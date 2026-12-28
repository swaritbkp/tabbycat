"""Deeper look: risk profile, holdings, the CAS statement path, portfolio facts, and the progress ring."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hello60 import calc, deep, limits, progress
from hello60.app import app
from hello60.store import REPO

c = TestClient(app)
FIX = Path(__file__).parent / "fixtures"
HIGH = {"fall20": "add", "swings": "biggest", "seen": "held", "purpose": "fast", "watching": "chance", "sip_fall": "more"}
LOW = {"fall20": "sell_all", "swings": "steady", "seen": "none", "purpose": "safe", "watching": "sleep", "sip_fall": "stop"}


@pytest.fixture(autouse=True)
def _adviser(monkeypatch):
    """The deeper look exists only for a SEBI-registered adviser; distributors and RMs never see it (decision 3)."""
    monkeypatch.setenv("HELLO60_PROFILE", "sebi_ria")


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    limits.LIMITER.reset()


def young(**kw):
    base = {"age": 28, "monthly_spend": 50_000, "monthly_saving": 25_000, "savings_so_far": 4_00_000, "stop_age": 58}
    return calc.Person(**{**base, **kw})


# ---------------------------------------------------------------- risk profile

def test_capacity_uses_known_answers_and_scores_unknowns_in_the_middle():
    full = young(income_type="salaried", dependants=0, liquid_cash=3_00_000, emis=0)
    assert deep.capacity(full) == (100, [])
    score, unknown = deep.capacity(young())
    assert unknown == ["income type", "dependants", "emergency fund", "EMIs"] and 30 + 12 + 10 + 10 + 9 == score
    tight = young(age=52, stop_age=55, income_type="self_employed", dependants=3, household="sole_earner",
                  liquid_cash=10_000, emis=30_000)
    assert deep.capacity(tight)[0] == 7 + 8 + 5 - 3 + 3 + 3


def test_willingness_needs_four_answers_and_spans_zero_to_hundred():
    assert deep.willingness({"fall20": "add", "swings": "big", "seen": "held"}) is None
    assert deep.willingness(HIGH) == 100 and deep.willingness(LOW) == 0
    assert deep.willingness({"fall20": "bogus", "swings": "big", "seen": "held", "purpose": "fast"}) is None


def test_the_lower_part_sets_the_profile_and_behaviour_is_flagged():
    p = young(age=55, stop_age=58, income_type="variable", dependants=3, liquid_cash=0, emis=25_000)
    r = deep.risk(p, HIGH)
    assert r.set_by == "capacity" and r.capacity < r.willingness and r.score == r.capacity
    assert "willing to take more risk than the plan can absorb" in r.flags
    r2 = deep.risk(young(income_type="salaried", dependants=0, liquid_cash=5_00_000, emis=0), LOW)
    assert r2.profile == "conservative" and r2.set_by == "willingness"
    assert {"would sell in a fall", "would stop or pause SIPs in a fall", "losses cost sleep",
            "more cautious than the plan needs"} <= set(r2.flags)


def test_fit_compares_the_mix_with_the_profile_range():
    p = young(income_type="salaried", dependants=0, liquid_cash=5_00_000, emis=0, equity_share=0.75)
    assert deep.risk(p, LOW).fit == "above"
    assert deep.risk(p, HIGH).fit == "inside"
    assert deep.risk(young(equity_share=0.10, income_type="salaried", dependants=0, liquid_cash=5_00_000,
                           emis=0), HIGH).fit == "below"


# ---------------------------------------------------------------- holdings and facts

@pytest.mark.parametrize("name,sub,asset", [
    ("Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "flexi and multi cap", "equity"),
    ("Nippon India Small Cap Fund - Regular Growth", "small cap", "equity"),
    ("HDFC Liquid Fund - Direct", "debt", "debt"),
    ("SBI Gold ETF", "gold and silver", "gold"),
    ("ICICI Prudential Balanced Advantage Fund", "hybrid", "mixed"),
    ("UTI Nifty 50 Index Fund", "index", "equity"),
    ("Axis ELSS Tax Saver Fund", "ELSS", "equity"),
    ("Kotak Arbitrage Fund", "arbitrage", "debt"),
])
def test_classify(name, sub, asset):
    assert deep.classify(name) == (sub, asset)


def test_names_never_carry_folio_or_pan_and_plans_are_read():
    assert deep.clean_name("Axis Bluechip Fund Direct Folio No: 9123456789 PAN ABCDE1234F") == "Axis Bluechip Fund Direct"
    assert deep.clean_name("X Fund 12345678 <script>") == "X Fund script"
    assert deep.plan_of("Axis Bluechip Fund - Direct Plan") == "direct" and deep.plan_of("Axis Bluechip Fund") == "regular"


def test_facts():
    hs = [deep.Holding("A Small Cap Fund - Direct", "small cap", "equity", 4_00_000, "direct"),
          deep.Holding("B Small Cap Fund", "small cap", "equity", 1_00_000, "regular"),
          deep.Holding("C Small Cap Fund", "small cap", "equity", 1_00_000, "regular"),
          deep.Holding("FDs", "fd", "debt", 4_00_000), deep.Holding("Gold", "gold", "gold", None)]
    f = deep.facts(hs, equity_tapped=0.25)
    assert f["total"] == 10_00_000 and f["share"] == {"equity": 0.6, "debt": 0.4} and f["equity_share"] == 0.6
    assert f["same_category"] == {"small cap": 3} and f["small_mid_share"] == 1.0
    assert f["biggest"]["share"] == 0.4 and f["amounts_missing"] == 1 and (f["direct"], f["regular"]) == (1, 2)
    taps = deep.facts(deep.from_taps({"mf": 5_00_000, "fd": 5_00_000}))
    assert taps["equity_share"] is None and taps["share"] == {"debt": 0.5, "mixed": 0.5}


# ---------------------------------------------------------------- the statement reader

def test_statement_must_be_a_pdf_and_not_too_big():
    with pytest.raises(deep.StatementProblem, match="isn't a PDF"):
        deep.read_statement(b"hello", "")
    with pytest.raises(deep.StatementProblem, match="too large"):
        deep.read_statement(b"%PDF-" + b"0" * 6_000_000, "")


def test_a_real_pdf_that_is_not_a_cas_is_said_plainly():
    with pytest.raises(deep.StatementProblem, match="couldn't read that as a CAS"):
        deep.read_statement((FIX / "not_cas.pdf").read_bytes(), "")


def test_a_wrong_password_is_said_plainly_and_a_right_one_opens():
    data = (FIX / "locked.pdf").read_bytes()
    with pytest.raises(deep.StatementProblem, match="password didn't open"):
        deep.read_statement(data, "wrong")
    with pytest.raises(deep.StatementProblem, match="couldn't read that as a CAS"):   # opened, but not a CAS
        deep.read_statement(data, "open-sesame")


def test_only_holdings_survive_a_parsed_statement():
    from casparser.types import CASData
    cas = CASData.model_validate({
        "statement_period": {"from": "01-Jan-2026", "to": "27-Dec-2026"},
        "investor_info": {"name": "Asha Verma", "email": "asha@example.com", "address": "12 MG Road", "mobile": "9876543210"},
        "cas_type": "DETAILED", "file_type": "CAMS",
        "folios": [{"folio": "9123456/78", "amc": "Axis", "PAN": "ABCDE1234F", "KYC": "OK", "PANKYC": "OK",
                    "schemes": [{"scheme": "Axis Bluechip Fund - Direct Growth", "rta_code": "X1", "rta": "CAMS",
                                 "type": "EQUITY", "isin": "INF846K01DP8", "nominees": ["Ravi Verma"],
                                 "open": Decimal(0), "close": Decimal(100), "close_calculated": Decimal(100),
                                 "valuation": {"date": "2026-12-27", "nav": Decimal(50), "value": Decimal(5000)},
                                 "transactions": []}]}]})
    hs, as_of, issuer = deep._holdings(cas)
    assert as_of == "27-Dec-2026" and issuer == "CAMS"
    blob = repr([h.__dict__ for h in hs])
    for secret in ("Asha", "asha@", "MG Road", "9876543210", "9123456", "ABCDE1234F", "Ravi", "INF846"):
        assert secret not in blob
    assert hs[0].value == 5000 and hs[0].plan == "direct" and hs[0].asset == "equity"


# ---------------------------------------------------------------- the conversation

def to_free():
    sid = c.post("/sessions").json()["session_id"]
    for body in [{"action": "hello"}, {"action": "hello_start"}, {"text": "31"}, {"text": "60k"}, {"text": "20k"},
                 {"text": "5 lakh"}, {"text": "55"}, {"action": "equity", "value": "most"}, {"action": "confirm"},
                 {"action": "coach_no"}]:
        c.post(f"/sessions/{sid}/turn", json=body)
    return sid


def turn(sid, **body):
    return c.post(f"/sessions/{sid}/turn", json=body).json()


def said(d):
    return " ".join(m.get("text") or "" for m in d["messages"])


def test_deeper_look_by_taps_end_to_end_with_progress_and_badges():
    sid = to_free()
    d = turn(sid, action="deep")
    assert d["stage"] == "risk" and "Question 1 of 6" in [m.get("label") for m in d["messages"]]
    for qid in ("fall20", "swings", "seen", "purpose", "watching", "sip_fall"):
        d = turn(sid, action="risk", value=HIGH[qid] if qid != "fall20" else "wait")
    assert d["stage"] == "hold_way" and "Your risk profile:" in said(d)
    risk_card = next(m for m in d["messages"] if m.get("card") == "risk")
    assert "equity_range" not in risk_card["data"]                         # the range stays with the host
    assert any(b["id"] == "know" for b in d["progress"]["new"]) and d["progress"]["confetti"]
    d = turn(sid, action="hold_tap")
    assert any(m.get("card") == "holdings_pick" for m in d["messages"])
    assert turn(sid, action="hold_pick", value="mf,bogus")["stage"] == "hold_pick"
    turn(sid, action="hold_pick", value="mf,fd,shares")
    turn(sid, text="5 lakh")
    turn(sid, action="hold_skip")
    d = turn(sid, text="2 lakh")
    assert d["stage"] == "free" and any(m.get("card") == "portfolio" for m in d["messages"])
    assert "skipped" in said(d) and "That's the deeper look done" in said(d)
    assert any(b["id"] == "xray" for b in d["progress"]["new"])
    s = REPO.get(sid)
    assert s.deep["risk"]["profile"] and len(s.deep["holdings"]) == 3
    assert "deep" not in [ch["id"] for ch in d["chips"]]


def test_skipping_the_risk_questions_gives_no_profile_and_no_guess():
    sid = to_free()
    turn(sid, action="deep")
    for _ in range(5):
        turn(sid, action="risk_skip")
    d = turn(sid, action="risk_skip")
    assert d["stage"] == "free" and "at least a few" in said(d) and not REPO.get(sid).deep.get("risk")


def statement_stage():
    sid = to_free()
    s = REPO.get(sid)
    s.deep = {"risk": {"profile": "balanced"}, "offered": True}
    s.stage = "cas"
    REPO.save(s)
    return sid


def test_statement_endpoint(monkeypatch):
    hs = [deep.Holding("Axis Bluechip Fund - Direct", "large cap", "equity", 30_00_000, "direct"),
          deep.Holding("HDFC Liquid Fund", "debt", "debt", 10_00_000, "regular")]
    seen = {}

    def fake(data, password):
        seen["pw"] = password
        return hs, "27-Dec-2026", "CAMS"
    monkeypatch.setattr(deep, "read_statement", fake)
    sid = statement_stage()
    r = c.post(f"/sessions/{sid}/statement", files={"file": ("cas.pdf", b"%PDF-1.7 x", "application/pdf")},
               data={"password": "MyCasPass1"})
    assert r.status_code == 200 and seen["pw"] == "MyCasPass1"
    d = r.json()
    assert "MyCasPass1" not in r.text and "Read your CAMS statement dated 27-Dec-2026" in said(d)
    assert d["stage"] == "deep_use"                                        # 40 lakh vs 5 lakh told
    d = turn(sid, action="use_yes")
    assert REPO.get(sid).person.savings_so_far == 40_00_000 and REPO.get(sid).person.equity_share == 0.75
    assert any(m.get("card") == "sixty" for m in d["messages"])
    t = c.get(f"/sessions/{sid}/transcript").text
    assert "MyCasPass1" not in t and "statement" in t


def test_statement_failures_and_limits(monkeypatch):
    sid = statement_stage()
    r = c.post(f"/sessions/{sid}/statement", files={"file": ("x.pdf", b"not a pdf", "application/pdf")},
               data={"password": "pw"})
    assert r.status_code == 200 and "isn't a PDF" in said(r.json()) and r.json()["stage"] == "cas"
    c.post(f"/sessions/{sid}/statement", files={"file": ("x.pdf", b"nope", "application/pdf")})
    c.post(f"/sessions/{sid}/statement", files={"file": ("x.pdf", b"nope", "application/pdf")})
    r = c.post(f"/sessions/{sid}/statement", files={"file": ("x.pdf", b"nope", "application/pdf")})
    assert r.status_code == 429
    other = to_free()
    r = c.post(f"/sessions/{other}/statement", files={"file": ("x.pdf", b"%PDF-", "application/pdf")})
    assert r.status_code == 409                                            # only while the card is open
    big = statement_stage()
    r = c.post(f"/sessions/{big}/statement", files={"file": ("x.pdf", b"%PDF-" + b"0" * 6_000_000, "application/pdf")})
    assert r.status_code == 413


def test_a_forged_statement_action_does_nothing():
    sid = statement_stage()
    d = turn(sid, action="cas_read")
    assert d["stage"] == "cas" and REPO.get(sid).deep.get("holdings") is None


# ---------------------------------------------------------------- progress

def test_progress_is_from_state_and_booking_is_outside_the_ring():
    sid = to_free()
    s = REPO.get(sid)
    snap = progress.snapshot(s)
    assert 0 < snap["pct"] < 100 and snap["next"]["id"] in ("coach", "check")
    s.booking = {"slot_iso": "x", "mode": "call"}
    assert progress.snapshot(s)["pct"] == snap["pct"]                     # booking adds a badge, not progress
    assert "pro" in [b["id"] for b in progress.snapshot(s)["badges"]]
    assert progress.snapshot(s)["new"] == []                              # each badge shows once


def test_no_confetti_for_a_hand_off_result():
    from hello60.store import Session
    s = Session("ses_x", "e", person=calc.Person(age=57, monthly_spend=1_50_000, monthly_saving=10_000,
                                                 savings_so_far=5_00_000, stop_age=60), answers_confirmed=True)
    assert calc.needs_hand_off(s.person)
    snap = progress.snapshot(s)
    assert snap["new"][0]["id"] == "sixty" and not snap["confetti"]
