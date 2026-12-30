"""Meeting reminders (never twice, never without a contact) and 30-day retention of unbooked answers."""
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from hello60 import upkeep
from hello60.app import app
from hello60.store import REPO

client = TestClient(app)


def _booked():
    sid = client.post("/sessions/demo/priya").json()["session_id"]
    client.post(f"/sessions/{sid}/question", json={"text": "is my sip enough to stop at 50"})
    slot = client.get("/slots").json()["slots"][-1]
    r = client.post(f"/sessions/{sid}/booking", json={"slot_iso": slot, "mode": "video", "name": "P",
                                                      "email": "p@example.com", "consent": True})
    assert r.status_code == 200
    return sid, datetime.fromisoformat(slot)


def test_reminders_go_once_each_in_their_window(monkeypatch):
    mails: list[str] = []
    monkeypatch.setattr(upkeep.settings, "SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr(upkeep.followup, "send_email",
                        lambda to, subject, body, ics=None: mails.append(subject + "\n" + body) or "sent")
    sid, slot = _booked()
    assert (sid, "day_before") not in upkeep.send_due(slot - timedelta(hours=30))     # too early
    day = upkeep.send_due(slot - timedelta(hours=23))
    assert (sid, "day_before") in day and (sid, "hour_before") not in day
    out = "\n".join(mails)
    assert "Tomorrow: your meeting" in out and "is my sip enough to stop at 50" in out and "PF" in out
    assert (sid, "day_before") not in upkeep.send_due(slot - timedelta(hours=22))     # never twice
    hour = upkeep.send_due(slot - timedelta(minutes=50))
    assert (sid, "hour_before") in hour
    assert (sid, "hour_before") not in upkeep.send_due(slot - timedelta(minutes=40))
    assert all(x[0] != sid for x in upkeep.send_due(slot + timedelta(minutes=5)))     # past meetings: nothing


def _email_on(monkeypatch):
    monkeypatch.setattr(upkeep.settings, "SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr(upkeep.followup, "send_email", lambda to, subject, body, ics=None: "sent")


def test_with_email_off_no_reminder_is_marked_as_gone():
    sid, slot = _booked()
    assert upkeep.send_due(slot - timedelta(hours=23)) == []
    assert REPO.claim_reminder(sid, "day_before")                 # still unclaimed, so it can go once email is on


def test_same_day_booking_gets_only_the_hour_reminder(monkeypatch):
    _email_on(monkeypatch)
    sid, slot = _booked()
    sent = upkeep.send_due(slot - timedelta(hours=2))
    assert (sid, "day_before") not in sent
    assert (sid, "hour_before") in upkeep.send_due(slot - timedelta(minutes=30))


def test_unbooked_answers_go_after_30_days_booked_and_emailed_stay():
    cold = client.post("/sessions/demo/arjun").json()["session_id"]
    emailed = client.post("/sessions/demo/arjun").json()["session_id"]
    client.post(f"/sessions/{emailed}/email", json={"email": "e@example.com", "consent": True})
    booked, _ = _booked()
    upkeep.purge(datetime.now(UTC) + timedelta(days=29))
    REPO.get(cold)                                       # still there before 30 days
    upkeep.purge(datetime.now(UTC) + timedelta(days=31))
    for sid in (emailed, booked):
        REPO.get(sid)
    try:
        REPO.get(cold)
        raise AssertionError("cold session should be gone")
    except KeyError:
        pass


def test_funnel_counts_each_stage():
    ev = "funnel-test"
    a = client.post(f"/sessions?event_id={ev}").json()["session_id"]
    client.post(f"/sessions?event_id={ev}")
    body = {"age": "30", "monthly_spend": "50k", "monthly_spend_period": "month", "monthly_saving": "20k",
            "monthly_saving_period": "month", "savings_so_far": "2 lakh", "stop_age": "55"}
    client.post(f"/sessions/{a}/answers", json=body)
    client.post(f"/sessions/{a}/confirm")
    client.post(f"/sessions/{a}/question", json={"text": "when can I stop"})
    row = next(r for r in REPO.funnel() if r["event_id"] == ev)
    assert (row["started"], row["finished"], row["asked"], row["booked"]) == (2, 1, 1, 0)
