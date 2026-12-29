"""Decide (part one): the stages of a Hello60 conversation and the moves allowed between them.

A move that is not listed here is a bug, and raises. Tests walk thousands of random conversations through the
loop and check that no reply ever needs a move outside this table.
"""
from __future__ import annotations

from typing import Any

INTAKE = ("age", "spend", "save", "saved", "stop", "equity")

TRANSITIONS: dict[str, set[str]] = {
    "intro": {"age", "code"},
    # A returning person (memory.py) is asked only the answers memory doesn't have, so a later one can come next.
    "code": {*INTAKE, "readback"},
    "age": {"spend", "readback", *INTAKE},
    "spend": {"save", "unit", "readback", *INTAKE},
    "save": {"saved", "unit", "readback", *INTAKE},
    "saved": {"stop", "unit", "readback", *INTAKE},
    "stop": {"equity", "readback"},
    "equity": {"readback"},
    "unit": {"spend", "save", "saved", "stop", "readback"},
    "readback": {"change", "coach_offer", "remember", *INTAKE},
    "remember": {"coach_offer"},
    "change": {*INTAKE, "readback"},
    "sample": {"coach_offer"},
    "coach_offer": {"coach", "free", "readback"},
    "coach": {"free", "readback"},
    "free": {"topics", "mc", "book_slot", "email_contact", "readback", "risk", "goal_kind", "promise_size",
             "promise_month"},
    "topics": {"free", "mc", "book_slot", "email_contact", "readback", "risk", "goal_kind", "promise_size",
               "promise_month"},
    "goal_kind": {"goal_amt", "free"},
    "goal_amt": {"goal_years", "free"},
    "goal_years": {"free"},
    "promise_size": {"promise_month", "free"},
    "promise_month": {"free"},
    "mc": {"free"},
    "risk": {"hold_way", "free"},
    "hold_way": {"hold_pick", "cas", "free"},
    "hold_pick": {"hold_amt", "free"},
    "hold_amt": {"free", "deep_use"},
    "cas": {"hold_pick", "free", "deep_use"},
    "deep_use": {"free"},
    "book_slot": {"book_mode", "email_contact", "free"},
    "book_mode": {"book_contact", "free"},
    "book_contact": {"free", "book_slot"},
    "email_contact": {"free"},
}
STAGES = frozenset(TRANSITIONS)
# Stages where typing "actually I spend 60k" changes an answer.
CORRECTABLE = frozenset({*INTAKE, "unit", "readback", "change", "coach_offer", "coach", "free", "topics"})


class BadMove(RuntimeError):
    pass


def move(s: Any, to: str) -> None:
    """Change stage, or raise if the table doesn't allow it. Staying put is always allowed."""
    if to == s.stage:
        return
    if to not in TRANSITIONS.get(s.stage, set()):
        raise BadMove(f"{s.stage} -> {to}")
    s.stage = to
