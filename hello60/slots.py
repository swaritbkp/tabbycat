"""Meeting slots from the host's weekly availability (config/host_availability.yaml), in IST."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from . import settings

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _tz(offset: str) -> timezone:
    sign = 1 if offset[0] == "+" else -1
    h, m = offset[1:].split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))


def offered(now: datetime | None = None, taken: set[str] | None = None) -> list[datetime]:
    """Nearest free slots: from now + lead time, within the horizon, not already booked."""
    cfg = settings.availability()
    tz = _tz(cfg["timezone"])
    now = (now or datetime.now(UTC)).astimezone(tz)
    start = now + timedelta(hours=cfg["min_lead_hours"])
    end = now + timedelta(hours=cfg["horizon_hours"])
    step = timedelta(minutes=cfg["slot_minutes"])
    taken = taken or set()
    out: list[datetime] = []
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end and len(out) < cfg["max_offered"]:
        for a, b in cfg["weekly"].get(DAYS[day.weekday()], []):
            ah, am = map(int, a.split(":"))
            bh, bm = map(int, b.split(":"))
            t = day.replace(hour=ah, minute=am)
            stop = day.replace(hour=bh, minute=bm)
            while t + step <= stop:
                if start <= t <= end and t.isoformat() not in taken:
                    out.append(t)
                    if len(out) >= cfg["max_offered"]:
                        return out
                t += step
        day += timedelta(days=1)
    return out


def is_offered(slot: datetime, now: datetime | None = None, taken: set[str] | None = None) -> bool:
    tz = _tz(settings.availability()["timezone"])
    return slot.astimezone(tz).isoformat() in {s.isoformat() for s in offered(now, taken)}


def slot_minutes() -> int:
    return settings.availability()["slot_minutes"]
