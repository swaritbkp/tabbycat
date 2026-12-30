"""Pankaj's step 4 (Dec 30). Each test failed before its fix.

1 the contact step says "so Neha can reach you", not "for the confirmation"
2 with email off, the host sees "Copy message", not "Send", and gets the message to copy and send themselves
3 with email off, the server log never prints the email address or the message text
"""
from __future__ import annotations

import logging
import os

import pytest
from fastapi.testclient import TestClient

from hello60 import followup, limits, settings
from hello60.app import app
from hello60.store import REPO

TOKEN = "test-token-long-enough-for-hello60"
os.environ["HELLO60_HOST_TOKEN"] = TOKEN
EMAIL = "copy.test@example.com"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setitem(limits.RULES, "ip", (100_000, 60))
    monkeypatch.setattr(settings, "SMTP_URL", "")                   # email off, as on the live app now


def host() -> TestClient:
    c = TestClient(app, headers={"Origin": "http://testserver"})
    assert c.post("/host/login", data={"token": TOKEN}, follow_redirects=False).status_code == 303
    return c


def chat(event="demo"):
    c = TestClient(app)
    sid = c.post(f"/sessions?event_id={event}").json()["session_id"]

    def go(**b):
        r = c.post(f"/sessions/{sid}/turn", json=b)
        assert r.status_code == 200, r.text
        return r.json()
    go(action="hello")
    go(action="hello_start")
    for x in ("31", "60k", "15k", "3 lakh", "60"):
        go(text=x)
    go(action="equity", value="not_sure")
    go(action="confirm")
    go(action="coach_no")
    return sid, go


def said(out: dict) -> str:
    return " | ".join(m.get("text") or "" for m in out["messages"])


def emailed(followup_ok: bool = False) -> str:
    sid, go = chat("cm")
    go(text="Should I move my PF to NPS?")
    go(action="book")
    go(action="email_only")
    go(action="contact", contact={"email": EMAIL, "consent": True, "followup": followup_ok})
    return sid


def brief_of(sid: str) -> dict:
    return next(b for b in REPO.briefs() if b["session_id"] == sid)


# ---------------------------------------------------------------- 1. contact step wording

def test_the_contact_step_says_so_neha_can_reach_you():
    _, go = chat()
    out = go(action="book")
    slot = next(m for m in out["messages"] if m.get("card") == "slots")["data"]["slots"][0]
    go(action="slot", value=slot)
    out = go(action="mode", value="call")
    assert out["stage"] == "book_contact"
    first = settings.HOST_NAME.split()[0]
    assert f"so {first} can reach you" in said(out) and "for the confirmation" not in said(out)


# ---------------------------------------------------------------- 2. "Copy message", not "Send"

def test_with_email_off_the_host_sees_copy_message_not_send():
    sid = emailed()
    c = host()
    page = c.get("/host").text
    assert "Copy message" in page and "Approve and send" not in page
    r = c.post(f"/host/briefs/{brief_of(sid)['brief_id']}/send", data={"answer_text": "Thank you for asking."},
               follow_redirects=False)
    assert r.status_code == 200 and "Copy message" in r.text and "Thank you for asking." in r.text
    assert EMAIL in r.text                                           # so the host knows where to send it
    assert ">Send<" not in r.text
    assert brief_of(sid)["status"] == "approved"                     # never "sent": nothing was sent


def test_the_check_page_offers_copy_too_when_email_is_off():
    sid = emailed()
    c = host()
    r = c.post(f"/host/briefs/{brief_of(sid)['brief_id']}/send", data={"answer_text": "You will get 15% returns."},
               follow_redirects=False)
    assert r.status_code == 200 and "did not calculate" in r.text
    assert "Copy message" in r.text and ">Send<" not in r.text


def test_the_api_approve_with_email_off_is_approved_not_sent():
    sid = emailed()
    c = TestClient(app)
    r = c.post(f"/host/briefs/{brief_of(sid)['brief_id']}/approve", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200 and r.json() == {"status": "approved", "email": "off"}


def test_a_followup_with_email_off_is_copied_not_sent():
    sid = emailed(followup_ok=True)
    c = host()
    page = c.get("/host/followups").text
    c.post(f"/host/followups/{sid}/draft", follow_redirects=False)
    page = c.get("/host/followups").text
    assert "Copy message" in page and "Approve and send" not in page
    draft = REPO.get(sid).plans["followup_draft"]["text"]
    r = c.post(f"/host/followups/{sid}/send", data={"text": draft}, follow_redirects=False)
    assert r.status_code == 200 and "Copy message" in r.text and EMAIL in r.text


def test_with_email_on_the_host_still_sends(monkeypatch):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(settings, "SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr(followup, "send_email", lambda to, subject, body, ics=None: sent.append((to, body)) or "sent")
    sid = emailed()
    c = host()
    assert "Approve and send" in c.get("/host").text
    r = c.post(f"/host/briefs/{brief_of(sid)['brief_id']}/send", data={"answer_text": "Thank you for asking."},
               follow_redirects=False)
    assert r.status_code == 303 and sent and sent[0][0] == EMAIL and brief_of(sid)["status"] == "sent"


# ---------------------------------------------------------------- 3. nothing personal in the server log

def test_email_off_never_prints_the_address_or_the_message(capsys, caplog):
    caplog.set_level(logging.DEBUG)
    assert followup.send_email(EMAIL, "Subject line", "Secret body text") == "off"
    sid = emailed(followup_ok=True)
    c = host()
    c.post(f"/host/briefs/{brief_of(sid)['brief_id']}/send", data={"answer_text": "Private answer words."})
    c.post(f"/host/followups/{sid}/draft")
    c.post(f"/host/followups/{sid}/send", data={"text": REPO.get(sid).plans["followup_draft"]["text"]})
    out = capsys.readouterr()
    logged = out.out + out.err + caplog.text
    for secret in (EMAIL, "Secret body text", "Subject line", "Private answer words."):
        assert secret not in logged


def test_ready_says_email_is_off_not_printed():
    r = TestClient(app).get("/ready").json()
    assert not any("printed" in d for d in r["degraded"])
    assert any(d.startswith("email off") for d in r["degraded"])


# ---------------------------------------------------------------- 4. "Show message again" on an approved brief

def test_an_approved_brief_can_show_its_message_again():
    sid = emailed()
    c = host()
    bid = brief_of(sid)["brief_id"]
    c.post(f"/host/briefs/{bid}/send", data={"answer_text": "Thank you for asking."})
    page = c.get("/host").text
    assert "Show message again" in page and f"/host/briefs/{bid}/message" in page
    again = c.get(f"/host/briefs/{bid}/message")
    assert again.status_code == 200 and "Copy message" in again.text
    assert "Thank you for asking." in again.text and EMAIL in again.text
    assert brief_of(sid)["status"] == "approved"                     # looking again changes nothing


def test_show_message_again_needs_sign_in_and_an_approved_brief():
    sid = emailed()
    bid = brief_of(sid)["brief_id"]
    assert TestClient(app).get(f"/host/briefs/{bid}/message").status_code == 401
    assert host().get(f"/host/briefs/{bid}/message").status_code == 404     # still a draft: nothing to show
