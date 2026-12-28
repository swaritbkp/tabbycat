"""Attendee phone screens (T-10): one server-rendered page plus static CSS, JS and fonts.

The page carries a small JSON boot block (host, disclaimers, topics, sample people) so the first screen
needs no extra request. Everything after that talks to the JSON API in app.py.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import settings
from .limits import MAX_QUESTIONS

STATIC = Path(__file__).parent / "static"
router = APIRouter()
EVENT_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
HEADERS = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
           "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
           "Permissions-Policy": "microphone=(self), camera=(), geolocation=(), payment=()"}


def _boot(event_id: str) -> dict:
    from .store import REPO
    prof = settings.active_profile()
    try:
        ev = REPO.event(event_id) or {}
    except Exception:  # noqa: BLE001 - the page must open even if storage is slow
        ev = {}
    people = json.loads((settings.ROOT / "demo" / "personas.json").read_text(encoding="utf-8"))["attendees"]
    topics = settings.topics()["topics"]
    return {
        "event_id": event_id,
        "event_title": ev.get("title"),
        "host": settings.HOST_NAME,
        "host_label": prof["label"],
        "host_noun": prof["host_noun"],
        "check_name": prof["check_name"],
        "lists": prof["lists"],
        "disclaimers": settings.disclaimer_lines(),
        "consent": settings.rules()["R-DPDP-CONSENT"]["text"],
        "topics": [{"id": k, "title": v["title"]} for k, v in topics.items()],
        "max_questions": MAX_QUESTIONS,
        "samples": [{"id": p["id"], "name": p["name"], "about": f"{p['age']}, {p['city']}, {p['work']}"}
                    for p in people],
    }


def page(event_id: str = "demo") -> HTMLResponse:
    boot = json.dumps(_boot(event_id), ensure_ascii=False).replace("<", "\\u003c")
    host = html.escape(settings.HOST_NAME)
    body = (STATIC / "index.html").read_text(encoding="utf-8")
    body = body.replace("{{HOST}}", host).replace("{{BOOT}}", boot)
    return HTMLResponse(body, headers=HEADERS)


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def home():
    return page()


@router.get("/e/{event_id}", response_class=HTMLResponse, include_in_schema=False)
def event(event_id: str):
    """The address printed in the QR code for one talk."""
    if not EVENT_ID.match(event_id):
        raise HTTPException(404, "unknown event")
    return page(event_id)


SECURITY_TXT = """Contact: https://github.com/swaritbkp/tabbycat/security/advisories/new
Expires: 2027-12-31T23:59:59.000Z
Preferred-Languages: en, hi
Policy: https://github.com/swaritbkp/tabbycat/blob/main/docs/SECURITY_PRIVACY.md
"""


@router.get("/.well-known/security.txt", include_in_schema=False)
def security_txt():
    """RFC 9116: where to report a security problem."""
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(SECURITY_TXT)


@router.get("/sw.js", include_in_schema=False)
def service_worker():
    """The service worker must be served from the root to look after / and /e/... pages."""
    return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


def mount(app) -> None:
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
