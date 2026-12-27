"""Model calls through the Future AGI Agent Command Center gateway (OpenAI-compatible).

The model does two narrow jobs only: classify a question into one of eight topics, and
reword a filled, checked template in plain words. It never produces a number: number_guard
rejects any wording that adds one, and the template text is used instead.
If no gateway key is set, both jobs fall back to deterministic code.
"""
from __future__ import annotations

import json
import re

from . import settings
from .guard import number_guard, redact_pii
from .tracing import tool

PROMPTS = settings.ROOT / "prompts"


def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


def _chat(system: str, user: str, max_tokens: int = 300) -> str | None:
    if not settings.GATEWAY_KEY:
        return None
    try:
        import httpx
    except ImportError:
        return None
    try:
        r = httpx.post(
            f"{settings.GATEWAY_URL}/chat/completions",
            headers={"Authorization": f"Bearer {settings.GATEWAY_KEY}"},
            json={"model": settings.MODEL, "temperature": 0, "max_tokens": max_tokens,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": redact_pii(user)}]},
            timeout=20,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    except Exception:  # noqa: BLE001 - deliberate fallback, app must keep running
        return None   # the caller falls back to deterministic code; the trace records the miss


@tool("classify_question", "Pick one of eight topics or route to the adviser")
def classify_llm(question: str, topic_ids: list[str]) -> tuple[str | None, float] | None:
    out = _chat(_prompt("classify_question.md").replace("{{TOPICS}}", ", ".join(topic_ids)), question, 60)
    if not out:
        return None
    try:
        m = re.search(r"\{.*\}", out, re.DOTALL)          # tolerate code fences or extra words
        data = json.loads(m.group(0)) if m else {}
        topic = data.get("topic")
        conf = float(data.get("confidence", 0))
        return (topic if topic in topic_ids else None), conf
    except Exception:  # noqa: BLE001 - deliberate fallback, app must keep running
        return None


@tool("word_answer", "Reword a checked template in plain words without adding numbers")
def word_answer(template_text: str) -> str:
    out = _chat(_prompt("answer_wording.md"), template_text, 220)
    if out and number_guard(template_text, out):
        return out.strip()
    return template_text
