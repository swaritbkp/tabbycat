import os

from fastapi.testclient import TestClient

from hello60.app import app

os.environ["HELLO60_HOST_TOKEN"] = "test-token-long-enough-for-hello60"


def _client():
    return TestClient(app, headers={"Origin": "http://testserver"})


def _brief(c):
    sid = c.post("/sessions/demo/arjun").json()["session_id"]
    c.post(f"/sessions/{sid}/question", json={"text": "how much term insurance do I need"})
    c.post(f"/sessions/{sid}/email", json={"email": "arjun@example.com", "consent": True})
    briefs = c.get("/host/briefs", headers={"Authorization": "Bearer test-token-long-enough-for-hello60"}).json()
    return sid, next(b for b in briefs if b["session_id"] == sid)


def _signin(c):
    assert c.post("/host/login", data={"token": "test-token-long-enough-for-hello60"}, follow_redirects=False).status_code == 303


def test_sign_in_required_and_wrong_token():
    c = _client()
    assert "Host token" in c.get("/host").text
    assert c.post("/host/login", data={"token": "nope"}).status_code == 401
    assert c.post("/host/briefs/brf_x/send", data={"answer_text": "x"}).status_code == 401


def test_read_edit_send(monkeypatch):
    from hello60 import followup, settings
    monkeypatch.setattr(settings, "SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr(followup, "send_email", lambda to, subject, body, ics=None: "sent")
    c = _client()
    _, b = _brief(c)
    r = c.post("/host/login", data={"token": "test-token-long-enough-for-hello60"}, follow_redirects=False)
    assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
    assert "test-token-long-enough-for-hello60" not in r.headers["set-cookie"]          # the cookie never carries the token
    page = c.get("/host").text
    assert "how much term insurance do I need" in page and "[GAP]" in page
    assert "Approve and send" in page and "AMFI-registered" in page
    ok = c.post(f"/host/briefs/{b['brief_id']}/send", data={"answer_text": "Your cover estimate is in the brief."},
                follow_redirects=False)
    assert ok.status_code == 303
    sent = next(x for x in c.get("/host/briefs", headers={"Authorization": "Bearer test-token-long-enough-for-hello60"}).json()
                if x["brief_id"] == b["brief_id"])
    assert sent["status"] == "sent"


def test_warns_on_new_numbers_and_forbidden_words(monkeypatch):
    from hello60 import followup, settings
    monkeypatch.setattr(settings, "SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr(followup, "send_email", lambda to, subject, body, ics=None: "sent")
    c = _client()
    _, b = _brief(c)
    _signin(c)
    r = c.post(f"/host/briefs/{b['brief_id']}/send",
               data={"answer_text": "My advice: you will get 15% returns."}, follow_redirects=False)
    assert r.status_code == 200 and "did not calculate" in r.text and "advice" in r.text
    r2 = c.post(f"/host/briefs/{b['brief_id']}/send",
                data={"answer_text": "My advice: you will get 15% returns.", "confirm": "yes"}, follow_redirects=False)
    assert r2.status_code == 303


def test_non_ascii_token_is_401_not_500():
    c = _client()
    assert c.post("/host/login", data={"token": "पासवर्ड"}).status_code == 401


def test_raw_token_or_expired_cookie_is_not_a_session():
    from hello60 import dashboard
    c = _client()
    c.cookies.set("hello60_host", "test-token-long-enough-for-hello60")
    assert "Host token" in c.get("/host").text
    old = dashboard._cookie_value(now=0)                       # expired long ago
    assert not dashboard._ok(old) and dashboard._ok(dashboard._cookie_value())
    good = dashboard._cookie_value()
    os.environ["HELLO60_HOST_TOKEN"] = "rotated-token-long-enough-for-hello60"
    try:
        assert not dashboard._ok(good)                         # changing the token signs everyone out
    finally:
        os.environ["HELLO60_HOST_TOKEN"] = "test-token-long-enough-for-hello60"


def test_funnel_and_call_first_order():
    c = _client()
    cold = c.post("/sessions/demo/arjun").json()["session_id"]
    c.post(f"/sessions/{cold}/email", json={"email": "cold@example.com", "consent": True})
    warm = c.post("/sessions/demo/arjun").json()["session_id"]
    c.post(f"/sessions/{warm}/question", json={"text": "how do I plan for my daughter's college"})
    slot = c.get("/slots").json()["slots"][0]
    assert c.post(f"/sessions/{warm}/booking", json={"slot_iso": slot, "mode": "call", "name": "W",
                                                       "email": "warm@example.com", "consent": True}).status_code == 200
    _signin(c)
    page = c.get("/host").text
    assert "Your events" in page and "Booked rate" in page and "Call these first" in page
    assert "booked a meeting" in page and "raised a child" in page
    from hello60 import dashboard
    assert dashboard.call_first(warm)[0] > dashboard.call_first(cold)[0]


def test_poster_has_qr_and_event_link():
    c = _client()
    assert c.get("/host/poster/jan10", follow_redirects=False).status_code == 303   # signed out
    _signin(c)
    r = c.get("/host/poster/jan10-ludhiana")
    assert r.status_code == 200 and "<svg" in r.text and "/e/jan10-ludhiana" in r.text
    assert c.get("/host/poster/bad%20id").status_code == 404
    assert c.get("/host/poster?event_id=new-talk", follow_redirects=False).headers["location"] == "/host/poster/new-talk"
