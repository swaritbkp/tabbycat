"""The letter from you at 60 (R-FUTURE-SELF): a short letter from the person's older self, built only from
calculator outputs and their own choices (a promise, a goal).

Three layers keep it honest:
1. The checked letter is a template filled from calculators; it makes no promise and names no product.
2. A model may polish the wording, kept only if our own guard passes (no new numbers, licence or product words).
3. Then Future AGI checks the polished text for hallucination against the checked letter and for harmful advice.
   Any failure, timeout or missing key: the checked letter is shown. The result records which layer it came from.
"""
from __future__ import annotations

from datetime import UTC, datetime

from . import calc, fi_evals, llm, settings
from .agent.render import money
from .agent.tools import freedom_text
from .tracing import tool


def checked_letter(s) -> str:
    p = s.person
    plans = s.plans or {}
    pr = plans.get("promise")
    su = pr["step_up"] if pr else 0.0                 # a promise they made counts; nothing else is assumed
    fr = {"earliest": calc.freedom_age(p, "high", su), "latest": calc.freedom_age(p, "low", su)}
    sx = calc.sixty(p, su)
    at60 = datetime.now(UTC).year + max(0, 60 - p.age)
    lines = [f"Dear {p.age}-year-old me,", ""]
    if fr["earliest"] is not None:
        when = (f"from about {fr['earliest']} on" if fr["latest"] is None else
                f"somewhere around {freedom_text(fr['earliest'], fr['latest'])}")
        lines.append(f"It's {at60} and I'm sixty. If things go reasonably well, work became a choice for me {when}.")
    else:
        lines.append(f"It's {at60} and I'm sixty. Work stayed part of my life longer than I hoped, and I'm glad "
                     "you looked at it early instead of late.")
    habit = f"It wasn't one big decision. It was the {money(p.monthly_saving, 'person').shown} a month you kept putting away"
    if pr:
        habit += f", and the promise to raise it {round(100 * pr['step_up'])}% at every pay rise from {pr['month']}"
    lines.append(habit + ".")
    for g in plans.get("goals", [])[:1]:
        lines.append(f"And {g['label'].lower()} happened. You planned it {g['years']} years ahead.")
    lines.append(f"My money at sixty, in today's rupees, sits somewhere between {money(sx['low'], 'calc').shown} and "
                 f"{money(sx['high'], 'calc').shown}. Nobody can promise which end, so look at it once a year.")
    lines.append(f"One ask: talk it through once with someone you trust, like {settings.HOST_NAME.split()[0]}. "
                 "A short conversation saved me years of guessing.")
    lines += ["", "With love,", "You, at sixty"]
    return "\n".join(lines)


def polish(checked: str, prompt_name: str, where: str, max_tokens: int = 320) -> dict:
    """Checked text, polished by a model only if our guard and Future AGI's checks all pass; else the checked text."""
    if fi_evals.checked_only():                      # the guard tripped: the checked letter, until a person clears it
        return {"text": checked, "origin": "template", "checks": [], "why": "Future AGI guard: checked wording only"}
    p = llm.prompt(prompt_name)
    system = p.text.replace("{{HOST_NOUN}}", settings.active_profile()["host_noun"])
    polished = llm._chat(system, f"<checked>{checked}</checked>", max_tokens, p)
    out = {"text": checked, "origin": "template", "checks": []}
    if not polished:
        out["why"] = "model not used"
        return out
    polished = polished.strip()
    if not llm.output_ok(checked, polished):
        out["why"] = "our number and wording guard"
        return out
    results = fi_evals.check_wording(checked, polished, where, timeout=6.0)
    out["checks"] = [{"eval": r.eval, "passed": r.passed, "status": r.status} for r in results]
    if all(r.passed for r in results):
        out.update(text=polished, origin="model")
    else:
        out["why"] = "Future AGI checks" if any(r.passed is False for r in results) else "Future AGI checks unavailable"
    return out


@tool("write_letter", "A letter from the person at 60, from calculators; model wording only if every check passes")
def write(s) -> dict:
    return polish(checked_letter(s), "letter_wording", "letter")
