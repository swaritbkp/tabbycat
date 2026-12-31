"""Forgets that must not be lost. When the memory service can't be reached, a forget is queued here (a random person
id and the answer's name, never a value) and finished later by the upkeep loop, or at the person's next turn. It is
never reported as done until the memory service has erased it and checked (its receipt is written there).

    queue(pid, slots)  slots are answer or extra names, or ["*"] for everything
    drain()            try what is due; retries back off from 1 to 60 minutes; after MAX_TRIES it is marked failed
                       and shows on /metrics, for a person to see to (never dropped silently)
    pending(pid)       names still waiting for this person
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from . import memory, metrics
from .store import REPO

log = logging.getLogger("hello60.erase")
MAX_TRIES = 30


def queue(pid: str, slots: list[str]) -> None:
    for slot in slots:
        REPO.erase_enqueue(pid, slot)
    metrics.MEMORY_CALLS.inc(op="erase_queued", result="queued")


def pending(pid: str | None) -> list[str]:
    return REPO.erase_pending(pid) if pid else []


def _one(pid: str, slot: str) -> None:
    if slot == "*":
        memory.forget_all(pid)
    else:
        memory.forget(pid, slot)              # found or not, verified: the answer is gone either way


def drain(now: datetime | None = None, person: str | None = None) -> dict:
    """Finish queued forgets that are due (only this person's, when given). Returns counts, for tests and ops."""
    now = now or datetime.now(UTC)
    done = failed = 0
    if not memory.enabled():
        return {"done": 0, "failed": 0}
    for row in REPO.erase_due(now if person is None else now + timedelta(days=1)):
        if person is not None and row["person_id"] != person:
            continue
        try:
            _one(row["person_id"], row["slot"])
            REPO.erase_result(row["id"], True, "erased and checked by the memory service", None)
            done += 1
        except memory.MemoryDown as e:
            tries = row["tries"] + 1
            retry = None if tries >= MAX_TRIES else now + timedelta(minutes=min(60, 2 ** min(tries - 1, 6)))
            REPO.erase_result(row["id"], False, f"memory down: {e}"[:200], retry)
            failed += 1
            if retry is None:
                log.error("a queued forget gave up after %s tries; see /metrics", tries)
                metrics.ERRORS.inc(kind="erase_gave_up")
    return {"done": done, "failed": failed}
