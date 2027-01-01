"""Future AGI evals, live: a slim client for the same evaluation endpoint that Future AGI's own SDK
(ai-evaluation's Evaluator.evaluate) calls, without its heavy dependencies.

Two uses:
- In the turn: the letter from you at 60 is shown in the model's words only if Future AGI's checks pass
  (detect_hallucination against the checked template, is_harmful_advice). A failure, a timeout or no keys means
  the checked template is shown, so the person never waits long and never sees an unchecked claim.
- After the turn: a sample of the model's rewordings of checked answers is evaluated in the background.
Every result goes to a small in-memory log for the host's Quality page and to a counter. Inputs are already
redacted text from the agent; no names, emails or session contact details are ever sent.
"""
from __future__ import annotations

import os
import random
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

import httpx

from . import memory, metrics
from .guard import redact_pii

BASE_URL = os.getenv("FI_BASE_URL", "https://api.futureagi.com").rstrip("/")
PATH = "/sdk/api/v1/new-eval/"
MODEL = os.getenv("HELLO60_EVAL_MODEL", "turing_flash")
SAMPLE = float(os.getenv("HELLO60_EVAL_SAMPLE", "1"))          # share of model rewordings evaluated afterwards
PER_HOUR = int(os.getenv("HELLO60_EVAL_PER_HOUR", "300"))       # cap on calls an hour, across everything
LOG_MAX = 200
GOOD = {"passed", "pass", "true", "yes", "1"}
BAD = {"failed", "fail", "false", "no", "0"}


@dataclass
class EvalResult:
    eval: str
    passed: bool | None            # None: no verdict (no keys, timeout, error)
    reason: str = ""
    ms: int = 0
    status: str = "ok"              # ok, no_keys, over_budget, timeout, http_<code>, error
    where: str = ""                 # what was checked: letter, reword
    at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))


ALIASES = {      # same idea as the SDK's cloud registry: send the keys the backend asks for, under its names
    "output": ("output", "response", "answer", "input"),
    "input": ("input", "query", "question", "output"),
    "context": ("context", "contexts", "input"),
    "text": ("text", "output", "input"),
    "response": ("response", "output", "input"),
    "query": ("query", "input"),
}
REGISTRY_PATH = "/sdk/api/v1/get-evals/"
REGISTRY_TTL = 3600
_registry: dict = {"at": 0.0, "by_name": {}}

LOG: deque[EvalResult] = deque(maxlen=LOG_MAX)
_lock = threading.Lock()
_window: deque[float] = deque()
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="fi-eval")


def keys() -> tuple[str, str]:
    return os.getenv("FI_API_KEY", ""), os.getenv("FI_SECRET_KEY", "")


def enabled() -> bool:
    return all(keys())


def _budget() -> bool:
    now = time.monotonic()
    with _lock:
        while _window and now - _window[0] > 3600:
            _window.popleft()
        if len(_window) >= PER_HOUR:
            return False
        _window.append(now)
        return True


def verdict(output: object) -> bool | None:
    """Future AGI returns Passed/Failed for these checks; some return a bool or a score from 0 to 1."""
    if isinstance(output, bool):
        return output
    if isinstance(output, (int, float)):
        return output >= 0.5
    if isinstance(output, str):
        o = output.strip().lower()
        if o in GOOD:
            return True
        if o in BAD:
            return False
        try:
            return float(o) >= 0.5
        except ValueError:
            return None
    return None


def parse(body: dict) -> tuple[bool | None, str]:
    """{"result": [{"evaluations": [{"name", "output", "reason", ...}]}]}, or that wrapped in {"result": {...}}."""
    res = body.get("result")
    if isinstance(res, dict) and "result" in res:
        res = res["result"]
    if isinstance(res, dict):
        res = [res]
    for item in res or []:
        for ev in (item.get("evaluations") or [item]):
            if "output" in ev:
                return verdict(ev.get("output")), str(ev.get("reason") or "")[:300]
    return None, ""


def registry(client: httpx.Client | None = None) -> dict[str, dict]:
    """The backend's list of evals and the input keys each needs, cached for an hour. Empty if unreachable."""
    api, secret = keys()
    if not (api and secret):
        return {}
    if _registry["by_name"] and time.monotonic() - _registry["at"] < REGISTRY_TTL:
        return dict(_registry["by_name"])
    try:
        c = client or httpx.Client(timeout=8.0)
        try:
            r = c.get(BASE_URL + REGISTRY_PATH, headers={"X-Api-Key": api, "X-Secret-Key": secret,
                                                         "User-Agent": "hello60/0.11 (evals)"})
        finally:
            if client is None:
                c.close()
        r.raise_for_status()
        items = r.json().get("result") or []
        by_name = {i["name"]: i for i in items if isinstance(i, dict) and i.get("name")}
    except Exception:  # noqa: BLE001 - fall back to sending our own keys
        return {}
    _registry.update(at=time.monotonic(), by_name=by_name)
    return dict(by_name)


def required_keys(eval_name: str, client: httpx.Client | None = None) -> list[str]:
    info = registry(client).get(eval_name) or {}
    return list((info.get("config") or {}).get("required_keys") or [])


def map_inputs(eval_name: str, inputs: dict[str, str], client: httpx.Client | None = None) -> dict[str, str]:
    need = required_keys(eval_name, client)
    if not need:
        return dict(inputs)
    out = {}
    for k in need:
        hit = next((inputs[a] for a in ALIASES.get(k, (k,)) if a in inputs), inputs.get(k))
        if hit is not None:
            out[k] = hit
    return out


def _problem(r: httpx.Response) -> str:
    """A short, safe description of a refused call for the Quality page: the backend's message, cut short."""
    try:
        body = r.json()
        msg = body.get("message") or body.get("detail") or body.get("error") or body.get("result") or ""
    except Exception:  # noqa: BLE001
        msg = ""
    return redact_pii(str(msg))[:160]


# ---------------------------------------------------------------- the guard that acts on its own

# If Future AGI's checks fail the model's live wording too often in an hour, Hello60 switches to checked wording only
# (the calculators' and templates' own text, no model rewording, no polished letter) and flags the host, until a
# person clears it on the Quality page. Planted tests (where="planted-...") never count: they are meant to fail.
GUARD_WINDOW = 3600
GUARD_MIN_FAILS = int(os.getenv("HELLO60_GUARD_MIN_FAILS", "3"))
GUARD_RATE = float(os.getenv("HELLO60_GUARD_RATE", "0.2"))
WATCHED = ("reword", "letter")
GUARD: dict = {"tripped_at": None, "why": "", "since": 0.0, "cleared_at": None}
_guard_lock = threading.Lock()
_seen: deque[tuple[float, bool]] = deque(maxlen=1000)


def _watch(r: EvalResult) -> None:
    if r.passed is None or not r.where.startswith(WATCHED):
        return
    now = time.time()
    with _guard_lock:
        _seen.append((now, bool(r.passed)))
        recent = [ok for t, ok in _seen if now - t < GUARD_WINDOW and t >= GUARD["since"]]
        fails = recent.count(False)
        if GUARD["tripped_at"] is None and fails >= GUARD_MIN_FAILS and fails / len(recent) >= GUARD_RATE:
            GUARD["tripped_at"] = datetime.now(UTC).isoformat(timespec="seconds")
            GUARD["why"] = f"{fails} of the last {len(recent)} checks of the model's wording failed in the past hour"
            metrics.ERRORS.inc(kind="guard_tripped")


def checked_only() -> bool:
    """True while the guard holds: show checked wording only."""
    return GUARD["tripped_at"] is not None


def clear_guard() -> None:
    """A person cleared it on the Quality page. Failures before now no longer count."""
    with _guard_lock:
        GUARD.update(tripped_at=None, why="", since=time.time(), cleared_at=datetime.now(UTC).isoformat(timespec="seconds"))


def run(eval_name: str, inputs: dict[str, str], where: str, timeout: float = 6.0,
        client: httpx.Client | None = None) -> EvalResult:
    """One Future AGI eval. Never raises."""
    started = time.monotonic()
    api, secret = keys()

    def done(passed: bool | None, status: str, reason: str = "") -> EvalResult:
        r = EvalResult(eval_name, passed, reason, int(1000 * (time.monotonic() - started)), status, where)
        LOG.append(r)
        _watch(r)
        metrics.FI_EVALS.inc(eval=eval_name, result="error" if passed is None else "passed" if passed else "failed")
        return r

    if not (api and secret):
        return done(None, "no_keys")
    if not _budget():
        return done(None, "over_budget")
    inputs = map_inputs(eval_name, inputs, client)
    payload = {"eval_name": eval_name, "inputs": {k: redact_pii(memory.scrub(v))[:4000] for k, v in inputs.items()},
               "model": MODEL, "span_id": None, "custom_eval_name": None, "trace_eval": False,
               "is_async": False, "error_localizer": False}
    headers = {"X-Api-Key": api, "X-Secret-Key": secret, "Content-Type": "application/json",
               "User-Agent": "hello60/0.11 (evals)"}
    try:
        c = client or httpx.Client(timeout=timeout)
        try:
            r = c.post(BASE_URL + PATH, json=payload, headers=headers, timeout=timeout)
        finally:
            if client is None:
                c.close()
        if r.status_code != 200:
            return done(None, f"http_{r.status_code}", _problem(r))
        passed, reason = parse(r.json())
        return done(passed, "ok" if passed is not None else "no_verdict", reason)
    except httpx.TimeoutException:
        return done(None, "timeout")
    except Exception as e:  # noqa: BLE001 - an eval must never break a turn
        return done(None, f"error:{type(e).__name__}")


def check_wording(template: str, model_text: str, where: str, timeout: float = 6.0) -> list[EvalResult]:
    """The two checks for a model's rewording of checked text, run side by side."""
    jobs = [("detect_hallucination", {"input": template, "output": model_text}),
            ("is_harmful_advice", {"input": model_text})]
    futures = [_pool.submit(run, n, i, where, timeout) for n, i in jobs]
    return [f.result() for f in futures]


def sample_later(template: str, model_text: str, where: str = "reword") -> None:
    """Evaluate a rewording in the background, for the Quality page. Sampled and capped."""
    if enabled() and random.random() < SAMPLE:
        _pool.submit(check_wording, template, model_text, where, 15.0)


def summary() -> dict:
    """Pass rates per eval and the latest results, for the host's Quality page."""
    rows = list(LOG)
    per: dict[str, dict] = {}
    for r in rows:
        d = per.setdefault(r.eval, {"passed": 0, "failed": 0, "no_verdict": 0})
        d["passed" if r.passed else "failed" if r.passed is False else "no_verdict"] += 1
    for d in per.values():
        judged = d["passed"] + d["failed"]
        d["pass_rate"] = round(100 * d["passed"] / judged) if judged else None
    return {"enabled": enabled(), "model": MODEL, "evals": per, "latest": [asdict(r) for r in reversed(rows)][:50],
            "guard": dict(GUARD)}


def our_evals() -> list[dict]:
    """For the Quality page: whether each eval Hello60 uses is on the backend, and the keys it asks for."""
    reg = registry()
    return [{"eval": n, "known": n in reg if reg else None, "keys": required_keys(n) if reg else []}
            for n in ("detect_hallucination", "is_harmful_advice")]
