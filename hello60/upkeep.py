"""Background upkeep: meeting reminders and data retention. One small loop, safe with several workers.

Reminders (to cut no-shows): an agenda the day before and a short reminder an hour before each booked meeting.
Each (session, kind) is claimed in the store first, so two workers never send the same reminder twice.
Retention (DPDP storage limitation): answers from people who neither booked nor left an email are deleted after
HELLO60_RETAIN_DAYS (default 30). People who booked or asked for an email keep their data for
HELLO60_RETAIN_BOOKED_DAYS (default 90) after the meeting or the request, then it is deleted too (purpose served).
Emails print to the console until HELLO60_SMTP_URL is set (see followup.py).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from datetime import UTC, datetime, timedelta

from . import followup, settings
from .money import words_inr
from .store import REPO

log = logging.getLogger("hello60.upkeep")
REMINDERS = {"day_before": timedelta(hours=24), "hour_before": timedelta(hours=1)}
EVERY_SECONDS = 60


def retain_days() -> int:
    return int(os.getenv("HELLO60_RETAIN_DAYS", "30"))


def _when(slot: datetime) -> str:
    return slot.strftime("%A %d %B at %I:%M %p").replace(" 0", " ")


def agenda_email(session_id: str, slot: datetime, mode: str) -> tuple[str, str]:
    """The day-before email: when, how, what they asked, and what to have handy. No advice, no numbers beyond
    their own confirmed answers."""
    s = REPO.get(session_id)
    host = settings.HOST_NAME
    asked = [q["text"] for q in s.questions][:3]
    lines = [f"Hello,\n\nA reminder that you meet {host} tomorrow, {_when(slot)} IST ({mode}).", ""]
    if s.person:
        lines.append(f"You told us you'd like the choice to stop working at {s.person.stop_age}, and you save "
                     f"about {words_inr(s.person.monthly_saving)} a month.")
    if asked:
        lines += ["", "You asked:"] + [f"- {q}" for q in asked]
        lines.append(f"{host} will start with these.")
    lines += ["", "If you can, have these handy (no need to send them):",
              "- your latest PF or EPF balance", "- a list of what you hold today (FDs, SIPs, policies)",
              "- your health and life cover amounts",
              "", "To change or cancel, reply to this email.", "", host]
    return f"Tomorrow: your meeting with {host}", "\n".join(lines) + "\n" + "\n".join(settings.disclaimer_lines())


def hour_email(slot: datetime, mode: str) -> tuple[str, str]:
    host = settings.HOST_NAME
    return (f"In an hour: your meeting with {host}",
            f"Hello,\n\nYou meet {host} at {_when(slot)} IST ({mode}). See you soon.\n\n{host}\n")


def send_due(now: datetime | None = None) -> list[tuple[str, str]]:
    """Send every reminder that is due and not yet sent. Returns (session id, kind) for each one sent."""
    now = now or datetime.now(UTC)
    sent: list[tuple[str, str]] = []
    if not followup.email_on():                    # email off: nothing can go, and none is marked as gone
        return sent
    for sid, slot_iso in REPO.bookings():
        slot = datetime.fromisoformat(slot_iso)
        if slot <= now:
            continue
        for kind, ahead in REMINDERS.items():
            # due once we are inside the window; the day-before one is skipped for meetings booked less than
            # 3 hours before the hour-before one would go, so a same-day booking gets one reminder, not two
            if now < slot - ahead or (kind == "day_before" and slot - now < timedelta(hours=3)):
                continue
            contact = REPO.contact(sid)
            if contact is None or not REPO.claim_reminder(sid, kind):
                continue
            try:
                mode = (REPO.get(sid).booking or {}).get("mode", "call")
                subject, body = agenda_email(sid, slot, mode) if kind == "day_before" else hour_email(slot, mode)
                followup.send_email(contact.email, subject, body)
                sent.append((sid, kind))
            except Exception:                      # one bad record must not stop the others
                log.exception("reminder failed", extra={"kind": kind})
    return sent


def retain_booked_days() -> int:
    return int(os.getenv("HELLO60_RETAIN_BOOKED_DAYS", "90"))


def purge(now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    n = REPO.purge_unbooked(now - timedelta(days=retain_days()))
    n += REPO.purge_served(now - timedelta(days=retain_booked_days()))
    if n:
        log.info("purged unbooked sessions", extra={"count": n})
    return n


JOBS: dict[str, dict] = {}       # job -> last run: when, result, how long, whether this server held the lock


def run_job(name: str, fn) -> bool:
    """Run a background job on one server only: whoever holds the job's lock runs it, the others skip this tick.
    Reminders are also guarded per message (claim_reminder), so even a lost lock can't send one twice."""
    from . import metrics
    started = datetime.now(UTC)
    with REPO.leader(name) as lead:
        if not lead:
            JOBS[name] = {**JOBS.get(name, {}), "skipped_at": started.isoformat(timespec="seconds")}
            metrics.JOB_RUNS.inc(job=name, result="skipped")
            return False
        try:
            fn()
            result = "ok"
        except Exception:
            log.exception("job failed", extra={"job": name})
            result = "failed"
    ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
    JOBS[name] = {"at": started.isoformat(timespec="seconds"), "result": result, "ms": ms}
    metrics.JOB_RUNS.inc(job=name, result=result)
    return result == "ok"


async def loop() -> None:
    """Runs for the life of the app. Purge once an hour, reminders every minute; each job on one server only."""
    ticks = 0
    while True:
        try:
            await asyncio.to_thread(run_job, "reminders", send_due)
            from . import erase, memory, webhook
            if memory.enabled():
                await asyncio.to_thread(run_job, "erase_queue", erase.drain)
            if webhook.enabled():
                await asyncio.to_thread(run_job, "webhooks", webhook.deliver_due)
            if ticks % 60 == 0:
                await asyncio.to_thread(run_job, "purge", purge)
        except Exception:
            log.exception("upkeep tick failed")
        ticks += 1
        await asyncio.sleep(EVERY_SECONDS)


@contextlib.asynccontextmanager
async def lifespan(_app):
    task = None
    if os.getenv("HELLO60_UPKEEP", "1") == "1":
        task = asyncio.create_task(loop())
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

