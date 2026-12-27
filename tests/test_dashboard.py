import os

from fastapi.testclient import TestClient

from hello60.app import app

os.environ["HELLO60_HOST_TOKEN"] = "test-token"


def _client():
    return TestClient(app)


def _brief(c):
    sid = c.post("/sessions/demo/arjun").json()["session_id"]
    c.post(f"/sessions/{sid}/question", json={"text": "how much term insurance do I need"})
    c.post(f"/sessions/{sid}/email", json={"email": "arjun@example.com", "consent": True})
    briefs = c.get("/host/briefs", headers={"Authorization": "Bearer test-token"}).json()
    return sid, next(b for b in briefs if b["session_id"] == sid)


def test_sign_in_required_and_wrong_token():
    c = _client()
    assert "Host token" in c.get("/host").text
    assert c.post("/host/login", data={"token": "nope"}).status_code == 401
    assert c.post("/host/briefs/brf_x/send", data={"answer_text": "x"}).status_code == 401


def test_read_edit_send():
    c = _client()
    _, b = _brief(c)
    r = c.post("/host/login", data={"token": "test-token"}, follow_redirects=False)
    assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
    c.cookies.set("hello60_host", "test-token")
    page = c.get("/host").text
    assert "how much term insurance do I need" in page and "[GAP]" in page
    assert "Approve and send" in page and "AMFI-registered" in page
    ok = c.post(f"/host/briefs/{b['brief_id']}/send", data={"answer_text": "Your cover estimate is in the brief."},
                follow_redirects=False)
    assert ok.status_code == 303
    sent = next(x for x in c.get("/host/briefs", headers={"Authorization": "Bearer test-token"}).json()
                if x["brief_id"] == b["brief_id"])
    assert sent["status"] == "sent"


def test_warns_on_new_numbers_and_forbidden_words():
    c = _client()
    _, b = _brief(c)
    c.cookies.set("hello60_host", "test-token")
    r = c.post(f"/host/briefs/{b['brief_id']}/send",
               data={"answer_text": "My advice: you will get 15% returns."}, follow_redirects=False)
    assert r.status_code == 200 and "did not calculate" in r.text and "advice" in r.text
    r2 = c.post(f"/host/briefs/{b['brief_id']}/send",
                data={"answer_text": "My advice: you will get 15% returns.", "confirm": "yes"}, follow_redirects=False)
    assert r2.status_code == 303


def test_non_ascii_token_is_401_not_500():
    c = _client()
    assert c.post("/host/login", data={"token": "पासवर्ड"}).status_code == 401
