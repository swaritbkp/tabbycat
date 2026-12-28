"""The planning tools: what-if levers and the cost of waiting, the goal planner, the promise to future me, the
letter from you at 60 and its checks, and the Future AGI eval client."""
from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from hello60 import brief, calc, fi_evals, ics, letter, limits, llm
from hello60.app import app
from hello60.store import REPO

c = TestClient(app)


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    limits.LIMITER.reset()


def person(**kw):
    base = {"age": 31, "monthly_spend": 60_000, "monthly_saving": 15_000, "savings_so_far": 3_00_000}
    return calc.Person(**{**base, **kw})


# ---------------------------------------------------------------- what-if and the cost of waiting

def test_whatif_with_no_change_matches_sixty_and_freedom():
    p = person()
    w, f, sx = calc.whatif(p), calc.freedom_range(p), calc.sixty(p)
    assert (w["earliest"], w["latest"], w["mid"]) == (f["earliest"], f["latest"], f["mid"])
    assert w["sixty_low"] == pytest.approx(sx["low"]) and w["sixty_high"] == pytest.approx(sx["high"])


def test_whatif_step_up_from_now_matches_the_step_up_path():
    p = person()
    w = calc.whatif(p, step_up=0.10)
    assert w["earliest"] == calc.freedom_age(p, "high", 0.10) and w["latest"] == calc.freedom_age(p, "low", 0.10)
    assert w["sixty_low"] == pytest.approx(calc.sixty(p, 0.10)["low"])


def test_saving_more_never_delays_and_waiting_never_helps():
    p = person()
    ages = [calc.whatif(p, extra=x)["earliest"] or 76 for x in (0, 5_000, 10_000, 20_000)]
    assert ages == sorted(ages, reverse=True) and ages[-1] < ages[0]
    waits = [calc.whatif(p, extra=10_000, step_up=0.10, delay=d)["mid"] or 76 for d in (0, 1, 3, 5)]
    assert waits == sorted(waits)


def test_cost_of_waiting_counts_years_lost():
    d = calc.cost_of_waiting(person(), 5_000, 0.10)
    assert d["id"] == "DELAY" and d["later"] - d["now"] == d["years_lost"] >= 1


def test_schedule_wealth_against_a_month_by_month_loop():
    p = person()
    r = calc.blended("mid", calc.eq(p))
    rm = (1 + r) ** (1 / 12) - 1
    bal, saving = p.savings_so_far, p.monthly_saving
    for month in range(12 * 10):
        y = month // 12
        if month % 12 == 0 and y >= 2:
            saving = (p.monthly_saving + 4_000) * 1.05 ** (y - 2)
        elif month % 12 == 0:
            saving = p.monthly_saving
        bal = bal * (1 + rm) + saving
    got = calc._schedule_wealth(p, p.age + 10, "mid", 4_000, 0.05, 2)
    assert got == pytest.approx(bal, rel=1e-9)


def test_whatif_endpoint_needs_sixty_and_bounds_inputs():
    s = REPO.create_session("demo")
    assert c.post(f"/sessions/{s.session_id}/whatif", json={}).status_code == 409
    s.person, s.answers_confirmed = person(), True
    REPO.save(s)
    r = c.post(f"/sessions/{s.session_id}/whatif", json={"extra": 5_000, "step_up": 0.1})
    assert r.status_code == 200
    j = r.json()
    assert j["calc_ids"] == ["WHATIF", "DELAY"] and j["wait"]["wait"] == 3 and j["sooner_years"] > 0
    assert "₹" in j["sixty"] and j["extra_max"] >= 20_000
    assert c.post(f"/sessions/{s.session_id}/whatif", json={"step_up": 0.5}).status_code in (400, 422)
    assert c.post(f"/sessions/{s.session_id}/whatif", json={"extra": -1}).status_code in (400, 422)
    assert c.post(f"/sessions/{s.session_id}/whatif", json={"delay": 11}).status_code in (400, 422)


# ---------------------------------------------------------------- goals

def test_goal_against_the_annuity_formula():
    p = person()
    g = calc.goal_plan(p, "education", 25_00_000, 15)
    future = 25_00_000 * 1.10 ** 15
    assert g["cost_then"] == pytest.approx(future)
    r = calc.eq(p) * calc.EQUITY["mid"] + (1 - calc.eq(p)) * calc.FIXED["mid"]
    rm = (1 + r) ** (1 / 12) - 1
    annuity = ((1 + rm) ** 180 - 1) / rm          # 15 years of month-end payments, monthly compounding
    assert g["monthly_mid"] == pytest.approx(future / annuity, rel=1e-9)
    assert g["monthly_low"] < g["monthly_mid"] < g["monthly_high"]


def test_goal_mix_gets_safer_as_the_goal_nears():
    p = person()
    assert [calc.goal_equity(p, y) for y in (1, 2, 3, 4, 5, 7, 8, 20)] == [0, 0, 0.2, 0.2, 0.4, 0.4, calc.eq(p), calc.eq(p)]
    assert calc.goal_plan(p, "car", 10_00_000, 2)["equity"] == 0


def test_every_goal_rate_has_a_rule():
    from hello60 import settings
    rules = settings.rules()
    for g in calc.GOALS.values():
        assert g["rule"] in rules


# ---------------------------------------------------------------- the conversation

def chat():
    sid = c.post("/sessions?event_id=demo").json()["session_id"]

    def go(**b):
        r = c.post(f"/sessions/{sid}/turn", json=b)
        assert r.status_code == 200, r.text
        return r.json()
    go(action="hello")
    go(action="hello_start")
    for x in ("31", "60k", "15k", "3 lakh", "60"):
        go(text=x)
    go(action="equity", value="not_sure")
    go(action="confirm")
    go(action="coach_no")
    return sid, go


def cards(out):
    return {m["card"]: m["data"] for m in out["messages"] if m["kind"] == "card"}


def test_goal_then_promise_then_letter(monkeypatch):
    monkeypatch.setattr(llm.settings, "GATEWAY_KEY", "")
    sid, go = chat()
    menu = [x["id"] for x in go(text="hi")["chips"]]
    assert {"whatif", "goal", "promise_start", "letter"} <= set(menu)
    assert go(action="goal")["stage"] == "goal_kind"
    assert go(action="goal_kind", value="education")["input"]["kind"] == "money"
    assert go(text="25 lakh")["stage"] == "goal_years"
    out = go(action="say", value="15")
    g = cards(out)["goal"]
    assert out["stage"] == "free" and g["years"] == 15 and g["rule"] == "R-EDU-INFLATION"
    assert any(b["id"] == "goal" for b in out["progress"]["new"])
    assert go(action="promise_start")["stage"] == "promise_size"
    first = go(action="promise_size", value="0.1")["chips"][0]
    assert first["label"] in [m[:3] for m in ics.MONTHS] and first["value"] in ics.MONTHS
    out = go(action="promise_month", value="April")
    pr = cards(out)["promise"]
    assert pr["pct"] == 10 and pr["month"] == "April" and out["stage"] == "free"
    assert "promise_start" not in [x["id"] for x in out["chips"]]
    r = c.get(f"/sessions/{sid}/promise.ics")
    assert r.status_code == 200 and "RRULE:FREQ=YEARLY" in r.text and "DTSTART;VALUE=DATE:" in r.text and "0401" in r.text
    out = go(action="letter")
    lt = cards(out)["letter"]
    assert lt["origin"] == "template" and "10% at every pay rise from April" in lt["text"]
    assert "child's education happened" in lt["text"]
    s = REPO.get(sid)
    md = brief.draft(s)["markdown"]
    assert "Promise to future me" in md and "Goal: Child's education" in md
    go(action="promise_off")
    assert c.get(f"/sessions/{sid}/promise.ics").status_code == 404


def test_goal_typed_answers_and_way_out():
    sid, go = chat()
    go(action="goal")
    assert go(text="a car")["stage"] == "goal_amt"
    assert go(text="no idea")["stage"] == "goal_amt"        # not an amount: asked again
    go(text="8 lakh")
    assert go(text="forty years")["stage"] == "goal_years"   # beyond the limit: asked again
    assert go(action="menu")["stage"] == "free"
    assert "goals" not in REPO.get(sid).plans


def test_promise_from_the_whatif_sheet_skips_the_size_question():
    _, go = chat()
    assert go(action="promise", value="0.5")["stage"] == "promise_size"     # not an offered size: asked properly
    go(action="menu")
    assert go(action="promise", value="0.15")["stage"] == "promise_month"


def test_promise_reminder_falls_next_year_when_the_month_has_passed():
    from datetime import UTC, datetime
    text = ics.promise_ics("x", "March", 10, now=datetime(2026, 12, 28, tzinfo=UTC))
    assert "DTSTART;VALUE=DATE:20270301" in text
    text = ics.promise_ics("x", "December", 10, now=datetime(2026, 11, 2, tzinfo=UTC))
    assert "DTSTART;VALUE=DATE:20261201" in text


# ---------------------------------------------------------------- the letter and its checks

def a_session():
    s = REPO.create_session("demo")
    s.person, s.answers_confirmed = person(), True
    return s


def test_letter_uses_the_model_only_when_every_check_passes(monkeypatch):
    s = a_session()
    checked = letter.checked_letter(s)
    polished = checked.replace("One ask:", "One small ask:")
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: polished)
    ok = [fi_evals.EvalResult("detect_hallucination", True), fi_evals.EvalResult("is_harmful_advice", True)]
    monkeypatch.setattr(fi_evals, "check_wording", lambda *a, **k: ok)
    out = letter.write(s)
    assert out["origin"] == "model" and out["text"] == polished
    bad = [fi_evals.EvalResult("detect_hallucination", False), ok[1]]
    monkeypatch.setattr(fi_evals, "check_wording", lambda *a, **k: bad)
    out = letter.write(s)
    assert out["origin"] == "template" and out["why"] == "Future AGI checks" and out["text"] == checked
    none = [fi_evals.EvalResult("detect_hallucination", None, status="no_keys"), ok[1]]
    monkeypatch.setattr(fi_evals, "check_wording", lambda *a, **k: none)
    assert letter.write(s)["why"] == "Future AGI checks unavailable"


def test_letter_with_a_new_number_never_reaches_future_agi(monkeypatch):
    s = a_session()
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: letter.checked_letter(s) + " You will earn 12% a year.")
    called = []
    monkeypatch.setattr(fi_evals, "check_wording", lambda *a, **k: called.append(1) or [])
    out = letter.write(s)
    assert out["origin"] == "template" and out["why"] == "our number and wording guard" and not called


def test_letter_counts_a_promise_and_never_names_a_product():
    s = a_session()
    plain = letter.checked_letter(s)
    s.plans = {"promise": {"step_up": 0.1, "month": "April"}}
    promised = letter.checked_letter(s)
    assert "promise" in promised and promised != plain
    for w in ("fund", "policy", "scheme", "guarantee", "will earn"):
        assert w not in promised.lower()


# ---------------------------------------------------------------- the Future AGI eval client

def test_verdicts_and_parsing():
    assert [fi_evals.verdict(x) for x in ("Passed", "Failed", True, 0.9, 0.1, "maybe")] == [True, False, True, True, False, None]
    body = {"result": [{"evaluations": [{"name": "pii", "output": "Passed", "reason": "none found"}]}]}
    assert fi_evals.parse(body) == (True, "none found")
    assert fi_evals.parse({"result": {"eval_status": "done", "result": [{"evaluations": [{"output": "Failed"}]}]}})[0] is False
    assert fi_evals.parse({}) == (None, "")


def test_run_sends_redacted_inputs_with_keys_and_logs(monkeypatch):
    monkeypatch.setenv("FI_API_KEY", "k" * 10)
    monkeypatch.setenv("FI_SECRET_KEY", "s" * 10)
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["key"], seen["body"] = str(req.url), req.headers["X-Api-Key"], req.content.decode()
        return httpx.Response(200, json={"result": [{"evaluations": [{"output": "Passed", "reason": "ok"}]}]})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    r = fi_evals.run("detect_hallucination", {"input": "mail me at a.b@example.com", "output": "x"}, "test",
                     client=client)
    assert r.passed is True and r.status == "ok" and seen["url"].endswith("/sdk/api/v1/new-eval/")
    assert seen["key"] == "k" * 10 and "a.b@example.com" not in seen["body"]
    assert fi_evals.summary()["evals"]["detect_hallucination"]["passed"] >= 1


def test_run_without_keys_or_with_errors_never_raises(monkeypatch):
    monkeypatch.delenv("FI_API_KEY", raising=False)
    assert fi_evals.run("pii", {"input": "x"}, "test").status == "no_keys"
    monkeypatch.setenv("FI_API_KEY", "k")
    monkeypatch.setenv("FI_SECRET_KEY", "s")
    bad = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(403)))
    assert fi_evals.run("pii", {"input": "x"}, "test", client=bad).status == "http_403"

    def boom(req):
        raise httpx.ReadTimeout("slow")
    slow = httpx.Client(transport=httpx.MockTransport(boom))
    assert fi_evals.run("pii", {"input": "x"}, "test", client=slow).status == "timeout"


def test_budget_caps_calls(monkeypatch):
    monkeypatch.setenv("FI_API_KEY", "k")
    monkeypatch.setenv("FI_SECRET_KEY", "s")
    monkeypatch.setattr(fi_evals, "PER_HOUR", 0)
    assert fi_evals.run("pii", {"input": "x"}, "test").status == "over_budget"


def test_inputs_follow_the_backend_registry(monkeypatch):
    reg = {"detect_hallucination": {"config": {"required_keys": ["context", "output"]}},
           "is_harmful_advice": {"config": {"required_keys": ["response"]}}}
    monkeypatch.setattr(fi_evals, "registry", lambda client=None: reg)
    assert fi_evals.map_inputs("detect_hallucination", {"input": "checked", "output": "worded"}) == \
        {"context": "checked", "output": "worded"}
    assert fi_evals.map_inputs("is_harmful_advice", {"input": "worded"}) == {"response": "worded"}
    assert fi_evals.map_inputs("pii", {"input": "x"}) == {"input": "x"}       # not listed: sent as given
