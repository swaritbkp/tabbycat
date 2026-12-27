"""Host dashboard (T-11): sign in with the host token, read each brief, edit the answer, approve and send.

Server-rendered HTML, no JavaScript, under 20 KB a page. The token is kept in an HttpOnly, SameSite=Strict
cookie, so forms cannot be posted from another site. Edited answers are checked before sending: numbers that the
calculators did not produce and wording the host's licence forbids are shown as warnings for the host to fix.
"""
from __future__ import annotations

import hmac
import html
import os

from fastapi import APIRouter, Cookie, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from . import brief as brief_mod
from . import followup, settings
from .guard import number_guard
from .store import REPO

router = APIRouter()
COOKIE = "hello60_host"
CSS = """body{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1f2a37}
h1{color:#b4541a;font-size:1.4rem}.b{border:1px solid #d9dde3;border-radius:8px;padding:1rem;margin:1rem 0}
pre{white-space:pre-wrap;background:#f6f7f9;padding:.8rem;border-radius:6px;font-size:.85rem}
textarea{width:100%;min-height:7rem;font:inherit}.w{color:#9a3412;background:#fff7ed;padding:.5rem;border-radius:6px}
.s{color:#5b6573;font-size:.85rem}button{background:#b4541a;color:#fff;border:0;padding:.5rem 1rem;border-radius:6px}
.tag{font-size:.75rem;padding:.1rem .5rem;border-radius:99px;background:#f1f3f6}"""


def _token() -> str:
    return os.getenv("HELLO60_HOST_TOKEN", "")


def _ok(cookie: str | None) -> bool:
    t = _token()
    return bool(t) and cookie is not None and hmac.compare_digest(cookie.encode(), t.encode())


def _page(title: str, inner: str) -> HTMLResponse:
    prof = settings.active_profile()
    foot = " · ".join(html.escape(x) for x in settings.disclaimer_lines())
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                        f"<title>{html.escape(title)}</title><style>{CSS}</style>"
                        f"<h1>Hello60 · {html.escape(prof['brief_title'])}s for {html.escape(settings.HOST_NAME)}</h1>"
                        f"{inner}<p class=s>{foot}</p>")


def suggested_answer(session_id: str) -> str:
    s = REPO.get(session_id)
    text = "\n".join(q["yours"] for q in s.questions if q.get("yours"))
    return text or "Thank you for your question. I'd like to go through it with you in person."


def check_answer(session_id: str, text: str) -> list[str]:
    """Warnings for the host: numbers not from the calculators, words the licence forbids."""
    warnings = []
    s = REPO.get(session_id)
    source = suggested_answer(session_id) + "\n" + brief_mod.draft(s)["markdown"]
    if not number_guard(source, text):
        warnings.append("This answer has a number Hello60 did not calculate. Check it before sending.")
    bad = [w for w in settings.active_profile().get("never_say", []) if w in text.lower()]
    if bad:
        warnings.append("Your licence profile does not allow these words: " + ", ".join(bad) + ".")
    return warnings


@router.get("/host", response_class=HTMLResponse)
def host_home(hello60_host: str | None = Cookie(default=None), status: str | None = None):
    if not _ok(hello60_host):
        return _page("Sign in", "<form method=post action=/host/login class=b><p>Host token</p>"
                     "<input type=password name=token required> <button>Sign in</button></form>")
    briefs = REPO.briefs(status)
    if not briefs:
        return _page("Briefs", "<p>No briefs yet. They appear when someone books or leaves an email.</p>")
    cards = []
    for b in sorted(briefs, key=lambda x: x.get("status") != "draft"):
        if b["status"] == "draft":
            try:
                b["markdown"] = brief_mod.draft(REPO.get(b["session_id"]))["markdown"]
            except KeyError:
                continue
        bid = html.escape(b["brief_id"])
        form = ""
        if b["status"] == "draft":
            ans = html.escape(suggested_answer(b["session_id"]))
            form = (f"<form method=post action=/host/briefs/{bid}/send><p><b>Answer to send</b> "
                    f"<span class=s>(your disclaimers are added automatically)</span></p>"
                    f"<textarea name=answer_text>{ans}</textarea><p><button>Approve and send</button></p></form>")
        cards.append(f"<div class=b><span class=tag>{html.escape(b['status'])}</span>"
                     f"<pre>{html.escape(b['markdown'])}</pre>{form}</div>")
    return _page("Briefs", "".join(cards))


@router.post("/host/login")
def host_login(token: str = Form(...)):
    if not _token() or not hmac.compare_digest(token.encode(), _token().encode()):
        raise HTTPException(401, "wrong token")
    r = RedirectResponse("/host", status_code=303)
    r.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=os.getenv("HELLO60_HTTPS") == "1",
                 max_age=12 * 3600)
    return r


@router.post("/host/briefs/{brief_id}/send", response_class=HTMLResponse)
def host_send(brief_id: str, answer_text: str = Form(...), confirm: str | None = Form(default=None),
              hello60_host: str | None = Cookie(default=None)):
    if not _ok(hello60_host):
        raise HTTPException(401, "sign in first")
    try:
        b = REPO.brief(brief_id)
    except KeyError:
        raise HTTPException(404, "brief not found")
    if b["status"] != "draft":
        return RedirectResponse("/host", status_code=303)
    warnings = check_answer(b["session_id"], answer_text)
    if warnings and confirm != "yes":
        w = "".join(f"<p class=w>{html.escape(x)}</p>" for x in warnings)
        return _page("Check before sending",
                     f"<div class=b>{w}<form method=post><textarea name=answer_text>{html.escape(answer_text)}"
                     f"</textarea><label><input type=checkbox name=confirm value=yes> Send anyway</label>"
                     f"<p><button>Send</button></p></form></div>")
    s = REPO.get(b["session_id"])
    contact = REPO.contact(s.session_id)
    b["status"] = "approved"
    if contact:
        from .app import _booking_ics  # local import avoids a cycle
        subject, body = followup.approved_answer_email(answer_text)
        followup.send_email(contact.email, subject, body, ics=_booking_ics(s.session_id, s.booking) if s.booking else None)
        b["status"] = "sent"
    b["approved_answer"] = answer_text
    REPO.save_brief(b)
    return RedirectResponse("/host", status_code=303)
