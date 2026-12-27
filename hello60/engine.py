"""run_planning_engine: the one tool that produces every number Hello60 shows.

Returns plain dicts, each with a calc id, so the brief can cite them and the trace shows them.
No personal identifiers go into spans: only ages and amounts.
"""
from __future__ import annotations

from dataclasses import asdict

from . import calc
from .tracing import tool


@tool("run_planning_engine", "Sixty ranges, freedom age range and gap to goal from the five answers")
def run_planning_engine(p: calc.Person) -> dict:
    return {
        "inputs": asdict(p),
        "sixty_a": calc.sixty(p),
        "sixty_b": calc.sixty(p, step_up=calc.STEP_UP),
        "freedom": calc.freedom_range(p),
        "freedom_step_up": {b: calc.freedom_age(p, b, step_up=calc.STEP_UP) for b in ("high", "mid", "low")},
        "gap": calc.gap_to_goal(p),
    }


@tool("second_look", "Idle cash, cover and gap checks for a SEBI-registered adviser host")
def second_look(p: calc.Person) -> dict:
    return {"idle": calc.idle_cash(p), "cover": calc.cover_check(p), "gap": calc.gap_to_goal(p)}
