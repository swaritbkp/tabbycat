"""The held-out questions' first run (Dec 28, 83 of 90): each fault, pinned with wordings that were not in the 90."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from hello60 import topics
from hello60.agent import nlu
from hello60.app import app

client = TestClient(app)


@pytest.mark.parametrize(("said", "rupees"), [
    ("pachpan hazaar", 55_000), ("paune do lakh", 175_000), ("paune teen lakh", 275_000), ("sava do lakh", 225_000),
    ("sadhe teen lakh", 350_000), ("pauna lakh", 75_000), ("dhai lakh", 250_000), ("dedh crore", 15_000_000),
    ("chalis hazar", 40_000), ("pachhattar hazaar", 75_000), ("do lakh", 200_000), ("half a lakh", 50_000),
    ("one and a half lakh", 150_000), ("two lakh fifty thousand", 250_000), ("sixty-five thousand", 65_000),
])
def test_spoken_numbers(said, rupees):
    r = nlu.read_money(said)
    assert r and r.sure and nlu.rupees(r) == rupees


@pytest.mark.parametrize(("said", "rupees"), [
    ("7 lakh in PF and 3 lakh in FD", 1_000_000), ("10k SIP plus 5k RD", 15_000), ("4L epf, and 60k in bank", 460_000),
    ("2 lakh + 1.5 lakh + 50k", 400_000), ("12 lakh PF aur 8 lakh mutual funds", 2_000_000),
    ("1 lakh 20 thousand and 30 thousand", 150_000), ("5 lakh FD and 2,50,000 in the bank", 750_000),
    ("10 lakh in all, 7 lakh PF and 3 lakh FD", 1_000_000), ("60k including 18k EMI", 60_000),
    ("2 kids, we spend 40k", 40_000), ("in 2019 I had 5 lakh", 500_000), ("12,50,000", 1_250_000),
])
def test_several_amounts_are_added_once(said, rupees):
    r = nlu.read_money(said)
    assert r and not r.unclear and nlu.rupees(r) == rupees


@pytest.mark.parametrize("said", [
    "5 lakh or 7 lakh", "it went from 40k to 60k", "10k a month and 1 lakh a year", "earlier 40k but now 55k",
    "I spend 60k and save 20k", "7 lakh PF 3 lakh FD", "40k, not 50k",
])
def test_amounts_that_could_mean_two_things_are_asked_about(said):
    assert nlu.read_money(said).unclear


@pytest.mark.parametrize(("said", "rupees"), [
    ("between 15 and 18 thousand", 16_500), ("between 40k and 50k", 45_000), ("20k to 30k", 25_000),
    ("20-25k", 22_500), ("1.5 to 2 lakh", 175_000), ("15000 to 18000", 16_500), ("80 thousand to 1 lakh", 90_000),
])
def test_ranges_take_the_middle_and_say_so(said, rupees):
    r = nlu.read_money(said)
    assert r.range and nlu.rupees(r) == rupees


@pytest.mark.parametrize("q", [
    "Suppose I never invest another rupee, is 18 lakh enough?", "what if I stop investing today",
    "suppose I don't save anything more, will it last?", "if I never put in more money, is that enough",
])
def test_never_saving_again_is_not_saving_more(q):
    assert nlu.read_whatif(q) is None
    assert topics.classify(q, None) == ("savings_alone", "rule")


@pytest.mark.parametrize(("q", "want"), [
    ("what if I increase my SIP to 30k", {"save_total": 30_000}), ("what if I raise my SIP by 5k", {"extra": 5_000}),
    ("what if I stop working at 50 and save 10k more", {"stop_age": 50, "extra": 10_000}),
    ("suppose I add another 8k a month", {"extra": 8_000}), ("what if I increase my SIP by 10% every year", {"step_up": 0.1}),
    ("suppose 18 lakh is more than enough", {}), ("what if I save an extra 5k", {"extra": 5_000}),
])
def test_whatif_amounts(q, want):
    assert nlu.read_whatif(q) == want


@pytest.mark.parametrize("q", ["At what age can I retire?", "What age will I retire?", "how soon can I stop working",
                               "when can I retire?", "at which age could we retire"])
def test_retire_age_questions_get_the_stop_age_answer(q):
    assert topics.classify(q, None) == ("when_stop", "rule")


@pytest.mark.parametrize("q", ["should I stop my SIP if the market falls?", "at what age can I buy an annuity to retire?",
                               "when should I stop my term plan?"])
def test_rules_do_not_grab_questions_for_the_host(q):
    assert topics.classify(q, None)[1] != "rule"


def _go(sid, **body):
    r = client.post(f"/sessions/{sid}/turn", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _said(out):
    return " ".join(m.get("text") or "" for m in out["messages"] if m["kind"] != "me")


def _talk(*lines):
    sid = client.post("/sessions?event_id=demo").json()["session_id"]
    _go(sid, text="let's start")
    out = {}
    for line in lines:
        out = _go(sid, text=line)
    return sid, out


UPTO_FREE = ("34", "60k", "22k", "18 lakh", "55", "about half", "that's right", "not now")


def test_the_sum_is_shown():
    _, out = _talk("34", "60k", "22k", "7 lakh in PF and 3 lakh in FD")
    assert "₹7,00,000 + ₹3,00,000" in _said(out) and "₹10,00,000" in _said(out)


def test_an_unclear_amount_is_asked_again():
    _, out = _talk("34", "60k", "22k", "5 lakh or 7 lakh")
    assert out["stage"] == "saved" and "one total" in _said(out)


def test_a_huge_whatif_is_asked_about_not_guessed():
    sid, _ = _talk(*UPTO_FREE)
    out = _said(_go(sid, text="what if I invest 5 lakh more?"))
    assert "every month" in out and "at sixty you'd have" not in out
    assert "at sixty you'd have" in _said(_go(sid, text="what if I invest 5 lakh more a month?"))


def test_raising_a_sip_to_an_amount_counts_only_the_difference():
    sid, _ = _talk(*UPTO_FREE)
    assert "₹8,000 more a month" in _said(_go(sid, text="what if I increase my SIP to 30k"))
    assert "already save" in _said(_go(sid, text="what if I increase my SIP to 10k"))


def test_never_investing_again_answers_from_their_savings():
    sid, _ = _talk(*UPTO_FREE)
    out = _said(_go(sid, text="Suppose I never invest another rupee, is 18 lakh enough?"))
    assert "With no new saving, the ₹18 lakh you have" in out and "more a month" not in out.split("With no new")[0]


def test_cash_above_total_savings_is_questioned_once_then_taken():
    sid, _ = _talk(*UPTO_FREE)
    _go(sid, action="check")
    out = _go(sid, text="30 lakh")
    assert "₹18,00,000" in _said(out) and "₹30,00,000" in _said(out) and "EMIs" not in _said(out)
    assert "EMIs" in _said(_go(sid, text="30 lakh"))


def test_a_small_bank_balance_with_zero_savings_is_fine():
    sid, _ = _talk("23", "18k", "2k", "0", "60", "hardly any", "that's right", "not now")
    _go(sid, action="check")
    assert "EMIs" in _said(_go(sid, text="15k"))


def test_thats_enough_can_be_typed():
    sid, _ = _talk(*UPTO_FREE)
    _go(sid, action="check"); _go(sid, text="4 lakh"); _go(sid, text="0")
    out = _go(sid, text="that's enough")
    assert out["stage"] == "free" and any(m.get("card") == "check" for m in out["messages"])
