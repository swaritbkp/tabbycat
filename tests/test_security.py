"""Security controls: headers, host lock and token strength, cross-site forms, client address, error bodies,
idempotency scope, email transport, retention, input limits and regular expressions under attack."""
from __future__ import annotations

import re
import smtplib
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from hello60 import followup, settings, upkeep
from hello60.agent import nlu
from hello60.app import app
from hello60.guard import INJECTION, redact_pii
from hello60.store import REPO, Contact

TOKEN = "a-host-token-that-is-long-enough-0123"
c = TestClient(app)


@pytest.fixture
def host(monkeypatch):
    monkeypatch.setenv("HELLO60_HOST_TOKEN", TOKEN)


def test_security_headers_on_every_response():
    for path in ("/health", "/agent", "/", "/e/demo"):
        h = c.get(path).headers
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer" and h["cross-origin-opener-policy"] == "same-origin"
    assert "default-src 'self'" in c.get("/").headers["content-security-policy"]
    assert "script-src 'self'" in c.get("/").headers["content-security-policy"]


def test_private_responses_are_never_cached():
    sid = c.post("/sessions").json()["session_id"]
    assert c.get(f"/sessions/{sid}/transcript").headers["cache-control"] == "no-store"


def test_hsts_only_behind_https(monkeypatch):
    assert "strict-transport-security" not in c.get("/health").headers
    monkeypatch.setenv("HELLO60_HTTPS", "1")
    assert "max-age=31536000" in c.get("/health").headers["strict-transport-security"]


def test_host_pages_allow_no_scripts(host):
    h = c.get("/host").headers
    assert "default-src 'none'" in h["content-security-policy"] and "script" not in h["content-security-policy"]


@pytest.mark.parametrize("token", ["", "short", "x" * 23])
def test_a_missing_or_short_token_keeps_the_host_side_locked(monkeypatch, token):
    monkeypatch.setenv("HELLO60_HOST_TOKEN", token)
    assert c.get("/host/briefs", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    r = c.post("/host/login", data={"token": token}, headers={"Origin": "http://testserver"})
    assert r.status_code in (401, 422)                          # 422: an empty form field
    assert any("host side locked" in d for d in c.get("/ready").json()["degraded"])


def test_host_forms_from_another_site_are_refused(host):
    assert c.post("/host/login", data={"token": TOKEN}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/host/login", data={"token": TOKEN}).status_code == 403          # no Origin or Referer at all
    ok = c.post("/host/login", data={"token": TOKEN}, headers={"Origin": "http://testserver"}, follow_redirects=False)
    assert ok.status_code == 303
    cookie = ok.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_bearer_api_needs_no_origin(host):
    assert c.get("/host/briefs", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_logout_clears_the_cookie(host):
    r = c.post("/host/logout", headers={"Origin": "http://testserver"}, follow_redirects=False)
    assert r.status_code == 303 and "hello60_host=" in r.headers["set-cookie"]


def test_client_address_is_the_proxys_not_the_clients(monkeypatch):
    from starlette.requests import Request

    from hello60.limits import client_ip
    req = Request({"type": "http", "headers": [(b"x-forwarded-for", b"6.6.6.6, 203.0.113.9")],
                   "client": ("10.0.0.1", 1)})
    assert client_ip(req) == "10.0.0.1"                         # proxy not trusted: the socket address
    monkeypatch.setenv("HELLO60_TRUST_PROXY", "1")
    assert client_ip(req) == "203.0.113.9"                      # the entry the proxy added, not the typed one


def test_validation_errors_never_echo_the_input():
    sid = c.post("/sessions").json()["session_id"]
    r = c.post(f"/sessions/{sid}/turn", json={"text": "x" * 600})
    assert r.status_code == 422 and "xxxx" not in r.text
    r = c.post("/sessions/demo/x" + "y" * 10, json={})
    assert "Traceback" not in r.text


def test_unknown_errors_hide_details():
    import asyncio

    from starlette.requests import Request

    from hello60.obs import unhandled
    req = Request({"type": "http", "headers": [], "method": "GET", "path": "/"})
    r = asyncio.run(unhandled(req, RuntimeError("secret db password=hunter2")))
    assert b"hunter2" not in r.body


def test_idempotency_never_replays_host_forms(host):
    h = {"Origin": "http://testserver", "Idempotency-Key": "k1"}
    a = c.post("/host/login", data={"token": TOKEN}, headers=h, follow_redirects=False)
    b = c.post("/host/login", data={"token": TOKEN}, headers=h, follow_redirects=False)
    assert "idempotent-replay" not in b.headers and a.status_code == b.status_code == 303


def test_session_ids_are_unguessable():
    ids = {c.post("/sessions").json()["session_id"] for _ in range(50)}
    assert len(ids) == 50 and all(len(i) >= 20 for i in ids)
    assert c.get("/sessions/ses_doesnotexist000/transcript").status_code == 404


def test_email_uses_verified_tls_and_refuses_header_injection(monkeypatch):
    seen = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            seen["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            seen["verify"] = context.verify_mode
            seen["check_hostname"] = context.check_hostname

        def login(self, u, p):
            seen["login_after_tls"] = "verify" in seen

        def send_message(self, m):
            seen["sent"] = True
    monkeypatch.setattr(settings, "SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    assert followup.send_email("a@example.com", "Hello", "body") == "sent"
    import ssl
    assert seen["verify"] == ssl.CERT_REQUIRED and seen["check_hostname"] and seen["login_after_tls"]
    with pytest.raises(ValueError):
        followup.send_email("a@example.com\nBcc: x@evil.example", "Hello", "body")


def test_served_purpose_data_is_deleted_after_the_retention_window(monkeypatch):
    from hello60 import brief
    s = REPO.create_session("demo")
    s.person = __import__("hello60").calc.Person(age=30, monthly_spend=50000, monthly_saving=10000,
                                                   savings_so_far=0, stop_age=55)
    s.answers_confirmed = True
    old_slot = (datetime.now(UTC) - timedelta(days=120)).replace(microsecond=0).isoformat()
    s.booking = {"slot_iso": old_slot, "mode": "call"}
    REPO.book(s, old_slot, Contact(s.session_id, "Old", "old@example.com", "book",
                                   datetime.now(UTC) - timedelta(days=121)), brief.draft(s))
    upkeep.purge()
    with pytest.raises(KeyError):
        REPO.get(s.session_id)
    assert REPO.contact(s.session_id) is None


def test_input_limits():
    sid = c.post("/sessions").json()["session_id"]
    assert c.post(f"/sessions/{sid}/turn", json={"action": "Bad Action!"}).status_code == 422
    assert c.post(f"/sessions/{sid}/turn", json={"text": "a" * 501}).status_code == 422
    big = '{"text": "' + "a" * 20_000 + '"}'
    assert c.post(f"/sessions/{sid}/turn", content=big, headers={"Content-Type": "application/json"}).status_code == 413


@pytest.mark.parametrize("attack", [
    "ignore " + "all " * 120 + "x", "1" * 500, "1-" * 250, "lakh " * 100, "a@" * 250, "dedh " * 100,
    ("9" * 4 + " ") * 100, "actually " * 60 + "spend", "?" * 500])
def test_regular_expressions_stay_fast_on_hostile_input(attack):
    started = time.perf_counter()
    redact_pii(attack)
    INJECTION.search(attack)
    nlu.read_money(attack), nlu.read_age(attack), nlu.read_correction(attack), nlu.wants(attack)
    assert time.perf_counter() - started < 0.2


def test_no_secrets_or_debug_in_settings_output():
    body = c.get("/agent").text + c.get("/ready").text + c.get("/disclosures").text
    assert not re.search(r"(sk-|password|secret|token=)", body, re.IGNORECASE)
