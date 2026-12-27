"""An independent second implementation of the Hello60 methods, written from docs/FORMULAS.md, sharing no code
with hello60/calc.py except the assumptions file. Every persona's numbers must match to the rupee.

Wealth is simulated month by month (not with closed forms); spending, sequence risk and term cover are
simulated year by year.
"""
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
A = yaml.safe_load((ROOT / "config/assumptions.yaml").read_text())
PEOPLE = json.loads((ROOT / "demo/personas.json").read_text())["attendees"]


def tier(city):
    c = city.lower()
    return "metro" if c in A["metro_cities"] else "tier2" if c in A["tier2_cities"] else "tier3"


def person(x):
    p = {"age": x["age"], "spend": x["monthly_spend"], "save": x["monthly_saving"], "have": x["savings_so_far"],
         "stop": x["stop_age"], "e": A["equity_chips"][x["equity_chip"]], "tier": tier(x["city"]),
         "liquid": None, "emis": None, "loans": None, "term": None, "h_own": None, "h_emp": None, "deps": None,
         "income": None, "hh": None, "itype": None, "youngest": None, "spouse": 0, "retire": None, "child": 0,
         "emi_end": None, "nri": False}
    m = {"liquid_cash": "liquid", "emis": "emis", "loans_outstanding": "loans", "term_cover": "term",
         "health_own": "h_own", "health_employer": "h_emp", "dependants": "deps", "monthly_income": "income",
         "household": "hh", "income_type": "itype", "youngest_dependant_age": "youngest", "spouse_income": "spouse",
         "retirement_savings": "retire", "child_costs": "child", "emi_end_age": "emi_end", "nri_returned": "nri"}
    for k, v in (x.get("second_look") or {}).items():
        p[m[k]] = v
    return p


def rate(band, e):
    return e * A["equity"][band] + (1 - e) * A["fixed"][band]


def wealth(p, years, band, step=0.0):
    """Month-by-month: savings grow monthly; saving paid at each month end; saving rises once a year."""
    rm = (1 + rate(band, p["e"])) ** (1 / 12) - 1
    bal, s = float(p["have"]), float(p["save"])
    for month in range(12 * years):
        if month and month % 12 == 0:
            s *= 1 + step
        bal = bal * (1 + rm) + s
    return bal


def spend_year(p, at_age, stop):
    child_gone = p["child"] > 0 and p["youngest"] is not None and p["youngest"] + (stop - p["age"]) >= A["child_costs_end_age"]
    base = max(0, p["spend"] - (p["emis"] or 0) - (p["child"] if child_gone else 0))   # spend includes EMIs
    med, liv = base * A["medical_share"], base * (1 - A["medical_share"])
    y = at_age - p["age"]
    out = 12 * (liv * (1 + A["inflation"]) ** y + med * (1 + A["medical_inflation"]) ** y)
    if p["emis"] and p["emi_end"] is not None and at_age < p["emi_end"]:
        out += 12 * p["emis"]
    return out


def need(p, stop, band):
    """Year by year: what must be in hand at stop to fund each year's spending to 90."""
    total, disc = 0.0, 1.0
    for t in range(A["plan_to_age"] - stop):
        total += spend_year(p, stop + t, stop) / disc
        b = "low" if t < A["sequence_years"] else band
        disc *= 1 + rate(b, A["post_equity_share"])
    return total


def freedom(p, band):
    for age in range(p["age"] + 1, A["freedom_max_age"] + 1):
        if wealth(p, age - p["age"], band) >= need(p, age, band):
            return age
    return None


def households(p):
    """Unknowns are never guessed: an unknown household means every household that fits what we know."""
    if p["hh"]:
        return [p["hh"]]
    if p["deps"] == 0:
        return ["single", "dual_income"]
    if p["deps"]:
        return ["dual_income", "sole_earner", "single_parent"]
    return ["single", "dual_income", "sole_earner", "single_parent"]


def term_need(p):
    t = A["term"]
    if p["deps"] is None:
        return None
    avail = (p["liquid"] or 0) + (max(0, p["have"] - p["retire"]) if p["retire"] is not None else 0)
    if p["deps"] == 0 and p["hh"] != "single_parent":
        pv = 0.0
    else:
        years = t["unknown_years"] if p["youngest"] is None else t["independence_age"] - p["youngest"]
        years = min(t["max_years"], max(t["min_years"], years))
        yearly = 12 * max(0, (p["spend"] - (p["emis"] or 0)) * (1 - t["self_share"]) - p["spouse"])
        pv, f = 0.0, 1.0
        for _ in range(years):
            pv += yearly / f
            yearly *= 1 + A["inflation"]
            f *= 1 + t["discount"]
    return max(0.0, pv + (p["loans"] or 0) - avail)


@pytest.mark.parametrize("x", PEOPLE, ids=[x["id"] for x in PEOPLE])
def test_matches_calc(x):
    from hello60 import calc
    p = calc.Person(age=x["age"], monthly_spend=x["monthly_spend"], monthly_saving=x["monthly_saving"],
                    savings_so_far=x["savings_so_far"], stop_age=x["stop_age"],
                    equity_share=calc.equity_share_from_chip(x["equity_chip"]), city_tier=calc.city_tier(x["city"]))
    for k, v in (x.get("second_look") or {}).items():
        setattr(p, k, v)
    q = person(x)
    yrs60 = max(60, q["age"]) - q["age"]
    for band in ("low", "mid", "high"):
        assert round(calc.wealth_at(p, q["age"] + yrs60, band)) == round(wealth(q, yrs60, band))
        assert round(calc.wealth_at(p, q["stop"], band, calc.STEP_UP)) == round(wealth(q, q["stop"] - q["age"], band, 0.10))
        assert round(calc.corpus_needed(p, q["stop"], band)) == round(need(q, q["stop"], band))
    f = calc.freedom_range(p)
    assert (f["earliest"], f["latest"]) == (freedom(q, "high"), freedom(q, "low"))
    tn, mine = calc.term_need(p)["need"], term_need(q)
    assert (tn is None and mine is None) or round(tn) == round(mine)
    itypes = [q["itype"]] if q["itype"] else list(A["emergency_months"])
    months = max(A["emergency_months"][i][h] for i in itypes for h in households(q))
    assert calc.idle_cash(p)["emergency_target"] == months * q["spend"]
