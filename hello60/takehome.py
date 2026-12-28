"""The take-home page, a reminder to look again next year, and "download my data" (DPDP right to access).

The page is theirs: the session id in the address is the key, as for every attendee endpoint. It carries no name
or email, is never cached or indexed, and prints on one A4 sheet. Every number on it comes from the calculators,
the same way the chat's do; the letter is the checked version, never a model's wording.
"""
from __future__ import annotations

import html
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response

from . import calc, ics, letter, settings
from .agent.render import money
from .agent.tools import freedom_text
from .store import REPO

router = APIRouter()
CSP = ("default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self' data:; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")
HEADERS = {"Content-Security-Policy": CSP, "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
           "Referrer-Policy": "no-referrer"}


def _session(session_id: str):
    try:
        return REPO.get(session_id)
    except KeyError:
        raise HTTPException(404, "session not found") from None


def summary_data(s) -> dict:
    p = s.person
    plans = s.plans or {}
    pr = plans.get("promise")
    su = pr["step_up"] if pr else 0.0
    sx = calc.sixty(p, su)
    fr = {"earliest": calc.freedom_age(p, "high", su), "latest": calc.freedom_age(p, "low", su)}
    return {
        "age": p.age, "stop_age": p.stop_age, "saving": money(p.monthly_saving, "person").shown,
        "sixty": f"{money(sx['low'], 'calc').shown} to {money(sx['high'], 'calc').shown}",
        "freedom": freedom_text(fr["earliest"], fr["latest"]), "promise": pr, "goals": plans.get("goals", []),
        "questions": [{"q": q["text"], "a": q.get("yours")} for q in s.questions][:10],
        "booking": s.booking, "letter": letter.checked_letter(s),
    }


@router.get("/sessions/{session_id}/summary", response_class=HTMLResponse, include_in_schema=True)
def summary(session_id: str):
    """A printable page of their own numbers, choices and questions. No contact details."""
    s = _session(session_id)
    if not (s.answers_confirmed and s.person):
        raise HTTPException(409, "see your Sixty first")
    d = summary_data(s)
    ev = REPO.event(s.event_id) or {}
    talk = " · ".join(html.escape(str(x)) for x in (ev.get("title"), ev.get("city"), ev.get("starts_on")) if x)
    first = html.escape(settings.HOST_NAME.split()[0])
    sid = html.escape(session_id)
    goals = "".join(f"<li><b>{html.escape(g['label'])}</b> in {g['years']} years: about "
                    f"{html.escape(money(g['monthly_low'], 'calc').shown)} to "
                    f"{html.escape(money(g['monthly_high'], 'calc').shown)} a month</li>" for g in d["goals"])
    qs = "".join(f"<li><b>{html.escape(q['q'])}</b>{('<br>' + html.escape(q['a'])) if q['a'] else ''}</li>"
                 for q in d["questions"])
    pr = d["promise"]
    promise = (f"<p class=vow>From {html.escape(pr['month'])}, I raise my monthly saving "
               f"{round(100 * pr['step_up'])}% at every pay rise.</p>") if pr else ""
    meeting = ""
    if d["booking"]:
        when = datetime.fromisoformat(d["booking"]["slot_iso"]).astimezone(ics.IST).strftime("%d %b %Y, %I:%M %p")
        meeting = f"<p>Meeting with {first}: <b>{html.escape(when)}</b> (India time).</p>"
    letter_html = "".join(f"<p>{'<br>'.join(html.escape(x) for x in para.split(chr(10)))}</p>"
                          for para in d["letter"].split("\n\n"))
    foot = " · ".join(html.escape(x) for x in settings.disclaimer_lines())
    body = f"""<!doctype html><html lang=en-IN><meta charset=utf-8><meta name=viewport content="width=device-width">
<meta name=robots content="noindex,nofollow"><title>My Hello60</title><link rel=stylesheet href="/static/summary.css">
<main><header><p class=k>{talk or 'Hello60'}</p><h1>Me at 60</h1></header>
<section class=big><div><span>Work could become optional at</span><b>{html.escape(d['freedom'])}</b></div>
<div><span>At 60, in today's money</span><b>{html.escape(d['sixty'])}</b></div></section>
<p class=s>From your answers: age {d['age']}, saving {html.escape(d['saving'])} a month, hoping to stop at {d['stop_age']}.
{'With your promise counted.' if pr else ''} Wide ranges, because nobody knows future returns.</p>
{promise}{f'<h2>My goals</h2><ul>{goals}</ul>' if goals else ''}{f'<h2>What I asked</h2><ul>{qs}</ul>' if qs else ''}
<h2>A letter from me at 60</h2><div class=letter>{letter_html}</div>
<h2>Next</h2>{meeting}<ul class=next><li><a href="/sessions/{sid}/checkup.ics" download>Add a reminder to look again in a year</a></li>
<li><a href="/sessions/{sid}/export" download="my-hello60-data.json">Download my data</a></li></ul>
<p class=s>Keep this page private: its address opens your answers. Delete them any time from the chat's menu.</p>
<footer>{foot}</footer></main></html>"""
    return HTMLResponse(body, headers=HEADERS)


@router.get("/sessions/{session_id}/checkup.ics")
def checkup(session_id: str):
    """A reminder one year from today to look at the numbers again."""
    s = _session(session_id)
    return Response(ics.checkup_ics(session_id, datetime.now(UTC) + timedelta(days=365), s.event_id),
                    media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="hello60-checkup.ics"'})


def _mask(email: str) -> str:
    user, _, domain = email.partition("@")
    return (user[:1] + "•••@" + domain) if domain else "•••"


@router.get("/sessions/{session_id}/export")
def export(session_id: str):
    """Everything Hello60 holds about this person, as JSON (DPDP right to access). The email is masked because
    the session id alone opens this; the host holds the full contact only with consent."""
    s = _session(session_id)
    c = REPO.contact(session_id)
    body = {
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"), "session_id": session_id,
        "event_id": s.event_id, "created_at": s.created_at.isoformat(),
        "answers": s.person.__dict__ if s.person else s.draft, "answers_confirmed": s.answers_confirmed,
        "questions": s.questions, "coach": s.discovery, "money_check": s.second_look,
        "deeper_look": {k: v for k, v in (s.deep or {}).items() if k != "pending_statement"},
        "plans": {k: v for k, v in (s.plans or {}).items() if not k.endswith("_draft")},
        "booking": s.booking, "badges": s.badges,
        "contact": {"name_given": bool(c.name), "email": _mask(c.email), "purpose": c.consent_purpose,
                    "consent_at": c.consent_at.isoformat()} if c else None,
        "conversation": s.transcript,
        "how_to_delete": "Open the chat's menu and choose Delete my answers, or send DELETE /sessions/{id}.",
    }
    return Response(__import__("json").dumps(body, ensure_ascii=False, default=str, indent=2),
                    media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="my-hello60-data.json"',
                             "Cache-Control": "no-store"})
