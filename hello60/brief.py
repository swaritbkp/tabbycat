"""The adviser's brief: every line cites a calc id or rule id. Deterministic template, no model."""
from __future__ import annotations

from . import calc, settings
from .money import words_inr
from .store import Session, new_id


def draft(s: Session) -> dict:
    p = s.person
    if p is None:
        raise ValueError("no confirmed answers")
    a, b, f, g = calc.sixty(p), calc.sixty(p, calc.STEP_UP), calc.freedom_range(p), calc.gap_to_goal(p)
    lines = [
        f"# Hello60 {settings.active_profile()['brief_title'].lower()}",
        "",
        "## Their numbers (as confirmed by them)",
        f"- Age {p.age}; wants to stop at {p.stop_age}.",
        f"- Household spend {words_inr(p.monthly_spend)} a month (EMIs not included); saving {words_inr(p.monthly_saving)} a month.",
        f"- Savings so far {words_inr(p.savings_so_far)}.",
        "",
        "## What Hello60 showed them",
        (f"- Wealth at 60, today's rupees: {words_inr(a['low'])} to {words_inr(a['high'])} as now; "
         f"{words_inr(b['low'])} to {words_inr(b['high'])} with a 10% yearly step-up. [SIXTY_A, SIXTY_B]"),
        f"- Freedom age: {f['earliest'] or 'after 75'} to {f['latest'] or 'after 75'}. [FREEDOM]",
        (f"- Gap at {p.stop_age} (middle returns): {words_inr(g['gap_today'])} in today's rupees; "
         f"about {words_inr(g['extra_monthly'])} more a month closes it. [GAP]"),
        "",
        "## Their questions, in their words",
    ]
    for q in s.questions or [{"text": "(none asked)", "topic": None}]:
        where = q.get("topic") or "for you"
        lines.append(f'- "{q["text"]}" (answered on topic: {where})' if q.get("topic") else f'- "{q["text"]}" (for you to answer)')
    if s.second_look:
        lines += ["", f"## {settings.active_profile()['check_name']}"]
        for item in s.second_look:
            lines.append(f"- {item['list'].upper()}: {item['text']} [{', '.join(item['cites'])}]")
    if s.booking:
        lines += ["", f"## Meeting: {s.booking['slot_iso']} ({s.booking['mode']})"]
    lines += ["", "## Suggested opening",
              ("Start with what looks fine (the keep list), then the questions they asked, then the reviews, "
               "each with the cost of changing. No product in the first two messages.")]
    if not settings.active_profile().get("may_show_plan_after_approval"):
        lines += ["", "_Needs brief for a distributor or RM: facts and questions only, no advice or plan._"]
    return {"brief_id": new_id("brf"), "session_id": s.session_id, "status": "draft", "markdown": "\n".join(lines)}
