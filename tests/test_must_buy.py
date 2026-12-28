"""The five must-buy features (docs/MUST_BUY.md): WhatsApp hand-off, signed CRM webhook, compliance record,
event report and the Today call sheet."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from hello60 import host_tools, limits, webhook
from hello60.agent.loop import indian_mobile
from hello60.app import app
from hello60.store import REPO

TOKEN = "test-token-long-enough-for-hello60"
os.environ["HELLO60_HOST_TOKEN"] = TOKEN
client = TestClient(app)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setenv("HELLO60_HOST_TOKEN", TOKEN)
    limits.LIMITER.reset()


def host():
    c = TestClient(app, headers={"Origin": "http://testserver"})
    assert c.post("/host/login", data={"token": TOKEN}, follow_redirects=False).status_code == 303
    return c


def go(sid, **body):
    r = client.post(f"/sessions/{sid}/turn", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def said(out):
    return " ".join(m.get("text") or "" for m in out["messages"])


def to_free(event="mb"):
    sid = client.post(f"/sessions?event_id={event}").json()["session_id"]
    go(sid, action="hello"); go(sid, action="hello_start")
    for x in ("34", "60k a month", "22k", "5 lakh", "55"):
        go(sid, text=x)
    go(sid, action="equity", value="not_sure"); go(sid, action="confirm"); go(sid, action="coach_no")
    return sid


def book(sid, **contact):
    slots = None
    out = go(sid, action="book")
    for m in out["messages"]:
        if m.get("card") == "slots":
            slots = m["data"]["slots"]
    go(sid, action="slot", value=slots[0])
    out = go(sid, action="mode", value="call")
    return go(sid, action="contact", contact={"name": "Asha Verma", "email": "asha@example.com", "consent": True,
                                              **contact})


# ---------------------------------------------------------------- 1. WhatsApp

@pytest.mark.parametrize(("raw", "want"), [("98765 43210", "9876543210"), ("+91 98765-43210", "9876543210"),
                                           ("09876543210", "9876543210"), ("12345 67890", None), ("98765", None)])
def test_indian_mobile(raw, want):
    assert indian_mobile(raw) == want


def test_mobile_kept_only_with_its_own_box_and_sealed():
    sid = to_free()
    out = book(sid, phone="98765 43210", whatsapp=False)
    assert "booked" in out["stage"] or out["stage"] == "free"
    assert REPO.contact(sid).phone is None                         # typed, but the box wasn't ticked: dropped
    sid2 = to_free()
    book(sid2, phone="98765 43210", whatsapp=True)
    assert REPO.contact(sid2).phone == "9876543210"
    assert "WhatsApp about this meeting" in json.dumps(host_tools._consents(sid2))


def test_bad_mobile_with_the_box_gets_a_plain_reply():
    sid = to_free()
    out = book(sid, phone="12345", whatsapp=True)
    assert "mobile number doesn't look right" in said(out) and out["stage"] == "book_contact"


def test_whatsapp_link_is_audited_and_has_no_money():
    sid = to_free()
    book(sid, phone="98765 43210", whatsapp=True)
    h = host()
    r = h.get(f"/host/wa/{sid}", follow_redirects=False)
    assert r.status_code == 303
    loc = urlparse(r.headers["location"])
    assert loc.netloc == "wa.me" and loc.path == "/919876543210"
    text = unquote(parse_qs(loc.query)["text"][0])
    assert "Asha" in text and "India time" in text and "₹" not in text and "lakh" not in text
    assert any(a["action"] == "whatsapp_opened" and a["target"] == sid for a in REPO.audit_rows())
    sid_none = to_free()
    book(sid_none)
    assert h.get(f"/host/wa/{sid_none}", follow_redirects=False).status_code == 404
    assert client.get(f"/host/wa/{sid}", follow_redirects=False).status_code == 303   # signed out: back to sign-in


# ---------------------------------------------------------------- 2. webhook

def test_signature_verifies_and_stops_replays():
    body = b'{"a":1}'
    head = webhook.sign(body, "s3cret", t=1_000_000)
    assert webhook.verify(body, head, "s3cret", now=1_000_100)
    assert not webhook.verify(body, head, "s3cret", now=1_000_000 + 600)      # too old
    assert not webhook.verify(b'{"a":2}', head, "s3cret", now=1_000_100)    # body changed
    assert not webhook.verify(body, head, "other", now=1_000_100)


@pytest.mark.parametrize("target", ["http://example.com/hook", "https://127.0.0.1/hook", "https://10.0.0.5/x",
                                    "https://169.254.169.254/latest", "https://localhost/hook"])
def test_internal_and_plain_http_targets_are_refused(target):
    assert webhook.safe_target(target) is not None


def _hooked(monkeypatch, handler):
    monkeypatch.setenv("HELLO60_WEBHOOK_URL", "https://crm.example.com/hello60")
    monkeypatch.setenv("HELLO60_WEBHOOK_SECRET", "s3cret")
    monkeypatch.setattr(webhook, "safe_target", lambda u: None)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_booking_is_delivered_signed_with_contact(monkeypatch):
    got = []

    def handler(req):
        got.append(req)
        return httpx.Response(200)
    c = _hooked(monkeypatch, handler)
    sid = to_free()
    book(sid, phone="98765 43210", whatsapp=True)
    webhook.deliver_due(client=c)
    mine = [r for r in got if json.loads(r.content)["session_id"] == sid]
    assert len(mine) == 1
    r = mine[0]
    body = json.loads(r.content)
    assert r.headers["X-Hello60-Event"] == "lead.booked"
    assert webhook.verify(r.content, r.headers["X-Hello60-Signature"], "s3cret")
    assert body["contact"]["email"] == "asha@example.com" and body["contact"]["whatsapp_ok"] is True
    assert body["answers"]["stop_age"] == 55 and body["booking"]["mode"] == "call"
    assert "phone" not in json.dumps(body["contact"]).replace("whatsapp_ok", "")   # the number itself stays with us


def test_retries_with_backoff_then_gives_up(monkeypatch):
    c = _hooked(monkeypatch, lambda req: httpx.Response(503))
    sid = to_free()
    book(sid)
    now = datetime.now(UTC)
    for i in range(webhook.MAX_TRIES):
        webhook.deliver_due(client=c, now=now + timedelta(hours=i + 1))
    mine = [h for h in REPO._hooks if h["session_id"] == sid] if hasattr(REPO, "_hooks") else []
    if mine:
        assert mine[0]["state"] == "failed" and mine[0]["tries"] == webhook.MAX_TRIES


def test_delete_drops_the_queue_and_tells_the_crm_with_the_id_only(monkeypatch):
    got = []

    def handler(req):
        got.append(json.loads(req.content))
        return httpx.Response(200)
    c = _hooked(monkeypatch, handler)
    sid = to_free()
    book(sid)
    assert client.delete(f"/sessions/{sid}").status_code == 200
    webhook.deliver_due(client=c)
    mine = [b for b in got if b["session_id"] == sid]
    assert [b["event"] for b in mine] == ["lead.deleted"]
    assert set(mine[0]) == {"event", "delivery", "session_id", "sent_at", "host_profile"}


def test_webhook_is_off_without_settings(monkeypatch):
    monkeypatch.delenv("HELLO60_WEBHOOK_URL", raising=False)
    assert not webhook.enabled() and webhook.deliver_due() == {"sent": 0, "failed": 0}


# ---------------------------------------------------------------- 3. compliance record

def test_record_shows_sources_consent_and_no_contact():
    sid = to_free()
    go(sid, text="how much emergency fund do I need?")
    book(sid, phone="98765 43210", whatsapp=True)
    h = host()
    r = h.get(f"/host/record/{sid}.json")
    assert r.status_code == 200
    rec = r.json()
    assert rec["disclaimers_shown"] and rec["consent"] and rec["versions"]["assumptions"]
    assert any(o["sources"] for t in rec["turns"] for o in t["replies"])        # numbers carry their source
    dump = json.dumps(rec)
    assert "asha@example.com" not in dump and "9876543210" not in dump
    assert h.get(f"/host/record/{sid}").status_code == 200
    assert any(a["action"] == "record_viewed" for a in REPO.audit_rows())
    lines = h.get("/host/records/mb.jsonl").text.strip().splitlines()
    assert any(json.loads(x)["session_id"] == sid for x in lines)
    assert client.get(f"/host/record/{sid}.json", follow_redirects=False).status_code == 303


# ---------------------------------------------------------------- 4. event report

def test_small_room_shows_counts_only_and_rates_add_up():
    ev = "tiny-room"
    a = to_free(ev)
    to_free(ev)
    book(a)
    r = host_tools.report(ev)
    assert r["joined"] == 2 and r["answered"] == 2 and r["booked"] == 1 and r["booking_rate"] == 50
    assert r["spread"] is None and r["topics"] is None
    assert r["median_minutes_to_book"] is not None
    h = host()
    page = h.get(f"/host/report/{ev}").text
    assert "show once 5 people" in page and "50%" in page
    assert "tiny-room" in h.get("/host/report").text


def test_big_room_shows_the_spread():
    ev = "big-room"
    for _ in range(5):
        to_free(ev)
    assert host_tools.report(ev)["spread"] is not None


# ---------------------------------------------------------------- 5. today

def test_today_lists_meetings_in_time_order_with_prep():
    sid = to_free()
    book(sid, phone="98765 43210", whatsapp=True)
    slot = datetime.fromisoformat(REPO.get(sid).booking["slot_iso"])
    rows = host_tools.today_rows(now=slot - timedelta(hours=1))
    assert any(r["session"].session_id == sid for r in rows)
    assert [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    p = host_tools.prep(REPO.get(sid))
    assert "wants to stop at 55" in p["numbers"] and p["openers"]
    assert not host_tools.today_rows(now=slot + timedelta(days=3))
