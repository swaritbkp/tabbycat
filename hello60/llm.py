"""Model calls through the Future AGI Agent Command Center gateway (OpenAI-compatible).

The model does two narrow jobs only: classify a question into one of eight topics, and reword a filled,
checked template in plain words. It never produces a number, a product or a claim:
  - input guard:  PII redacted, the person's text fenced in tags and treated as data
  - output guard: classify must return a known topic id; wording must add no number, no word the host's
                  licence forbids and no product word that was not in the template, else the template is used
  - reliability:  short timeouts, one retry with backoff on timeouts, 429 and 5xx, a fallback model, a circuit
                  breaker after repeated failures, and a per-session call budget
  - observability: one traced span per call with prompt id and version, model, outcome and latency (no text)
With no gateway key, both jobs fall back to deterministic code, so the app always answers.
"""
from __future__ import annotations

import contextvars
import re
import threading
import time
from dataclasses import dataclass
from functools import lru_cache

from pydantic import BaseModel, Field, ValidationError

from . import memory, metrics, settings
from .guard import number_guard, redact_pii
from .tracing import current_session, note_model_call, step, tool

PROMPTS = settings.ROOT / "prompts"
TIMEOUT = {"connect": 3.0, "read": 8.0}       # a person is waiting on a phone
RETRY_STATUSES = {429, 500, 502, 503, 504}
BREAKER_FAILS, BREAKER_COOLDOWN_S = 3, 60
SESSION_BUDGET = 20                           # model calls per attendee session; the rest use code
PRODUCT_WORDS = ("fund", "scheme", "policy", "insurer", "ulip", "nps", "elss", "stock", "share", "buy", "sell",
                 "switch", "guarantee", "assured", "best", "top-rated")


@dataclass(frozen=True)
class Prompt:
    id: str
    version: int
    text: str


# The prompt lab (hello60/prompt_lab.py) can pin an older version for a run, to measure a new one against it.
pinned: contextvars.ContextVar[dict[str, int] | None] = contextvars.ContextVar("hello60_pinned", default=None)


def prompt(name: str) -> Prompt:
    pin = (pinned.get() or {}).get(name)
    return _load(name, pin)


@lru_cache
def _load(name: str, version: int | None) -> Prompt:
    path = PROMPTS / f"{name}.md" if version is None else PROMPTS / "archive" / f"{name}@{version}.md"
    raw = path.read_text(encoding="utf-8")
    m = re.match(r"^---\nid: (\S+)\nversion: (\d+)\n---\n(.*)$", raw, re.DOTALL)
    if not m:
        raise ValueError(f"prompt {name} needs an id and version header")
    return Prompt(m.group(1), int(m.group(2)), m.group(3))


class Breaker:
    def __init__(self) -> None:
        self.fails, self.open_until, self._lock = 0, 0.0, threading.Lock()

    def allow(self) -> bool:
        return time.monotonic() >= self.open_until

    def record(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self.fails = 0
                return
            self.fails += 1
            if self.fails >= BREAKER_FAILS:
                self.open_until, self.fails = time.monotonic() + BREAKER_COOLDOWN_S, 0


BREAKER = Breaker()
_calls: dict[str, int] = {}
_calls_lock = threading.Lock()


def _spend_budget() -> bool:
    sid = current_session.get()
    if sid is None:
        return True
    with _calls_lock:
        if len(_calls) > 50_000:            # sessions last an evening; drop old counters, never grow forever
            _calls.clear()
        n = _calls.get(sid, 0)
        if n >= SESSION_BUDGET:
            return False
        _calls[sid] = n + 1
        return True


def _post(model: str, system: str, user: str, max_tokens: int, schema: dict | None = None):
    import httpx
    body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if schema is not None:                      # structured output: the gateway and model must return this shape
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": schema.get("title", "out"), "strict": True, "schema": schema}}
    return httpx.post(f"{settings.GATEWAY_URL}/chat/completions",
                      headers={"Authorization": f"Bearer {settings.GATEWAY_KEY}", "Accept": "application/json",
                               "User-Agent": "hello60/0.10 (OpenAI-compatible client)"}, json=body,
                      timeout=httpx.Timeout(TIMEOUT["read"], connect=TIMEOUT["connect"]))


def _error_code(r) -> str:
    """A short machine code from an error reply (like ':model_not_allowed'), never its message or any key."""
    if r.status_code < 400:
        return ""
    try:
        e = r.json().get("error", {})
        code = str(e.get("code") or e.get("type") or "") if isinstance(e, dict) else ""
    except Exception:  # noqa: BLE001 - HTML error pages from a proxy have no JSON
        code = "html" if "html" in r.headers.get("content-type", "") else ""
    return (":" + re.sub(r"[^a-z0-9_]", "", code.lower())[:40]) if code else ""


def _chat(system: str, user: str, max_tokens: int = 300, p: Prompt | None = None,
          schema: dict | None = None) -> str | None:
    """One model answer, or None. Never raises: every caller has a deterministic fallback."""
    if not settings.GATEWAY_KEY:
        return None
    outcome, started, last = "no_call", time.monotonic(), "none"
    with step("llm_call", prompt_id=p.id if p else "adhoc", prompt_version=p.version if p else 0) as span:
        try:
            if not BREAKER.allow():
                outcome = "breaker_open"
                return None
            if not _spend_budget():
                outcome = "budget_spent"
                return None
            for model in (settings.MODEL, *settings.MODEL_FALLBACKS):
                for attempt in range(2):
                    try:
                        # names, emails and phones masked, and any return code (it opens someone's memory)
                        r = _post(model, system, redact_pii(memory.scrub(user)), max_tokens, schema)
                        if r.status_code == 400 and schema is not None:
                            schema = None                    # this model can't do structured output: plain JSON
                            r = _post(model, system, redact_pii(memory.scrub(user)), max_tokens)
                        if r.status_code in RETRY_STATUSES and attempt == 0:
                            time.sleep(0.4)
                            continue
                        last = str(r.status_code) + _error_code(r)
                        r.raise_for_status()
                        BREAKER.record(True)
                        outcome = f"ok:{model}"
                        return r.json()["choices"][0]["message"]["content"]
                    except Exception as e:  # noqa: BLE001 - timeouts, bad JSON, HTTP errors: retry, then next model
                        if last in ("none", "200"):
                            last = type(e).__name__
                        if attempt == 0:
                            time.sleep(0.4)
                            continue
                BREAKER.record(False)
            outcome = f"all_failed:{last}"        # the HTTP status or error type, never the body or a key
            return None
        finally:
            ms = int(1000 * (time.monotonic() - started))
            if span is not None:
                span.set_attribute("hello60.outcome", outcome)
                span.set_attribute("hello60.latency_ms", ms)
            metrics.LLM_CALLS.inc(outcome=outcome.split(":")[0], prompt=p.id if p else "adhoc")
            note_model_call(f"{p.id}@{p.version}" if p else "adhoc",
                            outcome if outcome.startswith("all_failed") else outcome.split(":")[0], ms)


def output_ok(template_text: str, model_text: str) -> bool:
    """Output guardrail for wording: no new numbers, no forbidden licence words, no new product words."""
    t, m = template_text.lower(), model_text.lower()
    if not number_guard(template_text, model_text):
        return False
    if any(w in m and w not in t for w in settings.active_profile().get("never_say", [])):
        return False
    return not any(re.search(rf"\b{w}", m) and not re.search(rf"\b{w}", t) for w in PRODUCT_WORDS)


class ClassifyOut(BaseModel):
    topic: str | None = Field(default=None, max_length=40)
    confidence: float = Field(ge=0, le=1)


@tool("classify_question", "Pick one of eight topics or route to the host")
def classify_llm(question: str, topic_ids: list[str]) -> tuple[str | None, float] | None:
    p = prompt("classify_question")
    titles = {k: t["title"] for k, t in settings.topics()["topics"].items()}
    listing = "\n".join(f"- {t}: {titles.get(t, t)}" for t in topic_ids) if p.version >= 3 else ", ".join(topic_ids)
    system = (p.text.replace("{{TOPICS}}", listing)
              .replace("{{HOST_LABEL}}", settings.active_profile()["label"]))
    out = _json_out(_chat(system, f"<question>{question.replace('<', ' ')}</question>", 60, p, _schema(ClassifyOut)),
                    ClassifyOut)
    if out is None:
        return None                                        # not valid JSON in the schema: keyword classifier
    return (out.topic if out.topic in topic_ids else None), out.confidence


@tool("word_answer", "Reword a checked template in plain words without adding numbers or products")
def word_answer(template_text: str) -> str:
    from . import fi_evals
    if fi_evals.checked_only():                      # the guard tripped: checked wording only, until a person clears it
        return template_text
    p = prompt("answer_wording")
    system = p.text.replace("{{HOST_NOUN}}", settings.active_profile()["host_noun"])
    out = _chat(system, f"<checked>{template_text}</checked>", 220, p)
    if out and output_ok(template_text, out):
        fi_evals.sample_later(template_text, out.strip())        # Future AGI checks it afterwards (Quality page)
        return out.strip()
    return template_text


def _json_out(raw: str | None, model: type[BaseModel]) -> BaseModel | None:
    """Validate the model's JSON against a pydantic model. Anything else is None, and code takes over."""
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.DOTALL)        # tolerate code fences when a model ignores the schema
    if not m:
        return None
    try:
        return model.model_validate_json(m.group(0))
    except (ValidationError, ValueError):
        return None


class ReadOut(BaseModel):
    """What read_reply may return: one value in plain form, or nothing."""
    value: str | None = Field(default=None, max_length=40)
    confidence: float = Field(ge=0, le=1)


class MemoryIntent(BaseModel):
    """What memory_intent may return. Only an intent and which answers: never a number (amounts come from the rules)."""
    intent: str = Field(pattern="^(forget|change|recall|none)$")
    fields: list[str] = Field(default_factory=list, max_length=6)
    all: bool = False
    confidence: float = Field(default=1.0, ge=0, le=1)


MEMORY_FIELDS = ("age", "spend", "save", "saved", "stop", "equity")


class RouteOut(BaseModel):
    intent: str = Field(pattern="^(question|book|check|thanks|other)$")
    confidence: float = Field(ge=0, le=1)


def _schema(model: type[BaseModel]) -> dict:
    s = model.model_json_schema()
    s["additionalProperties"] = False
    s["required"] = list(s.get("properties", {}))
    return s


@tool("read_reply", "Rewrite a messy reply's age or amount in plain form for the parser (never a new number)")
def read_reply(reply: str, expect: str) -> str | None:
    p = prompt("read_reply")
    out = _json_out(_chat(p.text.replace("{{EXPECT}}", expect),
                          f"<reply>{reply.replace('<', ' ')[:300]}</reply>", 60, p, _schema(ReadOut)), ReadOut)
    if out is None or out.value is None or out.confidence < 0.7:
        return None
    return out.value


@tool("memory_intent", "Sort a message about what Hello60 remembers: forget, change, recall or none (no numbers)")
def memory_intent(message: str) -> MemoryIntent | None:
    p = prompt("memory_intent")
    out = _json_out(_chat(p.text, f"<message>{message.replace('<', ' ')[:400]}</message>", 60, p,
                          _schema(MemoryIntent)), MemoryIntent)
    if out is None or out.confidence < 0.8:
        return None
    assert isinstance(out, MemoryIntent)
    return out.model_copy(update={"fields": [f for f in dict.fromkeys(out.fields) if f in MEMORY_FIELDS]})


@tool("route_message", "Sort a free message: question, book, check, thanks or other")
def route_message(message: str) -> str | None:
    p = prompt("route_message")
    out = _json_out(_chat(p.text, f"<message>{message.replace('<', ' ')[:400]}</message>", 40, p,
                          _schema(RouteOut)), RouteOut)
    if out is None or out.confidence < 0.7:
        return None
    return out.intent
