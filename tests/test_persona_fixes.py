"""Pankaj's persona test (Jan 1, 60 Hinglish questions on live 0.15.0). Each test uses the exact sentences from his
file and failed before its fix.

1 pay, or a budget for an event, never changes spend, save or savings
2 typing at "Is that you?" (yes, haan, forget me, anything else), and forget during the five questions
3 "What do you remember about me?" names children and city (Pankaj's recall_sentence patch)
4 eight forgets at once: nobody is told memory is down
5 the shares question: a question is not an answer, and "none" is
"""
from __future__ import annotations

import pytest

from evals.memory.fake import FakeBackend
from hello60 import limits, llm, memory, settings
from tests.test_memory_fixes import Chat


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

PERSONA_ANSWERS = ("45", "1.5 lakh", "50k", "37 lakh", "60")


def answered(remember=True, equity="most") -> Chat:
    ch = Chat()
    ch.tap("hello")
    ch.tap("hello_start")
    for v in PERSONA_ANSWERS:
        ch(v)
    ch.tap("equity", equity)
    ch.tap("confirm")
    if remember:
        ch.tap("remember_yes")
    return ch


@pytest.fixture
def model_says(monkeypatch):
    """The model is on and sorts each sentence as it did live; every other model job stays quiet."""
    monkeypatch.setattr(settings, "GATEWAY_KEY", "test-only")
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: None)

    def use(intents: dict):
        monkeypatch.setattr(llm, "memory_intent", lambda text: intents.get(text))
    return use


# ---------------------------------------------------------------- 1. pay and event budgets

ONE = [("beti ki shaadi ka budget 25 nahi, 35 lakh rakho", "spend"),
       ("meri salary 2.4 nahi, 2.8 lakh hai", "save"),
       ("maine job switch kiya, ab in-hand 1.2 lakh hai", "spend")]


@pytest.mark.parametrize("text,wrong", ONE)
def test_pankaj_1_pay_or_an_event_budget_never_changes_a_money_answer(fake, model_says, text, wrong):
    model_says({text: llm.MemoryIntent(intent="change", fields=[wrong])})
    ch = answered()
    ch.tap("coach_no")
    ch(text)
    assert ch.last["stage"] != "readback", ch.said
    person = next(iter(fake.people.values()))
    assert person["spend"]["value"] == 150000 and person["save"]["value"] == 50000


@pytest.mark.parametrize("text", ["meri salary 2.4 nahi, 2.8 lakh hai", "maine job switch kiya, ab in-hand 1.2 lakh hai",
                                  "my salary is now 2.8 lakh"])
def test_pankaj_1_pay_is_said_back_and_asks_what_they_save_now(fake, model_says, text):
    model_says({text: llm.MemoryIntent(intent="change", fields=["save"])})
    ch = answered()
    ch.tap("coach_no")
    ch(text)
    assert "pay" in ch.said and "how much do you save" in ch.said.lower()


@pytest.mark.parametrize("text", ["beti ki shaadi ka budget 25 nahi, 35 lakh rakho", "meri salary 2.4 nahi, 2.8 lakh hai",
                                  "maine job switch kiya, ab in-hand 1.2 lakh hai"])
def test_pankaj_1_with_the_model_off_too(fake, text):
    ch = answered()
    ch.tap("coach_no")
    ch(text)
    assert ch.last["stage"] != "readback"


def test_pankaj_1_a_real_spend_change_still_works(fake, model_says):
    model_says({"actually we spend 1.8 lakh now": llm.MemoryIntent(intent="change", fields=["spend"])})
    ch = answered()
    ch.tap("coach_no")
    ch("actually we spend 1.8 lakh now")
    assert ch.last["stage"] == "readback" and ch.rows()["You spend"] == "₹1,80,000 a month"


# ---------------------------------------------------------------- 2. typing at "Is that you?"

def _back_on_the_same_phone() -> Chat:
    ch = answered()
    ch.tap("device_keep_yes")
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" in back.said
    return back


@pytest.mark.parametrize("word", ["yes", "haan main hi hoon"])
def test_pankaj_2_a_typed_yes_is_the_yes_button(fake, word):
    back = _back_on_the_same_phone()
    back(word)
    assert back.card("readback") is not None and back.card("readback").get("remembered")


def test_pankaj_2_forget_me_at_is_that_you_asks_first_then_forgets(fake):
    back = _back_on_the_same_phone()
    back("forget me")
    assert "nothing to forget" not in back.said and "Is that you?" in back.said
    back.tap("device_yes")
    assert "Forget everything" in back.said
    back.tap("forget_yes")
    assert "forgotten everything" in back.said and fake.people == {}


def test_pankaj_2_any_other_first_message_keeps_asking(fake):
    back = _back_on_the_same_phone()
    back("pichli baar ki baat yaad hai?")
    assert "Is that you?" in back.said and "How old are you?" not in back.said
    assert back.chips()[:2] == ["device_yes", "device_no"]


def test_pankaj_2_forget_during_the_five_questions(fake):
    ch = answered()
    code = ch.card("memory_code")["code"]
    new = Chat()
    new.tap("hello")
    new.tap("hello_start")
    new("Mera sab data mita do, forget me please")
    assert "Just your age" not in new.said
    assert "return code" in new.said          # nothing here; the way to forget a kept record is named
    assert code


# ---------------------------------------------------------------- 3. what do you remember

@pytest.mark.xfail(strict=True, reason="waits for Pankaj's recall_sentence.patch, not applied yet")
def test_pankaj_3_what_do_you_remember_names_children_and_city(fake):
    ch = answered()
    ch.tap("coach_no")
    ch("My daughter is 5")
    ch("I moved to Pune")
    ch("What do you remember about me?")
    said = ch.said
    assert "Nothing else" not in said
    assert "1 child" in said and "Pune" in said


# ---------------------------------------------------------------- 5. the shares question

def _at_equity() -> Chat:
    ch = Chat()
    ch.tap("hello")
    ch.tap("hello_start")
    for v in ("33", "40k", "5k", "5.5 lakh", "60"):
        ch(v)
    assert ch.last["stage"] == "equity"
    return ch


def test_pankaj_5_a_question_at_the_shares_step_is_not_an_answer(fake):
    ch = _at_equity()
    ch("Beti 5 saal ki hai. Uski padhai aur shaadi ke liye kitna save karun monthly?")
    assert ch.last["stage"] == "equity" and ch.card("readback") is None


@pytest.mark.parametrize("word", ["none", "zero", "nothing", "no MF yet", "kuch nahi"])
def test_pankaj_5_no_shares_can_be_typed(fake, word):
    ch = _at_equity()
    ch(word)
    rows = ch.rows()
    assert ch.last["stage"] == "readback" and rows["In shares or equity funds"] == "Hardly any", (word, ch.said)
