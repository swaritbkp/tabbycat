"""Security controls that apply to every response, and the host token rules.

- Headers on every response: no sniffing, no framing, no referrer, cross-origin isolation, HSTS behind HTTPS, and
  no caching of anything personal. The phone page sets its own strict CSP (web.py); host pages get a CSP with no
  scripts at all (only inline styles), so an injected tag can't run.
- Host token: at least 24 characters. A shorter token leaves the host side locked, so a guessable token can never
  open it, and /ready says why.
- Host forms (sign-in, send) must come from this site: the Origin or Referer must match the host the request was
  made to. The cookie is SameSite=Strict already; this is the second lock.
- Client address: behind a proxy, the right-most X-Forwarded-For entry is the one the proxy added; everything to
  its left was typed by the client and is never trusted for rate limits.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

MIN_TOKEN = 24
HOST_CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'none'")
PRIVATE_PREFIXES = ("/sessions", "/host", "/metrics")


def host_token() -> str:
    """The host token if it is long enough to be safe, else empty (host side locked)."""
    t = os.getenv("HELLO60_HOST_TOKEN", "")
    return t if len(t) >= MIN_TOKEN else ""


def token_problem() -> str | None:
    t = os.getenv("HELLO60_HOST_TOKEN", "")
    if not t:
        return "host side locked: no HELLO60_HOST_TOKEN"
    if len(t) < MIN_TOKEN:
        return f"host side locked: HELLO60_HOST_TOKEN is shorter than {MIN_TOKEN} characters"
    return None


def same_origin(request: Request) -> bool:
    """True if the form was posted from a page on this site (Origin, else Referer, must match the Host)."""
    want = request.headers.get("host", "")
    src = request.headers.get("origin") or request.headers.get("referer") or ""
    return bool(want) and urlparse(src).netloc == want


def public_base(request: Request) -> str:
    """The site's public address for links people will open (posters, emails): HELLO60_PUBLIC_URL if set, else the
    request's own address, with https when the app is told it runs behind HTTPS."""
    url = os.getenv("HELLO60_PUBLIC_URL", "").rstrip("/")
    if url:
        return url
    base = str(request.base_url).rstrip("/")
    return "https://" + base.split("://", 1)[1] if os.getenv("HELLO60_HTTPS") == "1" else base


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        # Cookie-based host forms only: a bearer-token API call can't be forged by another site's page
        if (path.startswith("/host") and request.method == "POST" and "authorization" not in request.headers
                and not same_origin(request)):
            return JSONResponse({"detail": "host forms must be sent from this site"}, status_code=403)
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        h.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=(), payment=()")
        if os.getenv("HELLO60_HTTPS") == "1":
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if path.startswith(PRIVATE_PREFIXES):
            h["Cache-Control"] = "no-store"
        if path.startswith("/host") and h.get("content-type", "").startswith("text/html"):
            h["Content-Security-Policy"] = HOST_CSP
        return response
