"""Calendar file (.ics, RFC 5545) for a booked meeting. No personal data beyond what the person sees."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta, timezone


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def event_uid(session_id: str, kind: str) -> str:
    """A stable id for one calendar event that never shows the session id: that id opens the chat's answers and its
    delete, and a calendar file is forwarded and shared. A keyed hash (HMAC-SHA256 with the host token, a server
    secret) can't be turned back into the id or worked out without the key, and it stays the same for the same
    booking, so calendar updates still match."""
    key = os.getenv("HELLO60_HOST_TOKEN") or "hello60-calendar"      # local runs without a token still get a hash
    return hmac.new(key.encode(), f"{kind}|{session_id}".encode(), hashlib.sha256).hexdigest()[:32]


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def meeting_ics(uid: str, start: datetime, minutes: int, host: str, mode: str) -> str:
    end = start + timedelta(minutes=minutes)
    how = {"call": "Phone call", "video": "Video call", "in_person": "In person"}.get(mode, mode)
    desc = (f"{how} with {host} about the money questions you asked. "
            "Bring your questions. Nothing will be sold to you in this first meeting.")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hello60//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:{event_uid(uid, 'meeting')}@hello60", f"DTSTAMP:{_utc(datetime.now(UTC))}",
        f"DTSTART:{_utc(start)}", f"DTEND:{_utc(end)}", f"SUMMARY:{_esc('Meeting with ' + host)}",
        f"DESCRIPTION:{_esc(desc)}",
        "BEGIN:VALARM", "TRIGGER:-PT1H", "ACTION:DISPLAY", "DESCRIPTION:Hello60 meeting in one hour", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def promise_ics(uid: str, month: str, pct: int, now: datetime | None = None) -> str:
    """A yearly all-day reminder on the 1st of the month of the next pay rise: the promise to future me."""
    now = now or datetime.now(UTC)
    m = MONTHS.index(month) + 1
    year = now.year if m > now.month else now.year + 1
    day = f"{year:04d}{m:02d}01"
    nxt = (datetime(year, m, 1, tzinfo=UTC) + timedelta(days=1)).strftime("%Y%m%d")
    desc = (f"Your Hello60 promise to future you: raise your monthly saving by {pct}% this year, as your pay rises. "
            "It's your promise, not a product. Change or drop it any time.")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hello60//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:{event_uid(uid, 'promise')}@hello60", f"DTSTAMP:{_utc(now)}",
        f"DTSTART;VALUE=DATE:{day}", f"DTEND;VALUE=DATE:{nxt}", "RRULE:FREQ=YEARLY",
        f"SUMMARY:{_esc(f'Raise my saving {pct}% (promise to future me)')}", f"DESCRIPTION:{_esc(desc)}",
        "BEGIN:VALARM", "TRIGGER:PT10H", "ACTION:DISPLAY", f"DESCRIPTION:{_esc('Your promise to future you')}",
        "END:VALARM", "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


IST = timezone(timedelta(hours=5, minutes=30))


def checkup_ics(uid: str, when: datetime, event_id: str) -> str:
    """An all-day reminder a year on: look at the numbers again, with the link back to the talk's chat."""
    day = when.astimezone(IST).strftime("%Y%m%d")
    nxt = (when.astimezone(IST) + timedelta(days=1)).strftime("%Y%m%d")
    desc = ("A year on: open Hello60 again and see how your Sixty has moved. Pay, savings and goals change; the "
            f"numbers should too. Event: {event_id}.")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hello60//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:{event_uid(uid, 'checkup')}@hello60", f"DTSTAMP:{_utc(datetime.now(UTC))}",
        f"DTSTART;VALUE=DATE:{day}", f"DTEND;VALUE=DATE:{nxt}", f"SUMMARY:{_esc('Money check-up: me at 60')}",
        f"DESCRIPTION:{_esc(desc)}", "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
