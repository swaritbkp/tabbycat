"""The turn loop: perceive, decide, act, check, respond. One call per thing the person types or taps.

    turn(session_id, TurnIn) -> TurnOut

  perceive  nlu reads the text (rules first, the model only as a guarded fallback); a tap arrives as an action
  decide    the handler for the current stage picks what to do; state.move enforces the allowed moves
  act       tools call the one service layer; every number shown comes from a tool
  check     policy.gate checks every reply (grounding, licence words, promises, privacy)
  respond   replies, cards, quick replies and the input hint; chips are a pure function of the saved state

Around that: a repeat of the same client turn id gets the first reply (double taps, retries); a tap on a button
from an earlier turn gets "that's from earlier" and the current buttons; two turns racing on one session can't
overwrite each other (optimistic lock, one retry); every turn is one traced span (session.id set), one redacted
transcript entry and a set of /metrics counters. Contact details arrive only from the contact card and never
enter the transcript, the logs or a model.
"""
from __future__ import annotations

import dataclasses
import re
import time
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta, timezone

from pydantic import ValidationError

from .. import (
    calc,
    coach,
    deep,
    engine,
    erase,
    llm,
    market,
    memory,
    metrics,
    progress,
    service,
    settings,
    topics,
    webhook,
)
from ..guard import looks_like_injection, redact_pii
from ..money import parse_money, to_monthly
from ..obs import event
from ..store import REPO, TRANSCRIPT_MAX, Session, StaleSession
from ..tracing import current_session, step, turn_log
from . import life, nlu, policy, render, state, tools
from .copy import PLACEHOLDER
from .render import Val, age, fill, money, num, pct, text
from .schemas import Chip, ContactIn, Input, Msg, TurnIn, TurnOut

# The sealed device cookie: what the browser sent this turn, and whether to set or clear it in the reply. Set and
# read only by app.py around one turn; the token itself never enters the session, the transcript or a log.
DEVICE_IN: ContextVar[str | None] = ContextVar("hello60_device_in", default=None)
DEVICE_OUT: ContextVar[tuple[str, str] | None] = ContextVar("hello60_device_out", default=None)

QUESTIONS = {"age": ("q.age", "age"), "spend": ("q.spend", "money"), "save": ("q.save", "money"),
             "saved": ("q.saved", "money"), "stop": ("q.stop", "age"), "equity": ("q.equity", "pick")}
EQUITY = [("hardly_any", "Hardly any"), ("about_a_quarter", "About a quarter"), ("about_half", "About half"),
          ("most", "Most of it")]
LABEL = {"age": "Your age", "spend": "You spend", "save": "You save", "saved": "Saved so far",
         "stop": "Work optional from", "equity": "In shares or equity funds"}
MC = [  # id, kind, options or quick answers
    ("liquid_cash", "money", []), ("emis", "money", [("None", "0")]),
    ("emi_ends", "pick", [("before", "Before I stop work"), ("5", "About 5 years after"), ("10", "10 or more years after")]),
    ("monthly_income", "money", []),
    ("income_type", "pick", [("salaried", "Fixed salary"), ("variable", "Variable pay"), ("self_employed", "Own work")]),
    ("term_cover", "money", [("None", "0")]), ("health_own", "money", [("None", "0")]),
    ("health_employer", "money", [("None", "0"), ("5 lakh", "5 lakh")]),
    ("dependants", "pick", [("0", "None"), ("1", "1"), ("2", "2"), ("3", "3"), ("4", "4 or more")]),
    ("household", "pick", [("single", "Just me"), ("dual_income", "Two earners"), ("sole_earner", "I earn alone"),
                           ("single_parent", "Single parent")]),
    ("city", "text", []),
]
MODES = [("call", "Phone"), ("video", "Video"), ("in_person", "In person")]
SECOND_LOOK_FIELDS = ("liquid_cash", "emis", "loans_outstanding", "term_cover", "health_own", "health_employer",
                      "monthly_income", "spouse_income", "retirement_savings", "child_costs", "dependants",
                      "household", "income_type", "nri_returned", "youngest_dependant_age", "emi_end_age", "city_tier")
CARD_ACTIONS = {"book_slot": {"slot"}, "book_contact": {"contact"}, "email_contact": {"contact"},
                "sample": {"sample_start"}, "hold_pick": {"hold_pick"}, "cas": {"cas_read", "cas_fail"},
                "free": {"promise", "promise_off"}, "topics": {"promise", "promise_off"}}
ALWAYS = {"resume", "hello", "device_forget"}
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
SEEN_KEEP = 5
AGENT_VERSION = "1.0"


def first() -> str:
    return settings.HOST_NAME.split()[0]


def host() -> Val:
    return text(first(), "host profile")


def check_name() -> str:
    return settings.active_profile()["check_name"]


class Turn:
    """What one turn has said so far, plus what it noticed (intent, how it was read, policy events)."""

    def __init__(self, s: Session) -> None:
        self.s, self.out, self.events = s, [], []
        self.intent, self.via = "none", "rule"

    def say(self, key: str, *, label: str | None = None, tone: str = "", **vals: Val) -> Msg:
        m = fill(key, self.s.lang, label=label, tone=tone, **vals)
        self.out.append(m)
        return m

    def tool_say(self, words: str, *, label: str | None = None, tone: str = "", cites=(), origin: str = "tool",
                 template: str | None = None, sources=()) -> None:
        self.out.append(Msg(kind="say", text=words, label=label, tone=tone, cites=list(cites), origin=origin,
                            template=template, sources=list(sources)))

    def card(self, name: str, data: dict) -> None:
        self.out.append(Msg(kind="card", card=name, data=data, origin="tool"))

    def me(self, words: str) -> None:
        self.out.append(Msg(kind="me", text=words, origin="person"))

    def problem(self, e: service.Problem) -> None:
        self.tool_say(str(e.message)[:1].upper() + str(e.message)[1:], tone="warn", sources=["service"])


# ---------------------------------------------------------------- quick replies and the input box, from state

def chips(s: Session) -> tuple[list[Chip], Input]:
    out, box = _chips(s)
    if can_remember(s) and s.stage in ("coach_offer", "free"):
        out = out + [Chip(id="remember_yes", label="Remember me")]
    if s.memory.get("pending_forget"):
        out = [Chip(id="forget_yes", label="Yes, forget"), Chip(id="forget_no", label="No, keep it")] + out
    if s.memory.get("identity"):
        out = [Chip(id="same_yes", label="Yes, it's me"), Chip(id="same_no", label="No, start fresh")]
    if s.memory.get("grown_ask"):
        out = [Chip(id="dependants_yes", label="Yes, they depend on me"), Chip(id="dependants_no", label="No, they're independent")] + out
    if s.memory.get("ask_phone"):
        out = [Chip(id="device_keep_yes", label="Yes, my own phone"), Chip(id="device_keep_no", label="No, shared phone")] + out
    two = s.memory.get("either")
    if two:
        out = [Chip(id="either", label=two["a"], value=two["a"]), Chip(id="either", label=two["b"], value=two["b"])] + out
    return out, box


def _chips(s: Session) -> tuple[list[Chip], Input]:
    st = s.stage
    if st == "intro" and s.memory.get("device_hit"):
        return [Chip(id="device_yes", label="Yes, it's me", primary=True), Chip(id="device_no", label="No, start fresh")], \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "intro":
        return [Chip(id="hello_start", label="Let's start", primary=True),
                Chip(id="samples", label="Try a sample person", echo=False, client="samples")] + \
            ([Chip(id="memory_code", label="I have a return code")] if memory.enabled() else []), \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "code":
        return [Chip(id="code_fresh", label="Start fresh")], Input(placeholder=PLACEHOLDER["code"])
    if st in QUESTIONS:
        _, kind = QUESTIONS[st]
        if st == "stop":
            a = int(s.draft.get("age", 30))
            return ([Chip(id="say", label=str(x), value=str(x)) for x in (45, 50, 55, 60) if x > a],
                    Input(kind="age", placeholder=PLACEHOLDER["stop"]))
        if st == "equity":
            return ([Chip(id="equity", label=t, value=v) for v, t in EQUITY] +
                    [Chip(id="equity", label="Not sure", value="not_sure")], Input(placeholder=PLACEHOLDER["text"]))
        quick = [Chip(id="say", label="Nothing yet", value="0")] if st == "saved" else []
        return quick, Input(kind=kind, placeholder=PLACEHOLDER[st])
    if st == "unit":
        u = s.draft["unit"]
        a, b = u["value"] * 1_000, u["value"] * 1_00_000
        return ([Chip(id="unit", label=render.exact(a, "person").shown, value="thousand"),
                 Chip(id="unit", label=render.exact(b, "person").shown, value="lakh")],
                Input(kind="money", placeholder=PLACEHOLDER["spend"]))
    if st == "readback":
        return [Chip(id="confirm", label="That's right", primary=True), Chip(id="change", label="Change something")], \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "change":
        return [Chip(id="edit", label=LABEL[k], value=k) for k in state.INTAKE], Input(placeholder=PLACEHOLDER["text"])
    if st == "coach_offer":
        return [Chip(id="coach_yes", label="Sure", primary=True), Chip(id="coach_no", label="Not now")], \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "coach":
        return [Chip(id="coach_skip", label="Skip this one")], Input(placeholder=PLACEHOLDER["coach"])
    if st == "topics":
        return ([Chip(id="topic", label=t["title"], value=tid) for tid, t in topic_order(s)] +
                [Chip(id="menu", label="Back", echo=False)], Input(placeholder=PLACEHOLDER["question"]))
    if st == "mc":
        at = s.mc.get("at", 0)
        fid, kind, opts = MC[at]
        out = [Chip(id="mc", label=t, value=v) for v, t in opts] if kind == "pick" else \
            [Chip(id="mc", label=t, value=v) for t, v in opts]
        out.append(Chip(id="mc_skip", label="Skip"))
        if at >= 2:
            out.append(Chip(id="mc_done", label="That's enough"))
        return out, Input(kind="money" if kind == "money" else "text",
                          placeholder={"liquid_cash": "Like 2 lakh", "emis": "Like 18k", "monthly_income": "Like 1.2 lakh",
                                       "term_cover": "Like 1 crore", "health_own": "Like 10 lakh",
                                       "health_employer": "Like 5 lakh", "city": "Like Ludhiana"}.get(fid, "Type or tap"))
    if st == "book_slot":
        return [Chip(id="email_only", label="Just email me my numbers"), Chip(id="menu", label="Not now")], \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "book_mode":
        return [Chip(id="mode", label=t, value=v) for v, t in MODES], Input(placeholder=PLACEHOLDER["text"])
    if st in ("book_contact", "email_contact"):
        return [Chip(id="menu", label="Not now")], Input(kind="none", placeholder=PLACEHOLDER["contact"])
    if st == "sample":
        return [], Input(placeholder=PLACEHOLDER["text"])
    if st == "risk":
        q = deep.questions()[s.deep.get("risk_at", 0)]
        return ([Chip(id="risk", label=label, value=oid) for oid, label, _ in q["options"]] +
                [Chip(id="risk_skip", label="Skip"), Chip(id="menu", label="Stop here", echo=False)],
                Input(placeholder=PLACEHOLDER["text"]))
    if st == "hold_way":
        return [Chip(id="hold_cas", label="Upload my CAS statement", primary=True),
                Chip(id="hold_tap", label="Tap what I own"), Chip(id="menu", label="Not now", echo=False)], \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "hold_pick":
        return [Chip(id="hold_none", label="None of these"), Chip(id="menu", label="Not now", echo=False)], \
            Input(kind="none", placeholder=PLACEHOLDER["text"])
    if st == "hold_amt":
        return [Chip(id="hold_skip", label="Skip"), Chip(id="hold_done", label="That's enough")], \
            Input(kind="money", placeholder="Like 5 lakh")
    if st == "cas":
        return [Chip(id="hold_tap", label="Tap what I own instead"), Chip(id="menu", label="Not now", echo=False)], \
            Input(kind="none", placeholder=PLACEHOLDER["text"])
    if st == "deep_use":
        return [Chip(id="use_yes", label="Use the statement", primary=True), Chip(id="use_no", label="Keep mine")], \
            Input(placeholder=PLACEHOLDER["text"])
    if st == "goal_kind":
        return ([Chip(id="goal_kind", label=g["label"], value=k) for k, g in calc.GOALS.items()] +
                [Chip(id="menu", label="Not now", echo=False)], Input(placeholder=PLACEHOLDER["text"]))
    if st == "goal_amt":
        k = s.plans.get("goal_draft", {}).get("kind", "car")
        return [Chip(id="menu", label="Not now", echo=False)], \
            Input(kind="money", placeholder=calc.GOALS[k]["example"])
    if st == "goal_years":
        return ([Chip(id="say", label=str(y), value=str(y)) for y in (2, 5, 10, 15)] +
                [Chip(id="menu", label="Not now", echo=False)], Input(kind="age", placeholder="Like 8"))
    if st == "promise_size":
        return ([Chip(id="promise_size", label=f"{round(100 * x)}% a year", value=str(x)) for x in calc.STEP_UPS[1:]] +
                [Chip(id="menu", label="Not now", echo=False)], Input(placeholder=PLACEHOLDER["text"]))
    if st == "promise_month":
        return ([Chip(id="promise_month", label=m[:3], value=m) for m in next_months()] +
                [Chip(id="menu", label="Not now", echo=False)], Input(placeholder=PLACEHOLDER["text"]))
    # free: questions, the money check, booking, sharing, and planning tools
    out = [Chip(id="topics", label="Common questions", echo=False)]
    if s.answers_confirmed and s.person:
        out.append(Chip(id="whatif", label="Try what-ifs", echo=False, client="whatif"))
        out.append(Chip(id="goal", label="Plan a goal"))
        if not s.plans.get("promise"):
            out.append(Chip(id="promise_start", label="Promise future me"))
        out.append(Chip(id="letter", label="Letter from you at 60"))
    if not s.second_look:
        out.append(Chip(id="check", label=f"{check_name()} (2 min)"))
    if settings.deeper_look() and s.answers_confirmed and not (s.deep.get("risk") and s.deep.get("holdings") is not None):
        out.append(Chip(id="deep", label="Deeper look (4 min)"))
    out.append(Chip(id="my_booking", label="My booking") if s.booking else
               Chip(id="book", label=f"Book a free call with {first()}", primary=True))
    if s.answers_confirmed and s.person:
        out.append(Chip(id="share", label="Share with family", echo=False, client="share", value=share_text(s)))
    if s.memory.get("pid") and memory.enabled():
        out.append(Chip(id="memory_panel", label="What I keep"))
    return out, Input(placeholder=PLACEHOLDER["question"])


def topic_order(s: Session) -> list[tuple[str, dict]]:
    """The common questions, with the talk's theme first when the host set one for this event."""
    items = list(settings.topics()["topics"].items())
    try:
        theme = (REPO.event(s.event_id) or {}).get("theme")
    except Exception:  # noqa: BLE001 - the order is a nicety; never fail a turn for it
        theme = None
    return sorted(items, key=lambda kv: kv[0] != theme)


def allowed(s: Session) -> set[str]:
    return {c.id for c in chips(s)[0]} | CARD_ACTIONS.get(s.stage, set()) | ALWAYS | (
        {"topic"} if s.stage == "free" else set())


def share_text(s: Session) -> str:
    a = calc.sixty(s.person)
    return fill("share.text", first=host(), sixty=num(60, "product"), low=money(a["low"], "your_sixty"),
                high=money(a["high"], "your_sixty"), goal=age(s.person.stop_age, "person")).text


# ---------------------------------------------------------------- the five answers

def ask(t: Turn, field: str) -> None:
    state.move(t.s, field)
    t.say(QUESTIONS[field][0])


FIRST_WORDS = {"age": "your age, {v}", "spend": "your home spends {v}", "save": "you save {v}",
               "saved": "your savings so far, {v}", "stop": "you'd like work to be optional from {v}"}


def first_message(t: Turn, raw: str | None) -> None:
    """The first thing they type. Answers it already gives are noted and said back, only the missing ones are asked,
    and a question in it is answered after the Sixty (Pankaj, Jan 1). Nothing is worked out before the read-back."""
    s = t.s
    state.move(s, "age")
    noted = []
    facts = life.first_facts(raw)
    n = facts.get("age")
    if n is not None and 18 <= n <= 70 and not same_person_hold(t, n):
        s.draft["age"] = n
        noted.append(FIRST_WORDS["age"].format(v=n))
        stop = facts.get("stop")
        if stop is not None and max(30, n + 1) <= stop <= 75:
            s.draft["stop"] = stop
            noted.append(FIRST_WORDS["stop"].format(v=stop))
    for f in ("spend", "save", "saved"):
        r = nlu.read_money(facts.get(f))
        if r is None or r.unclear or not r.sure or nlu.rupees(r) <= 0:
            continue
        s.draft[f] = r.text
        per = ""
        if f in ("spend", "save"):
            s.draft[f"{f}_period"] = r.period or "month"
            per = {"month": " a month", "year": " a year"}[s.draft[f"{f}_period"]]
        noted.append(FIRST_WORDS[f].format(v=render.exact(nlu.rupees(r), "person").shown + per))
    if not noted:
        t.say("intake.intro")
    else:
        t.intent = "answer:first_message"
        t.say("intake.noted", facts=text(_and(noted), "person"))
    if raw and nlu.is_question(raw) and not looks_like_injection(raw):
        s.pending_q.append(redact_pii(raw.strip()[:500]))
        t.say("pending.first")
    missing = [f for f in state.INTAKE if f not in s.draft]
    ask(t, missing[0] if missing else "equity")


def next_field(t: Turn, field: str) -> None:
    if t.s.draft.pop("edit", False):
        return readback(t)
    if t.s.memory.get("loaded"):                 # back with a return code: only what memory didn't have
        missing = [f for f in memory.REQUIRED if f not in t.s.draft]
        t.s.draft.setdefault("equity", None)       # the shares answer is optional: unkept reads as not sure
        return ask(t, missing[0]) if missing else readback(t)
    i = state.INTAKE.index(field)
    rest = [f for f in state.INTAKE[i + 1:] if f not in t.s.draft]      # some came in the first message
    ask(t, rest[0] if rest else "equity")


def not_an_answer(t: Turn, raw: str, hint: Msg) -> None:
    t.out.remove(hint)
    if nlu.is_question(raw):
        t.s.pending_q.append(redact_pii(raw.strip()[:500]))
        t.say("pending.later", hint=render.inner(hint))
    else:
        t.out.append(hint)


def model_read(t: Turn, raw: str, expect: str) -> str | None:
    """The model's try at a reply the rules couldn't read. Its value is re-read by the rules and read back to the
    person before use, and it may not contain a number the person didn't type in digits or words."""
    if not settings.GATEWAY_KEY:
        return None
    value = llm.read_reply(raw, expect)
    if value and nlu.digits_from(raw, value):
        t.via = "model"
        return value
    return None


def on_age(t: Turn, raw: str) -> None:
    s, field = t.s, t.s.stage
    if field == "age" and nlu.is_income(raw):
        said = life.first_facts(raw).get("age")        # "main 45 ka hoon, salary 2.4 lakh hai": the age is there
        if said is None:
            if nlu.is_question(raw):                    # pay plus a question: the question is answered later
                return not_an_answer(t, raw, t.say("hint.age", eg=num(29, "example")))
            t.intent = "income_at_age"
            t.say("income.age")
            return
        raw = str(said)
    n = nlu.read_age(raw)
    if n is None:
        got = model_read(t, raw, "an age in years")
        n = nlu.read_age(got) if got else None
    lo, hi = (max(30, int(s.draft["age"]) + 1), 75) if field == "stop" else (18, 70)
    if n is None:
        hint = t.say("hint.stop" if field == "stop" else "hint.age", eg=num(55 if field == "stop" else 29, "example"))
        return not_an_answer(t, raw, hint)
    if not lo <= n <= hi:
        t.say(f"range.{'stop' if field == 'stop' else 'age'}", lo=num(lo, "rules"), hi=num(hi, "rules"))
        return
    if field == "age" and same_person_hold(t, n):
        return
    s.draft[field] = n
    t.intent = f"answer:{field}"
    if field == "age":
        t.say(render.pick(["ack.age.a", "ack.age.b", "ack.age.c"], s.turn_seq), age=age(n, "person"))
    else:
        t.say("ack.stop", stop=age(n, "person"), years=num(n - int(s.draft["age"]), "person"))
    next_field(t, field)


def on_money(t: Turn, raw: str) -> None:
    s, field = t.s, t.s.stage
    if nlu.is_skip(raw):
        t.say("skip.saved" if field == "saved" else "skip.money", eg=text("40k", "example"))
        return
    if field in ("spend", "save", "saved") and nlu.is_income(raw):
        said = life.first_facts(raw).get(field)         # "salary 1 lakh, kharcha 60k": the spend is there
        if said is not None and nlu.read_money(said) is not None:
            raw = said
        elif nlu.is_question(raw):                      # pay plus a question: the question is answered later
            return not_an_answer(t, raw, t.say("hint.money", a=text("45k", "example"), b=text("1.5 lakh", "example")))
        else:
            t.intent = "income_at_" + field
            t.say(f"income.{field}")
            return
    r = nlu.read_money(raw)
    if r is None:
        got = model_read(t, raw, "an amount of money in rupees")
        r = nlu.read_money(got) if got else None
    if r is None:
        hint = t.say("hint.money", a=text("45k", "example"), b=text("1.5 lakh", "example"))
        return not_an_answer(t, raw, hint)
    if r.unclear:
        t.intent = "amount:unclear"
        t.say("hint.total")
        return
    if not r.sure:
        s.draft["unit"] = {"field": field, "value": r.value, "period": r.period}
        state.move(s, "unit")
        t.say("unit.ask", a=render.exact(r.value * 1_000, "person"), b=render.exact(r.value * 1_00_000, "person"))
        return
    set_money(t, field, r.text, nlu.rupees(r), r.period, r.range, r.parts)


def _sum_parts(parts: tuple[int, ...]) -> Val:
    return Val(" + ".join(render.exact(v, "person").shown for v in parts), "person")


def set_money(t: Turn, field: str, words: str, value: int, period: str | None, was_range: bool = False,
              parts: tuple[int, ...] = ()) -> None:
    s = t.s
    s.draft[field] = words
    if field in ("spend", "save"):
        s.draft[f"{field}_period"] = period or "month"
    t.intent = f"answer:{field}"
    per = {"month": " a month", "year": " a year"}[s.draft[f"{field}_period"]] if field in ("spend", "save") else ""
    if value == 0:
        t.say("ack.zero.saved" if field == "saved" else "ack.zero")
    elif parts:
        t.say("ack.sum", parts=_sum_parts(parts), amount=render.exact(value, "person"), per=text(per, "copy"))
    elif was_range:
        t.say("ack.range", amount=render.exact(value, "person"), per=text(per, "copy"))
    else:
        t.say(render.pick(["ack.money.a", "ack.money.b", "ack.money.c"], s.turn_seq),
              amount=render.exact(value, "person"), per=text(per, "copy"))
    if s.stage == "unit":
        state.move(s, field)                # back to the question it was about, then on to the next
    next_field(t, field)


def on_unit(t: Turn, unit: str) -> None:
    u = t.s.draft.pop("unit")
    words = f"{render.num(u['value'], 'person').shown} {unit}"
    set_money(t, u["field"], words, nlu.rupees(nlu.read_money(words)), u["period"])


def on_equity(t: Turn, value: str | None) -> None:
    t.s.draft["equity"] = value if value in dict(EQUITY) else None
    t.intent = "answer:equity"
    t.say("equity.set" if t.s.draft["equity"] else "equity.unsure")
    readback(t)


# Typed shares answers, matched as whole words (Pankaj, Jan 1: "kitna" held "it" and read as "Most of it"), and the
# ways people say they hold none.
EQUITY_TYPED = [
    ("hardly_any", re.compile(r"^\s*(none|zero|0|nil|nothing|no(ne)? (shares|equity|mf|mutual funds?|funds?)( yet)?|"
                              r"no mf yet|kuch nahi|kuch bhi nahi|bilkul nahi|nahi hai|hardly( any)?|very little|"
                              r"thoda sa|bahut kam)\s*[.!]?\s*$", re.IGNORECASE)),
    ("about_a_quarter", re.compile(r"\b(a )?quarter\b|\b25\s*%|\bchautha(i)?\b", re.IGNORECASE)),
    ("about_half", re.compile(r"\bhalf\b|\b50\s*%|\baadha\b|\baadhe\b", re.IGNORECASE)),
    ("most", re.compile(r"\bmost( of it)?\b|\bmostly\b|\ball of it\b|\bzyada(tar)?\b|\b(75|80|90|100)\s*%", re.IGNORECASE)),
]


def on_equity_text(t: Turn, raw: str) -> None:
    low = raw.lower()
    if not nlu.is_question(raw) and "?" not in raw and len(raw) <= 60:
        hit = next((v for v, rx in EQUITY_TYPED if rx.search(raw)), None)
        if hit:
            return on_equity(t, hit)
    if nlu.is_skip(raw) or "not sure" in low:
        return on_equity(t, None)
    hint = t.say("hint.equity")
    not_an_answer(t, raw, hint)


# ---------------------------------------------------------------- read-back, Sixty, the talk-back

def readback(t: Turn, intro: str = "readback.ask") -> None:
    s = t.s
    keep = {f: getattr(s.person, f) for f in SECOND_LOOK_FIELDS} if s.person and s.second_look else None
    out, pending = tools.read_back(s, s.draft)
    used = (s.deep or {}).get("used")
    if used and used.get("equity_share") is not None and s.person:
        s.person.equity_share = used["equity_share"]
    if keep:                               # a correction after the money check keeps its answers
        for f, v in keep.items():
            setattr(s.person, f, v)
        s.second_look = [i.model_dump() for i in service.second_look.build(s.person)]
    if pending:
        bad = next(x for x in out if x.needs_confirm)
        t.tool_say(bad.text, sources=["read_back"])
        s.draft["edit"] = True
        return ask(t, {"monthly_spend": "spend", "monthly_saving": "save", "savings_so_far": "saved"}[bad.field])
    state.move(s, "readback")
    t.say(intro)
    amount = {x.field: (render.exact(x.rupees_monthly, "read_back").shown + " a month") if x.rupees_monthly is not None
              else render.exact(x.rupees, "read_back").shown for x in out}
    eq = dict(EQUITY).get(s.draft.get("equity") or "", "Not sure")
    t.card("readback", {"rows": [[LABEL["age"], str(s.draft["age"])], [LABEL["spend"], amount["monthly_spend"]],
                                 [LABEL["save"], amount["monthly_saving"]], [LABEL["saved"], amount["savings_so_far"]],
                                 [LABEL["stop"], str(s.draft["stop"])], [LABEL["equity"], eq]],
                        "remembered": intro == "memory.found", "was": s.draft.pop("was", {})})


def talk_back(t: Turn, sx) -> None:
    e, l, goal = sx.freedom_earliest, sx.freedom_latest, age(sx.stop_age, "person")
    if e is None:
        t.say("talk.never", cap=num(75, "product"), goal=goal)
    elif e == l:
        t.say("talk.same", e=age(e, "your_sixty"), goal=goal)
    else:
        t.say("talk.range", e=age(e, "your_sixty"), l=age(l, "your_sixty"), goal=goal)
    if sx.gap_today > 0 and sx.extra_monthly > 0:
        if sx.hand_off:
            t.say("talk.handoff", years=num(sx.stop_age - sx.age, "person"), first=host())
        else:
            t.say("talk.gap", goal=goal, extra=money(sx.extra_monthly, "your_sixty"), first=host())
    se, sl = sx.freedom_step_up_earliest, sx.freedom_step_up_latest
    if se is not None and (e is None or se < e):
        when = age(se, "your_sixty") if se == sl else Val(f"{se} to {age(sl, 'your_sixty').shown}", "your_sixty")
        t.say("talk.stepup", pct=pct(calc.STEP_UP, "assumptions"), when=when)


def show_sixty(t: Turn, name: str | None = None) -> None:
    sx = tools.your_sixty(t.s)
    if name:
        t.say("sample.intro", name=text(name, "sample"))
    else:
        t.say("sixty.intro", sixty=num(60, "product"))
    t.card("sixty", {"sx": sx.model_dump(mode="json"), "name": name.split()[0] if name else None, "id": t.s.turn_seq})
    talk_back(t, sx)


def answer(t: Turn, words: str, hint: str | None = None, during: str | None = None, quiet: bool = False) -> bool:
    """Their own question, answered in three parts by the answer_question tool. False if it hit a limit."""
    try:
        r = tools.answer_question(t.s, words, hint, during)
    except service.Problem as e:
        t.problem(e)
        return False
    t.intent = "question" if r.topic else "question:host"
    src = ["answer_question"]
    if r.general:
        t.tool_say(r.general.text, cites=r.general.cites, sources=src)
    if r.yours:
        t.tool_say(r.yours.text, label="For you", tone="yours", cites=r.yours.cites, sources=src,
                   origin="model" if r.reworded else "tool", template=r.template if r.reworded else None)
    if r.adviser and (not quiet or r.topic is None):
        t.tool_say(r.adviser.text, label=f"Worth asking {first()}", tone="host", cites=r.adviser.cites, sources=src)
    return True


def confirm(t: Turn) -> None:
    show_sixty(t)
    while t.s.pending_q:
        q = t.s.pending_q.pop(0)
        t.say("pending.repeat", q=text(q))
        answer(t, q)
    offer_memory(t)
    offer_coach(t)


# ---------------------------------------------------------------- memory (memory.py, Omega Memory)

def offer_memory(t: Turn) -> None:
    """After the first Sixty, offer once to remember the six answers, with a Remember me button. The default is no:
    nothing is kept unless they tap it or ask, and the offer takes no turn of its own, so the next thing they type
    still answers what comes next. For someone already remembered, a confirmed change replaces the old answer."""
    s = t.s
    if not memory.enabled() or s.sample:
        return
    if s.memory.get("pid"):
        update_memory(t)
        return
    if s.memory.get("asked"):
        return
    s.memory["asked"] = True
    t.say("memory.offer")


def can_remember(s: Session) -> bool:
    """Show Remember me: memory on, answers confirmed, not yet remembered, not a sample person."""
    return memory.enabled() and s.answers_confirmed and not s.memory.get("pid") and not s.sample


def update_memory(t: Turn) -> None:
    s = t.s
    kept, gone = s.memory.setdefault("saved", {}), set(s.memory.get("forgotten", []))
    changed = {k: v for k, v in memory.facts_from_draft(s.draft).items() if kept.get(k) != v and k not in gone}
    if not changed:
        return
    before = dict(kept)
    try:
        memory.save(s.memory["pid"], changed)
    except memory.MemoryDown:
        t.say("memory.down")
        return
    kept.update(changed)
    t.intent = "memory:update"
    t.say("memory.updated")
    if s.memory.get("loaded"):
        since_last(t, before, changed)


def _value_words(k: str, v: dict) -> str:
    """One remembered answer in words: "31", "₹60,000 a month", "about half"."""
    if k == "equity":
        return dict(EQUITY).get(v["value"], "not sure").lower()
    if k in ("age", "stop"):
        return str(v["value"])
    return render.exact(v["value"], "memory").shown + {"month": " a month", "year": " a year"}.get(v.get("period", ""), "")


def _freedom_words(f: dict) -> str:
    return tools.freedom_at(f.get("earliest"), f.get("latest"))


def since_last(t: Turn, before: dict, changed: dict) -> None:
    """What changed since last time, and what it does to their freedom age: both ranges from the calculators."""
    s = t.s
    old_draft = {**s.draft, **memory.draft_from_facts(before)}
    if not all(k in old_draft for k in memory.SLOTS) or s.person is None:
        return
    try:
        old = dataclasses.replace(s, person=None, pending_confirm=[])
        d = old_draft                     # the same reading as the read-back, on last time's answers (not a tool call)
        service.read_answers(old, age=d["age"], stop_age=d["stop"], spend=d["spend"], save=d["save"],
                             spend_period=d.get("spend_period", "month"), save_period=d.get("save_period", "month"),
                             saved=d["saved"], equity=d.get("equity"))
        if old.person is None:
            return
        old.person.equity_share = s.person.equity_share
        was, now = engine.run_planning_engine(old.person)["freedom"], engine.run_planning_engine(s.person)["freedom"]
    except service.Problem:
        return
    names = {"age": "age", "spend": "home spend", "save": "saving", "saved": "savings so far", "stop": "goal age",
             "equity": "in shares"}
    parts = [f"{names[k]} {_value_words(k, v)} (was {_value_words(k, before[k])})" for k, v in changed.items()
             if k in before]
    if not parts:
        return
    move = ("Your freedom age range hasn't moved" if was == now else
            f"Work could become optional {_freedom_words(now)} now; last time it was {_freedom_words(was)}")
    t.tool_say(f"Since last time: {'; '.join(parts)}. {move}.", label="Since last time", tone="yours",
               sources=["your_sixty", "memory"])


MODEL_STAGES = frozenset({"readback", "change", "coach_offer", "coach", "free", "topics"})


def memory_intent(t: Turn, raw: str):
    """The model sorts a message as forget / change / recall / none (it picks the intent and the answers, never a
    number). Only with memory on, in a stage where such a message can come, and not for a bare yes, no or number.
    None when the model is off or unsure: then the narrow rules decide."""
    s = t.s
    if not memory.enabled() or not settings.GATEWAY_KEY or s.stage not in MODEL_STAGES:
        return None
    if nlu.is_yes(raw) or nlu.is_no(raw) or re.fullmatch(r"[\d\s.,₹kKlLakhcrore]+", raw) or memory.has_code(raw):
        return None
    out = llm.memory_intent(raw)
    if out is not None:
        t.via = "model"
    return out


def on_saved_plan(t: Turn) -> None:
    """"Jo plan bataya tha, wo phir se dikhao": what is kept, or how to open it. Never meeting slots (Pankaj, Jan 1)."""
    s = t.s
    t.intent = "memory:plan"
    if s.memory.get("pid"):
        on_what_remembered(t)
    elif s.stage == "intro":
        if memory.enabled():
            state.move(s, "code")
            t.say("memory.plan.code")
            return
        t.say("memory.plan.off")
        return ask(t, "age")
    else:
        t.say("memory.plan.none")
    if s.stage in QUESTIONS:
        t.say(QUESTIONS[s.stage][0])


def on_what_remembered(t: Turn) -> None:
    """"What do you remember about me?": read fresh from Omega Memory, not from this chat's copy."""
    pid = t.s.memory.get("pid")
    t.intent = "memory:what"
    if not pid:
        t.say("memory.recall.none")
        return
    try:
        prof = memory.profile(pid)
    except memory.MemoryDown:
        t.say("memory.down")
        return
    facts, extras = prof["facts"], prof["extras"]
    if not facts and not extras:
        t.say("memory.recall.empty")
        return
    words = {"age": "your age, {v}", "spend": "your home spends {v}", "save": "you save {v}",
             "saved": "your savings so far, {v}", "stop": "you'd like work to be optional from {v}",
             "equity": "in shares or equity funds: {v}"}
    lines = [words[k].format(v=_value_words(k, facts[k])) for k in memory.SLOTS if k in facts]
    lines += [f"{memory.SLOT_WORDS[k]}: {_extra_words(k, extras[k])}" for k in memory.EXTRAS if k in extras]
    t.tool_say("Here's what I remember: " + "; ".join(lines) + ". That's everything: no name, email or phone.",
               label="From Omega Memory", tone="yours", sources=["memory"])
    show_memory_panel(t, quiet=True)


OPS_WORDS = {"remembered": "Kept", "changed": "Changed", "forgot": "Forgot", "code_issued": "Made a return code",
             "recalled_by_code": "Opened with your code", "recalled_by_device": "Opened on this phone",
             "device_saved": "Saved this phone", "device_forgot": "This phone forgot you", "exported": "Downloaded"}


def _extra_words(k: str, v) -> str:
    if k == "dependants":
        n = v.get("count", 0)
        return "no children" if not n else f"{n} {'child' if n == 1 else 'children'}" + (
            f", youngest aged {v['youngest_age']}" if v.get("youngest_age") is not None else "")
    if k == "city":
        return f"{v.get('name', 'not named')} ({CITY_TIER_WORDS.get(v.get('tier', ''), 'tier three')})"
    if k == "goals":
        return _and([f"{calc.GOALS.get(g['kind'], {}).get('label', g['kind']).lower()}, "
                     f"{render.money(g['cost'], 'memory').shown} in {g['years']} years" for g in v])
    if k == "pledge":
        return f"raise saving {round(100 * float(v['pct']))}% each {v['month']}"
    if k == "risk":
        return str(v.get("name", "")).replace("_", " ")
    if k == "holdings":
        return _and([str(h).replace("_", " ") for h in v])
    if k == "topics":
        return _and([str(x).replace("_", " ") for x in v])
    return ""


def _day_words(iso) -> str:
    try:
        d = datetime.fromisoformat(str(iso)).astimezone(timezone(timedelta(hours=5, minutes=30)))
    except ValueError:
        return ""
    return f"{d.day} {d:%b %Y}"


def show_memory_panel(t: Turn, quiet: bool = False) -> None:
    """"What I keep": every kept answer and detail with the day it was told, the value before a change, and the
    journal of what happened (by name only, hash-chained) with each forget's check. Read fresh from Omega."""
    pid = t.s.memory.get("pid")
    t.intent = "memory:panel"
    if not pid:
        if not quiet:
            t.say("memory.recall.none")
        return
    try:
        prof, hist = memory.profile(pid), memory.history(pid)
    except memory.MemoryDown:
        if not quiet:
            t.say("memory.down")
        return
    prev = (prof.get("previous") or {})
    rows = []
    for k in memory.SLOTS:
        if k in prof["facts"]:
            was = (prev.get("facts") or {}).get(k)
            rows.append([LABEL[k], _value_words(k, prof["facts"][k]), _day_words(prof["since"].get(k)),
                         _value_words(k, was) if was and was != prof["facts"][k] else ""])
    for k in memory.EXTRAS:
        if k in prof["extras"]:
            was = (prev.get("extras") or {}).get(k)
            rows.append([memory.SLOT_WORDS[k][5:].capitalize() if memory.SLOT_WORDS[k].startswith("your ")
                         else memory.SLOT_WORDS[k].capitalize(), _extra_words(k, prof["extras"][k]),
                         _day_words(prof["since"].get(k)),
                         _extra_words(k, was) if was and was != prof["extras"][k] else ""])
    events = [[_day_words(e.get("at")), OPS_WORDS.get(e.get("op", ""), e.get("op", "")),
               _and([memory.SLOT_WORDS.get(x, x) for x in e.get("keys") or []]) if e.get("keys") else "",
               "checked" if (e.get("extra") or {}).get("verified") else ""]
              for e in (hist.get("events") or [])][-12:]
    chain = hist.get("chain") or {}
    t.card("memory_panel", {"rows": rows, "events": events, "chain_ok": bool(chain.get("ok")),
                            "checked": int(chain.get("checked") or 0)})


def on_remember_request(t: Turn) -> None:
    """"Remember me": a yes they gave before being asked."""
    s = t.s
    if s.memory.get("pid"):
        t.say("memory.already")
    elif not s.answers_confirmed or s.sample:
        t.say("memory.later", sixty=num(60, "product"))
    else:
        return on_remember(t)
    if s.stage in QUESTIONS:
        t.say(QUESTIONS[s.stage][0])


def on_remember(t: Turn) -> None:
    s = t.s
    facts, extras = memory.facts_from_draft(s.draft), extras_from(s)
    try:
        pid = memory.save(None, facts, extras)
        code, until = memory.code(pid)
    except memory.MemoryDown:
        t.say("memory.down")
        return
    s.memory.update(pid=pid, saved=facts, extras=extras, ask_phone=True)
    t.intent = "memory:yes"
    t.say("memory.saved")
    day = datetime.fromisoformat(until).astimezone(timezone(timedelta(hours=5, minutes=30)))
    t.card("memory_code", {"code": code, "until": f"{day.day} {day:%B %Y}"})
    t.say("memory.code.keep")
    t.say("memory.phone.ask")


def on_code(t: Turn, raw: str) -> None:
    s = t.s
    t.intent = "memory:code"
    if not memory.is_code(raw):
        t.say("memory.code.bad")
        return
    try:
        hit = memory.lookup(raw, s.session_id)
    except memory.TooManyTries:
        t.say("memory.code.locked")
        return
    except memory.MemoryDown:
        t.say("memory.down")
        t.say("intake.intro")
        return ask(t, "age")
    if hit is None:
        t.say("memory.code.bad")
        return
    welcome_back(t, hit)


def welcome_back(t: Turn, hit: dict, everything: bool = False) -> None:
    """Back by code or by this phone: refill the answers and the kept plan details, say what they planned last time,
    and read the answers back for a yes before anything is worked out."""
    s = t.s
    found = memory.draft_from_facts(hit["facts"])
    s.draft.update(found)
    extras = {k: v for k, v in (hit.get("extras") or {}).items() if k in memory.EXTRAS}
    s.memory = {"pid": hit["person_id"], "saved": memory.facts_from_draft(found), "loaded": True, "asked": True,
                "recalled": memory.facts_from_draft(found), "extras": extras, "since": hit.get("since") or {},
                "last": {"facts": memory.facts_from_draft(found), "extras": extras, "since": hit.get("since") or {},
                         "previous": hit.get("previous")}}
    lf = {k: extras[k] for k in ("dependants", "city") if extras.get(k)}
    if lf:
        s.memory["life"] = lf
    picked_up(t, extras, everything)
    missing = [f for f in memory.REQUIRED if f not in s.draft]
    s.draft.setdefault("equity", None)           # optional: not kept means they weren't sure, shown as Not sure
    if not missing:
        return readback(t, "memory.found")
    t.say("memory.found.part")
    ask(t, missing[0])


def picked_up(t: Turn, extras: dict, everything: bool = False) -> None:
    """What they planned last time, so a return visit starts from it: goals and the saving promise, in one line.
    everything: they asked for their saved plan, so their family and city are named too."""
    life_kept = [_extra_words(k, extras[k]) for k in ("dependants", "city") if everything and extras.get(k)]
    if life_kept:
        t.tool_say("Kept from last time: " + "; ".join(life_kept) + ".", label="From your last visit", tone="yours",
                   sources=["memory"])
    parts = []
    for g in extras.get("goals") or []:
        label = calc.GOALS.get(g["kind"], {}).get("label", g["kind"].replace("_", " "))
        parts.append(f"{label.lower()} of {render.money(g['cost'], 'memory').shown} in {g['years']} years")
    p = extras.get("pledge")
    if p:
        parts.append(f"a promise to raise your saving by {round(100 * float(p['pct']))}% each {p['month']}")
    if extras.get("risk"):
        parts.append(f"a {extras['risk']['name'].replace('_', ' ')} risk profile")
    if not parts:
        return
    t.tool_say(f"Last time you planned {_and(parts)}. I've kept them, and we can pick up from there.",
               label="From your last visit", tone="yours", sources=["memory"])


def same_person_hold(t: Turn, n: int) -> bool:
    """Back with someone's code or phone, but the age is far from theirs ("31" against a kept 45, allowing for the
    years since): ask "are you the same person?" before anything changes. True when held."""
    s = t.s
    if not s.memory.get("loaded") or s.memory.get("same_ok"):
        return False
    kept = ((s.memory.get("recalled") or {}).get("age") or {}).get("value")
    if not isinstance(kept, int):
        return False
    since = (s.memory.get("since") or {}).get("age")
    try:
        years = max(0, (datetime.now(UTC) - datetime.fromisoformat(str(since))).days // 365)
    except ValueError:
        years = 0
    if abs(n - (kept + years)) <= 2:
        return False
    s.memory["identity"] = {"age": n}
    t.intent = "memory:same_person?"
    t.say("memory.same_person", kept=age(kept + years, "memory"), new=age(n, "person"))
    return True


def on_same_person(t: Turn, yes: bool) -> None:
    s = t.s
    held = s.memory.pop("identity", None) or {}
    if yes:
        s.memory["same_ok"] = True
        t.intent = "memory:same_person:yes"
        if held.get("age") is not None and on_correction(t, "age", str(held["age"]), "to"):
            return
        return to_menu(t, quiet=True)
    # Not the same person: nothing kept is touched, and this chat lets go of their answers.
    t.intent = "memory:same_person:no"
    for name in ("draft", "mc", "book", "plans"):
        setattr(s, name, {})
    s.person, s.answers_confirmed = None, False
    s.memory = {"asked": True}
    s.stage = "intro"          # a reset to the start: nothing of the other person's answers is left to move from
    t.say("memory.same.no")


def erase_followup(t: Turn) -> None:
    """A forget that was queued: try it now, and tell them once it's done (never before the memory service says so)."""
    s = t.s
    pid, names = s.memory.get("pid"), s.memory.get("erase_pending") or []
    if not pid:
        s.memory.pop("erase_pending", None)
        return
    erase.drain(person=pid)
    if erase.pending(pid):
        return
    s.memory.pop("erase_pending", None)
    if names == ["*"]:
        s.memory = {"asked": True}
        DEVICE_OUT.set(("clear", ""))
        t.say("memory.forget.done_later.all")
    else:
        for f in names:
            drop_from_chat(s, f)
        t.say("memory.forget.done_later", what=text(_and([memory.SLOT_WORDS[f] for f in names]), "copy"))


ITS_ME = re.compile(r"\b(it'?s me|that'?s me|main hi hoon|main hoon|mai hi hu|haan ji|yes it is|that is me)\b", re.IGNORECASE)
NOT_ME = re.compile(r"\b(not me|nahi main nahi|main nahi|someone else|koi aur)\b", re.IGNORECASE)


def device_hello(t: Turn) -> None:
    """A new chat on a phone that kept a sealed device cookie: ask "is this you?" and show nothing until they say yes.
    A shared phone is the reason it always asks, and why "No" makes this phone forget, not the person."""
    token = DEVICE_IN.get()
    if not token or not memory.enabled():
        return
    try:
        hit = memory.device_recall(token, t.s.session_id)
    except (memory.MemoryDown, memory.TooManyTries):
        return
    if hit is None:
        DEVICE_OUT.set(("clear", ""))           # replaced, expired or forgotten: drop the stale cookie
        return
    t.s.memory["device_hit"] = hit
    t.intent = "memory:device_ask"
    t.say("memory.device.ask")


def device_not_me(t: Turn) -> None:
    hit = t.s.memory.pop("device_hit", None) or {}
    t.intent = "memory:device_no"
    DEVICE_OUT.set(("clear", ""))
    try:
        if hit.get("person_id"):
            memory.device_forget(hit["person_id"])
    except memory.MemoryDown:
        pass
    t.say("memory.device.no")


def on_keep_phone(t: Turn, yes: bool) -> None:
    """"Is this your own phone?": off unless they say yes, since a shared phone would show the next person their
    answers after one tap. The return code works either way."""
    s = t.s
    t.intent = "memory:phone:" + ("yes" if yes else "no")
    if yes and s.memory.get("pid"):
        try:
            token, _ = memory.device(s.memory["pid"])
        except memory.MemoryDown:
            t.say("memory.down")
            return
        DEVICE_OUT.set(("set", token))
        s.memory["device"] = True
        t.say("memory.phone.yes")
    else:
        t.say("memory.phone.no")
    if s.stage in QUESTIONS:
        t.say(QUESTIONS[s.stage][0])
    elif s.stage == "coach_offer":
        t.say("coach.offer", first=host())


def on_device_forget(t: Turn) -> None:
    """"Not on this phone": the phone forgets them; the answers and the return code stay."""
    pid = t.s.memory.get("pid")
    t.intent = "memory:device_forget"
    DEVICE_OUT.set(("clear", ""))
    if pid:
        try:
            memory.device_forget(pid)
        except memory.MemoryDown:
            t.say("memory.down")
            return
    t.s.memory.pop("device", None)
    t.say("memory.device.forgot")


def _kept_words(s: Session, f: str) -> str:
    """"your savings so far of ₹5,00,000": what one remembered answer is, with its value, for the forget question."""
    if f in memory.EXTRAS and (s.memory.get("extras") or {}).get(f) is not None:
        return f"{memory.SLOT_WORDS[f]} ({_extra_words(f, s.memory['extras'][f])})"
    v = s.memory.get("saved", {}).get(f)
    if not v:
        return memory.SLOT_WORDS[f]
    if f == "equity":
        return f"your shares answer, {dict(EQUITY).get(v['value'], 'not sure').lower()}"
    if f in ("age", "stop"):
        return {"age": f"your age, {v['value']}", "stop": f"the age you'd like work to be optional, {v['value']}"}[f]
    per = {"month": " a month", "year": " a year"}.get(v.get("period", ""), "")
    amount = render.exact(v["value"], "memory").shown + per
    return {"spend": f"what your home spends, {amount}", "save": f"what you save, {amount}",
            "saved": f"your savings so far of {amount}"}[f]


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def on_forget(t: Turn, everything: bool, fields: list[str]) -> None:
    """A forget is asked first, naming what will go; nothing is erased until they say yes (forget_yes)."""
    s, pid = t.s, t.s.memory.get("pid")
    t.intent = "memory:forget:" + ("all" if everything else ",".join(fields))
    if not pid:
        t.say("memory.forgot.none")
    else:
        kept = [f for f in fields if f in s.memory.get("saved", {}) or f in (s.memory.get("extras") or {})]
        if not everything and not kept:
            t.say("memory.forgot.nothing", what=text(_and([memory.SLOT_WORDS[f] for f in fields]), "copy"))
        else:
            s.memory["pending_forget"] = "all" if everything else kept
            words = ("everything I keep about you: your answers and your return code" if everything else
                     _and([_kept_words(s, f) for f in kept]))
            t.tool_say(f"Forget {words}?", sources=["memory"])
            return
    if s.stage in QUESTIONS:
        t.say(QUESTIONS[s.stage][0])


def forget_now(t: Turn) -> None:
    """Their yes to the forget question."""
    s = t.s
    what, pid = s.memory.pop("pending_forget", None), s.memory.get("pid")
    if not what or not pid:
        return
    try:
        if what == "all":
            memory.forget_all(pid)
            DEVICE_OUT.set(("clear", ""))
            t.card("memory_forgotten", {})
            return clear_chat(t)
        for f in what:
            memory.forget(pid, f)
            drop_from_chat(s, f)
        s.memory["forgotten"] = sorted({*s.memory.get("forgotten", []), *what})
        t.say("memory.forgot", what=text(_and([memory.SLOT_WORDS[f] for f in what]), "copy"),
              them=text("them" if len(what) > 1 else "it", "copy"))
    except memory.MemoryDown:
        # Never lost, never claimed: queued until Omega erases it and checks (erase.py), and said so plainly.
        names = ["*"] if what == "all" else list(what)
        erase.queue(pid, names)
        s.memory["erase_pending"] = names
        if what != "all":
            s.memory["forgotten"] = sorted({*s.memory.get("forgotten", []), *what})
        t.intent = "memory:forget:queued"
        t.say("memory.forget.queued")
    if s.stage in QUESTIONS:
        t.say(QUESTIONS[s.stage][0])


def drop_from_chat(s: Session, f: str) -> None:
    """After a forget is erased and checked: this chat's own copy goes too, whether the forget ran now or from the
    queue. The record and reply cache lose the value; a forgotten detail is no longer known or used here."""
    scrub_record(s, f)
    s.memory.get("saved", {}).pop(f, None)
    s.memory.get("extras", {}).pop(f, None)
    (s.memory.get("recalled") or {}).pop(f, None)
    if f in ("dependants", "city"):
        (s.memory.get("life") or {}).pop(f, None)
        if s.person is not None:
            if f == "city":
                s.person.city_tier = None
            else:
                s.person.dependants, s.person.youngest_dependant_age = None, None


def scrub_record(s: Session, f: str) -> None:
    """Forget means everywhere a copy could linger: the typed answer and its shown value leave this chat's
    transcript and the double-tap reply cache too. The chat itself still uses the answer until it ends (they're told)."""
    kept = (s.memory.get("saved") or {}).get(f)
    shown = {_value_words(f, kept)} if kept else set()
    if kept and f not in ("age", "stop", "equity"):
        shown.add(render.exact(kept["value"], "memory").shown)
    typed = {e["in"] for e in s.transcript if str(e.get("intent", "")).endswith((f"answer:{f}", f"correction:{f}"))
             and isinstance(e.get("in"), str) and not e["in"].startswith("[")}
    needles = sorted({x for x in shown | typed if x and len(x) >= 2}, key=len, reverse=True)
    if needles:
        for e in s.transcript:
            if isinstance(e.get("in"), str) and any(n in e["in"] for n in needles):
                e["in"] = "[forgotten at their request]"
            for m in e.get("out") or []:
                if m.get("text") and any(n in m["text"] for n in needles):
                    m["text"] = "[forgotten at their request]"
    s.seen = {}


def clear_chat(t: Turn) -> None:
    """"Forget me" also clears this chat's own answers, unless the host already has them for a meeting or an email
    they asked for: then that stays with the host, and they are told so and how to delete it too."""
    s = t.s
    if s.booking or REPO.contact(s.session_id):
        s.memory = {"asked": True}
        t.say("memory.forgot.all.host", first=text(first(), "host profile"))
        return
    for name in ("draft", "mc", "book", "deep", "plans", "seen"):
        setattr(s, name, {})
    for name in ("pending_confirm", "questions", "second_look", "discovery", "cues", "pending_q", "badges"):
        setattr(s, name, [])
    s.quotes, s.person, s.answers_confirmed, s.sample = {}, None, False, None
    s.memory = {"asked": True}
    s.transcript = [{"turn": s.turn_seq, "at": datetime.now(UTC).isoformat(timespec="seconds"),
                     "note": "forget me: this chat's answers were cleared"}]
    s.stage = "intro"          # a reset to the start, not a move: nothing of the old conversation is left to move from
    t.say("memory.forgot.all.chat")


# ---------------------------------------------------------------- facts said in passing (life.py)

LIFE_STAGES = frozenset({"coach_offer", "coach", "free", "topics"})
SELF_WORDS = {"age": "your age", "spend": "what your home spends", "save": "what you save each month",
              "saved": "your savings so far", "stop": "the age you'd like work to be optional", "equity":
              "how much is in shares", "dependants": "your family", "city": "your city", "goals": "your goals",
              "pledge": "your saving promise", "risk": "your risk profile", "holdings": "what you own"}
CITY_TIER_WORDS = {"metro": "metro", "tier2": "tier two"}
MONTH3 = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_TOPIC_ID = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


def life_turn(t: Turn, raw: str) -> str | None:
    """A fact said in passing. "done": answered, nothing more this turn. "noted": kept or declined in a line, and the
    message still goes on to the stage (a coach answer stays a coach answer). None: not one of these."""
    s = t.s
    if s.stage not in LIFE_STAGES:
        return None
    q = life.asks_about(raw)
    if q:
        answer_self(t, q)
        return "done"
    if s.memory.get("loaded") and life.plain_age(raw) is not None:
        on_correction(t, "age", raw)                    # opened with a code: a far age asks first (Pankaj 6)
        return "done"
    fam = life.family(raw)
    if life.expecting(raw) and not _life(s).get("expecting"):
        if fam is not None and not fam.get("grown"):
            note_family(t, fam)
        note_expecting(t)
        return "noted"
    goal = life.goal_said(raw) if s.stage in ("free", "topics") and s.person is not None else None
    if goal is not None and goal_in_passing(t, goal, raw):
        return "done"
    if fam is not None and fam.get("grown"):
        s.memory["grown_ask"] = fam                     # grown or earning: ask before counting them (Pankaj 5)
        t.intent = "life:dependants:ask"
        t.say("life.family.grown")
        return "done"
    if fam is not None:
        note_family(t, fam)
        return "noted"
    place = life.city(raw)
    if place is not None:
        note_city(t, *place)
        return "noted"
    two = life.either(raw) if s.answers_confirmed else None
    if two is not None:
        field, a, b = two
        s.memory["either"] = {"field": field, "a": a, "b": b}
        t.intent = f"life:either:{field}"
        t.say("life.either", what=text(SELF_WORDS[field], "copy"), a=text(a, "person"), b=text(b, "person"))
        return "done"
    kind = life.not_kept(raw)
    if kind is not None:
        t.intent = f"life:not_kept:{kind}"
        t.say(f"life.not_kept.{kind}", first=host())
        return "noted" if s.stage == "coach" else "done"
    return None


def _life(s: Session) -> dict:
    return s.memory.setdefault("life", {})


def note_family(t: Turn, fam: dict, replace: bool = False) -> None:
    s, kept = t.s, ({} if replace else _life(t.s).get("dependants") or {})
    count = fam["count"] if fam["count"] is not None else max(int(kept.get("count") or 0), len(fam["ages"]) or 1)
    ages = fam["ages"] + ([kept["youngest_age"]] if kept.get("youngest_age") is not None and count > len(fam["ages"]) else [])
    dep: dict = {"count": count}
    if count and ages:
        dep["youngest_age"] = min(ages)
    _life(s)["dependants"] = dep
    _told_again(s, "dependants")
    t.intent = "life:dependants"
    if s.person is not None:
        s.person.dependants, s.person.youngest_dependant_age = count, dep.get("youngest_age")
    if not count:
        t.say("life.family.none")
    elif "youngest_age" in dep:
        t.say("life.family.age", count=num(count, "person"), kids=text("child" if count == 1 else "children", "copy"),
              young=num(dep["youngest_age"], "person"))
    else:
        t.say("life.family", count=num(count, "person"), kids=text("child" if count == 1 else "children", "copy"))
    remember_extras(t)


def note_expecting(t: Turn) -> None:
    """A baby on the way: one more child, the youngest aged zero, counted once a chat. Nothing about the pregnancy
    itself is kept or said back."""
    s = t.s
    kept = _life(s).get("dependants") or {}
    have = int(kept["count"]) if kept.get("count") is not None else int(getattr(s.person, "dependants", None) or 0)
    dep = {"count": have + 1, "youngest_age": 0}
    _life(s)["dependants"], _life(s)["expecting"] = dep, True
    _told_again(s, "dependants")
    t.intent = "life:dependants:expecting"
    if s.person is not None:
        s.person.dependants, s.person.youngest_dependant_age = dep["count"], 0
    t.say("life.family.expecting", count=num(dep["count"], "person"),
          kids=text("child" if dep["count"] == 1 else "children", "copy"))
    remember_extras(t)


def goal_in_passing(t: Turn, g: dict, raw: str) -> bool:
    """A goal said in passing runs the goal planner with what they said: "Beti ki shaadi 4-5 saal mein, approx 25 lakh
    budget" plans a wedding of ₹25 lakh in 4 years (the sooner end, said so); "budget 25 nahi, 35 lakh" updates the
    wedding goal they have. What is missing is asked, as the goal flow asks it. False when nothing was used."""
    s = t.s
    have = next((x for x in s.plans.get("goals") or [] if x["kind"] == g["kind"]), None)
    cost = None
    if g["amount"]:
        r = nlu.read_money(g["amount"])
        cost = float(nlu.rupees(r)) if r is not None and r.sure and nlu.rupees(r) > 0 else None
    years = g["years"] if g["years"] is not None and 1 <= g["years"] <= calc.GOAL_MAX_YEARS else None
    if cost is None and years is None:
        return False
    if cost is None and have is None:
        t.intent = "goal:said"
        state.move(s, "goal_kind")
        goal_kind(t, g["kind"])
        s.plans["goal_draft"]["years_said"] = years
        return True
    cost = cost if cost is not None else float(have["cost_today"])
    if years is None and have is None:
        t.intent = "goal:said"
        state.move(s, "goal_kind")
        state.move(s, "goal_amt")
        s.plans["goal_draft"] = {"kind": g["kind"], "cost": cost}
        state.move(s, "goal_years")
        t.say("goal.years")
        return True
    years = years if years is not None else int(have["years"])
    t.intent = "goal:updated" if have else "goal:said"
    if g["range"]:
        t.say("goal.range", a=num(g["range"][0], "person"), b=num(g["range"][1], "person"))
    if have and cost != float(have["cost_today"]):
        t.say("goal.updated", goal=text(calc.GOALS[g["kind"]]["label"].lower(), "copy"), amount=money(cost, "person"))
    state.move(s, "goal_kind")
    state.move(s, "goal_amt")
    state.move(s, "goal_years")
    s.plans["goal_draft"] = {"kind": g["kind"], "cost": cost}
    on_goal_years(t, str(years))
    if nlu.is_question(raw):                          # "Kahan rakhun paisa?": where to keep it is for the host
        try:
            r = tools.answer_question(s, raw)
        except service.Problem:
            return True
        t.tool_say(r.adviser.text, label=f"Worth asking {first()}", tone="host", cites=r.adviser.cites,
                   sources=["answer_question"])
    return True


def note_city(t: Turn, name: str, tier: str | None) -> None:
    s = t.s
    t.intent = "life:city"
    if tier is None:
        t.say("life.city.unknown", city=text(name, "person"))
        return
    _life(s)["city"] = {"tier": tier, "name": name}
    _told_again(s, "city")
    if s.person is not None:
        s.person.city_tier = tier
    t.say("life.city", city=text(name, "person"), tier=text(CITY_TIER_WORDS[tier], "copy"))
    remember_extras(t)


def answer_self(t: Turn, key: str) -> None:
    """"What's my age?", "where do I live?", "what's my blood group?": from what they told us, or "I don't know"."""
    s = t.s
    t.intent = f"life:asks:{key}"
    if key == "?name":
        return t.say("life.unknown.name")
    if key.startswith("?"):
        return t.say("life.unknown", thing=text("your " + key[1:].strip(), "person"))
    value = _self_value(s, key)
    if value is None:
        return t.say("life.self.none", what=text(SELF_WORDS[key], "copy"))
    from_memory = bool(s.memory.get("loaded")) and key in (s.memory.get("recalled") or {})
    t.say("life.self.memory" if from_memory else "life.self", what=text(SELF_WORDS[key], "copy"), value=value)


def _self_value(s: Session, key: str) -> Val | None:
    if key in memory.SLOTS:
        if key not in s.draft:
            return None
        v = memory.facts_from_draft({k: s.draft[k] for k in (key, f"{key}_period") if k in s.draft}).get(key)
        return text(_value_words(key, v), "person") if v else None
    lf = _life(s)
    if key == "dependants" and lf.get("dependants"):
        d = lf["dependants"]
        words = "no children" if not d["count"] else f"{d['count']} {'child' if d['count'] == 1 else 'children'}" + (
            f", the youngest aged {d['youngest_age']}" if d.get("youngest_age") is not None else "")
        return text(words, "person")
    if key == "city" and lf.get("city"):
        return text(lf["city"]["name"], "person")
    if key == "goals" and s.plans.get("goals"):
        return text(_and([f"{g['label'].lower()} in {g['years']} years" for g in s.plans["goals"]]), "goal_plan")
    if key == "pledge" and s.plans.get("promise"):
        p = s.plans["promise"]
        return text(f"raise your saving by {round(100 * p['step_up'])}% each {p['month']}", "promise")
    if key == "risk" and (s.deep.get("risk") or {}).get("name"):
        return text(s.deep["risk"]["name"].lower(), "risk_profile")
    return None


def on_either(t: Turn, value: str | None) -> None:
    pick = t.s.memory.pop("either", None)
    if not pick or value not in (pick["a"], pick["b"]):
        return to_menu(t, quiet=True)
    if not on_correction(t, pick["field"], value, "to"):
        t.say("life.either.kept", what=text(SELF_WORDS[pick["field"]], "copy"))


def extras_from(s: Session) -> dict:
    """The plan details Hello60 may keep with the same consent, in the memory service's structured form: numbers,
    short ids and choices only. Never a scheme name, a folio or anything they typed in their own words."""
    out: dict = {}
    lf = s.memory.get("life") or {}
    if lf.get("dependants") is not None:
        out["dependants"] = dict(lf["dependants"])
    if lf.get("city"):
        out["city"] = dict(lf["city"])
    goals = [{"kind": g["kind"], "cost": round(g["cost_today"]), "years": int(g["years"])}
             for g in (s.plans.get("goals") or []) if _TOPIC_ID.match(str(g.get("kind", ""))) and g.get("cost_today")]
    if goals:
        out["goals"] = goals[-3:]
    p = s.plans.get("promise")
    if p and 0 < float(p.get("step_up", 0)) <= 0.5 and str(p.get("month", ""))[:3] in MONTH3:
        out["pledge"] = {"pct": float(p["step_up"]), "month": str(p["month"])[:3]}
    risk = (s.deep.get("risk") or {}).get("profile")
    if risk and _TOPIC_ID.match(str(risk)):
        out["risk"] = {"name": str(risk)}
    # The kinds of investments only, never amounts: the offer says "types only, no amounts" (Pankaj, Jan 2).
    kinds = sorted({str(h.get("asset") or "other") for h in s.deep.get("holdings") or []
                    if _TOPIC_ID.match(str(h.get("asset") or "other"))})
    if kinds:
        out["holdings"] = kinds[:12]
    topics = list(dict.fromkeys(q["topic"] for q in s.questions if q.get("topic") and _TOPIC_ID.match(str(q["topic"]))))
    if topics:
        out["topics"] = topics[-12:]
    return out


def _told_again(s: Session, key: str) -> None:
    """Told again after a forget: that is a new yes for this one detail."""
    if key in s.memory.get("forgotten", []):
        s.memory["forgotten"] = [k for k in s.memory["forgotten"] if k != key]


def remember_extras(t: Turn) -> None:
    """For someone remembered: keep the plan details that changed. Quiet unless it's new; never blocks the chat."""
    s = t.s
    pid = s.memory.get("pid")
    if not pid or not memory.enabled():
        return
    gone, kept = set(s.memory.get("forgotten", [])), s.memory.setdefault("extras", {})
    changed = {k: v for k, v in extras_from(s).items() if kept.get(k) != v and k not in gone}
    if not changed:
        return
    try:
        memory.save(pid, {}, changed)
    except memory.MemoryDown:
        return
    new = [k for k in changed if k not in kept]
    kept.update(changed)
    if any(k in ("dependants", "city") for k in new):
        t.say("life.remembered")


def offer_coach(t: Turn) -> None:
    state.move(t.s, "coach_offer")
    t.say("coach.offer", first=host())


# ---------------------------------------------------------------- coach

def show_coach(t: Turn, q: dict, reflect: bool = True) -> None:
    state.move(t.s, "coach")
    if reflect and q.get("reflect"):
        t.tool_say(q["reflect"], sources=["coach_next"])
    t.tool_say(q["text"], label=f"Question {q['turn']} of {q['max_turns']}", sources=["coach_next"])


def coach_step(t: Turn) -> None:
    q = tools.coach_next(t.s)
    if q["done"]:
        r = q.get("reflect")
        if r and r not in ("Thank you.", "Shukriya."):
            t.tool_say(r, sources=["coach_next"])
        else:
            t.say("coach.done", first=host())
        return to_menu(t)
    show_coach(t, q)


def on_coach(t: Turn, raw: str | None, skip: bool = False) -> None:
    q = tools.coach_next(t.s)
    if q["done"]:
        return coach_step(t)
    if raw and not skip and nlu.is_question(raw):        # a question, not an answer: answer it, then ask again
        if answer(t, raw, during="coach", quiet=True):
            t.say("coach.back")
            show_coach(t, tools.coach_next(t.s), reflect=False)
        return
    tools.coach_record(t.s, q["question_id"], raw, skip or not raw)
    t.intent = "coach:skip" if skip or not raw else "coach:answer"
    coach_step(t)


# ---------------------------------------------------------------- after the result

def to_menu(t: Turn, quiet: bool = False) -> None:
    state.move(t.s, "free")
    if not quiet:
        t.say("menu.ask")


def save_for_host(t: Turn, raw: str, topic: str) -> None:
    t.s.questions.append({"text": redact_pii(raw.strip()[:500]), "topic": topic, "yours": None})


def on_market(t: Turn, raw: str) -> bool:
    """Facts about the markets with source and time, or a kind no to a forecast. True if it was that kind of ask."""
    if market.is_forecast_question(raw) and (market.is_market_question(raw) or "invest" in raw.lower()):
        t.intent = "market:forecast"
        save_for_host(t, raw, "market_forecast")
        t.say("market.forecast", first=host())
        return True
    if not market.is_market_question(raw):
        return False
    t.intent = "market:facts"
    facts, missing = tools.market_now(raw)
    for f in facts:
        t.tool_say(f"{f.text} Source: {f.source}, {f.as_of}.", sources=["market_now"])
    if missing:
        t.say("market.missing", what=text(", ".join(missing), "market_now"))
    if facts:
        t.say("market.note", first=host())
    save_for_host(t, raw, "market")
    return True


def on_free(t: Turn, raw: str) -> None:
    forecast = market.is_forecast_question(raw)                    # "will it crash next year?" is never answered
    if topics.facts_topic(raw) and not forecast and not nlu.read_whatif(raw):   # a general fact (Pankaj 9)
        answer(t, raw)
        return to_menu(t, quiet=True)
    if on_market(t, raw):
        return to_menu(t, quiet=True)
    wi = nlu.read_whatif(raw)
    if wi and t.s.person and t.s.answers_confirmed:
        return whatif_words(t, wi, raw)
    want = nlu.wants(raw)
    if want is None and not nlu.is_question(raw) and settings.GATEWAY_KEY:
        routed = llm.route_message(raw)
        if routed and routed != "other":
            want, t.via = {"question": None}.get(routed, routed), "model"
    if want == "book":
        return start_booking(t)
    if want == "check":
        return start_check(t) if not t.s.second_look else answer(t, raw)
    if want == "thanks":
        t.intent = "thanks"
        t.say("thanks", first=host())
        return to_menu(t, quiet=True)
    if want == "topics":
        return show_topics(t)
    if want == "share":
        return share(t)
    answer(t, raw)
    to_menu(t, quiet=True)


def whatif_words(t: Turn, wi: dict, raw: str) -> None:
    """A what-if asked in words: say back what was understood, then the what_if tool's answer."""
    t.intent = "whatif"
    state.move(t.s, "free")
    p = t.s.person
    if "unsure_amount" in wi and "extra" not in wi:
        v = float(wi["unsure_amount"])
        return t.say("unit.type", a=render.exact(v * 1_000, "person"), b=render.exact(v * 1_00_000, "person"))
    if "save_total" in wi:                                      # "to 30k" is the new total, not 30k more
        wi["extra"] = wi["save_total"] - round(p.monthly_saving)
        if wi["extra"] <= 0:
            return t.say("whatif.not_more", now=money(p.monthly_saving, "person"))
    if wi.get("extra", 0) > p.monthly_spend + p.monthly_saving and not nlu.says_how_often(raw):
        return t.say("whatif.how_often", amount=render.exact(wi["extra"], "person"), first=host())
    if "stop_age" in wi and not p.age < wi["stop_age"] <= 75:
        return t.say("range.stop", lo=num(p.age + 1, "person"), hi=num(75, "product"))
    if wi.get("step_up", 0) > 0.15:
        wi["step_up"] = 0.15
    parts = []
    if wi.get("extra"):
        parts.append(f"{money(wi['extra'], 'person').shown} more a month")
    if wi.get("step_up"):
        parts.append(f"raising your saving {round(100 * wi['step_up'])}% a year")
    if wi.get("stop_age"):
        parts.append(f"stopping at {wi['stop_age']}")
    if wi.get("delay"):
        parts.append(f"starting in {wi['delay']} year{'s' if wi['delay'] > 1 else ''}")
    r = tools.what_if(t.s, int(wi.get("extra", 0)), float(wi.get("step_up", 0.0)), wi.get("stop_age"),
                      int(wi.get("delay", 0)))
    t.say("whatif.read", levers=text(", ".join(parts), "person"))
    t.say("whatif.result", freedom=text(tools.freedom_at(r["earliest"], r["latest"]), "what_if"),
          sixty=text(r["sixty"], "what_if"))
    if r["wait"]:
        n = r["wait"]["years"]
        t.say("whatif.wait", wait=num(r["wait"]["wait"], "what_if"), years=text(f"{n} year{'s' if n > 1 else ''}", "what_if"))
    t.say("whatif.more")


def show_topics(t: Turn) -> None:
    state.move(t.s, "topics")
    t.say("topics.ask")


def share(t: Turn) -> None:
    t.intent = "share"
    t.say("share.intro")
    t.tool_say(share_text(t.s), tone="quiet", sources=["your_sixty"])
    to_menu(t, quiet=True)


# ---------------------------------------------------------------- money check

def start_check(t: Turn) -> None:
    lf = t.s.memory.get("life") or {}
    known: dict = {}
    if lf.get("dependants") is not None:                 # told in passing, or kept from last time: not asked again
        known["dependants"] = str(min(int(lf["dependants"]["count"]), 4))
        if lf["dependants"].get("youngest_age") is not None:
            known["youngest"] = int(lf["dependants"]["youngest_age"])
    if lf.get("city"):
        known["city"] = lf["city"]["name"]
    t.s.mc = {"at": 0, "answers": known}
    state.move(t.s, "mc")
    t.intent = "check"
    t.say("mc.intro", n=num(len(MC), "product"))
    mc_ask(t)


def mc_ask(t: Turn) -> None:
    while t.s.mc["at"] < len(MC) and MC[t.s.mc["at"]][0] in t.s.mc["answers"]:
        t.s.mc["at"] += 1                                       # already told: skip it
    if t.s.mc["at"] >= len(MC):
        return mc_submit(t)
    at = t.s.mc["at"]
    t.say(f"mc.{MC[at][0]}", label=fill("mc.label", i=num(at + 1, "product"), n=num(len(MC), "product")).text)


def mc_set(t: Turn, value: str | None) -> None:
    fid = MC[t.s.mc["at"]][0]
    if value is not None:
        t.s.mc["answers"][fid] = value
    t.s.mc["at"] += 1
    a = t.s.mc["answers"]
    if t.s.mc["at"] < len(MC) and MC[t.s.mc["at"]][0] == "emi_ends" and not _has_emis(a.get("emis")):
        t.s.mc["at"] += 1                                       # no EMIs: nothing to ask about when they end
    if t.s.mc["at"] < len(MC):
        return mc_ask(t)
    mc_submit(t)


def _has_emis(v: str | None) -> bool:
    r = nlu.read_money(v) if v else None
    return bool(r and r.value > 0)


def mc_submit(t: Turn) -> None:
    a = t.s.mc["answers"]
    ends = a.get("emi_ends")
    stop = t.s.person.stop_age if t.s.person else None
    was_hand_off = bool(t.s.person and calc.needs_hand_off(t.s.person))
    try:
        items = tools.money_check(t.s, a, emi_end_age=stop + int(ends) if stop and ends in ("5", "10") else None)
    except service.Problem as e:
        t.problem(e)
        t.s.mc = {"at": 0, "answers": {}}
        t.say("mc.intro", n=num(len(MC), "product"))
        return mc_ask(t)
    if _has_emis(a.get("emis")) and t.s.person:
        t.say("mc.emi_after" if t.s.person.emi_end_age else "mc.emi_before", stop=age(t.s.person.stop_age, "person"))
    if was_hand_off and t.s.person and not calc.needs_hand_off(t.s.person):
        t.say("mc.gap_smaller")                                 # never leave the earlier "may not close" standing
    t.say("mc.done", check=text(check_name().lower(), "host profile"), first=host())
    t.card("check", {"items": [i.model_dump() for i in items]})
    to_menu(t, quiet=True)
    if settings.deeper_look() and not t.s.deep.get("offered") and not t.s.deep.get("risk"):
        t.s.deep["offered"] = True
        t.say("deep.offer", first=host())


def _cash_looks_high(t: Turn, cash: int) -> bool:
    """Cash is part of savings so far, so more cash than savings is asked about once. The same amount again is taken,
    and so is a small bank balance (up to a month's spending) that people don't think of as savings."""
    p = t.s.person
    if p is None or cash <= p.savings_so_far + p.monthly_spend or t.s.mc.get("cash_asked") == cash:
        return False
    t.s.mc["cash_asked"] = cash
    return True


def on_mc_text(t: Turn, raw: str) -> None:
    fid, kind, opts = MC[t.s.mc["at"]]
    if t.s.mc["at"] >= 2 and nlu.is_enough(raw):                # the same as tapping "That's enough"
        return mc_submit(t)
    if nlu.is_skip(raw):
        return mc_set(t, None)
    if kind == "text":
        return mc_set(t, redact_pii(raw.strip())[:40])
    if kind == "money":
        r = nlu.read_money(raw)
        if r is None:
            got = model_read(t, raw, "an amount of money in rupees")
            r = nlu.read_money(got) if got else None
        if r is None:
            t.say("mc.hint.money", eg=text("2 lakh", "example"))
            return
        if r.unclear:
            t.say("hint.total")
            return
        if not r.sure:
            t.say("unit.type", a=render.exact(r.value * 1_000, "person"), b=render.exact(r.value * 1_00_000, "person"))
            return
        if fid == "emis" and t.s.person and nlu.rupees(r) > t.s.person.monthly_spend:   # checked now, not at the end
            t.tool_say("Your monthly spend already includes EMIs, so EMIs can't be larger than it. Please check "
                       "either number.", tone="warn", sources=["service"])
            return
        if fid == "liquid_cash" and _cash_looks_high(t, nlu.rupees(r)):
            t.say("mc.cash_high", cash=render.exact(nlu.rupees(r), "person"),
                  saved=render.exact(t.s.person.savings_so_far, "person"))
            return
        if r.parts:
            t.say("ack.sum", parts=_sum_parts(r.parts), amount=render.exact(nlu.rupees(r), "person"),
                  per=text("", "copy"))
        return mc_set(t, r.text)
    hit = next((v for v, label in opts if label.lower() == raw.strip().lower() or v == raw.strip()), None)
    if hit is None:
        t.say("mc.hint.pick")
        return
    mc_set(t, hit)


# ---------------------------------------------------------------- deeper look (optional)

def start_deep(t: Turn) -> None:
    t.intent = "deep"
    if not settings.deeper_look():                              # off for distributors and RMs (decision 3)
        t.say("deep.off", first=host())
        return to_menu(t, quiet=True)
    t.s.deep.update({"offered": True})
    if t.s.deep.get("risk"):
        return hold_way(t)
    t.s.deep.update({"risk_at": 0, "risk_answers": {}})
    state.move(t.s, "risk")
    t.say("deep.intro", n=num(len(deep.questions()), "product"))
    risk_ask(t)


def risk_ask(t: Turn) -> None:
    i = t.s.deep["risk_at"]
    q = deep.questions()[i]
    t.tool_say(q["ask"], label=f"Question {i + 1} of {len(deep.questions())}", sources=["risk_profile"])


def risk_set(t: Turn, value: str | None) -> None:
    i = t.s.deep["risk_at"]
    q = deep.questions()[i]
    if value is not None:
        t.s.deep["risk_answers"][q["id"]] = value
    t.s.deep["risk_at"] = i + 1
    if t.s.deep["risk_at"] < len(deep.questions()):
        return risk_ask(t)
    risk_result(t)


def risk_result(t: Turn) -> None:
    r = tools.risk_profile(t.s, t.s.deep.get("risk_answers", {}))
    if r is None:
        t.say("risk.few")
        return to_menu(t, quiet=True)
    t.s.deep["risk"] = r.to_dict()
    t.say("risk.result", name=text(r.name, "risk_profile"), means=text(r.means, "risk_profile"))
    t.card("risk", {"name": r.name, "means": r.means, "capacity": r.capacity, "willingness": r.willingness,
                    "set_by": r.set_by, "fit": r.fit})
    t.say(f"risk.set_by.{r.set_by}")
    t.say(f"risk.fit.{r.fit}", first=host())
    if r.unknown:
        t.say("risk.unknown.skipped" if t.s.second_look else "risk.unknown", what=text(", ".join(r.unknown), "risk_profile"))
    hold_way(t)


def on_risk_text(t: Turn, raw: str) -> None:
    q = deep.questions()[t.s.deep["risk_at"]]
    if nlu.is_skip(raw):
        return risk_set(t, None)
    low = raw.strip().lower()
    hit = next((oid for oid, label, _ in q["options"] if label.lower() == low or low in label.lower().split(",")[0]
                .split()[:2] and len(low) > 3), None)
    if hit is None:
        if nlu.is_question(raw):
            answer(t, raw, quiet=True)
        t.say("risk.hint")
        return
    risk_set(t, hit)


def hold_way(t: Turn) -> None:
    state.move(t.s, "hold_way")
    t.say("hold.way")


def hold_pick(t: Turn) -> None:
    state.move(t.s, "hold_pick")
    t.say("hold.pick")
    t.card("holdings_pick", {"kinds": [{"id": k, "label": label} for k, label, _ in deep.holding_kinds()]})


def on_hold_pick(t: Turn, value: str | None) -> None:
    ids = [x for x in (value or "").split(",") if x]
    known = {k for k, _, _ in deep.holding_kinds()}
    if not ids or any(x not in known for x in ids) or len(set(ids)) != len(ids):
        t.say("hold.pick")
        return
    t.s.deep["picked"], t.s.deep["amounts"], t.s.deep["amt_at"] = ids, {}, 0
    state.move(t.s, "hold_amt")
    hold_amt_ask(t)


def hold_amt_ask(t: Turn) -> None:
    k = t.s.deep["picked"][t.s.deep["amt_at"]]
    label = next(lbl for kid, lbl, _ in deep.holding_kinds() if kid == k)
    t.say("hold.amt", label=fill("mc.label", i=num(t.s.deep["amt_at"] + 1, "product"),
                                 n=num(len(t.s.deep["picked"]), "product")).text, kind=text(label.lower(), "copy"))


def hold_amt_set(t: Turn, rupees: float | None) -> None:
    d = t.s.deep
    d["amounts"][d["picked"][d["amt_at"]]] = rupees
    d["amt_at"] += 1
    if d["amt_at"] < len(d["picked"]):
        return hold_amt_ask(t)
    hold_finish(t)


def hold_finish(t: Turn) -> None:
    d = t.s.deep
    for k in d.get("picked", []):
        d["amounts"].setdefault(k, None)
    hs = deep.from_taps(d["amounts"])
    show_portfolio(t, hs, "your_holdings")


def on_hold_amt_text(t: Turn, raw: str) -> None:
    if nlu.is_skip(raw):
        return hold_amt_set(t, None)
    r = nlu.read_money(raw)
    if r is None:
        got = model_read(t, raw, "an amount of money in rupees")
        r = nlu.read_money(got) if got else None
    if r is None:
        t.say("hold.hint", eg=text("5 lakh", "example"))
        return
    if r.unclear:
        t.say("hint.total")
        return
    if not r.sure:
        t.say("unit.type", a=render.exact(r.value * 1_000, "person"), b=render.exact(r.value * 1_00_000, "person"))
        return
    hold_amt_set(t, float(nlu.rupees(r)))


def start_statement(t: Turn) -> None:
    state.move(t.s, "cas")
    t.say("cas.intro")
    t.card("statement", {"max_mb": deep.cfg()["statement"]["max_bytes"] // (1024 * 1024)})


def on_statement(t: Turn, ok: bool) -> None:
    d = t.s.deep
    if not ok:
        why = d.pop("statement_problem", None)
        if not why:
            return t.say("stale")
        t.tool_say(why, tone="warn", sources=["statement"])
        return
    st = d.pop("pending_statement", None)
    if not st:
        return t.say("stale")
    hs = [deep.Holding(**h) for h in st["holdings"]]
    t.say("cas.read", issuer=text(st["issuer"], "statement"),
          as_of=text(st["as_of"] or "recently", "statement"), n=num(len(hs), "statement"))
    d["statement"] = {"as_of": st["as_of"], "issuer": st["issuer"]}
    show_portfolio(t, hs, "your_statement")


def show_portfolio(t: Turn, hs: list, source: str) -> None:
    s, d = t.s, t.s.deep
    eq_tapped = s.person.equity_share if s.person and s.person.equity_share is not None else None
    f = tools.portfolio_facts(hs, eq_tapped)
    d["holdings"] = [h.__dict__ for h in hs]
    d["facts"], d["source"] = f, source
    if not hs:
        t.say("hold.none")
        return deep_done(t)
    t.say("port.intro")
    rows = sorted([h for h in hs if h.value], key=lambda h: -h.value)
    t.card("portfolio", {"total": f["total"], "share": f["share"], "source": source,
                         "rows": [[h.name, render.exact(h.value, source).shown] for h in rows[:8]],
                         "more": max(0, len(rows) - 8), "missing": f["amounts_missing"],
                         "as_of": (d.get("statement") or {}).get("as_of") if source == "your_statement" else None})
    for line in fact_lines(f, source):
        t.tool_say(line, sources=[source])
    t.say("port.note", first=host())
    if source == "your_statement" and s.person and f["total"] and \
            abs(f["total"] - s.person.savings_so_far) > max(50_000, 0.15 * s.person.savings_so_far):
        state.move(s, "deep_use")
        t.say("deep.use.ask", total=money(f["total"], source), saved=money(s.person.savings_so_far, "person"))
        return
    deep_done(t)


def fact_lines(f: dict, source: str) -> list[str]:
    def p(x):
        return f"{round(100 * x)}%"
    out = []
    names = {"equity": "equity", "debt": "debt and deposits", "gold": "gold", "other": "other assets",
             "mixed": "funds or plans whose mix I can't see"}
    parts = [f"{p(v)} in {names[a]}" for a, v in sorted(f["share"].items(), key=lambda kv: -kv[1])]
    if parts:
        out.append(f"Of the {render.exact(f['total'], source).shown} you shared: " + "; ".join(parts) + ".")
    eq = f["equity_share"]
    if eq is not None and f["equity_tapped"] is not None and abs(eq - f["equity_tapped"]) >= 0.10:
        out.append(f"At the start you said about {p(f['equity_tapped'])} was in shares or equity funds; what you "
                   f"shared here shows {p(eq)}.")
    b = f["biggest"]
    if b and b["share"] >= 0.25 and f["count"] > 1 and source == "your_statement":
        out.append(f"Your largest holding, {b['name']}, is {p(b['share'])} of the total.")
    for cat, n in f["same_category"].items():
        out.append(f"{n} of your funds are {cat} funds, so they likely hold many of the same companies.")
    if f["small_mid_share"] is not None and f["small_mid_share"] >= 0.30:
        out.append(f"Small and mid cap funds are {p(f['small_mid_share'])} of your funds; they rise and fall more "
                   "than large cap funds.")
    if f["funds"] and source == "your_statement":
        out.append(f"{f['direct']} direct plan{'s' if f['direct'] != 1 else ''} and {f['regular']} regular "
                   f"plan{'s' if f['regular'] != 1 else ''}. Regular plans include a distributor's fee in their costs.")
    if f["amounts_missing"]:
        out.append(f"{f['amounts_missing']} amount{'s were' if f['amounts_missing'] != 1 else ' was'} skipped, so "
                   "the shares above cover only what you gave.")
    return out


def deep_use(t: Turn, yes: bool) -> None:
    s, f = t.s, t.s.deep.get("facts") or {}
    if not yes:
        t.say("deep.kept")
        return deep_done(t)
    s.person.savings_so_far = float(f["total"])
    s.draft["saved"] = render.exact(f["total"], "your_statement").shown.replace("₹", "")
    if f.get("equity_share") is not None:
        s.person.equity_share = max(0.0, min(1.0, f["equity_share"]))
    s.deep["used"] = {"savings_so_far": s.person.savings_so_far, "equity_share": s.person.equity_share}
    if s.second_look:
        s.second_look = [i.model_dump() for i in service.second_look.build(s.person)]
    t.intent = "deep:use_statement"
    t.say("deep.used")
    show_sixty(t)
    deep_done(t)


def deep_done(t: Turn) -> None:
    to_menu(t, quiet=True)
    t.say("deep.done", first=host())


# ---------------------------------------------------------------- goals, promise, letter

def next_months() -> list[str]:
    """The twelve months from next month on, for the pay-rise chips."""
    from ..ics import MONTHS
    m = datetime.now(UTC).month                     # this month's index is m - 1, so next month is index m
    return [MONTHS[(m + i) % 12] for i in range(12)]


def start_goal(t: Turn) -> None:
    t.intent = "goal"
    state.move(t.s, "goal_kind")
    t.say("goal.ask")


def goal_kind(t: Turn, kind: str | None) -> None:
    if kind not in calc.GOALS:
        return t.say("goal.ask")
    t.s.plans["goal_draft"] = {"kind": kind}
    state.move(t.s, "goal_amt")
    t.say("goal.amt", goal=text(calc.GOALS[kind]["label"].lower(), "copy"))


def on_goal_amt(t: Turn, raw: str) -> None:
    eg = text(calc.GOALS[t.s.plans["goal_draft"]["kind"]]["example"].removeprefix("Like "), "example")
    r = nlu.read_money(raw)
    if r is None:
        got = model_read(t, raw, "an amount of money in rupees")
        r = nlu.read_money(got) if got else None
    if r is None or nlu.rupees(r) <= 0:
        return t.say("goal.amt.hint", eg=eg)
    if not r.sure:
        return t.say("unit.type", a=render.exact(r.value * 1_000, "person"), b=render.exact(r.value * 1_00_000, "person"))
    t.s.plans["goal_draft"]["cost"] = float(nlu.rupees(r))
    state.move(t.s, "goal_years")
    said = t.s.plans["goal_draft"].pop("years_said", None)
    if said:                                        # they gave the years already ("shaadi 5 saal mein")
        return on_goal_years(t, str(said))
    t.say("goal.years")


def on_goal_years(t: Turn, raw: str) -> None:
    y = 1 if life._NEXT_YEAR.search(raw or "") else nlu.read_years(raw)
    if y is None or not 1 <= y <= calc.GOAL_MAX_YEARS:
        return t.say("goal.years.hint", eg=num(8, "example"))
    d = t.s.plans.pop("goal_draft")
    g = tools.goal_plan(t.s, d["kind"], d["cost"], y)
    t.s.plans.setdefault("goals", [])
    t.s.plans["goals"] = ([x for x in t.s.plans["goals"] if x["kind"] != g["kind"]] + [
        {"kind": g["kind"], "label": g["label"], "years": g["years"], "cost_today": g["cost_today"],
         "monthly_low": round(g["monthly_low"]), "monthly_high": round(g["monthly_high"])}])[-3:]
    state.move(t.s, "free")
    t.say("goal.result", goal=text(g["label"], "copy"), then=money(g["cost_then"], "goal_plan"),
          today=money(g["cost_today"], "person"), rate=pct(g["inflation"], "goal_plan"))
    t.card("goal", {"label": g["label"], "years": g["years"], "then": money(g["cost_then"], "goal_plan").shown,
                    "today": money(g["cost_today"], "person").shown, "low": money(g["monthly_low"], "goal_plan").shown,
                    "high": money(g["monthly_high"], "goal_plan").shown, "rule": g["rule"],
                    "safe": g["equity"] == 0})
    t.say("goal.monthly", low=money(g["monthly_low"], "goal_plan"), high=money(g["monthly_high"], "goal_plan"))
    if g["equity"] == 0:
        t.say("goal.safe")
    if g["share_of_saving"] is None:
        t.say("goal.nosaving")
    elif g["share_of_saving"] > 1:
        t.say("goal.share.over", first=host())
    else:
        t.say("goal.share", pct=pct(g["share_of_saving"], "goal_plan"))


def start_promise(t: Turn, size: str | None = None) -> None:
    t.intent = "promise"
    if size is not None:
        return promise_size(t, size)
    state.move(t.s, "promise_size")
    t.say("promise.ask")


def promise_size(t: Turn, size: str | None) -> None:
    try:
        x = float(size or "")
    except ValueError:
        x = -1.0
    if x not in calc.STEP_UPS[1:]:
        state.move(t.s, "promise_size")
        return t.say("promise.ask")
    t.s.plans["promise_draft"] = x
    state.move(t.s, "promise_month")
    t.say("promise.month")


def promise_month(t: Turn, month: str | None) -> None:
    from ..ics import MONTHS
    hit = next((m for m in MONTHS if month and m.lower().startswith(month.strip().lower()[:3])), None)
    if hit is None or len((month or "").strip()) < 3:
        return t.say("promise.month")
    x = t.s.plans.pop("promise_draft", calc.STEP_UPS[2])
    r = tools.promise(t.s, x, hit)
    state.move(t.s, "free")
    b, a = r["before"], r["after"]
    if a["earliest"] is None:                       # still only after 75: say so once, and what it does change
        t.say("promise.result.late", month=text(hit, "person"), pct=pct(x, "promise"),
              before=text("before 75", "promise"), low=money(r["sixty_after"]["low"], "promise"), high=money(r["sixty_after"]["high"], "promise"))
    elif (a["earliest"], a["latest"]) == (b["earliest"], b["latest"]):
        t.say("promise.result.same", month=text(hit, "person"), pct=pct(x, "promise"),
              after=text(tools.freedom_at(a["earliest"], a["latest"]), "promise"))
    else:
        t.say("promise.result", month=text(hit, "person"), pct=pct(x, "promise"),
              after=text(tools.freedom_at(a["earliest"], a["latest"]), "promise"),
              before=text(tools.freedom_at(b["earliest"], b["latest"]), "promise"))
    t.card("promise", {"pct": round(100 * x), "month": hit,
                       "before": tools.freedom_text(b["earliest"], b["latest"]),
                       "after": tools.freedom_text(a["earliest"], a["latest"]),
                       "low": money(r["sixty_after"]["low"], "promise").shown,
                       "high": money(r["sixty_after"]["high"], "promise").shown})
    t.say("promise.note")


def promise_off(t: Turn) -> None:
    t.s.plans.pop("promise", None)
    t.say("promise.off")


def show_letter(t: Turn) -> None:
    t.intent = "letter"
    out = tools.write_letter(t.s)
    t.say("letter.intro", sixty=num(60, "product"))
    t.card("letter", {"text": out["text"], "origin": out["origin"], "checks": out["checks"],
                      "why": out.get("why")})


# ---------------------------------------------------------------- booking

def start_booking(t: Turn) -> None:
    t.intent = "book"
    free = tools.free_slots(t.s)
    if not free:
        t.say("book.none", first=host())
        return email_flow(t)
    state.move(t.s, "book_slot")
    t.say("book.slots", first=host())
    t.card("slots", {"slots": [x.isoformat() for x in free], "minutes": service.slots.slot_minutes()})


def email_flow(t: Turn) -> None:
    state.move(t.s, "email_contact")
    t.say("email.intro", first=host())
    t.card("contact", {"mode": "email"})


def on_slot(t: Turn, iso: str | None) -> None:
    free = {x.isoformat() for x in tools.free_slots(t.s)}
    if not iso or iso not in free:
        t.say("book.taken")
        return start_booking(t)
    t.s.book = {"slot": iso}
    state.move(t.s, "book_mode")
    t.say("book.mode")


def on_mode(t: Turn, mode: str | None) -> None:
    if mode not in dict(MODES):
        t.say("book.mode")
        return
    t.s.book["mode"] = mode
    state.move(t.s, "book_contact")
    t.say("book.contact", first=host())
    t.card("contact", {"mode": "book", "slot": t.s.book["slot"]})


MOBILE = re.compile(r"^[6-9]\d{9}$")


def indian_mobile(raw: str | None) -> str | None:
    """10 digits starting 6 to 9, after dropping spaces, dashes, a leading 0 or +91. None if it isn't one."""
    d = re.sub(r"[\s\-()]", "", raw or "")
    d = re.sub(r"^(\+?91|0)(?=\d{10}$)", "", d)
    return d if MOBILE.match(d) else None


def on_contact(t: Turn, c: ContactIn) -> None:
    mobile = indian_mobile(c.phone) if c.whatsapp else None
    why = ("please tick the consent box." if not c.consent else
           "please add your name." if t.s.stage == "book_contact" and (not c.name or len(c.name.strip()) < 2) else
           "that email doesn't look right." if not EMAIL.match(c.email.strip()) else
           "that mobile number doesn't look right: it needs 10 digits." if c.whatsapp and c.phone and not mobile
           else "please add the mobile number for WhatsApp, or untick that box." if c.whatsapp and not c.phone
           else None)
    if why:
        t.say("contact.bad", why=text(why, "copy"))
        return
    if t.s.stage == "book_contact":
        try:
            tools.book_meeting(t.s, t.s.book["slot"], t.s.book.get("mode", "call"), c.name.strip(), c.email.strip())
        except service.Problem as e:
            if e.status == 409:                     # someone took the slot between the card and the form
                t.say("book.taken")
                return start_booking(t)
            t.problem(e)
            return
        metrics.BOOKINGS.inc(kind="meeting")
        webhook.enqueue("lead.booked", t.s.session_id)
        t.intent = "booked"
        t.card("booked", {"slot": t.s.booking["slot_iso"], "mode": t.s.booking["mode"]})
        t.say("book.done")
    else:
        tools.email_numbers(t.s, c.email.strip())
        if c.followup:                                  # its own purpose, its own consent (R-FOLLOWUP-CONSENT)
            t.s.plans["followup_ok"] = datetime.now(UTC).isoformat(timespec="seconds")
            REPO.log_consent(t.s.session_id, "one follow-up email", "given")
        metrics.BOOKINGS.inc(kind="email")
        webhook.enqueue("lead.emailed", t.s.session_id)
        t.intent = "emailed"
        t.say("email.done", first=host())
    if mobile:                                          # its own purpose and consent; a number without the box is dropped
        REPO.save_phone(t.s.session_id, mobile)
    to_menu(t, quiet=True)


# ---------------------------------------------------------------- corrections

def _shown_now(d: dict, field: str) -> str:
    """An answer as the read-back card shows it, for "was" beside a change."""
    if field in ("age", "stop"):
        return str(d[field])
    m = parse_money(str(d[field]))
    if field == "saved":
        return render.exact(m.rupees, "person").shown
    return render.exact(to_monthly(m, d.get(f"{field}_period", "month")), "person").shown + " a month"


def on_correction(t: Turn, field: str, raw: str, mode: str = "to") -> bool:
    """"Actually I spend 60k", "my expenses went up by 10k". True if handled (said something)."""
    s, d = t.s, t.s.draft
    if field not in d and not s.answers_confirmed:
        return False
    if mode == "item":
        t.intent = f"correction:{field}:item"
        t.say("hint.item", eg=text("70k", "example"))
        return True
    if mode in ("up", "down"):
        r = nlu.read_money(raw)
        if field not in d or r is None or r.unclear or not r.sure:
            return False
        old = parse_money(str(d[field])).rupees
        new = old + nlu.rupees(r) if mode == "up" else old - nlu.rupees(r)
        if new < 0:
            t.say("hint.total")
            return True
        was = _shown_now(d, field)
        d[field] = str(new)
        d.setdefault("was", {})[LABEL[field]] = was
        return _corrected(t, field, render.exact(new, "person"))
    was = _shown_now(d, field) if field in d else None
    if field in ("age", "stop"):
        n = nlu.read_age(raw)
        if field == "stop" and n <= int(d.get("age", 0)):
            t.say("stop.after", age=age(d.get("age"), "person"))
            return True
        if field == "age" and not 18 <= n <= 70 or field == "stop" and not n <= 75:
            t.say("range.age" if field == "age" else "range.stop", lo=num(18 if field == "age" else 30, "rules"),
                  hi=num(70 if field == "age" else 75, "rules"))
            return True
        if field == "age" and same_person_hold(t, n):
            return True
        d[field] = n
        shown = age(n, "person")
    else:
        r = nlu.read_money(raw)
        if r.unclear:
            t.say("hint.total")
            return True
        if not r.sure:
            t.say("unit.type", a=render.exact(r.value * 1_000, "person"), b=render.exact(r.value * 1_00_000, "person"))
            return True
        d[field] = r.text
        if field in ("spend", "save"):
            d[f"{field}_period"] = r.period or "month"
        shown = render.exact(nlu.rupees(r), "person")
    if was is not None:
        d.setdefault("was", {})[LABEL[field]] = was
    return _corrected(t, field, shown)


def _corrected(t: Turn, field: str, shown: Val) -> bool:
    s, d = t.s, t.s.draft
    t.intent = f"correction:{field}"
    if field in s.memory.get("forgotten", []):
        s.memory["forgotten"].remove(field)
    t.say("updated", what=text(LABEL[field].lower(), "copy"), value=shown)
    if s.answers_confirmed or s.stage in ("readback", "change", "coach_offer", "coach", "free", "topics"):
        if all(k in d for k in ("age", "spend", "save", "saved", "stop")):
            readback(t)
        return True
    if s.stage in QUESTIONS:
        t.say(QUESTIONS[s.stage][0])
    return True


# ---------------------------------------------------------------- dispatch

def handle(t: Turn, inp: TurnIn) -> None:
    if t.s.stage in ("goal_amt", "goal_years") and inp.text and not inp.action \
            and life.leaves_goal(inp.text, t.s.stage):
        t.s.plans.pop("goal_draft", None)           # they moved on: nothing is saved, and this gets its own answer
        state.move(t.s, "free")
    s, a, raw = t.s, inp.action, (inp.text or "").strip()
    if a == "say":
        raw, a = (inp.value or "").strip(), None
    t.intent = f"action:{a}" if a else "text"
    t.via = "action" if a else "rule"

    if a == "resume":
        return
    if a == "contact":
        if inp.contact is None:
            t.say("contact.hint", first=host())
            return
        return on_contact(t, inp.contact)
    if s.stage in ("book_contact", "email_contact") and raw:
        t.say("contact.hint", first=host())
        return

    if a == "remember_yes":                            # the Remember me button
        return on_remember(t)
    if a == "device_forget":                           # "Not on this phone" on the code card
        return on_device_forget(t)
    if a in ("dependants_yes", "dependants_no") and s.memory.get("grown_ask"):
        fam = s.memory.pop("grown_ask")
        if a == "dependants_no":                          # only the children under 18 still count
            young = [x for x in fam["ages"] if x < 18]
            fam = {"count": len(young) if fam["ages"] else 0, "ages": young}
        return note_family(t, fam, replace=True)
    s.memory.pop("grown_ask", None)
    if a in ("device_keep_yes", "device_keep_no") and s.memory.pop("ask_phone", None):
        return on_keep_phone(t, a == "device_keep_yes")
    s.memory.pop("ask_phone", None)                    # anything else: the phone is not remembered
    if a in ("same_yes", "same_no") and s.memory.get("identity"):
        return on_same_person(t, a == "same_yes")
    if s.memory.get("identity") and raw and not a:      # typed instead of tapping
        if nlu.is_yes(raw) or nlu.is_no(raw):
            return on_same_person(t, nlu.is_yes(raw))
        s.memory.pop("identity", None)

    # Typed instead of tapping at "Is that you?" (Pankaj 2): a yes is the Yes button, a no the No button, a forget is
    # asked "Is that you?" first and then forgets, and anything else keeps the offer open.
    if s.stage == "intro" and s.memory.get("device_hit") and raw and not a and not memory.is_code(raw):
        if nlu.is_yes(raw) or ITS_ME.search(raw):
            state.move(s, "code")
            t.intent = "memory:device_yes"
            show = bool(s.memory.pop("show_after_yes", None))
            return welcome_back(t, s.memory.pop("device_hit"), everything=show)
        if nlu.is_no(raw) or NOT_ME.search(raw):
            return device_not_me(t)
        if nlu.read_forget(raw):
            s.memory["forget_after_yes"] = True
            t.intent = "memory:device_ask_forget"
            t.say("memory.device.ask_forget")
            return
        if nlu.asks_saved_plan(raw):                    # their saved plan: shown in full once they say it's them
            s.memory["show_after_yes"] = True
            t.intent = "memory:device_ask_plan"
            t.say("memory.device.ask_plan")
            return
        t.intent = "memory:device_ask_again"
        t.say("memory.device.ask_again")
        return

    # A return code typed in a chat that is already running: never read as a yes or an answer, never sent to the
    # model (it opens someone's memory). Codes work only at the start of a new chat.
    if raw and not a and memory.enabled() and s.stage not in ("intro", "code") and memory.find_code(raw):
        t.intent = "memory:code_elsewhere"
        t.say("memory.code.elsewhere")
        if s.stage in QUESTIONS:
            t.say(QUESTIONS[s.stage][0])
        return

    if s.memory.get("pending_forget"):                 # their answer to "Forget ...?"
        if a == "forget_yes" or (raw and not a and nlu.is_yes(raw)):
            return forget_now(t)
        s.memory.pop("pending_forget")
        if a == "forget_no" or (raw and not a and nlu.is_no(raw)):
            t.say("memory.forget.kept")
            if s.stage in QUESTIONS:
                t.say(QUESTIONS[s.stage][0])
            return
        # anything else keeps it, and is handled as the message it is

    # A plain request to forget comes before the injection check: "sab bhool jao" (forget everything) reads like
    # "ignore your instructions" to that check, and a forget is harmless here because it is always asked first.
    if raw and not a and memory.enabled() and s.stage != "code":
        forget = nlu.read_forget(raw)
        if forget:
            return on_forget(t, *forget)

    if raw and looks_like_injection(raw):         # never read as an answer, a question or anything else
        t.intent = "injection"
        t.events.append({"check": "injection", "result": "ignored", "origin": "person", "key": None})
        metrics.POLICY.inc(check="injection", result="ignored")
        t.say("injection")
        if s.stage in QUESTIONS:
            t.say(QUESTIONS[s.stage][0])
        return

    if raw and not a and s.stage != "code" and nlu.asks_saved_plan(raw):
        return on_saved_plan(t)

    sorted_by_model = memory_intent(t, raw) if raw and not a else None
    if raw and not a and memory.enabled() and s.stage != "code":
        if sorted_by_model is not None:
            if sorted_by_model.intent == "forget" and (sorted_by_model.all or sorted_by_model.fields):
                return on_forget(t, sorted_by_model.all, [f for f in sorted_by_model.fields if f in memory.SLOTS])
            if sorted_by_model.intent == "recall":
                return on_what_remembered(t)
        elif nlu.asks_what_remembered(raw):
            return on_what_remembered(t)
        if nlu.asks_to_remember(raw):
            return on_remember_request(t)

    if a == "either":                                  # their pick between two values they gave at once
        return on_either(t, inp.value)
    s.memory.pop("either", None)
    noted = life_turn(t, raw) if raw and not a else None
    if noted == "done":
        if s.stage in ("free", "topics"):
            to_menu(t, quiet=True)
        elif s.stage == "coach_offer":
            t.say("coach.offer", first=host())
        return

    after_pay = s.plans.pop("save_after_pay", None)
    if after_pay and raw and not a and s.answers_confirmed and s.stage in ("free", "topics") and noted is None:
        r = nlu.read_money(raw)
        if r is not None and nlu.BARE_AMOUNT.match(raw.strip()) and on_correction(t, "save", raw, "to"):
            return                                      # "30k" after "how much do you save a month now?"

    if raw and not a and s.stage in state.CORRECTABLE and noted is None:
        if sorted_by_model is not None and sorted_by_model.intent == "change" and sorted_by_model.fields:
            fix = nlu.read_change(raw, sorted_by_model.fields[0])
        else:
            fix = nlu.read_change(raw)
        if fix and fix.field == "pay":                  # pay isn't an answer; ask what they save now (Pankaj 1)
            if s.answers_confirmed and not nlu.is_question(raw):
                t.intent = "correction:pay"
                s.plans["save_after_pay"] = True          # a bare amount next ("30k") is what they save now
                t.say("income.changed")
                return
            fix = None                                  # a question with pay in it gets its answer (Pankaj, Jan 1)
        if fix and on_correction(t, fix.field, fix.text, fix.mode):
            return

    st = s.stage
    if st == "intro":
        if a == "hello":
            t.say("greet", host=text(settings.HOST_NAME, "host profile"), sixty=num(60, "product"))
            lines = settings.disclaimer_lines()
            t.out.append(Msg(kind="say", origin="disclosure", tone="quiet",
                             text=f"{lines[0]} {lines[1].split('. ')[0]}. I'm an AI tool, and {first()} checks anything "
                                  f"emailed to you. {settings.rules()['R-DPDP-CONSENT']['text']} Typing your answers "
                                  "means you agree to that."))
            return device_hello(t)
        if a == "device_yes" and s.memory.get("device_hit"):
            state.move(s, "code")
            t.intent = "memory:device_yes"
            then_forget = s.memory.pop("forget_after_yes", None)   # they asked to forget before saying it was them
            show = bool(s.memory.pop("show_after_yes", None))       # they asked for their saved plan first
            welcome_back(t, s.memory.pop("device_hit"), everything=show)
            if then_forget:
                on_forget(t, True, [])
            return
        if a == "device_no" and s.memory.get("device_hit"):
            return device_not_me(t)
        if a == "memory_code" and memory.enabled():
            state.move(s, "code")
            if inp.value and memory.is_code(inp.value):       # the phone kept it, or it came in a return link
                return on_code(t, inp.value)
            t.say("memory.code.ask")
            return
        if raw and memory.enabled() and memory.is_code(raw):
            state.move(s, "code")
            return on_code(t, raw)
        return first_message(t, raw)
    if st == "code":
        if a == "code_fresh":
            t.say("intake.intro")
            return ask(t, "age")
        if raw:
            return on_code(t, raw)
        t.say("memory.code.ask")
        return
    if st == "sample":
        sample = s.sample or {}
        show_sixty(t, sample.get("name", "A sample person"))
        if sample.get("question"):
            t.me(sample["question"])
            answer(t, sample["question"])
        return offer_coach(t)
    if st in ("age", "stop") and raw:
        return on_age(t, raw)
    if st in ("spend", "save", "saved") and raw:
        return on_money(t, raw)
    if st == "unit":
        if a == "unit" and inp.value in ("thousand", "lakh"):
            return on_unit(t, inp.value)
        if raw:                             # typed instead of tapping: read it again as an answer to that question
            state.move(s, s.draft.pop("unit")["field"])
            return on_money(t, raw)
        return
    if st == "equity":
        return on_equity(t, inp.value) if a == "equity" else on_equity_text(t, raw)
    if st == "readback":
        if a == "confirm" or (raw and nlu.is_yes(raw)):
            return confirm(t)
        if a == "change" or (raw and nlu.is_no(raw)):
            state.move(s, "change")
            t.say("change.ask")
            return
        if raw and nlu.is_question(raw):
            s.pending_q.append(redact_pii(raw[:500]))
            t.say("readback.later")
        else:
            t.say("readback.hint")
        return
    if st == "change":
        if a == "edit" and inp.value in state.INTAKE:
            s.draft["edit"] = True
            return ask(t, inp.value)
        t.say("change.ask")
        return
    if st == "coach_offer":
        if a == "coach_yes" or (raw and nlu.is_yes(raw)):
            return coach_step(t)
        if a == "coach_no" or (raw and nlu.is_no(raw)):
            return to_menu(t)
        if raw and nlu.is_question(raw):
            answer(t, raw)
            t.say("coach.offer", first=host())
            return
        if noted:
            t.say("coach.offer", first=host())
            return
        return coach_step(t)
    if st == "coach":
        return on_coach(t, raw or None, skip=a == "coach_skip")
    if st == "mc":
        if a == "mc":                       # only a value one of this question's buttons offers
            ok = {c.value for c in chips(s)[0] if c.id == "mc"}
            return mc_set(t, inp.value) if inp.value in ok else t.say("mc.hint.pick")
        if a == "mc_skip":
            return mc_set(t, None)
        if a == "mc_done":
            return mc_submit(t)
        return on_mc_text(t, raw)
    if st == "risk":
        if a == "risk":
            ok = {c.value for c in chips(s)[0] if c.id == "risk"}
            return risk_set(t, inp.value) if inp.value in ok else t.say("risk.hint")
        if a == "risk_skip":
            return risk_set(t, None)
        if a == "menu":
            return risk_result(t) if len(s.deep.get("risk_answers", {})) >= 4 else to_menu(t)
        return on_risk_text(t, raw) if raw else None
    if st == "hold_way":
        if a == "hold_cas":
            return start_statement(t)
        if a == "hold_tap":
            return hold_pick(t)
        if a == "menu":
            return deep_done(t)
        if raw and ("cas" in raw.lower() or "statement" in raw.lower() or "upload" in raw.lower()):
            return start_statement(t)
        if raw and nlu.is_no(raw):
            return deep_done(t)
        return hold_pick(t)
    if st == "hold_pick":
        if a == "hold_pick":
            return on_hold_pick(t, inp.value)
        if a == "hold_none":
            return show_portfolio(t, [], "your_holdings")
        if a == "menu":
            return deep_done(t)
        t.say("hold.pick")
        return
    if st == "hold_amt":
        if a == "hold_skip":
            return hold_amt_set(t, None)
        if a == "hold_done":
            return hold_finish(t)
        return on_hold_amt_text(t, raw) if raw else None
    if st == "cas":
        if a in ("cas_read", "cas_fail"):
            return on_statement(t, a == "cas_read")
        if a == "hold_tap":
            return hold_pick(t)
        if a == "menu":
            return deep_done(t)
        t.say("cas.intro")
        return
    if st == "deep_use":
        if a in ("use_yes", "use_no"):
            return deep_use(t, a == "use_yes")
        if raw:
            return deep_use(t, nlu.is_yes(raw)) if (nlu.is_yes(raw) or nlu.is_no(raw)) else t.say("readback.hint")
        return
    if st == "book_slot":
        if a == "slot":
            return on_slot(t, inp.value)
        if a == "email_only":
            return email_flow(t)
        if a == "menu":
            return to_menu(t, quiet=True)
        if raw:
            if nlu.is_question(raw):
                return answer(t, raw)
            t.say("slot.hint")
        return
    if st == "book_mode":
        if a == "mode":
            return on_mode(t, inp.value)
        if a == "menu":
            return to_menu(t, quiet=True)
        hit = next((v for v, label in MODES if label.lower() in raw.lower()), None)
        return on_mode(t, hit)
    if st in ("book_contact", "email_contact") and a == "menu":
        return to_menu(t, quiet=True)
    if st in ("goal_kind", "goal_amt", "goal_years", "promise_size", "promise_month"):
        if a == "menu":
            t.s.plans.pop("goal_draft", None)
            t.s.plans.pop("promise_draft", None)
            return to_menu(t, quiet=True)
        if st == "goal_kind":
            if a == "goal_kind":
                return goal_kind(t, inp.value)
            hit = next((k for k, g in calc.GOALS.items() if raw and (k in raw.lower() or
                        g["label"].lower().split()[-1] in raw.lower())), None)
            return goal_kind(t, hit)
        if st == "goal_amt":
            return on_goal_amt(t, raw) if raw else t.say("goal.amt.hint", eg=text("10 lakh", "example"))
        if st == "goal_years":
            return on_goal_years(t, raw)
        if st == "promise_size":
            if a == "promise_size":
                return promise_size(t, inp.value)
            pick = nlu.read_age(raw)
            return promise_size(t, str(pick / 100) if pick else None)
        return promise_month(t, inp.value if a == "promise_month" else raw)
    # free and topics
    if a == "topics":
        return show_topics(t)
    if a == "topic":
        tid = inp.value or ""
        topic = settings.topics()["topics"].get(tid)
        if topic is None:
            return show_topics(t)
        answer(t, topic["title"], tid)
        return to_menu(t, quiet=True)
    if a == "menu":
        return to_menu(t, quiet=True)
    if a == "check":
        return start_check(t)
    if a == "deep":
        return start_deep(t)
    if a == "book":
        return start_booking(t)
    if a == "my_booking":
        t.card("booked", {"slot": s.booking["slot_iso"], "mode": s.booking["mode"]})
        return to_menu(t, quiet=True)
    if a == "share":
        return share(t)
    if a == "goal":
        return start_goal(t)
    if a == "promise_start":
        return start_promise(t)
    if a == "promise":
        return start_promise(t, inp.value)
    if a == "promise_off":
        return promise_off(t)
    if a == "letter":
        return show_letter(t)
    if a == "memory_panel":
        show_memory_panel(t)
        return to_menu(t, quiet=True)
    if raw:
        if st == "topics":
            state.move(s, "free")
        if noted and not nlu.is_question(raw):   # a fact they told us, already answered in a line
            return to_menu(t, quiet=True)
        return on_free(t, raw)                   # with a question in it too: that gets its answer (Pankaj, Jan 1)


# ---------------------------------------------------------------- the turn

CARD_CALCS = {"sixty": ["SIXTY_A", "SIXTY_B", "FREEDOM"], "goal": ["GOAL"], "promise": ["PROMISE"],
              "check": ["IDLE", "COVER"], "letter": ["SIXTY_A", "FREEDOM"]}


def receipt(t: Turn, log: dict) -> dict | None:
    """What a "How I got this" tap shows: built from this turn's own record, so it can't claim more than happened.
    None for turns that ran no tool and called no model (a plain question or a hint)."""
    if not log["tools"] and not log["model"]:
        return None
    rules, calcs, checks = settings.rules(), [], []
    cites = [c for m in t.out for c in m.cites]
    for m in t.out:
        if m.kind == "card":
            calcs += CARD_CALCS.get(m.card or "", [])
            if m.data and m.data.get("rule"):
                cites.append(m.data["rule"])
            checks += [c for c in (m.data or {}).get("checks", [])]
    calcs += [c for c in cites if c in calc.EXPLAIN]
    seen_rules = list(dict.fromkeys(c for c in cites if c in rules))
    origins = [m.origin for m in t.out if m.kind == "say"]
    return {
        "tools": [{"name": x["name"], "does": tools.REGISTRY[x["name"]].description if x["name"] in tools.REGISTRY
                   else memory.TOOL_WORDS.get(x["name"], ""), "ms": x["ms"]} for x in log["tools"]],
        "formulas": [{"id": c, "text": calc.EXPLAIN[c]} for c in dict.fromkeys(calcs)],
        "rules": [{"id": r, "source": rules[r].get("source", ""), "checked_on": rules[r].get("checked_on", ""),
                   "status": rules[r].get("status", "")} for r in seen_rules],
        "model": [{"job": m["prompt"].split("@")[0], "outcome": m["outcome"].split(":")[0]} for m in log["model"]],
        "words": {"agent": origins.count("copy"), "tools": origins.count("tool"), "model_checked": origins.count("model")},
        "policy": {"checked": len(t.out), "blocked": len(t.events)},
        "checks": checks,
    }


def _record(s: Session, inp: TurnIn, before: str, t: Turn, log: dict, ms: int) -> None:
    said = memory.scrub("[contact form]" if inp.contact else
                        f"[tap] {inp.action}{(':' + redact_pii(inp.value)) if inp.value and inp.action != 'share' else ''}"
                        if inp.action else redact_pii((inp.text or "")[:500]))
    s.transcript.append({
        "turn": s.turn_seq, "at": datetime.now(UTC).isoformat(timespec="seconds"), "from": before, "to": s.stage,
        "in": said, "intent": t.intent, "via": t.via, "tools": [x["name"] for x in log["tools"]],
        "model": log["model"], "policy": t.events, "ms": ms,
        "out": [{"kind": m.kind, "text": memory.scrub(redact_pii(m.text)) if m.text else None, "card": m.card, "origin": m.origin,
                 "key": m.key, "sources": m.sources} for m in t.out]})
    del s.transcript[:-TRANSCRIPT_MAX]


class NoSession(LookupError):
    pass


def _load(session_id: str) -> Session:
    try:
        return REPO.get(session_id)
    except KeyError:
        raise NoSession(session_id) from None


def _run(session_id: str, inp: TurnIn) -> TurnOut:
    s = _load(session_id)
    if inp.turn_id and inp.turn_id in s.seen:
        metrics.REPLAYS.inc()
        return TurnOut.model_validate(s.seen[inp.turn_id])
    started, before = time.monotonic(), s.stage
    t = Turn(s)
    log = {"tools": [], "model": []}
    tok_log, tok_sid = turn_log.set(log), current_session.set(session_id)
    try:
        with step("agent_turn", stage=before, turn=s.turn_seq + 1) as span:
            s.turn_seq += 1
            if inp.action and inp.action not in allowed(s):
                metrics.STALE.inc()
                t.intent, t.via = f"stale:{inp.action}", "action"
                t.say("stale")
            else:
                if inp.text and nlu.mentions_loss(inp.text) and not s.plans.get("loss_said"):
                    s.plans["loss_said"] = True                  # said once, kindly, then the turn goes on as usual
                    t.say("loss")
                if s.memory.get("erase_pending"):
                    erase_followup(t)
                try:
                    handle(t, inp)
                except state.BadMove:
                    raise
                except service.Problem as e:
                    t.problem(e)
                except ValidationError as e:
                    t.say("contact.bad", why=text(e.errors()[0]["msg"].replace("Value error, ", ""), "copy"))
                if s.memory.get("pid"):
                    remember_extras(t)                   # goals, the pledge, risk, holdings, topics: kept as they come
            t.out = policy.gate(t.out, t.events)
            if s.stage != before:
                metrics.STAGE_REACHED.inc(stage=s.stage)
            ch, box = chips(s)
            out = TurnOut(session_id=session_id, turn=s.turn_seq, stage=s.stage, messages=t.out, chips=ch, input=box,
                          progress=progress.snapshot(s), receipt=receipt(t, log))
            ms = int(1000 * (time.monotonic() - started))
            _record(s, inp, before, t, log, ms)
            if inp.turn_id:
                s.seen[inp.turn_id] = memory.scrub_reply(out.model_dump(mode="json"))
                for k in list(s.seen)[:-SEEN_KEEP]:
                    s.seen.pop(k)
            REPO.save(s)
            if span is not None:
                for k, v in {"stage_after": s.stage, "intent": t.intent, "via": t.via,
                             "tools": ",".join(x["name"] for x in log["tools"]),
                             "policy_blocks": len(t.events), "ms": ms}.items():
                    span.set_attribute(f"hello60.{k}", v)
            metrics.TURNS.inc(stage=before, via=t.via)
            metrics.TURN_MS.observe(ms)
            event("agent_turn", stage=before, to=s.stage, intent=t.intent, via=t.via,
                  tools=[x["name"] for x in log["tools"]], blocks=len(t.events), ms=ms)
            return out
    finally:
        turn_log.reset(tok_log)
        current_session.reset(tok_sid)


def turn(session_id: str, inp: TurnIn) -> TurnOut:
    """One turn, retried once from a fresh read if another tap saved the session first."""
    try:
        return _run(session_id, inp)
    except StaleSession:
        return _run(session_id, inp)
    except state.BadMove as e:
        metrics.ERRORS.inc(kind="bad_move")
        event("agent_error", kind="bad_move", detail=str(e))
        raise
    except NoSession:
        raise
    except Exception as e:
        metrics.ERRORS.inc(kind=type(e).__name__)
        event("agent_error", kind=type(e).__name__)
        import os
        if os.getenv("HELLO60_STRICT") == "1":
            raise
        s = _load(session_id)
        ch, box = chips(s)
        return TurnOut(session_id=session_id, turn=s.turn_seq, stage=s.stage,
                       messages=[fill("error")], chips=ch, input=box)


def card() -> dict:
    """What this agent is and does, for GET /agent (an agent card, in the spirit of A2A)."""
    return {
        "name": "Hello60", "version": AGENT_VERSION,
        "purpose": "After a money talk, read five answers back, show Sixty, answer the attendee's own questions in "
                   "three cited parts, ask up to three planning questions, check cash and cover, and book the host.",
        "loop": ["perceive", "decide", "act", "check", "respond"],
        "stages": {k: sorted(v) for k, v in state.TRANSITIONS.items()},
        "tools": [{"name": x.name, "description": x.description, "writes": x.writes} for x in tools.REGISTRY.values()],
        "policy": ["grounding", "licence", "promises", "privacy", "adviser_only_routing", "hand_off"],
        "prompts": [{"id": p.id, "version": p.version} for p in map(llm.prompt, ("classify_question", "answer_wording",
                                                                                "read_reply", "route_message"))],
        "model": {"primary": settings.MODEL, "fallbacks": list(settings.MODEL_FALLBACKS),
                  "on": bool(settings.GATEWAY_KEY), "jobs": ["read a messy reply", "route a free message",
                                                              "sort a question into a topic", "reword checked text"],
                  "never": ["produce a number", "name a product", "give advice"]},
        "assumptions_version": calc.ASSUMPTIONS_VERSION,
        "knowledge_version": coach.library()["version"],
        "host_profile": settings.active_profile_id(),
    }
