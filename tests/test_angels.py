"""The angels pass: facts said in passing, memory that grows, this phone asking "is this you?".

Runs on the in-process fake with the memory service's rules (evals/memory/fake.py); the same flows run on the real
Omega service in tests/test_omega_memory.py's fixture style where it matters.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from evals.memory.fake import FakeBackend
from hello60 import limits, memory, settings
from hello60.app import app

c = TestClient(app)


@pytest.fixture
def fake(monkeypatch):
    b = FakeBackend()
    monkeypatch.setattr(memory, "BACKEND", b)
    monkeypatch.setattr(settings, "GATEWAY_KEY", "")
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setitem(limits.RULES, "ip", (100_000, 60))
    return b


class Chat:
    def __init__(self, same_phone: bool = False) -> None:
        if not same_phone:
            c.cookies.clear()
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

    def chips(self) -> list[str]:
        return [x["id"] for x in self.last["chips"]]

    def card(self, name: str) -> dict | None:
        return next((m["data"] for m in self.last["messages"] if m["kind"] == "card" and m["card"] == name), None)


def answered(ch: Chat, age="31") -> Chat:
    ch.tap("hello")
    ch.tap("hello_start")
    for v in (age, "60k", "20k", "5 lakh", "55"):
        ch(v)
    ch.tap("equity", "about_half")
    ch.tap("confirm")
    return ch


def at_menu(ch: Chat) -> Chat:
    ch.tap("coach_no")
    return ch


# ---------------------------------------------------------------- item 1: any fact a judge gives

def test_a_child_and_their_age_are_kept_and_used_in_the_check(fake):
    ch = at_menu(answered(Chat()))
    ch("My daughter is 5")
    assert "1 child, the youngest aged 5" in ch.said
    ch.tap("check")
    for _ in range(12):
        if ch.card("check") or "Which city" in ch.said:
            break
        ch.tap("mc_skip")
    assert "How many people depend on your income" not in ch.said


def test_moving_city_sets_it_for_health_cover_and_the_check_skips_it(fake):
    ch = at_menu(answered(Chat()))
    ch("I moved to Pune")
    assert "Pune, a metro city" in ch.said
    ch.tap("check")
    asked = []
    for _ in range(12):
        asked.append(ch.said)
        if ch.card("check"):
            break
        ch.tap("mc_skip")
    assert ch.card("check") is not None
    assert not any("Which city do you live in" in a for a in asked)


def test_a_city_outside_the_list_is_asked_again_not_guessed(fake):
    ch = at_menu(answered(Chat()))
    ch("I shifted to Dubai")
    assert "nearest big city" in ch.said


@pytest.mark.parametrize("msg, kind", [("My name is Rahul", "name"), ("my email is rahul@example.com", "contact"),
                                       ("I work at Infosys", "work"), ("my favourite colour is blue", "taste")])
def test_a_fact_it_does_not_keep_gets_a_plain_line_saying_what_it_keeps(fake, msg, kind):
    ch = at_menu(answered(Chat()))
    ch(msg)
    assert "Memory holds only your six answers" in ch.said
    assert "rahul@example.com" not in str(ch.last)


@pytest.mark.parametrize("msg", ["what is my blood group?", "what's my name?", "what is my favourite colour?"])
def test_an_unknown_fact_about_them_is_i_dont_know_never_a_guess(fake, msg):
    ch = at_menu(answered(Chat()))
    ch(msg)
    assert "I don't know" in ch.said
    assert "Future values" not in ch.said


def test_a_known_fact_about_them_is_answered_from_what_they_said(fake):
    ch = at_menu(answered(Chat()))
    ch("how old am I?")
    assert "You told me your age: 31" in ch.said
    ch("I live in Ludhiana")
    ch("where do I live?")
    assert "Ludhiana" in ch.said


def test_two_values_at_once_get_a_question_and_the_pick_is_used(fake):
    ch = at_menu(answered(Chat()))
    ch("I want to stop at 55 or 58")
    assert "55 or 58" in ch.said and "Which should I use" in ch.said
    assert ch.chips()[:2] == ["either", "either"]
    ch.tap("either", "58")
    assert "58" in ch.said


# ---------------------------------------------------------------- item 4: memory that grows

def test_plan_details_are_remembered_and_picked_up_next_time(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    code = ch.card("memory_code")["code"]
    at_menu(ch)
    ch("My son is 3")
    assert "remember that too" in ch.said
    ch.tap("promise_start")
    ch.tap("promise_size", "0.1")
    ch("April")
    pid = next(iter(fake.people))
    assert fake.meta[pid]["extras"]["dependants"] == {"count": 1, "youngest_age": 3}
    assert fake.meta[pid]["extras"]["pledge"] == {"pct": 0.1, "month": "Apr"}
    back = Chat()
    back.tap("hello")
    back.tap("memory_code", code)
    assert "Last time you planned a promise to raise your saving by 10% each Apr" in back.said
    back.tap("confirm")
    back.tap("coach_no")
    back("how many kids do I have?")
    assert "1 child, the youngest aged 3" in back.said


def test_forgetting_a_plan_detail_removes_it(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    at_menu(ch)
    ch("I moved to Pune")
    pid = next(iter(fake.people))
    assert "city" in fake.meta[pid]["extras"]
    ch("forget my city")
    ch.tap("forget_yes")
    assert "city" not in fake.meta[pid]["extras"]


def test_extras_never_hold_free_text_or_names(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    at_menu(ch)
    ch("My name is Rahul and my daughter is 5")
    sent = str([b for p, b in fake.calls if p == "/v1/facts"])
    assert "Rahul" not in sent


# ---------------------------------------------------------------- item 3: this phone asks "is this you?"

def test_the_same_phone_is_asked_is_this_you_and_shows_nothing_before_yes(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    ch.tap("device_keep_yes")
    assert "h60_device" in c.cookies
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" in back.said
    assert back.chips() == ["device_yes", "device_no"]
    assert "60,000" not in str(back.last)
    back.tap("device_yes")
    assert back.card("readback") is not None and back.card("readback")["remembered"]


def test_not_me_starts_fresh_and_the_phone_forgets_but_the_code_still_works(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    code = ch.card("memory_code")["code"]
    ch.tap("device_keep_yes")
    back = Chat(same_phone=True)
    back.tap("hello")
    back.tap("device_no")
    assert "starting fresh" in back.said and "hello_start" in back.chips()
    again = Chat(same_phone=True)
    again.tap("hello")
    assert "Is that you?" not in again.said
    other = Chat()
    other.tap("hello")
    other.tap("memory_code", code)
    assert other.card("readback") is not None


def test_not_on_this_phone_from_the_code_card(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    ch.tap("device_keep_yes")
    ch.tap("device_forget")
    assert "This phone won't ask for you again" in ch.said
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" not in back.said


def test_the_device_token_never_reaches_the_page_or_the_transcript(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    r = c.post(f"/sessions/{ch.sid}/turn", json={"action": "device_keep_yes"})
    token = c.cookies.get("h60_device")
    assert token and token not in r.text
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    back = Chat(same_phone=True)
    back.tap("hello")
    back.tap("device_yes")
    tr = c.get(f"/sessions/{back.sid}/transcript").text
    assert token not in tr


def test_forget_me_also_makes_the_phone_forget(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch.tap("device_keep_yes")
    ch("forget everything about me")
    ch.tap("forget_yes")
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" not in back.said


# ---------------------------------------------------------------- item 7: two people, one code

def _back_with_code(fake, age="45") -> tuple[Chat, str]:
    ch = answered(Chat(), age=age)
    ch.tap("remember_yes")
    code = ch.card("memory_code")["code"]
    back = Chat()
    back.tap("hello")
    back.tap("memory_code", code)
    return back, next(iter(fake.people))


def test_a_far_away_age_never_overwrites_without_are_you_the_same_person(fake):
    back, pid = _back_with_code(fake)
    back.tap("change")
    back.tap("edit", "age")
    back("31")
    assert "Are you the same person" in back.said
    assert back.chips()[:2] == ["same_yes", "same_no"]
    assert fake.people[pid]["age"] == {"value": 45}


def test_same_person_yes_applies_the_change(fake):
    back, _ = _back_with_code(fake)
    back.tap("confirm")
    back.tap("coach_no")
    back("actually I'm 31")
    assert "Are you the same person" in back.said
    back.tap("same_yes")
    assert "31" in back.said


def test_same_person_no_keeps_their_memory_and_starts_fresh(fake):
    back, pid = _back_with_code(fake)
    back.tap("confirm")
    back.tap("coach_no")
    back("actually I'm 31")
    back.tap("same_no")
    assert "haven't changed anything" in back.said and back.last["stage"] == "intro"
    assert fake.people[pid]["age"] == {"value": 45}
    back("what do you remember about me?")
    assert "45" not in back.said


def test_a_near_age_is_a_normal_change(fake):
    back, _ = _back_with_code(fake)
    back.tap("confirm")
    back.tap("coach_no")
    back("actually I'm 46")
    assert "Are you the same person" not in back.said


# ---------------------------------------------------------------- item 6: safe erase and resume

class Flaky:
    """The fake service, but down until switched back on."""

    def __init__(self, inner: FakeBackend) -> None:
        self.inner, self.down = inner, False

    def call(self, path: str, body: dict):
        if self.down:
            raise memory.MemoryDown("unreachable")
        return self.inner.call(path, body)


def test_a_forget_with_memory_down_is_queued_never_claimed_and_finished_later(fake, monkeypatch):
    from hello60 import erase
    flaky = Flaky(fake)
    monkeypatch.setattr(memory, "BACKEND", flaky)
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    pid = next(iter(fake.people))
    flaky.down = True
    ch("forget my savings")
    ch.tap("forget_yes")
    assert "isn't forgotten yet" in ch.said and "I've forgotten" not in ch.said
    assert erase.pending(pid) == ["saved"]
    assert "saved" in fake.people[pid], "nothing is erased while memory is down"
    ch("thanks")                                      # still down: nothing claimed
    assert "done now" not in ch.said
    flaky.down = False
    ch("hello again")
    assert "done now: I've erased your savings so far" in ch.said
    assert "saved" not in fake.people[pid] and erase.pending(pid) == []


def test_the_upkeep_loop_finishes_a_queued_forget_me(fake, monkeypatch):
    from hello60 import erase
    flaky = Flaky(fake)
    monkeypatch.setattr(memory, "BACKEND", flaky)
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    pid = next(iter(fake.people))
    flaky.down = True
    ch("forget everything about me")
    ch.tap("forget_yes")
    assert erase.pending(pid) == ["*"] and pid in fake.people
    assert erase.drain(person=pid)["failed"] == 1
    flaky.down = False
    from datetime import UTC, datetime, timedelta
    assert erase.drain(datetime.now(UTC) + timedelta(hours=2), person=pid)["done"] == 1
    assert pid not in fake.people and erase.pending(pid) == []
    ch("hi")
    assert "erased everything I kept about you" in ch.said


# ---------------------------------------------------------------- item 8: forget means everywhere

def test_after_forget_my_savings_no_copy_is_left_anywhere_a_test_can_read(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    pid = next(iter(fake.people))
    ch("forget my savings")
    ch.tap("forget_yes")
    assert "taken it out of this chat's record" in ch.said
    tr = c.get(f"/sessions/{ch.sid}/transcript").text
    assert "5 lakh" not in tr and "5,00,000" not in tr
    assert "saved" not in fake.people[pid]
    ch("what do you remember about me?")
    assert "5,00,000" not in ch.said


def test_after_forget_me_nothing_is_left_in_memory_the_record_the_crm_queue_or_the_phone(fake, monkeypatch):
    from hello60 import webhook
    monkeypatch.setattr(webhook, "enabled", lambda: True)
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch.tap("device_keep_yes")
    ch("forget everything about me")
    ch.tap("forget_yes")
    assert fake.people == {} and fake.devices == {} and fake.codes == {} and fake.events == {}
    tr = c.get(f"/sessions/{ch.sid}/transcript").text
    for v in ("60,000", "20,000", "5,00,000", "60k", "5 lakh"):
        assert v not in tr
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" not in back.said


# ---------------------------------------------------------------- item 2: the host sees what changed

def test_the_brief_of_a_returner_opens_on_what_changed_and_they_rank_higher(fake, monkeypatch):
    from hello60 import brief
    from hello60.dashboard import call_first
    from hello60.store import REPO
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    code = ch.card("memory_code")["code"]
    ch.tap("promise_start")
    ch.tap("promise_size", "0.1")
    ch("April")
    back = Chat()
    back.tap("hello")
    back.tap("memory_code", code)
    back.tap("change")
    back.tap("edit", "spend")
    back("70k")
    back.tap("confirm")
    md = brief.draft(REPO.get(back.sid))["markdown"]
    assert "## Since their last visit" in md
    assert "Home spend up ₹10,000 a month since" in md and "₹60,000 a month then, ₹70,000 a month now" in md
    assert "Saving promise from last time: raise saving by 10% each Apr" in md
    score, why = call_first(back.sid)
    first_score, _ = call_first(ch.sid)
    assert score > first_score and any("came back to Hello60 on their own, and changed home spend" in w for w in why)
    row = next(r for r in REPO.funnel() if r["event_id"] == REPO.get(back.sid).event_id)
    assert row["returned"] >= 1 and row["remembered"] >= 2


# ---------------------------------------------------------------- item 9: What I keep

def test_what_i_keep_shows_each_fact_its_day_the_old_value_and_the_journal(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch("I moved to Pune")
    ch("actually we spend 70k now")
    ch.tap("confirm")
    ch.tap("coach_no")
    assert "memory_panel" in ch.chips()
    ch.tap("memory_panel")
    p = ch.card("memory_panel")
    rows = {r[0]: r for r in p["rows"]}
    assert rows["You spend"][1] == "₹70,000 a month" and rows["You spend"][3] == "₹60,000 a month"
    assert rows["City"][1].startswith("Pune") and rows["Your age"][2]
    ops = [e[1] for e in p["events"]]
    assert "Kept" in ops and "Changed" in ops and p["chain_ok"]
    ch("forget my city")
    ch.tap("forget_yes")
    ch.tap("memory_panel")
    p = ch.card("memory_panel")
    assert "City" not in {r[0] for r in p["rows"]}
    assert ["Forgot", "your city", "checked"] == p["events"][-1][1:]


def test_what_do_you_remember_also_shows_the_panel(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch("what do you remember about me?")
    assert ch.card("memory_panel") is not None


def test_the_download_is_one_persons_verified_bundle(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    r = c.get(f"/sessions/{ch.sid}/memory/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.json()["verified"] is True
    other = at_menu(answered(Chat()))
    assert c.get(f"/sessions/{other.sid}/memory/export").status_code == 404


# ---------------------------------------------------------------- item 10: a guard that acts on its own

def test_failed_wording_checks_switch_to_checked_wording_until_a_person_clears_it(monkeypatch):
    from hello60 import fi_evals, llm
    fi_evals.clear_guard()
    calls = []
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: calls.append(1) or "Reworded nicely.")
    monkeypatch.setattr(llm, "output_ok", lambda a, b: True)
    monkeypatch.setattr(fi_evals, "sample_later", lambda *a, **k: None)
    assert llm.word_answer("Checked text.") == "Reworded nicely."
    for _ in range(3):
        fi_evals._watch(fi_evals.EvalResult("is_harmful_advice", False, where="reword"))
    for _ in range(5):                             # planted tests never count
        fi_evals._watch(fi_evals.EvalResult("is_harmful_advice", False, where="planted-bad"))
    assert fi_evals.checked_only() and "3 of the last 3" in fi_evals.GUARD["why"]
    assert llm.word_answer("Checked text.") == "Checked text."
    fi_evals.clear_guard()
    assert not fi_evals.checked_only()
    assert llm.word_answer("Checked text.") == "Reworded nicely."


def test_planted_failures_alone_never_trip_the_guard():
    from hello60 import fi_evals
    fi_evals.clear_guard()
    for _ in range(10):
        fi_evals._watch(fi_evals.EvalResult("detect_hallucination", False, where="planted-bad"))
    assert not fi_evals.checked_only()


def test_a_few_failures_among_many_passes_do_not_trip_it():
    from hello60 import fi_evals
    fi_evals.clear_guard()
    for i in range(30):
        fi_evals._watch(fi_evals.EvalResult("detect_hallucination", i % 10 != 0, where="reword"))
    assert not fi_evals.checked_only()
    fi_evals.clear_guard()


# ---------------------------------------------------------------- Pankaj's review, Dec 31

def test_pankaj_2_a_queued_forget_that_finishes_also_clears_this_chats_copy(fake, monkeypatch):
    flaky = Flaky(fake)
    monkeypatch.setattr(memory, "BACKEND", flaky)
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch("I moved to Pune")
    flaky.down = True
    ch("forget my city")
    ch.tap("forget_yes")
    assert "isn't forgotten yet" in ch.said
    flaky.down = False
    ch("where do I live?")
    assert "erased your city" in ch.said
    assert "Pune" not in ch.said.split("erased your city")[1] and "I don't know your city" in ch.said


def test_pankaj_3_the_phone_is_not_remembered_unless_they_say_it_is_their_own(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    assert "h60_device" not in c.cookies, "off by default"
    assert "Is this your own phone?" in ch.said
    assert ch.chips()[:2] == ["device_keep_yes", "device_keep_no"]
    code = ch.card("memory_code")["code"]
    ch.tap("device_keep_no")
    assert "h60_device" not in c.cookies
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" not in back.said and "hello_start" in back.chips()
    other = Chat()
    other.tap("hello")
    other.tap("memory_code", code)
    assert other.card("readback") is not None, "the return code works either way"


def test_pankaj_3_their_own_phone_on_a_yes(fake):
    ch = answered(Chat())
    ch.tap("remember_yes")
    ch.tap("device_keep_yes")
    assert "h60_device" in c.cookies
    back = Chat(same_phone=True)
    back.tap("hello")
    assert "Is that you?" in back.said


# Pankaj 4: the words each stored detail must be named by, in the offer, the saved line and the "what I keep" line
KEPT_NAMES = {"dependants": "youngest child's age", "city": "city", "goals": "goals", "pledge": "saving promise",
              "risk": "risk profile", "holdings": "kinds of investments", "topics": "topics you ask about"}


def test_pankaj_4_every_detail_kept_is_named_before_and_after_remember_me():
    from hello60.agent.copy import COPY, KEEPS
    assert set(KEPT_NAMES) == set(memory.EXTRAS), "a new stored detail needs a name in the consent copy"
    for where, line in (("offer", COPY["memory.offer"]), ("saved", COPY["memory.saved"]), ("keeps", KEEPS)):
        for key, words in KEPT_NAMES.items():
            assert words in line, f"{where} does not name {key}"


def test_pankaj_4_the_offer_in_the_chat_names_them_too(fake):
    ch = answered(Chat())
    for words in KEPT_NAMES.values():
        assert words in ch.said


# Pankaj 5: only their own children; two ages count as two; grown, earning children are asked about
@pytest.mark.parametrize("said", ["my friend's daughter is 5", "my sister's son is 3", "my neighbour's kids are 4 and 6",
                                  "my son's friend is 5"])
def test_pankaj_5_someone_elses_child_is_not_read_as_theirs(said):
    from hello60.agent import life
    assert life.family(said) is None


@pytest.mark.parametrize("said,count,ages", [
    ("my kids are 25 and 28", None, [25, 28]),
    ("my children are 3, 6 and 9", None, [3, 6, 9]),
    ("my twins are 5 and 5", None, [5, 5]),
    ("my daughter is 5", None, [5]),
    ("my little son is 2", None, [2]),
    ("I have two kids aged 3 and 5", 2, [3, 5]),
    ("I have a 4 year old daughter", 1, [4]),
    ("my friend's daughter is 5 and my son is 3", None, [3]),
])
def test_pankaj_5_each_age_counts_as_a_child(said, count, ages):
    from hello60.agent import life
    fam = life.family(said)
    assert fam["count"] == count and fam["ages"] == ages


def test_pankaj_5_in_the_chat_a_friends_child_is_not_saved(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch("my friend's daughter is 5")
    assert "dependants" not in str(fake.meta) and "1 child" not in ch.said


def test_pankaj_5_grown_earning_children_are_asked_about_and_no_means_no_dependants(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch("my kids are 25 and 28 and earning")
    assert "still depend on your income" in ch.said
    assert "1 child" not in ch.said and "dependants" not in str(fake.meta)
    assert ch.chips()[:2] == ["dependants_yes", "dependants_no"]
    ch.tap("dependants_no")
    assert "no children depend on you" in ch.said
    ch("how many kids do I have?")
    assert "2" not in ch.said.split("how many")[-1] or "no children" in ch.said


def test_pankaj_5_grown_children_who_still_depend_are_kept_as_two(fake):
    ch = at_menu(answered(Chat()))
    ch.tap("remember_yes")
    ch("my kids are 19 and 22")
    assert "still depend on your income" in ch.said
    ch.tap("dependants_yes")
    assert "2 children, the youngest aged 19" in ch.said


# Pankaj 6: a plain age said later in a chat opened with someone's code asks first, like "actually I'm 61"
@pytest.mark.parametrize("said", ["I'm 61", "I am 61 years old", "my age is 61", "i'm 61 now", "I'm 61 btw"])
def test_pankaj_6_a_plain_far_away_age_asks_are_you_the_same_person(fake, said):
    back, pid = _back_with_code(fake)
    back.tap("confirm")
    back.tap("coach_no")
    back(said)
    assert "Are you the same person" in back.said
    assert back.chips()[:2] == ["same_yes", "same_no"]
    assert fake.people[pid]["age"] == {"value": 45}
    assert back.last["stage"] != "booked"


def test_pankaj_6_in_the_coach_questions_too(fake):
    back, pid = _back_with_code(fake)
    back.tap("confirm")
    back.tap("coach_yes")
    back("I'm 61")
    assert "Are you the same person" in back.said and fake.people[pid]["age"] == {"value": 45}


def test_pankaj_6_a_plain_near_age_is_not_held(fake):
    back, _ = _back_with_code(fake)
    back.tap("confirm")
    back.tap("coach_no")
    back("I'm 45")
    assert "Are you the same person" not in back.said
