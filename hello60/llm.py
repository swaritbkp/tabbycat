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
import json
import re
import threading
import time
from dataclasses import dataclass
from functools import lru_cache

from . import settings
from .guard import number_guard, redact_pii
from .tracing import step, tool

PROMPTS = settings.ROOT / "prompts"
TIMEOUT = {"connect": 3.0, "read": 8.0}       # a person is waiting on a phone
RETRY_STATUSES = {429, 500, 502, 503, 504}
BREAKER_FAILS, BREAKER_COOLDOWN_S = 3, 60
SESSION_BUDGET = 20                           # model calls per attendee session; the rest use code
PRODUCT_WORDS = ("fund", "scheme", "policy", "insurer", "ulip", "nps", "elss", "stock", "share", "buy", "sell",
                 "switch", "guarantee", "assured", "best", "top-rated")

current_session: contextvars.ContextVar[str | None] = contextvars.ContextVar("hello60_session", default=None)


@dataclass(frozen=True)
class Prompt:
    id: str
    version: int
    text: str


@lru_cache
def prompt(name: str) -> Prompt:
    raw = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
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


def _post(model: str, system: str, user: str, max_tokens: int):
    import httpx
    return httpx.post(
        f"{settings.GATEWAY_URL}/chat/completions",
        headers={"Authorization": f"Bearer {settings.GATEWAY_KEY}"},
        json={"model": model, "temperature": 0, "max_tokens": max_tokens,
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        timeout=httpx.Timeout(TIMEOUT["read"], connect=TIMEOUT["connect"]),
    )


def _chat(system: str, user: str, max_tokens: int = 300, p: Prompt | None = None) -> str | None:
    """One model answer, or None. Never raises: every caller has a deterministic fallback."""
    if not settings.GATEWAY_KEY:
        return None
    outcome, started = "no_call", time.monotonic()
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
                        r = _post(model, system, redact_pii(user), max_tokens)
                        if r.status_code in RETRY_STATUSES and attempt == 0:
                            time.sleep(0.4)
                            continue
                        r.raise_for_status()
                        BREAKER.record(True)
                        outcome = f"ok:{model}"
                        return r.json()["choices"][0]["message"]["content"]
                    except Exception:  # noqa: BLE001 - timeouts, bad JSON, HTTP errors: retry, then next model
                        if attempt == 0:
                            time.sleep(0.4)
                            continue
                BREAKER.record(False)
            outcome = "all_failed"
            return None
        finally:
            if span is not None:
                span.set_attribute("hello60.outcome", outcome)
                span.set_attribute("hello60.latency_ms", int(1000 * (time.monotonic() - started)))


def output_ok(template_text: str, model_text: str) -> bool:
    """Output guardrail for wording: no new numbers, no forbidden licence words, no new product words."""
    t, m = template_text.lower(), model_text.lower()
    if not number_guard(template_text, model_text):
        return False
    if any(w in m and w not in t for w in settings.active_profile().get("never_say", [])):
        return False
    return not any(re.search(rf"\b{w}", m) and not re.search(rf"\b{w}", t) for w in PRODUCT_WORDS)


@tool("classify_question", "Pick one of eight topics or route to the host")
def classify_llm(question: str, topic_ids: list[str]) -> tuple[str | None, float] | None:
    p = prompt("classify_question")
    system = (p.text.replace("{{TOPICS}}", ", ".join(topic_ids))
              .replace("{{HOST_LABEL}}", settings.active_profile()["label"]))
    out = _chat(system, f"<question>{question.replace('<', ' ')}</question>", 60, p)
    if not out:
        return None
    try:
        m = re.search(r"\{.*\}", out, re.DOTALL)          # tolerate code fences or extra words
        if not m:
            return None                                    # not JSON at all: use the keyword classifier
        data = json.loads(m.group(0))
        topic = data.get("topic")
        conf = min(1.0, max(0.0, float(data.get("confidence", 0))))
        return (topic if topic in topic_ids else None), conf
    except Exception:  # noqa: BLE001 - malformed model output: fall back to keywords
        return None


@tool("word_answer", "Reword a checked template in plain words without adding numbers or products")
def word_answer(template_text: str) -> str:
    p = prompt("answer_wording")
    system = p.text.replace("{{HOST_NOUN}}", settings.active_profile()["host_noun"])
    out = _chat(system, f"<checked>{template_text}</checked>", 220, p)
    if out and output_ok(template_text, out):
        return out.strip()
    return template_text
