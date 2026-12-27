"""Market facts: live index levels and dated rates, with sources and times; never a forecast, never in the maths."""
from __future__ import annotations

import ast
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from hello60 import limits, market, settings
from hello60.app import app
from hello60.store import REPO

c = TestClient(app)


def fake_chart(price=24512.4, prev=24610.0):
    now = int(time.time())
    stamps = [now - 86400 * (300 - i) for i in range(300)]
    closes = [20000 + i * 15 for i in range(298)] + [prev, price]
    return {"price": price, "time": now, "prev": prev, "closes": closes, "stamps": stamps}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    market.LIVE.cache.clear()
    market.LIVE.paused_until = 0.0
    yield
    market.LIVE.cache.clear()


def test_projections_never_use_market_data():
    tree = ast.parse((settings.ROOT / "hello60" / "calc.py").read_text())
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any("market" in m for m in imported)


def test_live_index_says_level_change_source_and_time(monkeypatch):
    monkeypatch.setattr(market, "_fetch", lambda symbol: fake_chart())
    f = market.live_index("nifty")
    assert f.text.startswith("Nifty 50 was at 24,512 at") and "down 0.4% on the day" in f.text
    assert "Yahoo Finance" in f.source and "IST" in f.as_of


def test_a_failed_source_is_said_plainly_and_paused(monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise TimeoutError

    import httpx
    monkeypatch.setattr(httpx, "get", boom)
    assert market.live_index("nifty") is None and market.live_index("sensex") is None
    assert len(calls) == 1                                   # paused after the first failure: no second wait


def test_stale_dated_facts_are_not_quoted():
    assert market.dated("ppf", today=date(2026, 12, 28)) is not None or market.dated_facts()["ppf"]["expires"] < date(2026, 12, 28)
    assert market.dated("repo_rate", today=date(2030, 1, 1)) is None


def test_questions_are_sorted():
    assert market.is_market_question("where is nifty today?") and market.is_market_question("current fd rates?")
    assert market.is_forecast_question("will the market crash next year?")
    assert market.is_forecast_question("is this a good time to invest?")
    assert not market.is_market_question("how much term cover do I need?")


def _free():
    sid = c.post("/sessions").json()["session_id"]
    for body in [{"action": "hello"}, {"action": "hello_start"}, {"text": "31"}, {"text": "60k"}, {"text": "20k"},
                 {"text": "5 lakh"}, {"text": "55"}, {"action": "equity", "value": "most"}, {"action": "confirm"},
                 {"action": "coach_no"}]:
        c.post(f"/sessions/{sid}/turn", json=body)
    return sid


def test_agent_answers_market_questions_with_sources(monkeypatch):
    monkeypatch.setattr(market, "_fetch", lambda symbol: fake_chart())
    sid = _free()
    d = c.post(f"/sessions/{sid}/turn", json={"text": "How is the Nifty doing today?"}).json()
    said = " ".join(m.get("text") or "" for m in d["messages"])
    assert "Nifty 50 was at 24,512" in said and "Source: Yahoo Finance" in said and "not a forecast" in said
    assert any("market_now" in m.get("sources", []) for m in d["messages"])
    d = c.post(f"/sessions/{sid}/turn", json={"text": "what is the repo rate now?"}).json()
    assert "RBI repo rate: 6.00%" in " ".join(m.get("text") or "" for m in d["messages"])


def test_agent_never_forecasts_and_saves_the_question():
    sid = _free()
    d = c.post(f"/sessions/{sid}/turn", json={"text": "Will the market go up next year? Should I invest now?"}).json()
    said = " ".join(m.get("text") or "" for m in d["messages"])
    assert "won't guess" in said and "%" not in said
    assert REPO.get(sid).questions[-1]["topic"] == "market_forecast"


def test_when_live_data_is_down_the_agent_says_so(monkeypatch):
    monkeypatch.setenv("HELLO60_MARKET_LIVE", "0")
    sid = _free()
    d = c.post(f"/sessions/{sid}/turn", json={"text": "where is sensex today?"}).json()
    assert "couldn't check Sensex level just now" in " ".join(m.get("text") or "" for m in d["messages"])


def test_market_endpoint(monkeypatch):
    monkeypatch.setattr(market, "_fetch", lambda symbol: fake_chart())
    body = c.get("/market").json()
    assert body["live"]["nifty"]["source"].startswith("Yahoo") and "not used in projections" in body["note"]
