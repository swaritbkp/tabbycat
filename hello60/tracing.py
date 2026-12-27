"""Tracing for Hello60 with Future AGI traceAI (fi-instrumentation-otel).

If FI_API_KEY and FI_SECRET_KEY are set and the package is installed, spans go to the
Future AGI project HELLO60. Otherwise every decorator is a no-op, so tests and local runs work.
Keys live only in a local .env; never commit them.
"""
from __future__ import annotations

import contextvars
import functools
import os
from contextlib import contextmanager

PROJECT = os.getenv("HELLO60_TRACE_PROJECT", "HELLO60")
# The attendee session in play. Every span carries it as session.id, so Future AGI shows one conversation per
# attendee instead of a pile of steps; the model budget is counted per session with it too.
current_session: contextvars.ContextVar[str | None] = contextvars.ContextVar("hello60_session", default=None)
# Per-turn record of tools and model calls, filled while the agent runs one turn (agent/loop.py).
turn_log: contextvars.ContextVar[dict | None] = contextvars.ContextVar("hello60_turn_log", default=None)


def note_tool(name: str, ms: int) -> None:
    log = turn_log.get()
    if log is not None:
        log["tools"].append({"name": name, "ms": ms})


def note_model_call(prompt: str, outcome: str, ms: int) -> None:
    log = turn_log.get()
    if log is not None:
        log["model"].append({"prompt": prompt, "outcome": outcome, "ms": ms})
_tracer = None

if os.getenv("FI_API_KEY") and os.getenv("FI_SECRET_KEY"):
    try:
        from fi_instrumentation import FITracer, register
        from fi_instrumentation.fi_types import ProjectType

        _provider = register(project_type=ProjectType.OBSERVE, project_name=PROJECT)
        _tracer = FITracer(_provider.get_tracer(__name__))
    except Exception:  # noqa: BLE001 - deliberate fallback, app must keep running
        _tracer = None


def tool(name: str, description: str = ""):
    """Mark a calculator or tool call as a traced tool span.

    Only the tool's name, description, outcome and the session id are recorded, never its arguments or result:
    those can hold what a person typed, or the name and email given to book a meeting."""
    def wrap(fn):
        if _tracer is None:
            return fn
        desc = description or (fn.__doc__ or "").strip()[:200]

        @functools.wraps(fn)
        def run(*a, **kw):
            with _tracer.start_as_current_span(name, fi_span_kind="tool") as span:
                sid = current_session.get()
                if sid:
                    span.set_attribute("session.id", sid)
                span.set_attribute("tool.name", name)
                span.set_attribute("tool.description", desc)
                try:
                    out = fn(*a, **kw)
                    span.set_attribute("hello60.outcome", "ok")
                    return out
                except Exception as e:
                    span.set_attribute("hello60.outcome", type(e).__name__)
                    raise
        return run
    return wrap


@contextmanager
def step(name: str, **attrs):
    """A chain span around one flow step. Use inside endpoints instead of decorating them,
    so FastAPI keeps the endpoint signature. Attributes must not include personal data."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name, fi_span_kind="chain") as span:
        sid = current_session.get()
        if sid:
            span.set_attribute("session.id", sid)
        for k, v in attrs.items():
            if v is not None:
                span.set_attribute(f"hello60.{k}", v if isinstance(v, (str, int, float, bool)) else str(v))
        yield span


def enabled() -> bool:
    return _tracer is not None
