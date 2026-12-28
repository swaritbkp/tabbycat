"""Pankaj's Dec 28 list: each fix, pinned so it can't come back."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from hello60 import calc, llm, settings, topics
from hello60.agent import nlu
from hello60.app import app

client = TestClient(app)


def person(**kw):
    base = {"age": 34, "monthly_spend": 60000, "monthly_saving": 22000, "savings_so_far": 500000, "stop_age": 55}
    base.update(kw)
    return calc.Person(**base)


def test_answers_with_personal_numbers_are_never_reworded(monkeypatch):
    """FIX_LOG #1: the model said "you're 55 now" and "stop saving". Numbers now go out as the calculator wrote them."""
    calls = []
    monkeypatch.setattr(topics, "word_answer", lambda t: calls.append(t) or "You're 55 now, stop saving.")
    out = topics.answer("s", "When can I stop working?", person(), topic_hint="when_stop")
    assert calls == [] and out.reworded is False
    assert "stop working" in out.yours.text and "Your goal was to stop at 55" in out.yours.text
    assert "55 now" not in out.yours.text


def test_expenses_question_gets_the_inflation_answer(monkeypatch):
    monkeypatch.setattr(llm, "GATEWAY_KEY", "", raising=False)
    for q in ("What will my 60k expenses become when I stop working?", "how much will my spending be at 60?"):
        assert topics.classify(q, None) == ("inflation", "rule")


@pytest.mark.parametrize(("said", "rupees"), [("2 lakh 50 thousand", 250000), ("1 crore 20 lakh", 12000000),
                                              ("2 lakh and 50 thousand", 250000), ("45k", 45000)])
def test_compound_amounts(said, rupees):
    assert nlu.rupees(nlu.read_money(said)) == rupees


@pytest.mark.parametrize("said", ["CTC 18 lakh", "my salary is 18 lakh", "80k in hand"])
def test_pay_is_never_read_as_an_age(said):
    assert nlu.read_age(said) is None


def _go(sid, **body):
    r = client.post(f"/sessions/{sid}/turn", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _said(out):
    return " ".join(m.get("text") or "" for m in out["messages"])


def test_pay_at_the_age_and_saved_questions_is_caught():
    sid = client.post("/sessions?event_id=demo").json()["session_id"]
    _go(sid, action="hello"); _go(sid, action="hello_start")
    out = _go(sid, text="CTC 18 lakh")
    assert out["stage"] == "age" and "your pay" in _said(out)
    _go(sid, text="34"); _go(sid, text="60k a month"); _go(sid, text="22k")
    out = _go(sid, text="80k in hand")
    assert out["stage"] == "saved" and "sounds like your income" in _said(out)


def test_a_death_gets_a_kind_word_once_and_the_turn_goes_on():
    sid = client.post("/sessions?event_id=demo").json()["session_id"]
    _go(sid, action="hello"); _go(sid, action="hello_start")
    out = _go(sid, text="I'm 34, my father passed away last year")
    assert "sorry for your loss" in _said(out) and out["stage"] == "spend"
    out = _go(sid, text="since he died we spend 60k a month")
    assert "sorry for your loss" not in _said(out)


def test_deeper_look_is_off_for_distributors_and_rms(monkeypatch):
    for pid in ("mutual_fund_distributor", "bank_rm"):
        monkeypatch.setenv("HELLO60_PROFILE", pid)
        assert settings.deeper_look() is False
    monkeypatch.setenv("HELLO60_PROFILE", "sebi_ria")
    assert settings.deeper_look() is True


def _to_check(sid):
    _go(sid, action="hello"); _go(sid, action="hello_start")
    for x in ("34", "60k a month", "22k", "5 lakh", "55"):
        _go(sid, text=x)
    _go(sid, action="equity", value="not_sure"); _go(sid, action="confirm"); out = _go(sid, action="coach_no")
    return out


def test_distributor_menu_has_no_deeper_look_and_progress_can_reach_full(monkeypatch):
    monkeypatch.setenv("HELLO60_PROFILE", "mutual_fund_distributor")
    sid = client.post("/sessions?event_id=demo").json()["session_id"]
    out = _to_check(sid)
    assert not any(c["id"] == "deep" for c in out["chips"])
    assert not any(s["id"] in ("risk", "holdings") for s in out["progress"]["steps"])
    assert client.post(f"/sessions/{sid}/statement", files={"file": ("a.pdf", b"%PDF")}).status_code == 403


def test_emis_ask_when_they_end_and_say_the_assumption(monkeypatch):
    monkeypatch.setenv("HELLO60_PROFILE", "mutual_fund_distributor")
    sid = client.post("/sessions?event_id=demo").json()["session_id"]
    _to_check(sid)
    out = _go(sid, action="check")
    _go(sid, text="2 lakh")
    out = _go(sid, text="18k")
    assert "When do those EMIs end" in _said(out)
    out = _go(sid, action="mc", value="before")
    assert "take-home" in _said(out)
    out = _go(sid, action="mc_done")
    assert "ending before you stop at 55" in _said(out)


def test_no_emis_skips_the_end_question(monkeypatch):
    monkeypatch.setenv("HELLO60_PROFILE", "mutual_fund_distributor")
    sid = client.post("/sessions?event_id=demo").json()["session_id"]
    _to_check(sid)
    _go(sid, action="check"); _go(sid, text="2 lakh")
    out = _go(sid, action="mc", value="0")
    assert "take-home" in _said(out) and "EMIs end" not in _said(out)


def test_emis_running_after_the_stop_age_raise_what_is_needed():
    before = calc.corpus_needed(person(emis=15000), 55, "mid")
    after = calc.corpus_needed(person(emis=15000, emi_end_age=65), 55, "mid")
    assert after > before
