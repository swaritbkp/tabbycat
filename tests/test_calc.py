import math

from hello60.calc import (
    Person,
    blended,
    corpus_needed,
    cover_check,
    equity_share_from_holdings,
    freedom_age,
    fv_monthly,
    gap_to_goal,
    idle_cash,
)


def test_blended_default_mix():
    assert math.isclose(blended("mid", 0.40), 0.086)
    assert math.isclose(blended("low", 0.40), 0.075)
    assert math.isclose(blended("high", 0.40), 0.093)


def test_step_up_zero_matches_annuity():
    r, n = 0.086, 20
    rm = (1 + r) ** (1 / 12) - 1
    closed = ((1 + rm) ** (12 * n) - 1) / rm
    assert math.isclose(fv_monthly(1, r, n), closed, rel_tol=1e-9)


def test_corpus_zero_real_return_is_years_times_spend():
    # if post-retirement return equals inflation, need = first year spend x years
    p = Person(age=30, monthly_spend=10_000, monthly_saving=0, savings_so_far=0)
    import hello60.calc as c
    old = c.POST_EQUITY_SHARE
    try:
        c.POST_EQUITY_SHARE = 0.0
        c.FIXED["mid"], keep = 0.06, c.FIXED["mid"]
        assert math.isclose(corpus_needed(p, 30, "mid"), 12 * 10_000 * 60)
    finally:
        c.POST_EQUITY_SHARE = old
        c.FIXED["mid"] = keep


def test_freedom_monotonic_in_bands():
    p = Person(age=34, monthly_spend=60_000, monthly_saving=40_000, savings_so_far=18_00_000)
    hi, mid, lo = freedom_age(p, "high"), freedom_age(p, "mid"), freedom_age(p, "low")
    assert hi <= mid <= lo


def test_gap_closes_with_extra_saving():
    p = Person(age=26, monthly_spend=45_000, monthly_saving=15_000, savings_so_far=3_00_000, stop_age=50)
    g = gap_to_goal(p)
    p2 = Person(age=26, monthly_spend=45_000, monthly_saving=15_000 + g["extra_monthly"],
                savings_so_far=3_00_000, stop_age=50)
    assert gap_to_goal(p2)["gap"] < 1


def test_idle_and_cover():
    p = Person(age=34, monthly_spend=60_000, monthly_saving=40_000, savings_so_far=18_00_000,
               liquid_cash=8_00_000, emis=42_000, loans_outstanding=45_00_000,
               term_cover=50_00_000, health_own=0, health_employer=5_00_000, dependants=2)
    ic = idle_cash(p)
    assert ic["emergency_target"] == 6 * 1_02_000
    assert ic["idle"] == 8_00_000 - 6_12_000
    cc = cover_check(p)
    assert cc["term_need"] == 15 * 12 * 60_000 + 45_00_000 - 18_00_000
    assert cc["term_gap"] == cc["term_need"] - 50_00_000
    assert len(cc["health_flags"]) == 2


def test_mix_from_holdings():
    assert math.isclose(equity_share_from_holdings(3_00_000, 5_00_000, 2_00_000), 0.4)
