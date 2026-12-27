"""Load and failure tests on the slow paths: many people at once, a flaky or slow model, a failing store."""
import os
import random
import socket
import statistics
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from hello60 import llm, settings
from hello60.app import app

client = TestClient(app)


@pytest.fixture(scope="module")
def server():
    """A real server in its own process, so the test's 24 client threads don't compete with it for Python's lock
    (in-process timing measured the test client as much as the app). Uses the same store settings as the run."""
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    env = {**os.environ, "HELLO60_NO_DOTENV": "1", "HELLO60_RATE_IP_PER_MIN": "5000"}   # limits have their own tests
    workers = "1"
    if os.getenv("TEST_DATABASE_URL"):            # same as the Dockerfile: two workers when sessions live in Postgres
        env["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        workers = "2"
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "hello60.app:app", "--port", str(port), "--log-level", "warning",
                             "--workers", workers],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/health", timeout=0.5).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


def _journey(base: str, i: int) -> tuple[list[int], list[float]]:
    codes, times = [], []
    with httpx.Client(base_url=base, timeout=10) as c:
        def call(method, path, **kw):
            t = time.monotonic()
            r = c.request(method, path, **kw)
            times.append((time.monotonic() - t) * 1000)
            codes.append(r.status_code)
            return r
        sid = call("POST", "/sessions/demo/" + ["arjun", "priya", "riya", "rohan"][i % 4]).json()["session_id"]
        call("POST", f"/sessions/{sid}/question", json={"text": "is my sip enough"})
        q = call("GET", f"/sessions/{sid}/next-question").json()
        call("POST", f"/sessions/{sid}/discovery", json={"question_id": q["question_id"], "answer": "to retire early"})
        call("POST", f"/sessions/{sid}/email", json={"email": f"p{i}@example.com", "consent": True})
    return codes, times


def test_a_room_of_120_people_at_once(server):
    """480 requests from 24 threads at once against a real server process. Every answer must be 200, and the
    time each person waits per request must stay low: p95 under 250 ms, p99 under 1 s."""
    for i in range(8):                               # warm up: first requests pay one-off import and cache costs
        _journey(server, 1000 + i)
    with ThreadPoolExecutor(max_workers=24) as pool:
        results = list(pool.map(lambda i: _journey(server, i), range(120)))
    bad = Counter(c for codes, _ in results for c in codes if c != 200)
    assert not bad, f"non-200 answers: {dict(bad)}"
    ms = sorted(t for _, times in results for t in times)
    assert len(ms) == 600
    p95, p99 = ms[int(0.95 * len(ms))], ms[int(0.99 * len(ms))]
    assert p95 < 250 and p99 < 1000, f"p95 {p95:.0f} ms, p99 {p99:.0f} ms"
    assert statistics.median(ms) < 200          # 24 people tapping at the same moment, Postgres included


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
