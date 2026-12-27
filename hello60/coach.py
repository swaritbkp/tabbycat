"""Discovery coach: after the numbers, ask one open question at a time, the way a good planner would.

The questions come from knowledge/planning.yaml (six-step process, planning areas, SPIN discovery). Which one
to ask is chosen by signals computed from the calculators, so a person whose cash is short is asked about
cash first, and a person with a gap to their stop age is asked which trade-off feels easier.

What the coach does not do: state facts, give numbers it did not get from the calculators, name products, or
call a model. Answers are stored in the person's own words (PII redacted) and go only to the host's brief.
The loop is bounded by coach_max_turns, and the person can skip any question.
"""
from __future__ import annotations

from functools import lru_cache

import yaml

from . import calc, settings
from .guard import looks_like_injection, redact_pii
from .money import words_inr
from .store import Session

ANSWER_MAX = 400


SIGNALS = frozenset({"always", "emergency_short", "has_dependants", "term_gap", "health_employer_only",
                     "health_low", "idle_cash", "emi_heavy", "near_stop", "goal_gap", "step_up_helps",
                     "negative_surplus", "zero_savings", "variable_income", "single_parent", "nri_returned",
                     "already_free", "age_55_plus"})
NEAR_STOP_YEARS = 10


@lru_cache
def knowledge() -> dict:
    return yaml.safe_load((settings.ROOT / "knowledge" / "planning.yaml").read_text(encoding="utf-8"))


@lru_cache
def library() -> dict:
    return yaml.safe_load((settings.ROOT / "knowledge" / "library.yaml").read_text(encoding="utf-8"))


def signals(s: Session) -> set[str]:
    """Which planning signals hold for this person. Every signal comes from a calculator output."""
    p = s.person
    out = {"always"}
    if p is None:
        return out
    checked = bool(s.second_look)
    if checked and p.liquid_cash is not None and calc.idle_cash(p)["short"] > 0:
        out.add("emergency_short")
    if checked and p.dependants > 0:
        out.add("has_dependants")
        if calc.cover_check(p)["term_gap"] > 0:
            out.add("term_gap")
    if checked and p.health_employer > 0 and p.health_own == 0:
        out.add("health_employer_only")
    if checked and calc.health_need(p)["total_gap"] > 0:
        out.add("health_low")
    if checked and p.liquid_cash is not None and calc.idle_cash(p)["idle"] > 0:
        out.add("idle_cash")
    debt = calc.debt_check(p)
    if checked and p.emis > 0 and debt["level"] in ("heavy", "stress"):
        out.add("emi_heavy")
    if debt["negative_surplus"]:
        out.add("negative_surplus")
    if p.savings_so_far <= 0:
        out.add("zero_savings")
    if p.income_type != "salaried":
        out.add("variable_income")
    if calc.household(p) == "single_parent":
        out.add("single_parent")
    if p.nri_returned:
        out.add("nri_returned")
    if p.age >= 55:
        out.add("age_55_plus")
    if calc.already_free(p):
        out.add("already_free")
    if p.stop_age - p.age <= NEAR_STOP_YEARS:
        out.add("near_stop")
    if calc.gap_to_goal(p)["gap"] > 0 and "already_free" not in out:
        out.add("goal_gap")
    base, stepped = calc.freedom_age(p, "mid"), calc.freedom_age(p, "mid", calc.STEP_UP)
    if stepped is not None and (base is None or base - stepped >= 2):
        out.add("step_up_helps")
    return out


def reflect(s: Session) -> str:
    """Say back what they told us, with their own confirmed numbers, before asking."""
    p = s.person
    if not s.discovery:
        return (f"You're {p.age}, your home runs on about {words_inr(p.monthly_spend)} a month, you save about "
                f"{words_inr(p.monthly_saving)} a month, and you'd like the choice to stop working at {p.stop_age}.")
    last = s.discovery[-1]
    return "No problem, we can leave that one." if last["skipped"] else "Thank you, that helps."


def next_question(s: Session) -> dict:
    k = knowledge()
    max_turns = k["coach_max_turns"]
    asked = {d["question_id"] for d in s.discovery}
    if len(s.discovery) >= max_turns:
        return {"done": True, "turn": len(s.discovery), "max_turns": max_turns,
                "reflect": f"Thank you. I've noted your answers for {settings.active_profile()['host_noun']}."}
    have = signals(s)
    for q in k["questions"]:
        if q["id"] not in asked and q["signal"] in have:
            return {"done": False, "question_id": q["id"], "area": q["area"], "kind": q["kind"],
                    "reflect": reflect(s), "text": q["text"].format(stop_age=s.person.stop_age),
                    "turn": len(s.discovery) + 1, "max_turns": max_turns, "skippable": True}
    return {"done": True, "turn": len(s.discovery), "max_turns": max_turns, "reflect": "Thank you."}


def record(s: Session, question_id: str, answer: str | None, skipped: bool) -> dict:
    q = next((x for x in knowledge()["questions"] if x["id"] == question_id), None)
    if q is None:
        raise KeyError(question_id)
    if any(d["question_id"] == question_id for d in s.discovery):
        raise ValueError("already answered")
    text = "" if skipped or not answer else redact_pii(answer.strip()[:ANSWER_MAX])
    flagged = bool(text) and looks_like_injection(text)
    s.discovery.append({"question_id": q["id"], "area": q["area"], "kind": q["kind"],
                        "question": q["text"].format(stop_age=s.person.stop_age),
                        "answer": "(removed: read like instructions to the tool)" if flagged else text,
                        "skipped": skipped or not text, "why": q["why"]})
    return s.discovery[-1]


def points_by_area(s: Session, general: int = 2, most: int = 3) -> dict[str, list[dict]]:
    """Knowledge points for the host's brief, cited. Points triggered by this person's own signals come first
    (up to `most` per area); general points fill in only while an area has fewer than `general`."""
    have, out = signals(s), {}
    specific = have - {"always"}
    for c in library()["concepts"]:
        if set(c["when"]) & specific and len(out.setdefault(c["area"], [])) < most:
            out[c["area"]].append(c)
    for c in library()["concepts"]:
        area = out.setdefault(c["area"], [])
        if "always" in c["when"] and c not in area and len(area) < general:
            area.append(c)
    return out


def meeting_questions(s: Session) -> list[str]:
    """SPIN questions for the host's first meeting, chosen by the same signals, at most three."""
    mq, have = knowledge()["meeting_questions"], signals(s)
    order = ["negative_surplus", "emi_heavy", "emergency_short", "term_gap", "health_employer_only",
             "already_free", "goal_gap", "step_up_helps", "always"]
    return [mq[k].format(stop_age=s.person.stop_age) for k in order if k in have][:3]
