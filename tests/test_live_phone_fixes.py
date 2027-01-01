"""Pankaj's live phone test (Dec 29). Each test failed before its fix.

1 the calendar files never carry the session id (it opens the chat's answers and its delete)
2 a return code never reaches the AI model; a code typed in a running chat gets a clear reply
3 "Delete my answers" erases Omega Memory too, and says so honestly when it can't
4 goal years take single digits: 2, 5, "like 8", "5 years"
5 "after 75" is said once and honestly, never "between after 75 and after 75"
6 a booking never promises an email that isn't sent
"""
from __future__ import annotations

import re
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

from evals.memory.fake import FakeBackend
from hello60 import app as app_mod
from hello60 import calc, ics, limits, llm, memory, settings, topics
from hello60.agent import nlu
from hello60.app import app
from hello60.store import REPO

c = TestClient(app)
CODE = "ABCDE-FGHJK-MNPQR-STUVW"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setitem(limits.RULES, "ip", (100_000, 60))
    monkeypatch.setattr(llm, "memory_intent", lambda text: None)


@pytest.fixture
def fake(monkeypatch):
    b = FakeBackend()
    monkeypatch.setattr(memory, "BACKEND", b)
    return b


class DownBackend:
    def call(self, path: str, body: dict) -> tuple[int, dict]:
        raise memory.MemoryDown("unreachable")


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

    def tap(self, action: str, value: str | None = None, **kw) -> dict:
        return self(action=action, value=value, **kw)

    @property
    def said(self) -> str:
        return " | ".join(m.get("text") or "" for m in self.last["messages"])

    @property
    def stage(self) -> str:
        return self.last["stage"]

    def card(self, name: str) -> dict | None:
        return next((m["data"] for m in self.last["messages"] if m["kind"] == "card" and m["card"] == name), None)


def answered(age="31", spend="60k", save="20k", saved="5 lakh", stop="55") -> Chat:
    ch = Chat()
    ch.tap("hello")
    ch.tap("hello_start")
    for v in (age, spend, save, saved, stop):
        ch(v)
    ch.tap("equity", "about_half")
    ch.tap("confirm")
    return ch


def booked() -> Chat:
    ch = answered()
    ch.tap("coach_no")
    ch.tap("book")
    slot = ch.card("slots")["slots"][0]
    ch.tap("slot", slot)
    ch.tap("mode", "call")
    ch.tap("contact", contact={"name": "Test Person", "email": "test.person@example.com", "consent": True})
    assert ch.card("booked")
    return ch


def _secret(sid: str) -> str:
    return sid.split("_", 1)[1]


# ---------------------------------------------------------------- 1. calendar files never carry the session id

def test_no_calendar_file_carries_the_session_id():
    ch = booked()
    ch.tap("promise_start")
    ch.tap("promise_size", "0.1")
    ch.tap("promise_month", "April")
    files = [c.get(f"/sessions/{ch.sid}/{name}").text for name in ("booking.ics", "promise.ics", "checkup.ics")]
    assert all("BEGIN:VCALENDAR" in f for f in files)
    for f in files:
        assert ch.sid not in f and _secret(ch.sid) not in f


def test_the_email_attachment_never_carries_the_session_id():
    ch = booked()
    s = REPO.get(ch.sid)
    cal = app_mod._booking_ics(ch.sid, s.booking)        # what both send paths attach
    assert "BEGIN:VEVENT" in cal and _secret(ch.sid) not in cal


def test_each_calendar_event_keeps_one_uid_so_updates_still_work():
    ch = booked()
    uid = lambda text: re.search(r"^UID:(.+)$", text, re.MULTILINE).group(1).strip()
    a, b = (uid(c.get(f"/sessions/{ch.sid}/booking.ics").text) for _ in range(2))
    assert a == b
    other = booked()
    assert uid(c.get(f"/sessions/{other.sid}/booking.ics").text) != a
    kinds = {uid(ics.meeting_ics("s_x", calc_now(), 30, "Host", "call")),
             uid(ics.checkup_ics("s_x", calc_now(), "demo")),
             uid(ics.promise_ics("s_x", "April", 10))}
    assert len(kinds) == 3                                # three events, three ids


def calc_now():
    from datetime import UTC, datetime
    return datetime(2027, 1, 20, 10, 0, tzinfo=UTC)


# ---------------------------------------------------------------- 2. return codes never reach the model

def test_a_code_typed_in_a_running_chat_is_never_a_yes(fake):
    ch = answered()
    assert ch.stage == "coach_offer"
    ch(CODE)
    assert "open a new chat" in ch.said.lower() and ch.stage == "coach_offer"
    assert "What would stopping work" not in ch.said      # the coaching questions did not start


def test_a_code_inside_a_sentence_is_caught_too(fake):
    ch = answered()
    ch.tap("coach_no")
    ch(f"here is my code {CODE.lower()}")
    assert "open a new chat" in ch.said.lower() and ch.stage == "free"


def test_a_code_is_never_sent_to_the_memory_model(fake, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(settings, "GATEWAY_KEY", "test-only")
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: None)
    monkeypatch.setattr(llm, "memory_intent", lambda text: seen.append(text))
    ch = answered()
    ch.tap("coach_no")
    ch(f"my code is {CODE}")
    assert not any("ABCDE" in t.upper() for t in seen)


def test_the_model_call_itself_scrubs_codes(monkeypatch):
    sent: list[str] = []

    class R:
        status_code = 200
        headers: ClassVar[dict] = {}

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

    def post(model, system, user, max_tokens, schema=None):
        sent.append(user)
        return R()
    monkeypatch.setattr(settings, "GATEWAY_KEY", "test-only")
    monkeypatch.setattr(llm, "_post", post)
    llm._chat("system", f"please read {CODE} and also {CODE.lower().replace('-', ' ')}")
    assert sent and "ABCDE" not in sent[0].upper() and "[return code]" in sent[0]


# ---------------------------------------------------------------- 3. delete erases the memory too

def test_delete_my_answers_erases_the_memory_too(fake):
    ch = answered()
    ch.tap("remember_yes")
    code = ch.card("memory_code")["code"]
    assert fake.people
    r = c.delete(f"/sessions/{ch.sid}")
    assert r.status_code == 200 and r.json()["deleted"] is True
    assert fake.people == {}
    back = Chat()
    back.tap("hello")
    back(code)
    assert "didn't match" in back.said                   # the code opens nothing now


def test_delete_with_the_memory_service_down_is_honest_and_can_be_retried(fake, monkeypatch):
    ch = answered()
    ch.tap("remember_yes")
    monkeypatch.setattr(memory, "BACKEND", DownBackend())
    r = c.delete(f"/sessions/{ch.sid}")
    assert r.status_code == 503 and "try again" in r.json()["detail"].lower()
    assert "deleted" not in r.json() or r.json().get("deleted") is not True
    assert REPO.get(ch.sid)                              # nothing half-done: the retry can still erase both
    monkeypatch.setattr(memory, "BACKEND", fake)
    assert c.delete(f"/sessions/{ch.sid}").status_code == 200 and fake.people == {}


def test_delete_without_anything_remembered_needs_no_memory_service(monkeypatch):
    monkeypatch.setattr(memory, "BACKEND", DownBackend())
    ch = answered()
    assert c.delete(f"/sessions/{ch.sid}").status_code == 200


# ---------------------------------------------------------------- 4. goal years take single digits

@pytest.mark.parametrize("raw,years", [("2", 2), ("5", 5), ("8", 8), ("5 years", 5), ("in 3 yrs", 3), ("15", 15),
                                       ("five", 5), ("twelve years", 12), ("1", 1)])
def test_years_reader(raw, years):
    assert nlu.read_years(raw) == years


@pytest.mark.parametrize("raw", ["5 lakh", "80k", "soon", ""])
def test_years_reader_refuses_money_and_words(raw):
    assert nlu.read_years(raw) is None


@pytest.mark.parametrize("tap", [True, False])
def test_the_2_and_5_buttons_and_typed_years_work(tap):
    for y in ("2", "5"):
        ch = answered()
        ch.tap("coach_no")
        ch.tap("goal")
        ch.tap("goal_kind", "car")
        ch("5 lakh")
        assert ch.stage == "goal_years"
        ch.tap("say", y) if tap else ch(f"{y} years")
        assert ch.stage == "free" and ch.card("goal")["years"] == int(y), ch.said


# ---------------------------------------------------------------- 5. "after 75" said once, honestly

LATE = calc.Person(age=45, monthly_spend=80_000, monthly_saving=5_000, savings_so_far=200_000, stop_age=60)


def test_the_step_up_answer_never_says_between_after_75_and_after_75():
    assert calc.freedom_range(LATE)["earliest"] is None
    text = topics.compose("step_up", LATE)[1].text
    assert "after 75 and after 75" not in text and "before 75" in text and "at 60" in text


def test_the_when_to_stop_answer_never_says_between_after_75_and_after_75():
    text = topics.compose("when_stop", LATE)[1].text
    assert "after 75 and after 75" not in text and "before 75" in text


def test_the_promise_never_says_at_after_75_instead_of_after_75():
    ch = answered(age="45", spend="80k", save="5k", saved="2 lakh", stop="60")
    ch.tap("coach_no")
    ch.tap("promise_start")
    ch.tap("promise_size", "0.1")
    ch.tap("promise_month", "April")
    assert ch.stage == "free"
    assert "at after 75" not in ch.said and "instead of after 75" not in ch.said
    assert "before 75" in ch.said and "₹" in ch.said      # honest: not before 75, but more money at sixty


def test_freedom_words_read_as_plain_english():
    from hello60.agent.tools import freedom_at
    assert freedom_at(None, None) == "only after 75"
    assert freedom_at(52, None) == "at 52 or later"
    assert freedom_at(52, 52) == "at 52"
    assert freedom_at(50, 54) == "between 50 and 54"


# ---------------------------------------------------------------- 6. no promise of an email that isn't sent

def test_a_booking_never_promises_an_email():
    ch = booked()
    assert "Your meeting is booked. Add it to your calendar." in ch.said
    assert "on its way" not in ch.said
