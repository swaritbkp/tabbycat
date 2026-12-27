"""Properties of the calculators (version 2). Golden numbers are in test_worked_examples.py; a second,
independent implementation is in test_independent.py."""
import math

import pytest

from hello60 import calc
from hello60.calc import (
    Person,
    already_free,
    blended,
    corpus_needed,
    debt_check,
    emergency_months,
    equity_share_from_holdings,
    freedom_age,
    fv_monthly,
    gap_to_goal,
    health_need,
    idle_cash,
    spend_at_stop,
    term_need,
)


def test_blended_bands():
    assert [round(blended(b, 0.5), 4) for b in ("low", "mid", "high")] == [0.0625, 0.0825, 0.1025]
    assert [round(blended(b, 0.3), 4) for b in ("low", "mid", "high")] == [0.0595, 0.0755, 0.0915]


def test_step_up_zero_matches_annuity():
    r, n = 0.0825, 20
    rm = (1 + r) ** (1 / 12) - 1
    assert math.isclose(fv_monthly(1, r, n), ((1 + rm) ** (12 * n) - 1) / rm, rel_tol=1e-9)


def test_sequence_risk_raises_the_need():
    p = Person(age=40, monthly_spend=50_000, monthly_saving=0, savings_so_far=0)
    with_seq = corpus_needed(p, 60, "mid")
    old = calc.SEQUENCE_YEARS
    try:
        calc.SEQUENCE_YEARS = 0
        calc.corpus_needed.cache_clear()            # assumptions changed: drop cached results
        assert corpus_needed(p, 60, "mid") < with_seq
    finally:
        calc.SEQUENCE_YEARS = old
        calc.corpus_needed.cache_clear()
    assert corpus_needed(p, 60, "low") >= with_seq >= corpus_needed(p, 60, "high")


def test_medical_inflation_and_child_costs_in_retirement_spend():
    base = Person(age=35, monthly_spend=60_000, monthly_saving=0, savings_so_far=0, stop_age=60)
    s = spend_at_stop(base)
    plain = 60_000 * 1.06 ** 25
    assert s["future"] > plain                                 # health part grows faster
    kid = Person(age=35, monthly_spend=60_000, monthly_saving=0, savings_so_far=0, stop_age=60,
                 child_costs=15_000, youngest_dependant_age=5)
    assert spend_at_stop(kid)["child_costs_end"] and spend_at_stop(kid)["retire_base_today"] == 45_000
    young_parent = Person(age=35, monthly_spend=60_000, monthly_saving=0, savings_so_far=0, stop_age=40,
                          child_costs=15_000, youngest_dependant_age=1)
    assert not spend_at_stop(young_parent)["child_costs_end"]


def test_emis_past_stop_age_are_counted():
    p = Person(age=45, monthly_spend=40_000, monthly_saving=0, savings_so_far=0, stop_age=55, emis=20_000)
    no_tail = corpus_needed(p, 55, "mid")
    p.emi_end_age = 60
    assert corpus_needed(p, 55, "mid") > no_tail


@pytest.mark.parametrize("itype,hh,months", [("salaried", "single", 3), ("salaried", "dual_income", 4),
                                             ("salaried", "sole_earner", 6), ("salaried", "single_parent", 9),
                                             ("variable", "single", 6), ("self_employed", "sole_earner", 12)])
def test_emergency_months_table(itype, hh, months):
    p = Person(age=30, monthly_spend=50_000, monthly_saving=0, savings_so_far=0, income_type=itype, household=hh,
               dependants=1 if hh in ("sole_earner", "single_parent") else 0)
    assert emergency_months(p) == (months, months)
    assert idle_cash(p)["emergency_target"] == months * 50_000


def test_unknown_household_or_income_widens_the_range_never_guesses():
    p = Person(age=30, monthly_spend=50_000, monthly_saving=0, savings_so_far=0, dependants=0)
    assert emergency_months(p) == (3, 9)            # single or dual income, any income type
    p.income_type = "salaried"
    assert emergency_months(p) == (3, 4)
    unknown = Person(age=30, monthly_spend=50_000, monthly_saving=0, savings_so_far=0)
    i = idle_cash(unknown)
    assert i["months"] == "3 to 12" and i["idle"] == 0 and i["short"] == 0 and not i["cash_known"]


def test_term_need_rules():
    single = Person(age=28, monthly_spend=40_000, monthly_saving=0, savings_so_far=5_00_000, loans_outstanding=10_00_000,
                    liquid_cash=2_00_000, dependants=0)
    assert term_need(single)["need"] == 8_00_000                 # loans minus cash only
    assert term_need(single)["gap"] is None                      # current cover not given: no gap claimed
    single.dependants = None
    assert term_need(single)["need"] is None and not term_need(single)["known"]   # never assumed
    fam = Person(age=35, monthly_spend=50_000, monthly_saving=0, savings_so_far=20_00_000, dependants=2,
                 youngest_dependant_age=20, liquid_cash=0)
    assert term_need(fam)["years"] == 10                         # at least 10 years
    fam.youngest_dependant_age = 0
    assert term_need(fam)["years"] == 25
    fam.retirement_savings = 20_00_000                           # all of it in EPF/PPF/NPS: not counted
    assert term_need(fam)["available"] == 0
    fam.retirement_savings = 5_00_000
    assert term_need(fam)["available"] == 15_00_000
    rich_spouse = Person(age=35, monthly_spend=50_000, monthly_saving=0, savings_so_far=0, dependants=1,
                         household="dual_income", spouse_income=80_000, youngest_dependant_age=2)
    assert term_need(rich_spouse)["need"] == 0


def test_health_by_city_family_age():
    assert health_need(Person(30, 30_000, 0, 0, city_tier="tier3", dependants=0))["suggested"] == 5_00_000
    assert not health_need(Person(30, 30_000, 0, 0, city_tier="tier3"))["known"]      # family not given
    assert not health_need(Person(30, 30_000, 0, 0, dependants=0))["known"]           # city not given
    assert health_need(Person(30, 30_000, 0, 0, city_tier="metro", dependants=2))["suggested"] == 30_00_000
    h = health_need(Person(50, 30_000, 0, 0, city_tier="tier2", dependants=1, health_employer=10_00_000,
                           health_own=0))
    assert h["suggested"] == 25_00_000 and h["own_base"] == 8_00_000 and h["own_gap"] == 8_00_000


def test_foir_levels_and_negative_surplus():
    p = Person(30, 1_00_000, 10_000, 0, emis=60_000, monthly_income=1_00_000)     # spend includes the EMIs
    d = debt_check(p)
    assert d["level"] == "stress" and d["negative_surplus"] and d["surplus"] == -10_000
    p.emis = 35_000
    assert debt_check(p)["level"] == "watch"
    est = Person(30, 40_000, 10_000, 0, emis=10_000)            # no income: nothing estimated, no share claimed
    assert debt_check(est)["ratio"] is None and debt_check(est)["take_home"] is None


def test_already_free_and_edge_ages():
    assert already_free(Person(44, 80_000, 0, 6_50_00_000, stop_age=50, equity_share=0.5))
    assert not already_free(Person(23, 18_000, 2_000, 0))
    old = Person(58, 60_000, 30_000, 50_00_000, stop_age=60)
    assert freedom_age(old, "mid") is None or freedom_age(old, "mid") > 58


def test_freedom_monotonic_in_bands():
    p = Person(age=34, monthly_spend=40_000, monthly_saving=60_000, savings_so_far=30_00_000, equity_share=0.6)
    hi, mid, lo = (freedom_age(p, b) or 99 for b in ("high", "mid", "low"))
    assert hi <= mid <= lo


def test_gap_closes_with_extra_saving():
    p = Person(age=26, monthly_spend=45_000, monthly_saving=15_000, savings_so_far=3_00_000, stop_age=50)
    g = gap_to_goal(p)
    p2 = Person(age=26, monthly_spend=45_000, monthly_saving=15_000 + g["extra_monthly"],
                savings_so_far=3_00_000, stop_age=50)
    assert gap_to_goal(p2)["gap"] < 1


def test_mix_from_holdings():
    assert math.isclose(equity_share_from_holdings(3_00_000, 5_00_000, 2_00_000), 0.4)


def test_cache_follows_changed_answers():
    p = Person(age=30, monthly_spend=40_000, monthly_saving=10_000, savings_so_far=0)
    first = corpus_needed(p, 60, "mid")
    p.monthly_spend = 50_000                        # same object, new answers: a new key, never a stale value
    assert corpus_needed(p, 60, "mid") > first


def test_after_tax_is_lower_than_sixty_and_never_negative():
    from hello60 import calc
    p = calc.Person(age=30, monthly_spend=50000, monthly_saving=25000, savings_so_far=500000, stop_age=55,
                    equity_share=0.6)
    a, t = calc.sixty(p), calc.sixty_after_tax(p)
    for b in ("low", "mid", "high"):
        assert 0 < t[b] < a[b]
    nothing = calc.Person(age=59, monthly_spend=40000, monthly_saving=0, savings_so_far=100000, stop_age=60)
    assert calc.sixty_after_tax(nothing)["mid"] <= calc.sixty(nothing)["mid"]


def test_after_tax_view_is_off_unless_turned_on():
    from fastapi.testclient import TestClient

    from hello60 import settings
    from hello60.app import app
    c = TestClient(app)
    sid = c.post("/sessions/demo/arjun").json()["session_id"]
    assert c.post(f"/sessions/{sid}/confirm").json()["sixty_after_tax"] is None
    settings.AFTER_TAX = True
    try:
        r = c.post(f"/sessions/{sid}/confirm").json()["sixty_after_tax"]
        assert r["calc_id"] == "SIXTY_TAX" and r["low"] <= r["mid"] <= r["high"]
    finally:
        settings.AFTER_TAX = False



def test_emis_are_inside_spend_never_added_twice():
    """Pankaj 5: the chat asks for spend including EMIs, so EMIs are never added on top."""
    from hello60.calc import retirement_base_today
    p = Person(30, 60_000, 10_000, 0, emis=20_000, liquid_cash=0, income_type="salaried", household="single",
               dependants=0, monthly_income=80_000)
    assert idle_cash(p)["emergency_target"] == 3 * 60_000
    assert debt_check(p)["surplus"] == 80_000 - 60_000 - 10_000
    living, medical = retirement_base_today(p, 55)
    assert round(living + medical) == 40_000                    # EMIs end before the stop age


def test_zero_take_home_is_said_not_turned_into_a_share():
    """Pankaj 6: take-home 0 never gives 'EMIs are 18% of your pay'."""
    p = Person(30, 40_000, 0, 0, emis=10_000, monthly_income=0)
    d = debt_check(p)
    assert d["no_income"] and d["ratio"] is None and d["level"] is None and not d["negative_surplus"]
