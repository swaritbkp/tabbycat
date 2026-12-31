"""Host dashboard (T-11): sign in with the host token, read each brief, edit the answer, approve and send.

Server-rendered HTML, no JavaScript, under 20 KB a page. Signing in sets an HttpOnly, SameSite=Strict cookie
that holds a signed expiry, never the token itself, so forms cannot be posted from another site and a copied
cookie stops working after 12 hours or as soon as the token changes.

The home page opens with the event funnel (who started, finished, asked, booked) and orders briefs by who to call
first, with the reasons in plain words. Each event has a printable QR poster at /host/poster/{event_id}. Edited answers are checked before sending: numbers that the
calculators did not produce and wording the host's licence forbids are shown as warnings for the host to fix.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import io
import os
import time

import segno
from fastapi import APIRouter, Cookie, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import audit, coach, followup, settings
from . import brief as brief_mod
from .brief import LABELS, since_last_visit
from .guard import number_guard
from .store import REPO

router = APIRouter()
COOKIE = "hello60_host"
CSS = """body{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1f2a37}
h1{color:#b4541a;font-size:1.4rem}.b{border:1px solid #d9dde3;border-radius:8px;padding:1rem;margin:1rem 0}
pre{white-space:pre-wrap;background:#f6f7f9;padding:.8rem;border-radius:6px;font-size:.85rem}
textarea{width:100%;min-height:7rem;font:inherit}.w{color:#9a3412;background:#fff7ed;padding:.5rem;border-radius:6px}
.s{color:#5b6573;font-size:.85rem}button{background:#b4541a;color:#fff;border:0;padding:.5rem 1rem;border-radius:6px}
.tag{font-size:.75rem;padding:.1rem .5rem;border-radius:99px;background:#f1f3f6}
table{border-collapse:collapse;width:100%}td,th{padding:.35rem .5rem;border-bottom:1px solid #e5e8ec;text-align:right}
td:first-child,th:first-child{text-align:left}.why{color:#1f6f43;font-size:.9rem}
input[type=text]{padding:.4rem;border:1px solid #c9ced6;border-radius:6px}"""
SESSION_HOURS = 12
EVENT_OK = __import__("re").compile(r"^[A-Za-z0-9_-]{1,40}$")


def _token() -> str:
    from .security import host_token
    return host_token()                     # empty if unset or too short: the host side stays locked


def _sig(exp: int) -> str:
    return hmac.new(_token().encode(), f"host|{exp}".encode(), hashlib.sha256).hexdigest()


def _cookie_value(now: float | None = None) -> str:
    exp = int((time.time() if now is None else now) + SESSION_HOURS * 3600)
    return f"{exp}.{_sig(exp)}"


def _ok(cookie: str | None, now: float | None = None) -> bool:
    """A signed, unexpired cookie made with the current token."""
    if not _token() or not cookie or "." not in cookie:
        return False
    exp, sig = cookie.split(".", 1)
    if not exp.isdigit() or int(exp) < (time.time() if now is None else now):
        return False
    return hmac.compare_digest(sig.encode(), _sig(int(exp)).encode())


def _page(title: str, inner: str) -> HTMLResponse:
    prof = settings.active_profile()
    foot = " · ".join(html.escape(x) for x in settings.disclaimer_lines())
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                        f"<title>{html.escape(title)}</title><style>{CSS}</style>"
                        f"<h1>Hello60 · {html.escape(prof['brief_title'])}s for {html.escape(settings.HOST_NAME)}</h1>"
                        f"{inner}<p class=s>{foot}</p>")


def send_words() -> tuple[str, str, str]:
    """The host's buttons: with email off nothing is sent, so the host copies the message instead."""
    if followup.email_on():
        return "Approve and send", "Send", "Send anyway"
    return "Copy message", "Copy message", "Copy anyway"


def copy_page(to: str, subject: str, body: str, back: str) -> HTMLResponse:
    """Email is off: the approved message, ready for the host to copy and send from their own Gmail or WhatsApp."""
    return _page("Copy message", f"<div class=b><h2>Copy message</h2><p>Email is off, so Hello60 sent nothing. Copy "
                 f"this message and send it yourself, from your own email or WhatsApp.</p><p><b>To:</b> "
                 f"{html.escape(to)}</p><p><b>Subject:</b> {html.escape(subject)}</p>"
                 f"<textarea readonly>{html.escape(body)}</textarea></div><p><a href={back}>Back</a></p>")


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


CALL_FIRST = {   # signal -> (weight, plain reason). Only facts from their own confirmed answers.
    "negative_surplus": (2, "spends more than they earn each month"),
    "emergency_short": (1, "less than six months of cash put by"),
    "term_gap": (1, "family depends on them and cover looks short"),
    "goal_gap": (1, "short of their own stop-work goal"),
    "near_stop": (1, "wants to stop work within ten years"),
    "step_up_helps": (1, "a yearly step-up would move their date a lot"),
}


def call_first(session_id: str) -> tuple[int, list[str]]:
    """How warm this lead is, and why, in plain words. Booked people and people who opened up come first."""
    try:
        s = REPO.get(session_id)
    except KeyError:
        return -1, []
    score, why = 0, []
    if s.booking:
        score += 5
        why.append("booked a meeting")
    if s.questions:
        score += 2
        why.append(f"asked {len(s.questions)} question{'s' if len(s.questions) > 1 else ''} of their own")
    said = [d for d in s.discovery if not d["skipped"]]
    if said:
        score += len(said)
        why.append(f"answered {len(said)} of the coach's questions")
    if s.cues:
        labels = (coach.knowledge().get("cues") or {})
        why.append("raised " + ", ".join(labels[c]["label"] for c in s.cues if c in labels))
        score += 1
    mem = s.memory or {}
    if mem.get("loaded"):
        score += 3
        changed = [LABELS[k] for k in since_last_visit(s)]
        why.append("came back to Hello60 on their own" + (f", and changed {', '.join(changed)}" if changed else ""))
    if s.person:
        have = coach.signals(s)
        for sig, (w, reason) in CALL_FIRST.items():
            if sig in have:
                score += w
                why.append(reason)
    return score, why


def _funnel_html() -> str:
    rows = REPO.funnel()
    if not rows:
        return "<div class=b><p>No one has scanned yet. Print a poster below and put it up at your talk.</p></div>"
    body = "".join(
        f"<tr><td>{html.escape(r['event_id'])} <a class=s href='/host/poster/{html.escape(r['event_id'])}'>poster</a>"
        f" <a class=s href='/host/pulse/{html.escape(r['event_id'])}'>pulse</a>"
        f" <a class=s href='/host/wall/{html.escape(r['event_id'])}'>questions</a>"
        f"</td><td>{r['started']}</td><td>{r['finished']}</td><td>{r['asked']}</td><td>{r['booked']}</td>"
        f"<td>{r['emailed']}</td><td>{r.get('remembered', 0)}</td><td>{r.get('returned', 0)}</td>"
        f"<td>{(100 * r['booked'] // r['started']) if r['started'] else 0}%</td></tr>"
        for r in rows)
    return ("<div class=b><h2>Your events</h2><table><tr><th>Event</th><th>Started</th><th>Saw their numbers</th>"
            "<th>Asked a question</th><th>Booked</th><th>Email only</th><th>Asked to be remembered</th>"
            "<th>Came back</th><th>Booked rate</th></tr>"
            f"{body}</table><p class=s>Came back: people who returned by their code or phone, so you know who is still "
            "thinking it over. Hello60 never contacts them; they choose to return.</p></div>")


def _poster_form() -> str:
    return ("<form method=get action=/host/poster class=b><p><b>Poster for a new talk</b> "
            "<span class=s>(letters, numbers, - and _; for example jan10-ludhiana)</span></p>"
            "<input type=text name=event_id required maxlength=40 pattern='[A-Za-z0-9_-]{1,40}'> "
            "<button>Make poster</button></form>")


@router.get("/host", response_class=HTMLResponse)
def host_home(hello60_host: str | None = Cookie(default=None), status: str | None = None):
    if not _ok(hello60_host):
        return _page("Sign in", "<form method=post action=/host/login class=b><p>Host token</p>"
                     "<input type=password name=token required> <button>Sign in</button></form>")
    briefs = REPO.briefs(status)
    nav = ("<p class=s><a href=/host/today>Today's meetings</a> · <a href=/host/report>Event reports</a> · "
           "<a href=/host/quality>Quality: Future AGI checks</a> · <a href=/host/ops>Ops</a> · "
           "<a href=/host/followups>Follow-ups</a> · <a href=/host/audit>Audit log</a> · "
           "<a href=/host/leads.csv>Download leads (CSV)</a></p>")
    from . import fi_evals
    from .host_live import event_form
    alarm = ("<p class=w><b>Checked wording only:</b> Future AGI's checks failed the model's wording too often, so "
             "Hello60 switched to checked text on its own. <a href=/host/quality>See why and clear it</a>.</p>"
             if fi_evals.checked_only() else "")
    top = alarm + nav + _funnel_html() + event_form() + _poster_form()
    if not briefs:
        return _page("Briefs", top + "<p>No briefs yet. They appear when someone books or leaves an email.</p>")
    ranked = []
    for b in briefs:
        score, why = call_first(b["session_id"]) if b["status"] == "draft" else (-1, [])
        ranked.append((b["status"] != "draft", -score, b, why))
    ranked.sort(key=lambda x: (x[0], x[1]))
    cards = ["<h2>Call these first</h2>"] if ranked and not ranked[0][0] else []
    for _, _, b, why in ranked:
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
                    f"<textarea name=answer_text>{ans}</textarea><p><button>{send_words()[0]}</button></p></form>")
        if b["status"] == "approved" and REPO.contact(b["session_id"]):     # email off: the host copies it
            form = f"<p><a href=/host/briefs/{bid}/message>Show message again</a></p>"
        reason = (f"<p class=why>Why now: {html.escape('; '.join(why))}.</p>" if why else "")
        from .host_tools import wa_link
        sid = html.escape(b["session_id"])
        links = f"<p>{wa_link(b['session_id'])} <a href='/host/record/{sid}'>Compliance record</a></p>"
        cards.append(f"<div class=b><span class=tag>{html.escape(b['status'])}</span>{reason}"
                     f"<pre>{html.escape(b['markdown'])}</pre>{links}{form}</div>")
    return _page("Briefs", top + "".join(cards))


def _qr_svg(url: str) -> str:
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=10, border=2, xmldecl=False, svgns=True,
                                   dark="#16275B", light="#FFFFFF")
    return buf.getvalue().decode()


@router.get("/host/poster", response_class=HTMLResponse)
def poster_redirect(event_id: str, hello60_host: str | None = Cookie(default=None)):
    if not _ok(hello60_host):
        return RedirectResponse("/host", status_code=303)
    if not EVENT_OK.match(event_id):
        raise HTTPException(422, "use letters, numbers, - and _ only")
    return RedirectResponse(f"/host/poster/{event_id}", status_code=303)


@router.get("/host/poster/{event_id}", response_class=HTMLResponse)
def poster(event_id: str, request: Request, hello60_host: str | None = Cookie(default=None)):
    """A printable A4 poster: one big QR to the event's own link, the host's name and one line on what it does."""
    if not _ok(hello60_host):
        return RedirectResponse("/host", status_code=303)
    if not EVENT_OK.match(event_id):
        raise HTTPException(404, "no such event")
    from .security import public_base
    url = f"{public_base(request)}/e/{event_id}"
    prof = settings.active_profile()
    host = html.escape(settings.HOST_NAME)
    ev = REPO.event(event_id) or {}
    talk = " · ".join(html.escape(str(x)) for x in (ev.get("title"), ev.get("city"), ev.get("starts_on")) if x)
    css = ("@page{size:A4;margin:18mm}body{font-family:system-ui,sans-serif;color:#16275B;text-align:center;"
           "margin:0}h1{font-size:44px;margin:24px 0 8px}p{font-size:22px;margin:8px 0}.qr svg{width:120mm;"
           "height:120mm}.u{font-size:18px;color:#4B5D84}.f{font-size:12px;color:#4B5D84;margin-top:24px}"
           "@media screen{body{max-width:760px;margin:2rem auto}.np{display:block}}@media print{.np{display:none}}")
    foot = " · ".join(html.escape(x) for x in settings.disclaimer_lines())
    return HTMLResponse(
        f"<!doctype html><meta charset=utf-8><title>Poster: {html.escape(event_id)}</title><style>{css}</style>"
        f"<p class='np u'>Print this page (Ctrl+P). <a href=/host>Back</a></p>"
        f"{f'<p class=u>{talk}</p>' if talk else ''}"
        f"<h1>What will you have at 60?</h1><p>Five quick answers. See your own range in two minutes.</p>"
        f"<div class=qr>{_qr_svg(url)}</div><p class=u>{html.escape(url)}</p>"
        f"<p>Ask {host} your own question, free.</p>"
        f"<p class=f>{html.escape(prof['label'])}. No sign-up; your answers stay private and you can delete them "
        f"any time. {foot}</p>")


@router.post("/host/login")
def host_login(token: str = Form(...)):
    if not _token() or not hmac.compare_digest(token.encode(), _token().encode()):
        raise HTTPException(401, "wrong token")
    audit.record("sign_in")
    r = RedirectResponse("/host", status_code=303)
    r.set_cookie(COOKIE, _cookie_value(), httponly=True, samesite="strict", secure=os.getenv("HELLO60_HTTPS") == "1",
                 max_age=SESSION_HOURS * 3600)
    return r


@router.post("/host/logout")
def host_logout(hello60_host: str | None = Cookie(default=None)):
    if _ok(hello60_host):
        audit.record("sign_out")
    r = RedirectResponse("/host", status_code=303)
    r.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=os.getenv("HELLO60_HTTPS") == "1")
    return r


@router.get("/host/briefs/{brief_id}/message", response_class=HTMLResponse)
def host_message_again(brief_id: str, hello60_host: str | None = Cookie(default=None)):
    """The approved message again, to copy: email off, so the host sends it themselves. Changes nothing."""
    if not _ok(hello60_host):
        raise HTTPException(401, "sign in first")
    try:
        b = REPO.brief(brief_id)
    except KeyError:
        raise HTTPException(404, "brief not found") from None
    contact = REPO.contact(b["session_id"])
    if b["status"] != "approved" or not b.get("approved_answer") or contact is None:
        raise HTTPException(404, "no approved message to show")
    subject, body = followup.approved_answer_email(b["approved_answer"])
    return copy_page(contact.email, subject, body, "/host")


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
        _, button, anyway = send_words()
        return _page("Check before sending",
                     f"<div class=b>{w}<form method=post><textarea name=answer_text>{html.escape(answer_text)}"
                     f"</textarea><label><input type=checkbox name=confirm value=yes> {anyway}</label>"
                     f"<p><button>{button}</button></p></form></div>")
    s = REPO.get(b["session_id"])
    contact = REPO.contact(s.session_id)
    b["status"] = "approved"
    copy = None
    if contact:
        from .app import _booking_ics  # local import avoids a cycle
        subject, body = followup.approved_answer_email(answer_text)
        if followup.send_email(contact.email, subject, body,
                               ics=_booking_ics(s.session_id, s.booking) if s.booking else None) == "sent":
            b["status"] = "sent"
        else:                                         # email off: approved, and the host copies it
            copy = copy_page(contact.email, subject, body, "/host")
    b["approved_answer"] = answer_text
    REPO.save_brief(b)
    audit.record("brief_" + b["status"], b["brief_id"], warnings=len(warnings), edited=answer_text !=
                 suggested_answer(b["session_id"]))
    return copy or RedirectResponse("/host", status_code=303)
