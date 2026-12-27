"""The outputs shown for each made-up persona in demo/personas.json and docs/PERSONAS.md, from the calculators.
Regenerate with scripts/gen_personas_doc.py; tests/test_personas.py fails if the stored text drifts."""
from __future__ import annotations

from . import calc
from .money import words_inr

NOT_GIVEN = "not given yet"


def build(x: dict) -> calc.Person:
    p = calc.Person(age=x["age"], monthly_spend=x["monthly_spend"], monthly_saving=x["monthly_saving"],
                    savings_so_far=x["savings_so_far"], stop_age=x["stop_age"],
                    equity_share=calc.equity_share_from_chip(x["equity_chip"]), city_tier=calc.city_tier(x["city"]))
    for k, v in (x.get("second_look") or {}).items():
        setattr(p, k, v)
    return p


def _age(a):
    return "after 75" if a is None else str(a)


def outputs(x: dict) -> dict:
    p = build(x)
    a, b, f, g = calc.sixty(p), calc.sixty(p, calc.STEP_UP), calc.freedom_range(p), calc.gap_to_goal(p)
    out = {"sixty_a": f"{words_inr(a['low'])} to {words_inr(a['high'])}",
           "sixty_b": f"{words_inr(b['low'])} to {words_inr(b['high'])}",
           "freedom": f"{_age(f['earliest'])} to {_age(f['latest'])}",
           "gap_today": words_inr(g["gap_today"]), "extra_monthly": words_inr(g["extra_monthly"])}
    if not x.get("second_look"):
        return out
    i, c, d = calc.idle_cash(p), calc.cover_check(p), calc.debt_check(p)
    out["emergency"] = f"{i['months']} months, {calc.target_text(i)}"
    gap = c["term_gap"]
    out["term_gap"] = NOT_GIVEN if gap is None else words_inr(gap)
    h = c["health"]
    out["health_suggested"] = words_inr(h["suggested"]) if h["known"] else NOT_GIVEN
    out["emi_share"] = (f"{round(100 * d['ratio'])}% ({d['level']})" if d["ratio"] is not None else
                        "pay is zero" if d["no_income"] else NOT_GIVEN)
    if d["surplus"] is not None and d["surplus"] < 0:
        out["surplus"] = f"-{words_inr(-d['surplus'])} a month"
    if calc.already_free(p):
        out["already_free"] = True
    return out
