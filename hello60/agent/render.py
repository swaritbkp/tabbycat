"""Respond: fill the agent's copy with typed values that carry their source.

A value is shown text plus where it came from (a tool, the person, a product constant, an example). The reply
keeps the list of shown values as its facts, so the policy gate can prove every number in it came from one of
them, and the transcript can say which tool each number came from.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..money import format_inr, words_inr
from .copy import COPY
from .schemas import Msg


@dataclass(frozen=True)
class Val:
    shown: str
    source: str
    facts: tuple[str, ...] = field(default=())


def roundish(x: float) -> float:
    """Below a lakh, round to the nearest thousand; above, words_inr rounds to one decimal of a lakh or crore."""
    return x if abs(x) >= 1_00_000 else round(x / 1000) * 1000


def money(x: float, source: str) -> Val:
    return Val(words_inr(roundish(x)), source)


def exact(x: float, source: str) -> Val:
    return Val(format_inr(x), source)


def age(x: int | None, source: str) -> Val:
    return Val("after 75" if x is None else str(int(x)), source)


def num(x: float, source: str) -> Val:
    return Val(str(int(x)) if float(x).is_integer() else str(x), source)


def pct(x: float, source: str) -> Val:
    return Val(f"{round(100 * x)}%", source)


def text(x: str, source: str = "person") -> Val:
    return Val(str(x), source)


def inner(m: Msg) -> Val:
    """Another reply used inside this one; its facts come along."""
    return Val(m.text or "", "copy", tuple(m.facts))


def template(key: str, lang: str = "en") -> str:
    return COPY.get(f"{key}.hi") if lang == "hinglish" and f"{key}.hi" in COPY else COPY[key]


def fill(key: str, lang: str = "en", *, label: str | None = None, tone: str = "", **vals: Val) -> Msg:
    t = template(key, lang)
    facts: list[str] = []
    for v in vals.values():
        facts.append(v.shown)
        facts.extend(v.facts)
    return Msg(kind="say", text=t.format(**{k: v.shown for k, v in vals.items()}), label=label, tone=tone,
               origin="copy", key=key, sources=sorted({v.source for v in vals.values()}), facts=facts)


def pick(keys: list[str], seed: int) -> str:
    """Some variety in short acknowledgements, but deterministic, so a replayed conversation reads the same."""
    return keys[seed % len(keys)] if keys else keys[0]


def years(a: int, b: int) -> int:
    return max(0, math.floor(b - a))
