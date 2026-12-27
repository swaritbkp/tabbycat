"""Golden tests: the numbers in docs/FORMULAS.md (Hello60_formulas_and_examples.pdf). If one fails, fix the doc or the code."""
from hello60.calc import (
    STEP_UP,
    Person,
    corpus_needed,
    cover_check,
    default_equity_share,
    freedom_age,
    freedom_range,
    fv_lump,
    fv_monthly,
    gap_to_goal,
    idle_cash,
    sixty,
)

RIYA = Person(26, 45_000, 30_000, 3_00_000, stop_age=45, equity_share=0.50)
ARJUN = Person(34, 60_000, 40_000, 18_00_000, stop_age=55, liquid_cash=8_00_000, emis=42_000,
               loans_outstanding=45_00_000, term_cover=50_00_000, health_own=0, health_employer=5_00_000, dependants=2)


def r(x):
    return round(x)


def test_ex2_mix():
    assert default_equity_share(26) == 0.70 and default_equity_share(46) == 0.54


def test_ex3_ex4_ex6():
    assert r(fv_monthly(10_000, 0.09, 10)) == 18_97_187
    assert r(fv_lump(5_00_000, 0.09, 10)) == 11_83_682
    assert r(fv_monthly(10_000, 0.09, 3, 0.10)) == 4_49_181


def test_ex5_corpus():
    p = Person(30, 50_000, 0, 0)
    assert r(corpus_needed(p, 60, "mid")) == 7_79_70_701


def test_ex7_riya_sixty():
    a, b = sixty(RIYA), sixty(RIYA, STEP_UP)
    assert r(a["mid"]) == 1_09_51_809
    assert (round(a["low"] / 1e5, 1), round(a["high"] / 1e7, 1)) == (82.5, 1.3)
    assert (round(b["low"] / 1e7, 1), round(b["high"] / 1e7, 1)) == (3.0, 4.0)


def test_ex8_riya_freedom_and_gap():
    f = freedom_range(RIYA)
    assert (f["earliest"], f["mid"], f["latest"]) == (58, 62, 70)
    assert (freedom_age(RIYA, "high", STEP_UP), freedom_age(RIYA, "low", STEP_UP)) == (46, 51)
    g = gap_to_goal(RIYA)
    assert r(g["need"]) == 4_84_72_317 and r(g["have"]) == 1_87_81_886
    assert r(g["gap"]) == 2_96_90_431 and r(g["extra_monthly"]) == 51_667


def test_ex9_ex10_arjun():
    assert idle_cash(ARJUN)["idle"] == 1_88_000
    c = cover_check(ARJUN)
    assert c["term_need"] == 1_35_00_000 and c["term_gap"] == 85_00_000 and len(c["health_flags"]) == 2
