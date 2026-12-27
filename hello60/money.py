"""Indian money parser for Hello60.

Turns what people type ("1.5L", "dedh lakh", "12,50,000", "18 LPA") into whole rupees.
Numbers never come from the model: every money answer passes through parse_money()
and is read back to the person before it is used.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

UNITS = {
    "k": 1_000, "thousand": 1_000, "hazar": 1_000, "hazaar": 1_000, "hajar": 1_000,
    "l": 1_00_000, "lakh": 1_00_000, "lakhs": 1_00_000, "lac": 1_00_000, "lacs": 1_00_000,
    "lpa": 1_00_000,
    "cr": 1_00_00_000, "crore": 1_00_00_000, "crores": 1_00_00_000,
}
# Hindi fractions said before a unit: "dedh lakh" = 1.5 lakh.
WORD_NUMBERS = {
    "aadha": 0.5, "sava": 1.25, "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "paune do": 1.75,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "das": 10,
}
YEARLY = re.compile(r"\b(lpa|p\.?a\.?|per annum|a year|per year|yearly|annual(ly)?|saal|salana)\b")
MONTHLY = re.compile(r"\b(pm|p\.?m\.?|per month|a month|monthly|mahina|mahine|mahina)\b")


@dataclass
class Money:
    rupees: int
    period: str | None        # "month", "year" or None if not stated
    needs_confirm: bool       # True when the read-back must ask before using it
    note: str = ""

    def read_back(self) -> str:
        if self.needs_confirm and self.note.startswith("Did you mean"):
            return self.note
        per = {"month": " a month", "year": " a year"}.get(self.period or "", "")
        return f"So, {format_inr(self.rupees)}{per}?"


def format_inr(amount: float) -> str:
    """₹ with Indian grouping: 1250000 -> ₹12,50,000."""
    n = round(amount)
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return f"{sign}₹{s}"


def words_inr(amount: float) -> str:
    """Short form for screens: 4.1 crore, 18.6 lakh, 45,000."""
    a = abs(amount)
    if a >= 1_00_00_000:
        return f"₹{amount / 1_00_00_000:.1f} crore".replace(".0 ", " ")
    if a >= 1_00_000:
        return f"₹{amount / 1_00_000:.1f} lakh".replace(".0 ", " ")
    return format_inr(amount)


ZERO = re.compile(r"^(0|zero|nil|none|nothing( yet| so far)?|no( savings| emis?| cover| loans?)?|nahi|nahin|"
                  r"kuch nahi|not yet|abhi nahi)[.!]?$")


def parse_money(text: str) -> Money:
    if text is None or not str(text).strip():
        raise ValueError("empty")
    t = str(text).lower().strip()
    if ZERO.match(t):
        return Money(0, None, False, "zero")
    period = "year" if YEARLY.search(t) else ("month" if MONTHLY.search(t) else None)
    t = re.sub(r"(₹|rs\.?|inr|rupees?)", " ", t)
    t = YEARLY.sub(lambda m: " lpa " if m.group(0) == "lpa" else " ", t)
    t = MONTHLY.sub(" ", t)
    t = t.replace("-", " - ").strip()

    for word, val in sorted(WORD_NUMBERS.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(rf"\b{word}\b", str(val), t)

    # A range such as "20-25k" uses the midpoint and must be confirmed.
    rng = re.fullmatch(r"\s*([\d.,]+)\s*-\s*([\d.,]+)\s*([a-z]+)?\s*", t)
    if rng:
        a, b, unit = rng.groups()
        lo = _apply(a, unit)
        hi = _apply(b, unit)
        return Money(round((lo + hi) / 2), period, True, "range, midpoint used")

    m = re.fullmatch(r"\s*([\d.,]+)\s*([a-z]+)?\s*", t)
    if not m:
        raise ValueError(f"could not read: {text!r}")
    num, unit = m.groups()
    if unit and unit not in UNITS:
        raise ValueError(f"unknown unit {unit!r} in {text!r}")
    value = _apply(num, unit)
    if value < 0:
        raise ValueError("negative")
    needs_confirm = unit is None and value < 1000 and value != 0
    if needs_confirm:
        k, l = format_inr(value * 1_000), format_inr(value * 1_00_000)
        return Money(round(value), period, True, f"Did you mean {k} or {l}?")
    return Money(round(value), period, False, "")


def _apply(num: str, unit: str | None) -> float:
    if num.count(".") > 1:
        raise ValueError(f"bad number {num!r}")
    value = float(num.replace(",", ""))
    return value * UNITS.get(unit or "", 1)


def to_monthly(m: Money, default_period: str = "month") -> int:
    """Money question answers are monthly unless the person said yearly or flipped the switch."""
    period = m.period or default_period
    return round(m.rupees / 12) if period == "year" else m.rupees
