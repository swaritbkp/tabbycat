"""Act: the agent's tools. Each is a named, described, traced call into the one service layer.

The agent never computes a number itself. It calls a tool, and only a tool's output is shown, so every number
in a reply traces back to a tool call recorded in the transcript (and to a span in Future AGI).
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from .. import coach, deep, market, metrics, service
from ..tracing import note_tool, tool


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    writes: bool                      # changes the session (the loop saves after the turn)
    fn: Callable


REGISTRY: dict[str, Tool] = {}


def register(name: str, description: str, writes: bool = False):
    def wrap(fn):
        traced = tool(name, description)(fn)

        def run(*a, **kw):
            started = time.monotonic()
            try:
                return traced(*a, **kw)
            finally:
                ms = int(1000 * (time.monotonic() - started))
                note_tool(name, ms)
                metrics.TOOL_CALLS.inc(tool=name)
        REGISTRY[name] = Tool(name, description, writes, run)
        return run
    return wrap


@register("read_back", "Parse the five answers into rupees and say each one back for checking", writes=True)
def read_back(s, d: dict):
    return service.read_answers(s, age=d["age"], stop_age=d["stop"], spend=d["spend"],
                                spend_period=d.get("spend_period", "month"), save=d["save"],
                                save_period=d.get("save_period", "month"), saved=d["saved"], equity=d.get("equity"))


@register("your_sixty", "Wealth at 60, the age work becomes optional, and the gap to the goal, as ranges", writes=True)
def your_sixty(s):
    return service.sixty(s)


@register("answer_question", "Answer their own question in three parts: generally true, your numbers, for the host",
          writes=True)
def answer_question(s, text: str, topic_hint: str | None = None, during: str | None = None):
    return service.ask(s, text, topic_hint, during)


@register("coach_next", "Pick the next open planning question from their numbers and the themes they raised")
def coach_next(s) -> dict:
    return coach.next_question(s)


@register("coach_record", "Keep their answer to a planning question, in their words, for the host", writes=True)
def coach_record(s, question_id: str, answer: str | None, skip: bool) -> dict:
    return coach.record(s, question_id, answer, skip)


@register("money_check", "Check cash, cover and family; say plainly what is not known yet", writes=True)
def money_check(s, answers: dict):
    raw = {k: answers.get(k) for k in service.MONEY_FIELDS}
    dep = answers.get("dependants")
    return service.money_check(s, raw, dependants=int(dep) if dep is not None else None,
                               household=answers.get("household"), income_type=answers.get("income_type"),
                               city=answers.get("city"))


@register("free_slots", "The host's nearest free meeting times, in India time")
def free_slots(s):
    return service.free_slots(s)


@register("book_meeting", "Hold a slot and save contact, consent and brief together", writes=True)
def book_meeting(s, slot_iso: str, mode: str, name: str, email: str) -> str:
    return service.book(s, slot_iso, mode, name, email)


@register("email_numbers", "Save their email and consent so the host can check and send their numbers", writes=True)
def email_numbers(s, email: str) -> str:
    return service.email_only(s, email)


@register("market_now", "Index levels and today's rates, each with its source and time; facts only, never a forecast")
def market_now(text: str):
    return market.answer(text)


@register("risk_profile", "Risk profile: the lower of capacity (from answers already given) and willingness (six questions)")
def risk_profile(s, answers: dict):
    return deep.risk(s.person, answers) if s.person else None


@register("portfolio_facts", "Facts about what the person owns: mix, concentration, same-category funds, plan types")
def portfolio_facts(holdings: list, equity_tapped):
    return deep.facts(holdings, equity_tapped)
