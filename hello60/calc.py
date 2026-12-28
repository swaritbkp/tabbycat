"""Hello60 calculators, version 2. Deterministic and unit-tested; the model never produces a number.

All amounts are rupees; ages are whole years; every result carries a calc id so the brief and the trace can
cite where a number came from. Methods and their sources are in rules/rules.yaml (ids in the docstrings),
assumptions in config/assumptions.yaml, worked examples in docs/FORMULAS.md, independent re-computation in
tests/test_independent.py.
"""
from __future__ import annotations

import functools
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, fields
from pathlib import Path as _Path
from typing import Any, Literal, TypeVar, cast

import yaml as _yaml

_F = TypeVar("_F", bound=Callable[..., Any])
_A = _yaml.safe_load((_Path(__file__).resolve().parent.parent / "config" / "assumptions.yaml").read_text())

ASSUMPTIONS_VERSION: int = int(_A["version"])
INFLATION: float = float(_A["inflation"])
MEDICAL_INFLATION: float = float(_A["medical_inflation"])
MEDICAL_SHARE: float = float(_A["medical_share"])
EQUITY: dict[str, float] = {k: float(v) for k, v in _A["equity"].items()}
FIXED: dict[str, float] = {k: float(v) for k, v in _A["fixed"].items()}
EQUITY_CHIPS = dict(_A["equity_chips"])
EQUITY_MIN: float = float(_A["equity_fallback_min"])
EQUITY_MAX: float = float(_A["equity_fallback_max"])
POST_EQUITY_SHARE: float = float(_A["post_equity_share"])
SEQUENCE_YEARS: int = int(_A["sequence_years"])
PLAN_TO_AGE: int = int(_A["plan_to_age"])
SIXTY: int = int(_A["sixty_age"])
STEP_UP: float = float(_A["step_up"])
FREEDOM_MAX_AGE: int = int(_A["freedom_max_age"])
CHILD_COSTS_END_AGE: int = int(_A["child_costs_end_age"])
EMERGENCY = _A["emergency_months"]
TERM = _A["term"]
HEALTH = _A["health"]
FOIR = _A["foir"]
METRO = set(_A["metro_cities"])
TIER2 = set(_A["tier2_cities"])
BANDS = ("low", "mid", "high")

Household = Literal["single", "dual_income", "sole_earner", "single_parent"]
IncomeType = Literal["salaried", "variable", "self_employed"]
CityTier = Literal["metro", "tier2", "tier3"]


@dataclass
class Person:
    # the five answers
    age: int
    monthly_spend: float          # household, everything: rent, EMIs, bills, food, fees (as the chat asks it)
    monthly_saving: float         # SIPs and PF included
    savings_so_far: float
    stop_age: int = 60
    equity_share: float | None = None    # None: 100 minus age, kept between 30% and 70%
    # money check. None means "not asked or skipped" and stays unknown: nothing is assumed (Pankaj, Dec 27).
    liquid_cash: float | None = None      # savings account + FDs
    emis: float | None = None             # part of monthly_spend, never added on top of it
    loans_outstanding: float | None = None
    term_cover: float | None = None
    health_own: float | None = None       # own policy, base plus any top-up
    health_employer: float | None = None
    dependants: int | None = None
    monthly_income: float | None = None   # take-home pay; 0 means no take-home pay right now
    household: Household | None = None
    income_type: IncomeType | None = None
    city_tier: CityTier | None = None
    youngest_dependant_age: int | None = None
    spouse_income: float = 0.0            # spouse's monthly take-home, which continues
    retirement_savings: float | None = None   # part of savings_so_far in EPF, PPF, NPS (not for emergencies)
    child_costs: float = 0.0              # part of monthly spend that is child-specific (school, college)
    emi_end_age: int | None = None        # None: EMIs end before the stop age
    nri_returned: bool = False


def v(x: float | None) -> float:
    """An unknown amount counts as nothing in a sum. Only used where adding nothing assumes nothing."""
    return 0.0 if x is None else x


_PERSON_FIELDS = tuple(f.name for f in fields(Person))   # cache key: the answers as they are now


def _memo(fn: _F) -> _F:
    """Cache a pure calculator by the person's current values and its other arguments (bounded, newest kept).
    A person whose answers change gets a new key, so a cached value is never stale."""
    cache: OrderedDict[tuple[Any, ...], Any] = OrderedDict()

    @functools.wraps(fn)
    def wrapper(p: Person, *args: Any, **kwargs: Any) -> Any:
        key = (tuple(getattr(p, f) for f in _PERSON_FIELDS), args, tuple(sorted(kwargs.items())))
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
        value = fn(p, *args, **kwargs)
        cache[key] = value
        if len(cache) > 4096:
            cache.popitem(last=False)
        return value
    wrapper.cache_clear = cache.clear  # type: ignore[attr-defined]
    return cast(_F, wrapper)


def city_tier(city: str | None) -> CityTier | None:
    c = (city or "").strip().lower()
    return None if not c else "metro" if c in METRO else "tier2" if c in TIER2 else "tier3"


def household(p: Person) -> Household | None:
    """The household they told us. Never guessed from dependants."""
    return p.household


def households_possible(p: Person) -> tuple[str, ...]:
    if p.household:
        return (p.household,)
    if p.dependants == 0:
        return ("single", "dual_income")
    if p.dependants:
        return ("dual_income", "sole_earner", "single_parent")
    return ("single", "dual_income", "sole_earner", "single_parent")


# ---------- growth ----------

def default_equity_share(age: int) -> float:
    """Fallback when the person skips the mix question: 100 minus age, kept between 30% and 70%."""
    return min(EQUITY_MAX, max(EQUITY_MIN, (100 - age) / 100))


def equity_share_from_chip(chip: str) -> float:
    return float(EQUITY_CHIPS[chip])


def equity_share_from_holdings(equity: float, fixed: float, nps: float = 0.0, age: int = 35) -> float:
    """Mix from amounts: MF and shares count as equity, NPS as half equity."""
    total = equity + fixed + nps
    if total <= 0:
        return default_equity_share(age)
    return (equity + 0.5 * nps) / total


def eq(p: Person) -> float:
    return p.equity_share if p.equity_share is not None else default_equity_share(p.age)


def blended(band: str, equity_share: float) -> float:
    return equity_share * EQUITY[band] + (1 - equity_share) * FIXED[band]


def monthly_rate(r: float) -> float:
    return float((1 + r) ** (1 / 12) - 1)


def fv_lump(amount: float, r: float, years: int) -> float:
    return amount * (1 + r) ** years


def fv_monthly(saving: float, r: float, years: int, step_up: float = 0.0) -> float:
    """Saving paid at the end of each month; it rises by step_up once a year."""
    rm = monthly_rate(r)
    one_year = ((1 + rm) ** 12 - 1) / rm if rm else 12.0   # value at year end of 1 rupee a month
    return sum(saving * (1 + step_up) ** y * one_year * (1 + r) ** (years - 1 - y) for y in range(years))


def wealth_at(p: Person, age: int, band: str, step_up: float = 0.0) -> float:
    years = age - p.age
    if years <= 0:
        return p.savings_so_far
    r = blended(band, eq(p))
    return fv_lump(p.savings_so_far, r, years) + fv_monthly(p.monthly_saving, r, years, step_up)


def todays_rupees(amount: float, years: int) -> float:
    return amount / (1 + INFLATION) ** years


# ---------- retirement spending (R-RETIRE-SPEND, R-MEDICAL-INFLATION) ----------

def child_costs_end_by(p: Person, age: int) -> bool:
    """Child-specific costs stop once the youngest dependant reaches CHILD_COSTS_END_AGE."""
    if p.child_costs <= 0 or p.youngest_dependant_age is None:
        return False
    return bool(p.youngest_dependant_age + (age - p.age) >= CHILD_COSTS_END_AGE)


def retirement_base_today(p: Person, stop_age: int) -> tuple[float, float]:
    """Monthly spending in today's rupees from the stop age: (living, medical). Child costs drop if they end."""
    base = p.monthly_spend - v(p.emis) - (p.child_costs if child_costs_end_by(p, stop_age) else 0.0)
    base = max(0.0, base)                       # EMIs are inside spend; those still running are added back below
    return base * (1 - MEDICAL_SHARE), base * MEDICAL_SHARE


def annual_spend_at(p: Person, at_age: int, stop_age: int) -> float:
    """Spending in the year starting at at_age (future rupees): living grows with inflation, medical with
    medical inflation, and EMIs still running after the stop age are added at their fixed amount."""
    living, medical = retirement_base_today(p, stop_age)
    y = at_age - p.age
    spend = 12 * (living * (1 + INFLATION) ** y + medical * (1 + MEDICAL_INFLATION) ** y)
    if p.emis and p.emi_end_age is not None and at_age < p.emi_end_age:
        spend += 12 * p.emis
    return spend


@_memo
def corpus_needed(p: Person, stop_age: int, band: str) -> float:
    """Money needed at stop_age to pay spending from stop_age to 90, paid at the start of each year.
    Sequence risk (R-SEQUENCE-RISK): the first SEQUENCE_YEARS years earn the low band whatever the band."""
    n = PLAN_TO_AGE - stop_age
    living, medical = retirement_base_today(p, stop_age)        # same sums as annual_spend_at, hoisted out of the loop
    emi = 12 * p.emis if p.emis and p.emi_end_age is not None else 0.0
    r_low, r_band = blended("low", POST_EQUITY_SHARE), blended(band, POST_EQUITY_SHARE)
    total, factor = 0.0, 1.0
    for t in range(max(0, n)):
        at_age = stop_age + t
        y = at_age - p.age
        spend = 12 * (living * (1 + INFLATION) ** y + medical * (1 + MEDICAL_INFLATION) ** y)
        if emi and p.emi_end_age is not None and at_age < p.emi_end_age:
            spend += emi
        total += spend / factor
        factor *= 1 + (r_low if t < SEQUENCE_YEARS else r_band)
    return total


def sixty(p: Person, step_up: float = 0.0) -> dict:
    """Wealth at 60 in today's rupees, low to high band (calc id SIXTY_A or SIXTY_B)."""
    target = max(SIXTY, p.age)          # someone already 60 or older sees today's wealth
    years = target - p.age
    vals = {b: todays_rupees(wealth_at(p, target, b, step_up), years) for b in BANDS}
    return {"id": "SIXTY_B" if step_up else "SIXTY_A", "low": vals["low"], "high": vals["high"], "mid": vals["mid"]}


TAX = _A.get("tax", {})
HAND_OFF_YEARS = 10


def needs_hand_off(p: Person) -> bool:
    """True when "save this much more a month" would be unkind or useless: they would need to save more extra each
    month than their whole household spends, or they are within 10 years of stopping with almost nothing saved.
    Then the number goes to the host's brief and the person hears a kind hand-off instead."""
    g = gap_to_goal(p)
    if g["gap"] <= 0:
        return False
    years = p.stop_age - p.age
    return g["extra_monthly"] > p.monthly_spend or (years <= HAND_OFF_YEARS and p.savings_so_far < 12 * p.monthly_spend)


def paid_in(p: Person, years: int, step_up: float = 0.0) -> float:
    """Everything they put in by then: savings so far plus every monthly saving (with any yearly step-up)."""
    return p.savings_so_far + sum(12 * p.monthly_saving * (1 + step_up) ** y for y in range(max(years, 0)))


def sixty_after_tax(p: Person, step_up: float = 0.0) -> dict:
    """DRAFT (R-TAX-EQUITY-LTCG, R-TAX-DEBT-SLAB): Sixty less the tax if all of it were withdrawn at 60.
    Cautious: one year's equity exemption only, debt gains at an assumed slab, EPF and PPF not treated as tax-free."""
    target = max(SIXTY, p.age)
    years = target - p.age
    put_in = paid_in(p, years, step_up)
    out = {}
    for b in BANDS:
        value = wealth_at(p, target, b, step_up)
        gain = max(value - put_in, 0.0)
        eq_gain, debt_gain = gain * eq(p), gain * (1 - eq(p))
        tax = (max(eq_gain - TAX["equity_ltcg_exempt"], 0.0) * TAX["equity_ltcg_rate"]
               + debt_gain * TAX["debt_slab_rate"])
        out[b] = todays_rupees(value - tax, years)
    return {"id": "SIXTY_TAX", "low": out["low"], "mid": out["mid"], "high": out["high"]}


@_memo
def freedom_age(p: Person, band: str, step_up: float = 0.0) -> int | None:
    for age in range(p.age + 1, FREEDOM_MAX_AGE + 1):
        if wealth_at(p, age, band, step_up) >= corpus_needed(p, age, band):
            return age
    return None


def freedom_range(p: Person) -> dict:
    """Earliest age money lasts to 90: high band gives the earliest, low band the latest (calc id FREEDOM)."""
    return {"id": "FREEDOM", "earliest": freedom_age(p, "high"), "latest": freedom_age(p, "low"),
            "mid": freedom_age(p, "mid")}


def gap_to_goal(p: Person, band: str = "mid") -> dict:
    """Gap at the person's own stop age, and extra monthly saving that closes it (calc id GAP)."""
    years = p.stop_age - p.age
    need = corpus_needed(p, p.stop_age, band)
    have = wealth_at(p, p.stop_age, band)
    gap = max(0.0, need - have)
    r = blended(band, eq(p))
    extra = gap / fv_monthly(1.0, r, years) if gap > 0 and years > 0 else 0.0
    return {"id": "GAP", "need": need, "have": have, "gap": gap, "extra_monthly": extra,
            "need_today": todays_rupees(need, years), "gap_today": todays_rupees(gap, years)}


def spend_at_stop(p: Person) -> dict:
    """Monthly spending in the first year after stopping, in future rupees (calc id SPEND_AT_STOP)."""
    years = p.stop_age - p.age
    living, medical = retirement_base_today(p, p.stop_age)
    return {"id": "SPEND_AT_STOP", "today": p.monthly_spend, "retire_base_today": living + medical,
            "future": annual_spend_at(p, p.stop_age, p.stop_age) / 12, "years": years,
            "medical_future": medical * (1 + MEDICAL_INFLATION) ** years,
            "child_costs_end": child_costs_end_by(p, p.stop_age)}


def savings_alone(p: Person, band: str = "mid") -> dict:
    """Savings so far, with no new saving, against money needed at the stop age (calc id SAVINGS_ALONE)."""
    years = p.stop_age - p.age
    r = blended(band, eq(p))
    grown = fv_lump(p.savings_so_far, r, years)
    need = corpus_needed(p, p.stop_age, band)
    return {"id": "SAVINGS_ALONE", "grown": grown, "need": need, "share_covered": grown / need if need else 1.0}


def already_free(p: Person) -> bool:
    """Savings today already pay for life to 90 if work stopped now, at low returns."""
    return bool(p.age < PLAN_TO_AGE and p.savings_so_far >= corpus_needed(p, p.age, "low"))


# ---------- cash (R-EMERGENCY-MONTHS) ----------

def emergency_months(p: Person) -> tuple[int, int]:
    """Months by income type and household. What we don't know widens the range; nothing is assumed."""
    incomes = (p.income_type,) if p.income_type else tuple(EMERGENCY)
    vals = [EMERGENCY[i][h] for i in incomes for h in households_possible(p)]
    return min(vals), max(vals)


def months_text(lo: int, hi: int) -> str:
    return f"{lo}" if lo == hi else f"{lo} to {hi}"


def idle_cash(p: Person) -> dict:
    """Emergency fund sized by income type and household, on monthly spend (EMIs included); cash beyond the top
    of the range may be idle, cash below the bottom is short (calc id IDLE). Unknown cash: no idle or short."""
    lo, hi = emergency_months(p)
    t_lo, t_hi = lo * p.monthly_spend, hi * p.monthly_spend
    out = {"id": "IDLE", "months": months_text(lo, hi), "months_lo": lo, "months_hi": hi, "exact": lo == hi,
           "emergency_target": t_hi, "target_lo": t_lo, "target_hi": t_hi, "idle": 0.0, "short": 0.0,
           "cash_known": p.liquid_cash is not None}
    if p.liquid_cash is not None:
        out["idle"], out["short"] = max(0.0, p.liquid_cash - t_hi), max(0.0, t_lo - p.liquid_cash)
    return out


def target_text(i: dict) -> str:
    from .money import words_inr
    return (words_inr(i["target_hi"]) if i["exact"] else
            f"{words_inr(i['target_lo'])} to {words_inr(i['target_hi'])}")


# ---------- protection (R-TERM-NEEDS, R-HEALTH-SIZE) ----------

def _pv_growing(annual: float, years: int, growth: float, discount: float) -> float:
    """Present value of `annual` paid at the start of each year for `years`, growing at `growth`."""
    g = (1 + growth) / (1 + discount)
    return annual * sum(g ** t for t in range(years))


def available_for_family(p: Person) -> float:
    """Assets the family could use at once: cash plus non-retirement investments. EPF, PPF and NPS are left
    out; if the split is unknown, only cash counts (the cautious choice)."""
    cash = p.liquid_cash or 0.0
    if p.retirement_savings is None:
        return cash
    return cash + max(0.0, p.savings_so_far - p.retirement_savings)


def term_need(p: Person) -> dict:
    """Needs method: the family's share of spending, less the spouse's continuing income, until the youngest
    dependant is independent, as a present value; plus loans; minus assets the family could use."""
    loans = v(p.loans_outstanding)
    avail = available_for_family(p)
    if p.dependants is None:                    # not asked or skipped: no estimate at all
        return {"known": False, "years": 0, "family_annual": 0.0, "pv_family": 0.0, "loans": loans,
                "available": avail, "need": None, "gap": None, "hlv": None}
    if p.dependants == 0 and p.household != "single_parent":
        years, family_annual, pv = 0, 0.0, 0.0
    else:
        if p.youngest_dependant_age is None:
            years = TERM["unknown_years"]
        else:
            years = TERM["independence_age"] - p.youngest_dependant_age
        years = min(TERM["max_years"], max(TERM["min_years"], years))
        living = p.monthly_spend - v(p.emis)          # loans are covered by the loans line, so EMIs come out here
        family_monthly = max(0.0, living * (1 - TERM["self_share"]) - p.spouse_income)
        family_annual = 12 * family_monthly
        pv = _pv_growing(family_annual, years, INFLATION, TERM["discount"])
    need = max(0.0, pv + loans - avail)
    hlv = None
    if p.monthly_income:                        # 0 or unknown: no life-value check
        work_years = max(0, p.stop_age - p.age)
        surplus = 12 * max(0.0, p.monthly_income - (p.monthly_spend - v(p.emis)) * TERM["self_share"])
        hlv = _pv_growing(surplus, work_years, INFLATION, TERM["discount"])
    return {"known": True, "years": years, "family_annual": family_annual, "pv_family": pv, "loans": loans,
            "available": avail, "need": need, "gap": None if p.term_cover is None else max(0.0, need - p.term_cover),
            "hlv": hlv, "loans_known": p.loans_outstanding is not None}


def health_need(p: Person) -> dict:
    """Suggested health cover by city tier, family and age. Unknown city or family: no suggestion, we ask."""
    if p.dependants is None and p.household is None:
        family = None
    else:
        family = bool(p.dependants) or p.household in ("dual_income", "sole_earner", "single_parent")
    if family is None or p.city_tier is None:
        return {"known": False, "family": family, "city_known": p.city_tier is not None, "suggested": None,
                "own_base": None, "own": p.health_own, "employer": p.health_employer, "total": None,
                "own_gap": 0.0, "total_gap": 0.0, "topup": 0.0}
    suggested = HEALTH["family" if family else "individual"][p.city_tier]
    if p.age >= 45:
        suggested += HEALTH["age_45_plus_extra"]
    third = round(suggested / 3 / 1e5) * 1e5           # a third of the suggestion, to the nearest lakh
    own_base = min(HEALTH["own_base_max"], max(HEALTH["own_base_min"], third))
    covers_known = p.health_own is not None and p.health_employer is not None
    total = v(p.health_own) + v(p.health_employer) if covers_known else None
    return {"known": True, "suggested": suggested, "own_base": own_base, "own": p.health_own,
            "employer": p.health_employer, "total": total, "covers_known": covers_known,
            "own_gap": max(0.0, own_base - p.health_own) if p.health_own is not None else 0.0,
            "total_gap": max(0.0, suggested - total) if covers_known else 0.0,
            "topup": max(0.0, suggested - max(p.health_own, own_base)) if p.health_own is not None else 0.0,
            "family": family}


def cover_check(p: Person) -> dict:
    """Term cover by the needs method and health cover by city, family and age (calc id COVER)."""
    t, h = term_need(p), health_need(p)
    flags = []
    if h["own_gap"] > 0 and v(p.health_employer) > 0:
        flags.append("own base cover is below " + _lakh(h["own_base"]) + "; employer cover ends with the job")
    if h["total_gap"] > 0:
        flags.append(f"total cover is below the {_lakh(h['suggested'])} suggested for "
                     f"{'a family' if h['family'] else 'one person'} in a {p.city_tier} city")
    if h["own_gap"] > 0 and not v(p.health_employer):
        flags.append("own base cover is below " + _lakh(h["own_base"]))
    return {"id": "COVER", "term_need": t["need"], "term_gap": t["gap"], "term": t, "health": h,
            "health_total": h["total"], "health_flags": flags}


def _lakh(x: float) -> str:
    return f"₹{x / 1e5:g} lakh"


# ---------- debt and surplus (R-FOIR-LEVELS) ----------

def debt_check(p: Person) -> dict:
    """EMIs against take-home pay, only when both are known and pay is above zero. Nothing is estimated.
    Spend already includes EMIs, so the surplus is take-home minus spend minus saving."""
    income, emis = p.monthly_income, p.emis
    ratio = level = None
    if income and emis is not None:
        ratio = emis / income
        level = ("comfortable" if ratio <= FOIR["comfortable"] else "watch" if ratio <= FOIR["watch"]
                 else "heavy" if ratio <= FOIR["heavy"] else "stress")
    surplus = (income - p.monthly_spend - p.monthly_saving) if income else None
    return {"id": "DEBT", "take_home": income, "income_given": income is not None, "no_income": income == 0,
            "ratio": ratio, "level": level, "surplus": surplus,
            "negative_surplus": surplus is not None and surplus < 0}


# ---------- what-if levers, cost of waiting, goals, promise (WHATIF, DELAY, GOAL, PROMISE) ----------

_G = _yaml.safe_load((_Path(__file__).resolve().parent.parent / "config" / "goals.yaml").read_text(encoding="utf-8"))
GOALS: dict = _G["goals"]
GOAL_MAX_YEARS: int = _G["max_years"]
STEP_UPS = (0.0, 0.05, 0.10, 0.15)


def _schedule_wealth(p: Person, age: int, band: str, extra: float, step_up: float, delay: int) -> float:
    """Savings so far plus today's saving, plus a change that starts after `delay` years: from then the monthly
    saving is (saving + extra) and it rises by step_up a year. Same monthly compounding as fv_monthly."""
    years = age - p.age
    if years <= 0:
        return p.savings_so_far
    r = blended(band, eq(p))
    rm = monthly_rate(r)
    one_year = ((1 + rm) ** 12 - 1) / rm if rm else 12.0
    total = fv_lump(p.savings_so_far, r, years)
    for y in range(years):
        m = p.monthly_saving if y < delay else (p.monthly_saving + extra) * (1 + step_up) ** (y - delay)
        total += m * one_year * (1 + r) ** (years - 1 - y)
    return total


def _freedom_with(p: Person, band: str, extra: float, step_up: float, delay: int) -> int | None:
    for a in range(p.age + 1, FREEDOM_MAX_AGE + 1):
        if _schedule_wealth(p, a, band, extra, step_up, delay) >= corpus_needed(p, a, band):
            return a
    return None


def whatif(p: Person, extra: float = 0.0, step_up: float = 0.0, stop_age: int | None = None, delay: int = 0) -> dict:
    """The levers on the Sixty card (calc id WHATIF): freedom range, Sixty range and the gap at the chosen stop age,
    for a change of `extra` a month and a yearly rise of `step_up`, starting in `delay` years."""
    extra, delay = max(0.0, extra), max(0, min(delay, 10))
    stop = max(p.age + 1, min(stop_age or p.stop_age, FREEDOM_MAX_AGE))
    target = max(SIXTY, p.age)
    sx = {b: todays_rupees(_schedule_wealth(p, target, b, extra, step_up, delay), target - p.age) for b in BANDS}
    years = stop - p.age
    need = corpus_needed(p, stop, "mid")
    have = _schedule_wealth(p, stop, "mid", extra, step_up, delay)
    return {"id": "WHATIF", "earliest": _freedom_with(p, "high", extra, step_up, delay),
            "latest": _freedom_with(p, "low", extra, step_up, delay),
            "mid": _freedom_with(p, "mid", extra, step_up, delay),
            "sixty_low": sx["low"], "sixty_high": sx["high"], "stop_age": stop,
            "gap_today": todays_rupees(max(0.0, need - have), years), "covered": min(1.0, have / need) if need else 1.0}


def cost_of_waiting(p: Person, extra: float, step_up: float, wait: int = 3) -> dict:
    """Freedom age (middle returns) if the change starts now and if it starts in `wait` years (calc id DELAY)."""
    now, later = _freedom_with(p, "mid", extra, step_up, 0), _freedom_with(p, "mid", extra, step_up, wait)
    years = (later - now) if now is not None and later is not None else None
    return {"id": "DELAY", "now": now, "later": later, "wait": wait, "years_lost": years}


def goal_equity(p: Person, years: int) -> float:
    for band in _G["horizon_mix"]:
        if years < band["under_years"]:
            return float(band["equity"])
    return eq(p)


def goal_plan(p: Person, kind: str, cost_today: float, years: int) -> dict:
    """A goal (calc id GOAL): its cost when it falls due, and the monthly saving that reaches it, from high returns
    (least) to low returns (most). Money already saved is not assumed to go to the goal."""
    g = GOALS[kind]
    years = max(1, min(years, GOAL_MAX_YEARS))
    future = cost_today * (1 + g["inflation"]) ** years
    e = goal_equity(p, years)
    need = {b: future / fv_monthly(1.0, e * EQUITY[b] + (1 - e) * FIXED[b], years) for b in BANDS}
    share = need["mid"] / p.monthly_saving if p.monthly_saving > 0 else None
    return {"id": "GOAL", "kind": kind, "label": g["label"], "rule": g["rule"], "inflation": g["inflation"],
            "years": years, "cost_today": cost_today, "cost_then": future, "equity": e,
            "monthly_low": need["high"], "monthly_high": need["low"], "monthly_mid": need["mid"],
            "share_of_saving": share}


def promise(p: Person, step_up: float) -> dict:
    """A yearly rise in monthly saving from the next pay rise (calc id PROMISE): freedom range before and after."""
    base, after = freedom_range(p), {b: freedom_age(p, b, step_up) for b in BANDS}
    return {"id": "PROMISE", "step_up": step_up, "before": {"earliest": base["earliest"], "latest": base["latest"]},
            "after": {"earliest": after["high"], "latest": after["low"]},
            "sixty_after": sixty(p, step_up) if step_up else sixty(p)}


# Plain-words explanation behind the "explain this number" tap (calc id -> text). No personal data.
EXPLAIN = {
    "SIXTY_TAX": "Sixty less a cautious estimate of tax if everything were withdrawn at 60: equity gains above one year's exemption at 12.5%, other gains at an assumed 20% slab. Draft until the tax rules are checked.",
    "SIXTY_A": "What your savings so far and your monthly saving may grow to by 60, at low, middle and high returns, shown in today's rupees (divided by 6% inflation a year).",
    "SIXTY_B": "The same, if your monthly saving rises 10% every year, for example with pay rises.",
    "FREEDOM": "The earliest age at which, if you stop working then, your money may last to 90. Living costs rise 6% a year and health costs 10% a year, and the first five years after stopping are assumed to be poor for returns. Earliest uses high returns, latest uses low returns.",
    "GAP": "The money needed at the age you chose, minus what your savings may grow to by then, at middle returns, and the extra monthly saving that closes it.",
    "IDLE": "Your emergency fund: months of household spend (EMIs included), from 3 for a single salaried person up to 12 for a sole earner with variable or business income. Cash and FDs above it are shown as possibly idle.",
    "COVER": "Term cover: what your family would need each year until your youngest is 25, less your spouse's income, plus loans, minus cash and non-retirement savings. Health cover: suggested by city and family size, with your own base policy kept separate from employer cover.",
    "SPEND_AT_STOP": "Your monthly spending in the first year after you stop, with child costs dropped if your youngest will be grown up, living costs grown at 6% and health costs at 10% a year.",
    "SAVINGS_ALONE": "What your savings so far may grow to by the age you chose with no new saving, compared with the money needed then.",
    "WHATIF": "Your freedom age and Sixty again, if you save a little more a month, raise your saving each year or stop at another age. The change starts when you say; everything else is worked out the same way as before.",
    "DELAY": "Your freedom age at middle returns if the change starts now, and if it starts in three years. The difference is what waiting costs.",
    "GOAL": "What the goal may cost when it falls due (education costs rise 10% a year, others 6%), and the monthly saving that reaches it. Money needed within 3 years earns fixed-income returns only; the mix takes more shares the further away the goal is. The range runs from high returns (least) to low returns (most).",
    "PROMISE": "Your freedom age if your monthly saving rises by the share you chose every year, starting at your next pay rise.",
    "DEBT": "Your EMIs as a share of take-home pay: up to 30% is comfortable, 30 to 40% worth watching, 40 to 50% heavy, above 50% a strain.",
}


def assumptions_summary(p: Person) -> str:
    e = eq(p)
    return (f"Inflation {INFLATION:.0%} (health {MEDICAL_INFLATION:.0%}); equity {EQUITY['low']:.0%} to "
            f"{EQUITY['high']:.0%}; fixed income {FIXED['low']:.1%} to {FIXED['high']:.1%}; your mix {e:.0%} "
            f"equity; money lasts to {PLAN_TO_AGE}, surviving {SEQUENCE_YEARS} poor years after you stop. "
            "Illustrations, not promises.")
