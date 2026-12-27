from fastapi.testclient import TestClient

from hello60 import limits
from hello60.app import app
from hello60.limits import Limiter

client = TestClient(app, headers={"Origin": "http://testserver"})


def test_sliding_window():
    lim = Limiter()
    assert all(lim.allow("k", 3, 60, now=t) == 0 for t in (0, 1, 2))
    assert lim.allow("k", 3, 60, now=3) == 58       # oldest hit expires at 60
    assert lim.allow("k", 3, 60, now=60.5) == 0


def test_bad_json_is_400_and_bad_answers_stay_422():
    sid = client.post("/sessions").json()["session_id"]
    r = client.post(f"/sessions/{sid}/answers", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 400
    r2 = client.post(f"/sessions/{sid}/answers", json={"age": 5})
    assert r2.status_code == 422


def test_oversized_body_and_long_fields():
    sid = client.post("/sessions").json()["session_id"]
    big = "x" * (limits.MAX_BODY_BYTES + 1)
    assert client.post(f"/sessions/{sid}/question", content=big.encode(),
                       headers={"content-type": "application/json"}).status_code == 413
    r = client.post(f"/sessions/{sid}/answers", json={"age": 30, "monthly_spend": "9" * 41, "monthly_saving": "1",
                                                      "savings_so_far": "1", "stop_age": 60})
    assert r.status_code == 422


def test_per_session_rate_limit(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (3, 60))
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    codes = [client.post(f"/sessions/{sid}/question", json={"text": "how much SIP"}).status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429
    other = client.post("/sessions/demo/arjun").json()["session_id"]          # other people are unaffected
    assert client.post(f"/sessions/{other}/question", json={"text": "how much SIP"}).status_code == 200


def test_question_cap(monkeypatch):
    monkeypatch.setattr("hello60.service.MAX_QUESTIONS", 2)
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    codes = [client.post(f"/sessions/{sid}/question", json={"text": "is my sip enough"}).status_code
             for _ in range(3)]
    assert codes == [200, 200, 429]


def test_host_login_brute_force_limited(monkeypatch):
    monkeypatch.setitem(limits.RULES, "login", (2, 600))
    codes = [client.post("/host/login", data={"token": "guess"}).status_code for _ in range(3)]
    assert codes == [401, 401, 429]
