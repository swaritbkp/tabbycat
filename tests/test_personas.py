"""Every persona's displayed outputs match the calculators, and the edge personas show the behaviour they exist for."""
import json
from pathlib import Path

import pytest

from hello60 import calc, coach
from hello60.money import words_inr
from hello60.store import Session

PEOPLE = json.loads((Path(__file__).parent.parent / "demo/personas.json").read_text())["attendees"]


def build(x):
    p = calc.Person(age=x["age"], monthly_spend=x["monthly_spend"], monthly_saving=x["monthly_saving"],
                    savings_so_far=x["savings_so_far"], stop_age=x["stop_age"],
                    equity_share=calc.equity_share_from_chip(x["equity_chip"]), city_tier=calc.city_tier(x["city"]))
    for k, v in (x.get("second_look") or {}).items():
        setattr(p, k, v)
    return p


@pytest.mark.parametrize("x", PEOPLE, ids=[x["id"] for x in PEOPLE])
def test_outputs_match_code(x):
    p = build(x)
    a, g = calc.sixty(p), calc.gap_to_goal(p)
    assert x["outputs"]["sixty_a"] == f"{words_inr(a['low'])} to {words_inr(a['high'])}"
    assert x["outputs"]["extra_monthly"] == words_inr(g["extra_monthly"])


def signals(pid):
    x = next(y for y in PEOPLE if y["id"] == pid)
    s = Session("ses_t", "t", person=build(x), answers_confirmed=True)
    if x.get("second_look"):
        s.second_look = [{"list": "keep", "text": "x", "cites": []}]
    return coach.signals(s), s


@pytest.mark.parametrize("pid,signal,first_q", [
    ("aman", "zero_savings", "Q-START"),
    ("vikas", "negative_surplus", "Q-SURPLUS"),
    ("rajesh", "age_55_plus", "Q-AFTER-SALARY"),   # after his cover question
    ("kavita", "single_parent", "Q-CASH-SHORT"),
    ("imran", "nri_returned", "Q-GOAL-MEANING"),
    ("dev", "variable_income", "Q-CASH-SHORT"),
    ("suresh", "emi_heavy", "Q-EMI-LOAD"),
    ("ananya", "already_free", "Q-ALREADY-FREE"),
    ("tanvi", "variable_income", "Q-CASH-SHORT"),
])
def test_edge_personas_trigger_their_signal_and_first_question(pid, signal, first_q):
    sig, s = signals(pid)
    assert signal in sig
    asked = []
    for _ in range(coach.knowledge()["coach_max_turns"]):
        q = coach.next_question(s)
        if q["done"]:
            break
        asked.append(q["question_id"])
        coach.record(s, q["question_id"], "an answer", False)
    assert first_q in asked, asked
