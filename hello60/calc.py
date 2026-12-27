"""Hello60 calculators. Deterministic, unit-tested; the model never produces a number.

All amounts are rupees. Ages are whole years. Every result carries a calc id
so the brief and the trace can cite where a number came from.
"""
from __future__ import annotations

from dataclasses import dataclass

# ---- Assumptions: loaded from config/assumptions.yaml (labelled on screen as illustrations) ----
from pathlib import Path as _Path

try:
    import yaml as _yaml
    _A = _yaml.safe_load((_Path(__file__).resolve().parent.parent / "config" / "assumptions.yaml").read_text())
except Exception:  # noqa: BLE001 - deliberate fallback, app must keep running
    _A = {}

INFLATION = _A.get("inflation", 0.06)
EQUITY = dict(_A.get("equity", {"low": 0.09, "mid": 0.11, "high": 0.12}))
FIXED = dict(_A.get("fixed", {"low": 0.065, "mid": 0.07, "high": 0.075}))
EQUITY_CHIPS = dict(_A.get("equity_chips", {"hardly_any": 0.10, "about_a_quarter": 0.25, "about_half": 0.50, "most": 0.75}))
EQUITY_MIN = _A.get("equity_fallback_min", 0.30)
EQUITY_MAX = _A.get("equity_fallback_max", 0.70)
POST_EQUITY_SHARE = _A.get("post_equity_share", 0.30)
PLAN_TO_AGE = _A.get("plan_to_age", 90)
SIXTY = _A.get("sixty_age", 60)
STEP_UP = _A.get("step_up", 0.10)
FREEDOM_MAX_AGE = _A.get("freedom_max_age", 75)
EMERGENCY_MONTHS = _A.get("emergency_months", 6)
TERM_YEARS_OF_SPEND = _A.get("term_years_of_spend", 15)
HEALTH_MIN_FAMILY = _A.get("health_min_family", 10_00_000)
HEALTH_MIN_SINGLE = _A.get("health_min_single", 5_00_000)
BANDS = ("low", "mid", "high")


@dataclass
class Person:
    age: int
    monthly_spend: float          # household, rent included, EMIs not included
    monthly_saving: float         # SIPs and PF included
    savings_so_far: float
    stop_age: int = 60
    equity_share: float | None = None    # None = use the one-tap chip, else 100 minus age (30% to 70%)
    # optional second-look inputs
    liquid_cash: float | None = None      # savings account + FDs
    emis: float = 0.0
    loans_outstanding: float = 0.0
    term_cover: float = 0.0
    health_own: float = 0.0
    health_employer: float = 0.0
    dependants: int = 0


def default_equity_share(age: int) -> float:
    """Fallback when the person skips the mix question: 100 minus age, kept between 30% and 70%."""
    return min(EQUITY_MAX, max(EQUITY_MIN, (100 - age) / 100))


def equity_share_from_chip(chip: str) -> float:
    return EQUITY_CHIPS[chip]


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
    return (1 + r) ** (1 / 12) - 1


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


def corpus_needed(p: Person, stop_age: int, band: str) -> float:
    """Money needed at stop_age to pay rising spending from stop_age to 90 (paid at the start of each year)."""
    first_year = 12 * p.monthly_spend * (1 + INFLATION) ** (stop_age - p.age)
    rp = blended(band, POST_EQUITY_SHARE)
    g = (1 + INFLATION) / (1 + rp)
    n = PLAN_TO_AGE - stop_age
    if n <= 0:
        return 0.0
    return first_year * n if abs(g - 1) < 1e-12 else first_year * (1 - g ** n) / (1 - g)


def sixty(p: Person, step_up: float = 0.0) -> dict:
    """Wealth at 60 in today's rupees, low to high band (calc id SIXTY_A or SIXTY_B)."""
    target = max(SIXTY, p.age)          # someone already 60 or older sees today's wealth
    years = target - p.age
    vals = {b: todays_rupees(wealth_at(p, target, b, step_up), years) for b in BANDS}
    return {"id": "SIXTY_B" if step_up else "SIXTY_A", "low": vals["low"], "high": vals["high"], "mid": vals["mid"]}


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


def idle_cash(p: Person) -> dict:
    """Cash beyond six months of spend plus EMIs (calc id IDLE)."""
    target = EMERGENCY_MONTHS * (p.monthly_spend + p.emis)
    liquid = p.liquid_cash or 0.0
    return {"id": "IDLE", "emergency_target": target, "idle": max(0.0, liquid - target),
            "short": max(0.0, target - liquid)}


def cover_check(p: Person) -> dict:
    """Term cover need and health cover flags (calc id COVER)."""
    if p.dependants > 0:
        need = TERM_YEARS_OF_SPEND * 12 * p.monthly_spend + p.loans_outstanding - p.savings_so_far
        need = max(0.0, need)
    else:
        need = max(0.0, p.loans_outstanding - p.savings_so_far)
    term_gap = max(0.0, need - p.term_cover)
    health_total = p.health_own + p.health_employer
    floor = HEALTH_MIN_FAMILY if p.dependants > 0 else HEALTH_MIN_SINGLE
    flags = []
    if p.health_own == 0:
        flags.append("only employer cover, which usually ends with the job")
    if health_total < floor:
        flags.append(f"total health cover below the {floor // 1_00_000} lakh rule of thumb")
    return {"id": "COVER", "term_need": need, "term_gap": term_gap, "health_total": health_total,
            "health_flags": flags}


def spend_at_stop(p: Person) -> dict:
    """Monthly spend at the person's stop age, in future rupees (calc id SPEND_AT_STOP)."""
    years = p.stop_age - p.age
    future = p.monthly_spend * (1 + INFLATION) ** years
    return {"id": "SPEND_AT_STOP", "today": p.monthly_spend, "future": future, "years": years}


def savings_alone(p: Person, band: str = "mid") -> dict:
    """Savings so far, with no new saving, against money needed at the stop age (calc id SAVINGS_ALONE)."""
    years = p.stop_age - p.age
    r = blended(band, eq(p))
    grown = fv_lump(p.savings_so_far, r, years)
    need = corpus_needed(p, p.stop_age, band)
    return {"id": "SAVINGS_ALONE", "grown": grown, "need": need, "share_covered": grown / need if need else 1.0}


# Plain-words explanation behind the "explain this number" tap (calc id -> text). No personal data.
EXPLAIN = {
    "SIXTY_A": "What your savings so far and your monthly saving may grow to by 60, at low, middle and high returns, shown in today's rupees (divided by 6% inflation a year).",
    "SIXTY_B": "The same, if your monthly saving rises 10% every year, for example with pay rises.",
    "FREEDOM": "The earliest age at which, if you stop working then, your money may last to 90 while your spending rises 6% a year. Earliest uses high returns, latest uses low returns.",
    "GAP": "The money needed at the age you chose, minus what your savings may grow to by then, at middle returns, and the extra monthly saving that closes it.",
    "IDLE": "Six months of household spend plus EMIs is the emergency fund. Cash and FDs above that are shown as possibly idle.",
    "COVER": "Term cover estimate: 15 years of household spend plus loans outstanding, minus savings so far. Health cover is flagged if it comes only from your employer or is below Rs 10 lakh for a family or Rs 5 lakh for one person.",
    "SPEND_AT_STOP": "Today's monthly spend grown by 6% a year until the age you chose.",
    "SAVINGS_ALONE": "What your savings so far may grow to by the age you chose with no new saving, compared with the money needed then.",
}


def assumptions_summary(p: Person) -> str:
    e = eq(p)
    return (f"Inflation {INFLATION:.0%}; equity {EQUITY['low']:.0%} to {EQUITY['high']:.0%}; fixed income "
            f"{FIXED['low']:.1%} to {FIXED['high']:.1%}; your mix {e:.0%} equity; money lasts to {PLAN_TO_AGE}. "
            "Illustrations, not promises.")
