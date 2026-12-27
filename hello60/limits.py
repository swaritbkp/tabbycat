"""Abuse limits (T-12): request size, per-IP and per-session rates, a cap on questions, and 400 on bad JSON.

Limits are per app server and kept in memory, which suits one server at an event. Behind several servers, move
the counters to Redis or Postgres. Everyone at one venue may share a single Wi-Fi address, so the per-IP limit is
generous and the per-session limit does the real work. Every number can be changed with an environment variable.
"""
from __future__ import annotations

import os
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


def _env(name: str, default: int) -> int:
    return int(os.getenv(name, default))


MAX_BODY_BYTES = _env("HELLO60_MAX_BODY_BYTES", 16_384)
MAX_QUESTIONS = _env("HELLO60_MAX_QUESTIONS", 10)            # per session; the host takes the rest in person
# (requests, window in seconds)
RULES = {
    "ip": (_env("HELLO60_RATE_IP_PER_MIN", 600), 60),           # a whole venue on one Wi-Fi
    "session": (_env("HELLO60_RATE_SESSION_PER_MIN", 60), 60),     # every typed reply is now one turn
    "create": (_env("HELLO60_RATE_CREATE_PER_HOUR", 400), 3600),  # new sessions per IP
    "login": (_env("HELLO60_RATE_LOGIN_PER_10MIN", 10), 600),     # host sign-in tries per IP
    "statement": (_env("HELLO60_RATE_STATEMENT_PER_HOUR", 3), 3600),  # CAS uploads per session
}
SESSION_PATH = re.compile(r"^/sessions/(ses_[\w-]+)")
STATEMENT_PATH = re.compile(r"^/sessions/ses_[\w-]+/statement$")
MAX_STATEMENT_BYTES = 5 * 1024 * 1024 + 64 * 1024          # the PDF limit plus the form around it


class Limiter:
    """Sliding-window counter. allow() returns 0 if allowed, else seconds to wait."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: int, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._hits) > 100_000:     # prune idle keys so memory stays bounded
                for k in [k for k, v in self._hits.items() if not v or v[-1] <= now - 3600]:
                    del self._hits[k]
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(1, int(q[0] + window - now) + 1)
            q.append(now)
            return 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


LIMITER = Limiter()


def client_ip(request: Request) -> str:
    """Behind your own proxy (HELLO60_TRUST_PROXY=1), the address that proxy added: the right-most entry of
    X-Forwarded-For, or the HELLO60_PROXY_HOPS-th from the right behind a chain. Entries further left were written
    by the client and are never trusted, so nobody can dodge a rate limit by typing an address."""
    if os.getenv("HELLO60_TRUST_PROXY") == "1":
        hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
        n = max(1, int(os.getenv("HELLO60_PROXY_HOPS", "1")))
        if len(hops) >= n:
            return hops[-n]
    return request.client.host if request.client else "unknown"


def _too_many(wait: int, what: str) -> JSONResponse:
    return JSONResponse({"detail": f"too many {what}; try again in {wait} seconds"}, status_code=429,
                        headers={"Retry-After": str(wait)})


class AbuseLimits(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        size = request.headers.get("content-length")
        cap = MAX_STATEMENT_BYTES if STATEMENT_PATH.match(request.url.path) else MAX_BODY_BYTES
        if size and size.isdigit() and int(size) > cap:
            return JSONResponse({"detail": "request too large"}, status_code=413)
        if request.method in ("POST", "PUT", "PATCH") and not size:
            body = await request.body()                     # chunked upload: measure it
            if len(body) > cap:
                return JSONResponse({"detail": "request too large"}, status_code=413)
        ip, path = client_ip(request), request.url.path
        checks = [("ip:" + ip, "ip", "requests")]
        if request.method == "POST" and (path == "/sessions" or path.startswith("/sessions/demo/")):
            checks.append(("create:" + ip, "create", "new sessions"))
        if path == "/host/login":
            checks.append(("login:" + ip, "login", "sign-in tries"))
        m = SESSION_PATH.match(path)
        if m:
            checks.append(("session:" + m.group(1), "session", "requests"))
            if request.method == "POST" and STATEMENT_PATH.match(path):
                checks.append(("statement:" + m.group(1), "statement", "statement uploads"))
        for key, rule, what in checks:
            limit, window = RULES[rule]
            wait = LIMITER.allow(key, limit, window)
            if wait:
                return _too_many(wait, what)
        return await call_next(request)


async def bad_json_is_400(request: Request, exc: RequestValidationError):
    """Malformed JSON is the caller's mistake in form, so 400; well-formed but invalid answers stay 422."""
    if any(e.get("type") == "json_invalid" for e in exc.errors()):
        return JSONResponse({"detail": "request body is not valid JSON"}, status_code=400)
    # Say what was wrong and where, but never echo the value back (it may be personal data)
    return JSONResponse({"detail": [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
                                    for e in exc.errors()]}, status_code=422)
