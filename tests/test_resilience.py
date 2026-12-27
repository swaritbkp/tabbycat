"""Load and failure tests on the slow paths: many people at once, a flaky or slow model, a failing store."""
import random
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from hello60 import llm, settings
from hello60.app import app

client = TestClient(app)


def _journey(i: int) -> tuple[list[int], float]:
    t = time.monotonic()
    codes = []
    r = client.post("/sessions/demo/" + ["arjun", "priya", "riya", "rohan"][i % 4])
    codes.append(r.status_code)
    sid = r.json()["session_id"]
    codes.append(client.post(f"/sessions/{sid}/question", json={"text": "is my sip enough"}).status_code)
    q = client.get(f"/sessions/{sid}/next-question").json()
    codes.append(client.post(f"/sessions/{sid}/discovery",
                             json={"question_id": q["question_id"], "answer": "to retire early"}).status_code)
    codes.append(client.post(f"/sessions/{sid}/email", json={"email": f"p{i}@example.com", "consent": True}).status_code)
    return codes, time.monotonic() - t


def test_a_room_of_120_people_at_once(caplog):
    """480 requests from 24 threads. Checks every answer is 200 and the server-side time per request
    (from the request log), which is what a person feels; thread scheduling in the test client is not."""
    import json
    import logging
    caplog.set_level(logging.INFO, logger="hello60")
    logging.getLogger("hello60").propagate = True
    try:
        with ThreadPoolExecutor(max_workers=24) as pool:
            results = list(pool.map(_journey, range(120)))
    finally:
        logging.getLogger("hello60").propagate = False
    assert all(c == 200 for codes, _ in results for c in codes)
    ms = sorted(json.loads(r.getMessage())["ms"] for r in caplog.records
                if r.getMessage().startswith('{"ts"') and '"event": "http"' in r.getMessage())
    assert len(ms) >= 480
    p95, p99 = ms[int(0.95 * len(ms))], ms[int(0.99 * len(ms))]
    assert p95 < 250 and p99 < 1000, f"server p95 {p95} ms, p99 {p99} ms"
    assert statistics.median(t for _, t in results) < 10


def test_flaky_and_slow_model_never_breaks_an_answer(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_KEY", "chaos")
    monkeypatch.setattr(settings, "MODEL_FALLBACKS", ("backup",))
    monkeypatch.setattr(llm, "BREAKER", llm.Breaker())
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    rnd = random.Random(7)

    class R:
        def __init__(self, status, content):
            self.status_code, self._c = status, content

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return {"choices": [{"message": {"content": self._c}}]}

    def chaos(model, system, user, max_tokens):
        roll = rnd.random()
        if roll < 0.3:
            raise TimeoutError
        if roll < 0.5:
            return R(503, "")
        if roll < 0.6:
            return R(200, "garbage, not json, with 99 new numbers and the best fund")
        return R(200, '{"topic": "sip_enough", "confidence": 0.9}' if "<question>" in user else user[9:-10])
    monkeypatch.setattr(llm, "_post", chaos)
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    for _ in range(10):
        r = client.post(f"/sessions/{sid}/question", json={"text": "is my sip enough for 55"})
        assert r.status_code == 200
        body = r.json()
        assert "best fund" not in str(body) and " 99 " not in str(body)


def test_breaker_keeps_latency_low_when_model_is_down(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_KEY", "down")
    monkeypatch.setattr(llm, "BREAKER", llm.Breaker())
    slept = []
    monkeypatch.setattr(llm.time, "sleep", lambda s: slept.append(s))
    calls = []

    def down(*a):
        calls.append(1)
        raise TimeoutError
    monkeypatch.setattr(llm, "_post", down)
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    for _ in range(6):
        assert client.post(f"/sessions/{sid}/question", json={"text": "when can I retire"}).status_code == 200
    first_two = 2 * 2 * (1 + len(settings.MODEL_FALLBACKS))       # two questions, two jobs, retries per model
    assert len(calls) <= first_two * 2, "breaker should stop calls after repeated failures"
