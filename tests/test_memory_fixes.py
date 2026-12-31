"""Pankaj's seven memory fixes (Dec 29). Each test failed before its fix.

1 ordinary questions never erase memory; a forget is asked first, naming what goes
2 the model sorts forget / change / recall (it picks the intent and the answers only); narrow rules when it's off
3 "by 10k" changes by 10k; an amount for one item never replaces home spend (this runs for everyone)
4 the shares answer is remembered too: six answers
5 "forget me" clears this chat's own answers, and says what is kept elsewhere
(6 and 7 are in memory-service/test)
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from evals.memory.fake import FakeBackend
from hello60 import limits, llm, memory
from hello60.app import app

c = TestClient(app)


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setitem(limits.RULES, "ip", (100_000, 60))
    monkeypatch.setattr(llm, "memory_intent", lambda text: None)      # model off unless a test turns it on


@pytest.fixture
def fake(monkeypatch):
    b = FakeBackend()
    monkeypatch.setattr(memory, "BACKEND", b)
    return b


class Chat:
    def __init__(self, same_phone: bool = False) -> None:
        if not same_phone:
            c.cookies.clear()             # a new chat is a new phone unless the test says otherwise
        self.sid = c.post("/sessions").json()["session_id"]
        self.last: dict = {}

    def __call__(self, text: str | None = None, **kw) -> dict:
        body = {"text": text} if text is not None else {}
        body.update(kw)
        r = c.post(f"/sessions/{self.sid}/turn", json=body)
        assert r.status_code == 200, r.text
        self.last = r.json()
        return self.last

    def tap(self, action: str, value: str | None = None) -> dict:
        return self(action=action, value=value)

    @property
    def said(self) -> str:
        return " | ".join(m.get("text") or "" for m in self.last["messages"])

    def card(self, name: str) -> dict | None:
        return next((m["data"] for m in self.last["messages"] if m["kind"] == "card" and m["card"] == name), None)

    def chips(self) -> list[str]:
        return [x["id"] for x in self.last["chips"]]

    def rows(self) -> dict[str, str]:
        return dict((self.card("readback") or {}).get("rows", []))


def answered(spend="60k", saved="5 lakh", equity="about_half", remember=True) -> Chat:
    ch = Chat()
    ch.tap("hello")
    ch.tap("hello_start")
    for v in ("31", spend, "20k", saved, "55"):
        ch(v)
    ch.tap("equity", equity)
    ch.tap("confirm")
    if remember and memory.BACKEND is not None:
        ch.tap("remember_yes")
    return ch


def kept(fake: FakeBackend) -> dict:
    assert len(fake.people) == 1
    return next(iter(fake.people.values()))


# ---------------------------------------------------------------- 1. questions never erase memory

QUESTIONS = ["If I stop saving, will my money last?", "what if I stop saving at 50?", "I will never stop saving",
             "I never saved much before, is it too late?", "how do I remove risk from my savings?",
             "can I delete my loan to cut expenses?", "should I clear my home loan or invest?",
             "forget about retirement, can I travel?", "don't keep me waiting"]


@pytest.mark.parametrize("q", QUESTIONS)
def test_an_ordinary_question_never_erases_memory(fake, q):
    ch = answered()
    before = json.dumps(kept(fake), sort_keys=True)
    ch(q)
    assert json.dumps(kept(fake), sort_keys=True) == before, q
    assert "forget_yes" not in ch.chips() and "Forget your" not in ch.said


def test_someone_never_remembered_gets_an_answer_not_nothing_to_forget(fake):
    ch = answered(remember=False)
    ch.tap("coach_no")
    ch("If I stop saving, will my money last?")
    assert "nothing to forget" not in ch.said


def test_a_forget_is_asked_first_naming_what_goes(fake):
    ch = answered()
    ch("forget my savings")
    assert "Forget your savings so far of ₹5,00,000?" in ch.said
    assert {"forget_yes", "forget_no"} <= set(ch.chips())
    assert "saved" in kept(fake), "nothing is erased before the yes"
    ch.tap("forget_no")
    assert "saved" in kept(fake) and "keep" in ch.said.lower()
    ch("forget my savings")
    ch.tap("forget_yes")
    assert "saved" not in kept(fake) and "forgotten your savings so far" in ch.said


def test_forget_me_is_asked_first_too(fake):
    ch = answered()
    ch("forget me")
    assert "Forget everything" in ch.said and fake.people
    ch("yes")
    assert not fake.people and "forgotten everything" in ch.said


def test_anything_but_yes_keeps_it_and_the_message_is_still_handled(fake):
    ch = answered()
    ch("forget my age")
    ch("what do you remember about me?")
    assert "age" in kept(fake) and "your age, 31" in ch.said


# ---------------------------------------------------------------- 2. the model sorts; rules are narrow when it's off

@pytest.fixture
def model_on(monkeypatch):
    """The model is on, but only memory_intent answers (stubbed per test); every other model job stays quiet."""
    from hello60 import settings
    monkeypatch.setattr(settings, "GATEWAY_KEY", "test-only")
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: None)

    def use(intents: dict):
        monkeypatch.setattr(llm, "memory_intent", lambda text: intents.get(text))
    return use


@pytest.mark.parametrize("text,field,row,value", [
    ("my corpus has grown to 21 lakh", "saved", "Saved so far", "₹21,00,000"),
    ("just had my birthday, 35 now", "age", "Your age", "35"),
    ("new spend: 68k", "spend", "You spend", "₹68,000 a month"),
    ("I was wrong about my savings, it's 25 lakh", "saved", "Saved so far", "₹25,00,000"),
    ("I'd rather stop at 58", "stop", "Work optional from", "58"),
])
def test_the_model_finds_a_change_and_the_rules_read_the_amount(fake, model_on, text, field, row, value):
    model_on({text: llm.MemoryIntent(intent="change", fields=[field])})
    ch = answered()
    ch(text)
    assert ch.last["stage"] == "readback" and ch.rows()[row] == value


def test_a_change_with_no_amount_the_rules_can_read_is_ignored(fake, model_on):
    model_on({"my spend changed": llm.MemoryIntent(intent="change", fields=["spend"])})
    ch = answered()
    ch("my spend changed")
    assert ch.last["stage"] != "readback"


@pytest.mark.parametrize("text", ["take my savings off your records", "drop my savings from memory"])
def test_the_model_finds_a_forget_and_it_is_still_asked_first(fake, model_on, text):
    model_on({text: llm.MemoryIntent(intent="forget", fields=["saved"])})
    ch = answered()
    ch(text)
    assert "Forget your savings so far of ₹5,00,000?" in ch.said and "saved" in kept(fake)


@pytest.mark.parametrize("text", ["delete my record", "I want to be forgotten", "sab bhool jao"])
def test_the_model_finds_forget_me(fake, model_on, text):
    model_on({text: llm.MemoryIntent(intent="forget", all=True)})
    ch = answered()
    ch(text)
    assert "Forget everything" in ch.said


@pytest.mark.parametrize("text", ["do you still have my numbers?", "what have you got on me?"])
def test_the_model_finds_a_recall_question(fake, model_on, text):
    model_on({text: llm.MemoryIntent(intent="recall")})
    ch = answered()
    ch(text)
    assert "Here's what I remember" in ch.said


def test_forget_two_answers_names_both(fake):
    ch = answered()
    ch("forget my savings and my age")
    assert "your savings so far of ₹5,00,000 and your age, 31" in ch.said
    ch.tap("forget_yes")
    assert "saved" not in kept(fake) and "age" not in kept(fake)
    assert "savings so far and your age" in ch.said


def test_with_the_model_off_only_an_explicit_request_forgets(fake):
    ch = answered()
    ch("take my savings off your records")         # the model would catch this; the narrow rules don't
    assert "Forget your" not in ch.said


def test_memory_intent_reads_only_what_the_schema_allows(monkeypatch):
    monkeypatch.undo()
    calls = iter(['{"intent": "forget", "fields": ["saved", "email"], "all": false, "confidence": 0.9}',
                  '{"intent": "steal", "fields": [], "all": false, "confidence": 0.9}',
                  '{"intent": "change", "fields": ["spend"], "all": false, "confidence": 0.4}'])
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: next(calls))
    first = llm.memory_intent("drop my savings")
    assert first is not None and first.intent == "forget" and first.fields == ["saved"]
    assert llm.memory_intent("x") is None
    assert llm.memory_intent("y") is None, "unsure answers are not used"


# ---------------------------------------------------------------- 3. "by" and items (memory off: this is for everyone)

@pytest.mark.parametrize("text,row,value,was", [
    ("my expenses went up by 10k", "You spend", "₹70,000 a month", "₹60,000 a month"),
    ("my savings dropped by 2 lakh", "Saved so far", "₹3,00,000", "₹5,00,000"),
    ("I cut my expenses by 5k", "You spend", "₹55,000 a month", "₹60,000 a month"),
    ("I raised my SIP by 5k", "You save", "₹25,000 a month", "₹20,000 a month"),
    # Pankaj, Dec 29: when they say both how much and what it is now, the new amount they state wins.
    ("my expenses went up by 10k to 70k", "You spend", "₹70,000 a month", "₹60,000 a month"),
    ("my expenses went up to 70k by 10k", "You spend", "₹70,000 a month", "₹60,000 a month"),
    ("my expenses went up by 15k to 70k", "You spend", "₹70,000 a month", "₹60,000 a month"),
    ("my savings dropped by 2 lakh to 3 lakh", "Saved so far", "₹3,00,000", "₹5,00,000"),
    ("I raised my SIP by 5k to 25k", "You save", "₹25,000 a month", "₹20,000 a month"),
    ("my expenses went up by 10k due to rent", "You spend", "₹70,000 a month", "₹60,000 a month"),
])
def test_by_changes_by_that_much_and_shows_old_and_new(monkeypatch, text, row, value, was):
    monkeypatch.setattr(memory, "BACKEND", None)
    ch = answered()
    ch.tap("coach_no")
    ch(text)
    assert ch.last["stage"] == "readback", ch.said
    assert ch.rows()[row] == value
    assert ch.card("readback")["was"][row] == was


def test_an_amount_for_one_item_never_replaces_home_spend(monkeypatch):
    monkeypatch.setattr(memory, "BACKEND", None)
    ch = answered()
    ch.tap("coach_no")
    ch("I now spend 5k on petrol")
    assert ch.last["stage"] != "readback" and "one part" in ch.said


# ---------------------------------------------------------------- 4. six answers

def test_the_shares_answer_comes_back(fake):
    ch = answered(equity="about_half")
    code = ch.card("memory_code")["code"]
    assert kept(fake)["equity"] == {"value": "about_half"}
    b = Chat()
    b.tap("hello")
    b.tap("memory_code", code)
    assert b.rows()["In shares or equity funds"] == "About half"


def test_freedom_age_is_the_same_when_they_come_back(fake):
    ch = Chat()
    ch.tap("hello")
    ch.tap("hello_start")
    for v in ("31", "60k", "20k", "5 lakh", "55"):
        ch(v)
    ch.tap("equity", "about_half")
    ch.tap("confirm")
    before = ch.card("sixty")["sx"]["freedom_earliest"]
    assert "six answers" in ch.said
    ch.tap("remember_yes")
    code = ch.card("memory_code")["code"]
    b = Chat()
    b.tap("hello")
    b.tap("memory_code", code)
    b.tap("confirm")
    assert b.card("sixty")["sx"]["freedom_earliest"] == before


# ---------------------------------------------------------------- 5. forget me clears this chat's answers

def test_forget_me_clears_this_chats_answers(fake):
    ch = answered()
    ch("forget me")
    ch.tap("forget_yes")
    data = c.get(f"/sessions/{ch.sid}/export").json()
    text = json.dumps(data)
    assert data["answers"] in ({}, None), data["answers"]
    assert "60k" not in text and "5 lakh" not in text and "60000" not in text
    assert ch.last["stage"] == "intro"


def test_forget_me_says_what_stays_with_the_host_after_a_booking(fake):
    from hello60.store import REPO
    ch = answered()
    sess = REPO.get(ch.sid)
    sess.booking = {"slot": "2027-01-06T15:00:00+05:30", "mode": "call"}
    REPO.save(sess)
    ch("forget me")
    ch.tap("forget_yes")
    assert "stays with Neha" in ch.said and not fake.people
    assert REPO.get(ch.sid).person is not None, "the host's brief still has what they shared for the meeting"
