"""Check: one gate that every outgoing reply passes, whatever produced it.

    grounding    every number in the agent's own words, or in a model's rewording, is one a tool or the person
                 produced (the reply's facts, or the checked text the model was given)
    licence      no word the host's licence forbids (for a distributor: adviser, advice, financial plan, ...)
    promises     no guaranteed, assured or risk-free returns, unless it is saying they are not
    privacy      no email address, phone number, PAN or Aadhaar number in any reply

A reply that fails is replaced by its checked template where there is one, or by a safe line, and the event is
written to the transcript and counted in /metrics. In tests (HELLO60_STRICT=1) a failure in the agent's own
copy raises, because it can only be a bug.
"""
from __future__ import annotations

import os
import re

from .. import metrics, settings
from ..guard import grounded, number_guard, redact_pii
from .schemas import Msg

PROMISE = re.compile(r"\b(guarantee[ds]?|assured returns?|risk[- ]free|sure[- ]shot|can'?t lose|double your money)\b",
                     re.IGNORECASE)
NEGATED = re.compile(r"\b(not|no|never|isn'?t|aren'?t|cannot|can'?t|nothing is)\b[\w\s,]{0,24}$", re.IGNORECASE)
SAFE = "I can't say that here. {host} can take it up with you when you meet."


class PolicyBug(AssertionError):
    pass


def _promises(text: str) -> bool:
    return any(not NEGATED.search(text[:m.start()]) for m in PROMISE.finditer(text))


def _licence_words(text: str) -> list[str]:
    low = text.lower()
    return [w for w in settings.active_profile().get("never_say", []) if re.search(rf"\b{re.escape(w)}\b", low)]


def gate(msgs: list[Msg], events: list[dict]) -> list[Msg]:
    strict = os.getenv("HELLO60_STRICT") == "1"
    out = []
    for m in msgs:
        if m.kind != "say" or not m.text or m.origin in ("disclosure", "person"):
            out.append(m)
            continue
        problems = []
        if m.origin == "copy" and not grounded(m.facts, m.text):
            problems.append("grounding")
        if m.origin == "model" and not number_guard(m.template or "", m.text):
            problems.append("grounding")
        if m.origin in ("copy", "model") and _licence_words(m.text):
            problems.append("licence")
        if m.origin in ("copy", "model") and _promises(m.text):
            problems.append("promises")
        clean = redact_pii(m.text)
        if clean != m.text:
            problems.append("privacy")
        for p in problems:
            events.append({"check": p, "result": "blocked", "origin": m.origin, "key": m.key})
            metrics.POLICY.inc(check=p, result="blocked")
        if not problems:
            metrics.POLICY.inc(check="all", result="passed")
            out.append(m)
            continue
        if strict and m.origin == "copy":
            raise PolicyBug(f"agent copy {m.key!r} failed {problems}: {m.text}")
        if m.origin == "model" and m.template and problems != ["privacy"]:
            out.append(m.model_copy(update={"text": redact_pii(m.template), "origin": "tool"}))
        elif problems == ["privacy"]:
            out.append(m.model_copy(update={"text": clean}))
        else:
            host = settings.active_profile()["host_noun"]
            out.append(Msg(kind="say", text=SAFE.format(host=host[0].upper() + host[1:]), origin="copy",
                           key="policy.safe", tone="host"))
    return out
