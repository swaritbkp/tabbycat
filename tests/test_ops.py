"""Health, readiness, request ids, idempotency, error envelopes and config validation."""
import json

from fastapi.testclient import TestClient

from hello60 import config_check
from hello60.app import app

client = TestClient(app, raise_server_exceptions=False)


def test_health_and_ready():
    assert client.get("/health").json() == {"ok": True}
    r = client.get("/ready").json()
    assert r["ready"] and r["checks"] == {"config": "ok", "storage": "ok"} and r["knowledge_version"] >= 1
    assert any(d.startswith("model:") for d in r["degraded"])            # no key in tests: degraded, still ready


def test_ready_fails_when_storage_is_down(monkeypatch):
    from hello60.store import REPO

    def boom():
        raise ConnectionError("db down")
    monkeypatch.setattr(REPO, "ping", boom)
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["checks"]["storage"] == "failed"


def test_request_id_echoed_and_generated():
    assert client.get("/health", headers={"X-Request-ID": "abc123"}).headers["x-request-id"] == "abc123"
    assert len(client.get("/health").headers["x-request-id"]) == 16


def test_idempotent_booking_is_not_repeated():
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    slot = client.get("/slots").json()["slots"][0]
    body = {"slot_iso": slot, "mode": "call", "name": "A", "email": "a@example.com", "consent": True}
    h = {"Idempotency-Key": "book-1-" + sid}
    first = client.post(f"/sessions/{sid}/booking", json=body, headers=h)
    again = client.post(f"/sessions/{sid}/booking", json=body, headers=h)
    assert first.status_code == again.status_code == 200 and again.headers.get("idempotent-replay") == "true"
    assert first.json() == again.json()                                    # same brief id: one brief, not two
    other = client.post(f"/sessions/{sid}/booking", json={**body, "mode": "video"}, headers=h)
    assert other.status_code == 422


def test_unexpected_error_has_envelope_and_transient_is_503(monkeypatch):
    from hello60 import app as app_mod

    class OperationalError(Exception):
        pass

    def broken(_):
        raise OperationalError("connection refused")
    monkeypatch.setattr(app_mod.REPO, "get", broken)
    r = client.get("/sessions/ses_x/next-question")
    assert r.status_code == 503 and r.headers["retry-after"] == "2" and "request_id" in r.json()

    def bug(_):
        raise ZeroDivisionError
    monkeypatch.setattr(app_mod.REPO, "get", bug)
    r = client.get("/sessions/ses_x/next-question")
    assert r.status_code == 500 and "ZeroDivision" not in r.text


def test_logs_are_json_without_personal_data(caplog):
    import logging
    caplog.set_level(logging.INFO, logger="hello60")
    logging.getLogger("hello60").propagate = True
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    client.post(f"/sessions/{sid}/email", json={"email": "secret.person@example.com", "consent": True})
    logging.getLogger("hello60").propagate = False
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith('{"ts"')]
    http = [x for x in lines if x["event"] == "http"]
    assert http and all({"request_id", "route", "status", "ms"} <= set(x) for x in http)
    dump = json.dumps(lines)
    assert "secret.person" not in dump and sid not in dump


def test_config_check_passes_and_catches_bad_refs(monkeypatch):
    assert config_check.problems() == []
    import yaml
    real = yaml.safe_load

    def bad(text):
        d = real(text)
        if isinstance(d, dict) and "concepts" in d:
            d["concepts"][0]["cites"] = ["R-DOES-NOT-EXIST"]
            d["concepts"][1]["when"] = ["typo_signal"]
        return d
    monkeypatch.setattr(config_check.yaml, "safe_load", bad)
    found = config_check.problems()
    assert any("unknown rule R-DOES-NOT-EXIST" in p for p in found) and any("typo_signal" in p for p in found)


def test_dotenv_loader(tmp_path, monkeypatch):
    from hello60 import _load_dotenv
    f = tmp_path / ".env"
    f.write_text("# comment\nHELLO60_T1=abc   # note\nHELLO60_T2=\nHELLO60_T3='q'\nHELLO60_T4=keep\n")
    monkeypatch.setenv("HELLO60_T4", "from-env")
    monkeypatch.delenv("HELLO60_T1", raising=False)
    _load_dotenv(f)
    import os
    assert os.environ["HELLO60_T1"] == "abc" and "HELLO60_T2" not in os.environ
    assert os.environ["HELLO60_T3"] == "q" and os.environ["HELLO60_T4"] == "from-env"
