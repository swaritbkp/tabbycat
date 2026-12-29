"""Remembering a person between chats, through the memory service (memory-service/, Omega Memory).

Only the six answers a person confirmed on the read-back card, and only when they tap Remember me or ask for it.
Never a name, email or phone. The Python calculators still do all the maths: memory only
refills the six answers, and the person confirms them again before anything is worked out.

    save(pid, facts)  -> pid       new person when pid is None; an answer that changed replaces the old one
    code(pid)         -> code, expires_at
    recall(code, client) -> (pid, facts) | None, or raises TooManyTries
    forget(pid, slot) / forget_all(pid)
    facts(pid)        -> what is remembered now, read from Omega (for "what do you remember about me?")

Every call is one traced span (memory.<op>, with the operation, outcome and time; never a value, id or code), a
/metrics count and latency, and a line in the turn's "How I got this" tools.

Off when HELLO60_MEMORY_URL or HELLO60_MEMORY_TOKEN is empty. When the service can't be reached, every call raises
MemoryDown and the chat carries on without memory. Tests swap BACKEND for an in-process fake.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
from typing import Any, Protocol

import httpx

from . import metrics
from .money import parse_money
from .tracing import note_tool, step

SLOTS = ("age", "spend", "save", "saved", "stop", "equity")
REQUIRED = ("age", "spend", "save", "saved", "stop")          # the shares answer is optional, as in the chat
EQUITY = ("hardly_any", "about_a_quarter", "about_half", "most", "not_sure")
CODE = re.compile(r"^[A-HJKMNP-Za-hjkmnp-z]{5}([\s-]?[A-HJKMNP-Za-hjkmnp-z]{5}){3}$")
SLOT_WORDS = {"age": "your age", "spend": "what your home spends", "save": "what you save each month",
              "saved": "your savings so far", "stop": "the age you'd like work to be optional",
              "equity": "how much of your savings is in shares"}


class MemoryDown(RuntimeError):
    """The memory service didn't answer, or answered with an error. The chat goes on without memory."""


class TooManyTries(RuntimeError):
    """Too many wrong return codes from this chat, or from everyone, for now."""


class Backend(Protocol):
    def call(self, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]: ...


class HttpBackend:
    def __init__(self, url: str, token: str, timeout: float = 2.5) -> None:
        self.url, self.token, self.timeout = url.rstrip("/"), token, timeout

    def health(self) -> bool:
        try:
            with httpx.Client(timeout=1.0, trust_env=False) as c:
                return c.get(self.url + "/health").status_code == 200
        except httpx.HTTPError:
            return False

    def call(self, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        try:
            # trust_env=False: the token goes straight to the memory service, never through a proxy from the env.
            with httpx.Client(timeout=self.timeout, trust_env=False) as c:
                r = c.post(self.url + path, json=body, headers={"authorization": f"Bearer {self.token}"})
        except httpx.HTTPError as e:
            raise MemoryDown(type(e).__name__) from None
        try:
            return r.status_code, r.json()
        except ValueError:
            raise MemoryDown("not json") from None


def _from_env() -> Backend | None:
    url, token = os.getenv("HELLO60_MEMORY_URL", ""), os.getenv("HELLO60_MEMORY_TOKEN", "")
    return HttpBackend(url, token) if url and token else None


BACKEND: Backend | None = _from_env()


def enabled() -> bool:
    return BACKEND is not None


TOOL_WORDS = {"memory_save": "Kept your confirmed answers in Omega Memory", "memory_code": "Made your return code",
              "memory_recall": "Found your answers by your return code", "memory_read": "Read what Omega Memory keeps",
              "memory_forget": "Erased one answer from Omega Memory, and checked it's gone",
              "memory_forget_all": "Erased everything Omega Memory kept about you, and checked"}
OPS = {"/v1/facts": "save", "/v1/codes": "code", "/v1/recall": "recall", "/v1/facts/get": "read",
       "/v1/forget": "forget", "/v1/forget-all": "forget_all"}


def _call(path: str, body: dict[str, Any], ok: tuple[int, ...] = (200,)) -> tuple[int, dict[str, Any]]:
    if BACKEND is None:
        raise MemoryDown("off")
    op, started, result = OPS.get(path, "other"), time.monotonic(), "down"
    with step(f"memory.{op}", op=op, store="omega-memory") as span:
        try:
            status, data = BACKEND.call(path, body)
            result = {200: "ok", 404: "miss", 429: "locked"}.get(status, "down")
            if status not in ok:
                raise MemoryDown(f"{path} {status}")
            return status, data
        finally:
            ms = int(1000 * (time.monotonic() - started))
            metrics.MEMORY_CALLS.inc(op=op, result=result)
            metrics.MEMORY_MS.observe(ms)
            note_tool(f"memory_{op}", ms)
            if span is not None:
                span.set_attribute("hello60.memory_result", result)
                span.set_attribute("hello60.ms", ms)


def health() -> str:
    """For /ready: "off", "ok" or "down". Never raises."""
    if BACKEND is None:
        return "off"
    check = getattr(BACKEND, "health", None)
    return "ok" if check is None or check() else "down"


def is_code(raw: str | None) -> bool:
    return bool(raw) and bool(CODE.match(str(raw).strip()))


def client_id(session_id: str) -> str:
    """Which chat a code attempt came from, for the wrong-tries limit; a hash, so the session id stays here."""
    return hashlib.sha256(f"hello60-chat:{session_id}".encode()).hexdigest()[:32]


def facts_from_draft(draft: dict) -> dict[str, dict]:
    """The confirmed answers, as the memory service takes them: whole rupees and ages, with the period for money."""
    out: dict[str, dict] = {}
    for f in ("age", "stop"):
        if draft.get(f) is not None:
            out[f] = {"value": int(draft[f])}
    for f in ("spend", "save", "saved"):
        if draft.get(f) is None:
            continue
        v = {"value": int(parse_money(str(draft[f])).rupees)}
        if f != "saved":
            v["period"] = draft.get(f"{f}_period") or "month"
        out[f] = v
    if draft.get("equity") in EQUITY:
        out["equity"] = {"value": draft["equity"]}
    return out


def draft_from_facts(facts: dict[str, dict]) -> dict:
    """Remembered answers back into the chat's draft, in the form the read-back reads."""
    d: dict = {}
    for f, v in facts.items():
        if f == "equity" and isinstance(v, dict) and v.get("value") in EQUITY:
            d["equity"] = v["value"]
            continue
        if f not in SLOTS or not isinstance(v, dict) or not isinstance(v.get("value"), int):
            continue
        d[f] = v["value"] if f in ("age", "stop") else str(v["value"])
        if f in ("spend", "save"):
            d[f"{f}_period"] = v.get("period") if v.get("period") in ("month", "year") else "month"
    return d


def save(pid: str | None, facts: dict[str, dict]) -> str:
    body: dict[str, Any] = {"facts": facts}
    if pid:
        body["person_id"] = pid
    return str(_call("/v1/facts", body)[1]["person_id"])


def code(pid: str) -> tuple[str, str]:
    d = _call("/v1/codes", {"person_id": pid})[1]
    return str(d["code"]), str(d["expires_at"])


def recall(raw_code: str, session_id: str) -> tuple[str, dict] | None:
    status, d = _call("/v1/recall", {"code": raw_code.strip(), "client": client_id(session_id)}, ok=(200, 404, 429))
    if status == 429:
        raise TooManyTries()
    if status == 404:
        return None
    return str(d["person_id"]), dict(d.get("facts") or {})


def facts(pid: str) -> dict[str, dict]:
    return dict(_call("/v1/facts/get", {"person_id": pid})[1].get("facts") or {})


def forget(pid: str, slot: str) -> bool:
    """True when the answer was there and is now verifiably erased."""
    d = _call("/v1/forget", {"person_id": pid, "slot": slot})[1]
    if not d.get("verified"):
        raise MemoryDown("not verified")
    return bool(d.get("found"))


def forget_all(pid: str) -> int:
    d = _call("/v1/forget-all", {"person_id": pid})[1]
    if not d.get("verified"):
        raise MemoryDown("not verified")
    return int(d.get("erased", 0))


_CODE_ANYWHERE = re.compile(r"(?<![A-Za-z])[A-HJKMNP-Za-hjkmnp-z]{5}(?:[\s-]?[A-HJKMNP-Za-hjkmnp-z]{5}){3}(?![A-Za-z])")


def find_code(text: str | None) -> str | None:
    """A return code in a message: the whole message, or one inside a sentence written as shown (with dashes or in
    capitals), so four ordinary five-letter words in lower case are never taken for one."""
    if is_code(text):
        return str(text).strip()
    m = _CODE_ANYWHERE.search(str(text or ""))
    return m.group() if m and ("-" in m.group() or m.group().isupper()) else None


def has_code(text: str | None) -> bool:
    """Anything that could be a code, however written: such a message never goes to the model."""
    return bool(_CODE_ANYWHERE.search(str(text or "")))


def scrub(text: str) -> str:
    """A return code never goes into the transcript, the reply cache or a log: it opens someone's memory."""
    return _CODE_ANYWHERE.sub("[return code]", text)


def scrub_reply(reply: dict) -> dict:
    for m in reply.get("messages", []):
        if m.get("text"):
            m["text"] = scrub(m["text"])
        if m.get("card") == "memory_code" and m.get("data"):
            m["data"] = {**m["data"], "code": "[return code]"}
    return reply
