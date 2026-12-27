"""Request ids, structured JSON logs, idempotency keys and error envelopes.

Logs are one JSON object per line on stdout, with no personal data: no names, emails, phone numbers, request
bodies or answer text. Session ids are logged as a short hash so a host can follow one person's requests
without the log holding the id itself.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sys
import threading
import time
import uuid
from collections import OrderedDict

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware

from .limits import SESSION_PATH

log = logging.getLogger("hello60")
if not log.handlers:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    log.propagate = False


def event(name: str, **fields) -> None:
    log.info(json.dumps({"ts": round(time.time(), 3), "event": name, **fields}, default=str))


def short_hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:10]


class RequestLog(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex[:16]
        request.state.request_id = rid
        started = time.monotonic()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            route = request.scope.get("route")
            m = SESSION_PATH.match(request.url.path)
            event("http", request_id=rid, method=request.method,
                  route=getattr(route, "path", request.url.path if not m else "/sessions/{id}/..."),
                  status=status, ms=int(1000 * (time.monotonic() - started)),
                  session=short_hash(m.group(1)) if m else None)


# Idempotency: a retried POST with the same Idempotency-Key gets the first answer back instead of acting twice.
IDEMPOTENT_TTL_S = 24 * 3600
IDEMPOTENT_MAX = 10_000


class _IdemStore:
    def __init__(self) -> None:
        self.items: OrderedDict[str, tuple[float, str, int, bytes, str]] = OrderedDict()
        self.locks: dict[str, threading.Lock] = {}
        self.lock = threading.Lock()

    def key_lock(self, k: str) -> threading.Lock:
        with self.lock:
            return self.locks.setdefault(k, threading.Lock())

    def get(self, k: str):
        with self.lock:
            v = self.items.get(k)
            if v and time.time() - v[0] > IDEMPOTENT_TTL_S:
                self.items.pop(k, None)
                return None
            return v

    def put(self, k: str, v) -> None:
        with self.lock:
            self.items[k] = v
            while len(self.items) > IDEMPOTENT_MAX:
                old, _ = self.items.popitem(last=False)
                self.locks.pop(old, None)


IDEM = _IdemStore()


class Idempotency(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        key = request.headers.get("idempotency-key")
        if (request.method != "POST" or not key or request.url.path.startswith("/host")
                or request.url.path.endswith("/statement")):
            return await call_next(request)      # host forms set cookies; statement uploads carry a password
        if len(key) > 64:
            return JSONResponse({"detail": "Idempotency-Key is too long"}, status_code=400)
        body = await request.body()
        digest = hashlib.sha256(body).hexdigest()
        k = f"{request.url.path}|{key}"
        with IDEM.key_lock(k):                     # two retries at once: the second waits for the first
            hit = IDEM.get(k)
            if hit:
                if hit[1] != digest:
                    return JSONResponse({"detail": "Idempotency-Key reused with a different body"}, status_code=422)
                return Response(hit[3], status_code=hit[2], media_type=hit[4], headers={"Idempotent-Replay": "true"})
            response = await call_next(request)
            chunks = [c async for c in response.body_iterator]
            data = b"".join(chunks)
            if response.status_code < 500:          # never cache a server error; let the client retry
                IDEM.put(k, (time.time(), digest, response.status_code, data,
                             response.headers.get("content-type", "application/json")))
            return Response(data, status_code=response.status_code, headers=dict(response.headers))


async def stale(request: Request, exc: Exception):
    """Two saves raced on one session (double tap, second tab). Nothing was overwritten; the phone retries."""
    event("stale_session", request_id=getattr(request.state, "request_id", None))
    return JSONResponse({"detail": "That was saved from another tap a moment ago. Please try again."},
                        status_code=409, headers={"Retry-After": "1"})


async def unhandled(request: Request, exc: Exception):
    rid = getattr(request.state, "request_id", "")
    transient = type(exc).__name__ in ("OperationalError", "PoolTimeout", "ConnectionTimeout")
    event("error", request_id=rid, kind=type(exc).__name__, transient=transient)
    if transient:
        return JSONResponse({"detail": "storage is busy; please try again", "request_id": rid}, status_code=503,
                            headers={"Retry-After": "2"})
    return JSONResponse({"detail": "something went wrong on our side", "request_id": rid}, status_code=500)
