"""Market facts for the agent: where the Nifty and Sensex are, and today's rates, each with its source and time.

Two kinds of fact:
  live    index levels and recent returns from Yahoo Finance's public chart data (no key; may be delayed by up to
          15 minutes). Cached for five minutes, three-second timeout, and skipped for five minutes after a failure,
          so a slow source never slows the chat. HELLO60_MARKET_LIVE=0 turns it off.
  dated   rates and long-run figures in config/market_facts.yaml (repo rate, CPI, PPF, EPF, FD rates, bond yield,
          Nifty long-run returns), each with source, date read and expiry. A fact past its expiry is not quoted.

What this module never does: forecast, say whether now is a good time, or name what to buy. Questions like that go
to the host. And nothing here feeds the projections: calc.py uses only config/assumptions.yaml, which the team
approves (a test checks that calc never imports this module).
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from functools import lru_cache

import yaml

from . import settings

IST = timezone(timedelta(hours=5, minutes=30))
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d"
INDICES = {"nifty": ("^NSEI", "Nifty 50"), "sensex": ("^BSESN", "Sensex")}
CACHE_S, PAUSE_S, TIMEOUT_S = 300, 300, 3.0

ASKS_MARKET = re.compile(
    r"\b(nifty|sensex|market today|markets? (today|now|doing|level)|how (is|are) the markets?|stock market|"
    r"share market|repo( rate)?|rbi rate|interest rates? (now|today)|fd rates?|fixed deposit rates?|ppf rate|"
    r"epf rate|pf rate|inflation (now|today|rate)|cpi|bond yields?|g-?sec|bazaar)\b", re.IGNORECASE)
ASKS_FORECAST = re.compile(
    r"\b(will (the )?(market|nifty|sensex|rates?)|going to (rise|fall|crash|go up|go down)|good time|right time|"
    r"should i (wait|invest now|buy now|sell now|stop my sip)|market crash|predict|forecast|target|next year|"
    r"girega|badhega|kab invest)\b", re.IGNORECASE)
TOPICS = {  # words in a question -> the dated facts that answer it
    "repo_rate": r"repo|rbi|interest rates?",
    "cpi": r"inflation|cpi|prices",
    "ppf": r"ppf|small savings",
    "epf": r"\bepf\b|\bpf\b|provident",
    "fd_rates": r"\bfd\b|fixed deposit|deposit rates?",
    "gsec_10y": r"bond|g-?sec|yield",
    "nifty_long_run": r"long run|long term|average return|historical|over the years",
}


@dataclass(frozen=True)
class Fact:
    text: str
    source: str
    as_of: str


@lru_cache
def dated_facts() -> dict:
    return yaml.safe_load((settings.ROOT / "config" / "market_facts.yaml").read_text(encoding="utf-8"))["facts"]


def _fresh(f: dict, today: date | None = None) -> bool:
    return (today or datetime.now(IST).date()) <= f["expires"]


def dated(key: str, today: date | None = None) -> Fact | None:
    f = dated_facts().get(key)
    if not f or not _fresh(f, today):
        return None
    return Fact(f"{f['label']}: {f['value']}.", f["source"], f["as_of"].strftime("%-d %b %Y"))


class _Live:
    def __init__(self) -> None:
        self.cache: dict[str, tuple[float, dict]] = {}
        self.paused_until = 0.0
        self.lock = threading.Lock()


LIVE = _Live()


def _fetch(symbol: str) -> dict | None:
    """One chart read. Returns closes and the last trade time, or None. Never raises."""
    if os.getenv("HELLO60_MARKET_LIVE", "1") != "1" or time.monotonic() < LIVE.paused_until:
        return None
    try:
        import httpx
        r = httpx.get(CHART.format(symbol=symbol.replace("^", "%5E")), timeout=TIMEOUT_S,
                      headers={"User-Agent": "Mozilla/5.0 (Hello60 market facts)"})
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
        stamps = [t for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"], strict=False)
                  if c is not None]
        meta = res["meta"]
        return {"price": meta.get("regularMarketPrice") or closes[-1], "time": meta.get("regularMarketTime") or stamps[-1],
                "prev": meta.get("chartPreviousClose") if len(closes) < 2 else closes[-2],
                "closes": closes, "stamps": stamps}
    except Exception:  # noqa: BLE001 - any failure: say we couldn't check, and pause before trying again
        LIVE.paused_until = time.monotonic() + PAUSE_S
        return None


def live_index(key: str) -> Fact | None:
    symbol, name = INDICES[key]
    with LIVE.lock:
        hit = LIVE.cache.get(symbol)
        if hit and time.monotonic() - hit[0] < CACHE_S:
            d = hit[1]
        else:
            d = _fetch(symbol)
            if d is None:
                return None
            LIVE.cache[symbol] = (time.monotonic(), d)
    when = datetime.fromtimestamp(d["time"], UTC).astimezone(IST)
    year_start = datetime(when.year, 1, 1, tzinfo=IST).timestamp()
    first_this_year = next((i for i, t in enumerate(d["stamps"]) if t >= year_start), None)
    parts = []
    if d.get("prev"):
        day = 100 * (d["price"] / d["prev"] - 1)
        parts.append(f"{'up' if day >= 0 else 'down'} {abs(day):.1f}% on the day")
    if first_this_year and first_this_year > 0:
        ytd = 100 * (d["price"] / d["closes"][first_this_year - 1] - 1)
        parts.append(f"{'up' if ytd >= 0 else 'down'} {abs(ytd):.1f}% this year")
    if len(d["closes"]) > 200:
        yr = 100 * (d["price"] / d["closes"][0] - 1)
        parts.append(f"{'up' if yr >= 0 else 'down'} {abs(yr):.1f}% over the last year")
    level = f"{d['price']:,.0f}"
    text = f"{name} was at {level} at {when.strftime('%-I:%M %p on %-d %b')} India time"
    text += (", " + ", ".join(parts) + "." if parts else ".")
    return Fact(text, "Yahoo Finance index data (may be delayed up to 15 minutes)", when.strftime("%-d %b %Y, %-I:%M %p IST"))


def is_market_question(text: str) -> bool:
    return bool(ASKS_MARKET.search(text or ""))


def is_forecast_question(text: str) -> bool:
    return bool(ASKS_FORECAST.search(text or ""))


def answer(text: str) -> tuple[list[Fact], list[str]]:
    """Facts that answer a market question, and the names of what couldn't be checked just now."""
    low = (text or "").lower()
    facts: list[Fact] = []
    missing: list[str] = []
    wants_index = [k for k in INDICES if k in low] or (
        ["nifty", "sensex"] if re.search(r"market|bazaar", low) else [])
    for k in wants_index:
        f = live_index(k)
        (facts.append(f) if f else missing.append(INDICES[k][1] + " level"))
    keys = [k for k, rx in TOPICS.items() if re.search(rx, low)]
    if wants_index and "nifty_long_run" not in keys and re.search(r"return|done|perform", low):
        keys.append("nifty_long_run")
    for k in keys:
        f = dated(k)
        (facts.append(f) if f else missing.append(dated_facts()[k]["label"]))
    return facts, missing


def snapshot() -> dict:
    """Everything this module can say right now, for GET /market."""
    live = {k: live_index(k) for k in INDICES}
    return {"live": {k: (f.__dict__ if f else None) for k, f in live.items()},
            "dated": {k: (dated(k).__dict__ if dated(k) else {"stale": True, "label": v["label"]})
                      for k, v in dated_facts().items()},
            "note": "Facts about the markets, with sources and times. Not a forecast and not used in projections."}
