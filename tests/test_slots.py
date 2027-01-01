from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from hello60 import slots
from hello60.app import app
from hello60.ics import meeting_ics

IST = timezone(timedelta(hours=5, minutes=30))
client = TestClient(app)


def test_offered_respects_lead_time_hours_and_sunday():
    # Saturday 2 Jan 2027, 12:00 IST: lead time 2h -> first slot 14:00 is after Saturday's 14:00 close,
    # Sunday is closed, so the first slot is Monday 10:00.
    now = datetime(2027, 1, 2, 12, 0, tzinfo=IST)
    s = slots.offered(now)
    assert s[0] == datetime(2027, 1, 4, 10, 0, tzinfo=IST)
    assert len(s) == 0 or all(x.minute % 20 == 0 for x in s)


def test_offered_weekday_and_taken():
    now = datetime(2027, 1, 5, 9, 0, tzinfo=IST)            # Tuesday 9:00 -> first slot 11:00
    s = slots.offered(now)
    assert s[0] == datetime(2027, 1, 5, 11, 0, tzinfo=IST) and len(s) == 6
    s2 = slots.offered(now, taken={s[0].isoformat()})
    assert s2[0] == datetime(2027, 1, 5, 11, 20, tzinfo=IST)
    assert slots.is_offered(s[1], now) and not slots.is_offered(datetime(2027, 1, 5, 13, 0, tzinfo=IST), now)


def test_ics_is_valid_and_has_no_contact_details():
    text = meeting_ics("ses_x", datetime(2027, 1, 5, 11, 0, tzinfo=IST), 20, "Neha Sharma", "video")
    assert text.startswith("BEGIN:VCALENDAR") and "DTSTART:20270105T053000Z" in text and "DTEND:20270105T055000Z" in text
    assert "@example" not in text and text.endswith("END:VCALENDAR\r\n")


def _ready_session():
    sid = client.post("/sessions/demo/arjun").json()["session_id"]
    return sid


def test_double_booking_blocked_and_ics_download():
    first = client.get("/slots").json()["slots"][0]
    a, b = _ready_session(), _ready_session()
    body = {"slot_iso": first, "mode": "call", "name": "A", "email": "a@example.com", "consent": True}
    assert client.post(f"/sessions/{a}/booking", json=body).status_code == 200
    assert client.post(f"/sessions/{b}/booking", json={**body, "email": "b@example.com"}).status_code == 409
    assert first not in client.get("/slots").json()["slots"]
    r = client.get(f"/sessions/{a}/booking.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    client.delete(f"/sessions/{a}")                         # delete frees the slot
    assert first in client.get("/slots").json()["slots"]


def test_unoffered_slot_rejected():
    sid = _ready_session()
    body = {"slot_iso": "2020-01-01T10:00:00+05:30", "mode": "call", "name": "A", "email": "a@example.com",
            "consent": True}
    assert client.post(f"/sessions/{sid}/booking", json=body).status_code == 409


def test_a_full_set_of_slots_is_offered_at_any_time_of_the_week_even_after_many_bookings():
    # Pankaj (Jan 1): with a 48-hour horizon the booking tests ran out of slots on Friday afternoon, and on
    # Saturday 9 Jan at 11 am the live app would offer only 7. Every half hour of a week, after 24 bookings,
    # six slots are still offered.
    start = datetime(2027, 1, 4, 0, 0, tzinfo=IST)
    short = []
    for k in range(7 * 48):
        now = start + timedelta(minutes=30 * k)
        taken: set[str] = set()
        for _ in range(4):
            got = slots.offered(now, taken)
            if len(got) < 6:
                short.append((now.strftime("%a %H:%M"), len(taken), len(got)))
                break
            taken |= {s.isoformat() for s in got}
    assert not short, short[:5]


def test_saturday_9_january_at_11_am_offers_a_full_set():
    s = slots.offered(datetime(2027, 1, 9, 11, 0, tzinfo=IST))
    assert len(s) == 6 and s[0] == datetime(2027, 1, 9, 13, 0, tzinfo=IST)
