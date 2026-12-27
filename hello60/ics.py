"""Calendar file (.ics, RFC 5545) for a booked meeting. No personal data beyond what the person sees."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def meeting_ics(uid: str, start: datetime, minutes: int, host: str, mode: str) -> str:
    end = start + timedelta(minutes=minutes)
    how = {"call": "Phone call", "video": "Video call", "in_person": "In person"}.get(mode, mode)
    desc = (f"{how} with {host} about the money questions you asked. "
            "Bring your questions. Nothing will be sold to you in this first meeting.")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hello60//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:{uid}@hello60", f"DTSTAMP:{_utc(datetime.now(UTC))}",
        f"DTSTART:{_utc(start)}", f"DTEND:{_utc(end)}", f"SUMMARY:{_esc('Meeting with ' + host)}",
        f"DESCRIPTION:{_esc(desc)}",
        "BEGIN:VALARM", "TRIGGER:-PT1H", "ACTION:DISPLAY", "DESCRIPTION:Hello60 meeting in one hour", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
