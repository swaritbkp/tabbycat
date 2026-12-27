"""Golden numbers from docs/FORMULAS.md (version 4). If one fails, fix the doc or the code, never just the number.
Each value was also re-computed by the independent implementation in test_independent.py."""
import json
from pathlib import Path

from hello60.calc import (
    STEP_UP,
    Person,
    already_free,
    annual_spend_at,
    city_tier,
    corpus_needed,
    debt_check,
    default_equity_share,
    equity_share_from_chip,
    freedom_age,
    freedom_range,
    fv_lump,
    fv_monthly,
    gap_to_goal,
    health_need,
    idle_cash,
    sixty,
    spend_at_stop,
    term_need,
    todays_rupees,
    wealth_at,
)

RIYA = Person(26, 45_000, 30_000, 3_00_000, stop_age=45, equity_share=0.50)
ARJUN = Person(34, 1_02_000, 40_000, 18_00_000, stop_age=55, equity_share=0.50, liquid_cash=8_00_000, emis=42_000,
               loans_outstanding=45_00_000, term_cover=50_00_000, health_employer=5_00_000, health_own=0, dependants=2,
               household="dual_income", income_type="salaried", city_tier="metro")
PEOPLE = {x["id"]: x for x in json.loads((Path(__file__).parent.parent / "demo/personas.json").read_text())["attendees"]}


def persona(pid):
    x = PEOPLE[pid]
    p = Person(age=x["age"], monthly_spend=x["monthly_spend"], monthly_saving=x["monthly_saving"],
               savings_so_far=x["savings_so_far"], stop_age=x["stop_age"],
               equity_share=equity_share_from_chip(x["equity_chip"]), city_tier=city_tier(x["city"]))
    for k, v in (x.get("second_look") or {}).items():
        setattr(p, k, v)
    return p


def r(x):
    return round(x)


def test_ex2_mix():
    assert default_equity_share(26) == 0.70 and default_equity_share(46) == 0.54


def test_ex3_ex4_ex6_growth():
    assert r(fv_monthly(10_000, 0.09, 10)) == 18_97_187
    assert r(fv_lump(5_00_000, 0.09, 10)) == 11_83_682
    assert r(fv_monthly(10_000, 0.09, 3, 0.10)) == 4_49_181


def test_ex5_corpus_with_sequence_and_medical():
    p = Person(30, 50_000, 0, 0)
    assert r(annual_spend_at(p, 60, 60)) == 40_07_978
    assert r(corpus_needed(p, 60, "mid")) == 11_10_95_425
    assert r(todays_rupees(corpus_needed(p, 60, "mid"), 30)) == 1_93_42_839


def test_ex7_riya_sixty():
    a, b = sixty(RIYA), sixty(RIYA, STEP_UP)
    assert (r(a["low"]), r(a["mid"]), r(a["high"])) == (69_82_445, 1_09_51_809, 1_54_97_977)
    assert (r(b["low"]), r(b["mid"]), r(b["high"])) == (2_69_96_067, 3_60_06_066, 4_55_24_900)


def test_ex8_riya_freedom_and_gap():
    f = freedom_range(RIYA)
    assert (f["earliest"], f["mid"], f["latest"]) == (61, 70, None)
    assert (freedom_age(RIYA, "high", STEP_UP), freedom_age(RIYA, "mid", STEP_UP),
            freedom_age(RIYA, "low", STEP_UP)) == (48, 52, 57)
    assert r(wealth_at(RIYA, 70, "mid")) == 19_36_88_277 and r(corpus_needed(RIYA, 70, "mid")) == 18_54_78_421
    assert r(wealth_at(RIYA, 69, "mid")) == 17_73_51_980 and r(corpus_needed(RIYA, 69, "mid")) == 18_07_64_294
    g = gap_to_goal(RIYA)
    assert (r(g["need"]), r(g["have"]), r(g["gap"])) == (6_64_76_778, 1_87_81_886, 4_76_94_893)
    assert r(g["gap_today"]) == 1_57_63_783 and r(g["extra_monthly"]) == 82_999


def test_ex9_arjun_cash_and_debt():
    i = idle_cash(ARJUN)
    assert (i["months"], i["emergency_target"], i["idle"]) == ("4", 4_08_000, 3_92_000)   # dual income, salaried
    d = debt_check(ARJUN)
    assert d["ratio"] is None and d["level"] is None        # take-home not given: no share of pay claimed


def test_ex10_arjun_term_and_health():
    t = term_need(ARJUN)
    assert (t["years"], t["family_annual"], r(t["pv_family"])) == (20, 5_76_000, 1_05_52_338)
    assert (r(t["need"]), r(t["gap"])) == (1_42_52_338, 92_52_338)
    h = health_need(ARJUN)
    assert (h["suggested"], h["own_base"], h["own_gap"], h["total_gap"], h["topup"]) == (
        30_00_000, 10_00_000, 10_00_000, 25_00_000, 20_00_000)


def test_ex11_kavita_single_parent():
    k = persona("kavita")
    assert idle_cash(k)["months"] == "9" and idle_cash(k)["short"] == 2_55_000
    t = term_need(k)
    assert (t["years"], r(t["need"]), r(t["gap"]), r(t["hlv"])) == (19, 74_02_841, 49_02_841, 1_32_12_459)
    s = spend_at_stop(k)
    assert s["child_costs_end"] and s["retire_base_today"] == 33_000
    h = health_need(k)
    assert (h["suggested"], h["own_base"], h["topup"]) == (20_00_000, 7_00_000, 13_00_000)


def test_ex12_vikas_overspends_and_suresh_emis():
    v = debt_check(persona("vikas"))
    assert v["negative_surplus"] and v["surplus"] == -13_000
    s = debt_check(persona("suresh"))
    assert s["level"] == "stress" and round(s["ratio"], 3) == 0.538
    sp = persona("suresh")
    assert r(annual_spend_at(sp, 55, 60)) == 17_29_025             # EMIs end at 55, before he stops at 60


def test_ex13_rajesh_near_retirement():
    rj = persona("rajesh")
    f = freedom_range(rj)
    assert (f["earliest"], f["mid"], f["latest"]) == (64, 66, 69)
    g = gap_to_goal(rj)
    assert r(g["gap_today"]) == 56_59_556 and r(g["extra_monthly"]) == 1_66_990


def test_ex14_ananya_already_free_and_tanvi_no_dependants():
    an = persona("ananya")
    assert already_free(an) and r(corpus_needed(an, 44, "low")) == 4_36_80_782
    tv = persona("tanvi")
    assert term_need(tv)["need"] == 0 and idle_cash(tv)["months"] == "6"
