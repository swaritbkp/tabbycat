"""What makes Hello60 a must-buy (docs/MUST_BUY.md), all behind the host sign-in and all audited:

- WhatsApp hand-off (/host/wa/{session}): one tap opens WhatsApp on the host's own phone with a short message about
  the meeting. Only for people who gave a mobile and ticked its own box. The message holds no money and no numbers
  but the meeting's date and time; the host presses Send, never Hello60.
- Compliance record (/host/record/{session}, .json, /host/records/{event}.jsonl): what the person was shown, with the
  source of every number, the disclaimers, consent history, policy blocks and the versions in force.
- Event report (/host/report, /host/report/{event}): the funnel with each rate defined; spreads only for 5 or more.
- Today (/host/today): the call sheet. Today's and tomorrow's meetings in India time, each with 60-second prep.

Server-rendered, no JavaScript.
"""
from __future__ import annotations

import html
import json
import statistics
from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Cookie, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import audit, calc, coach, fi_evals, settings
from .dashboard import _page
from .host_live import BUCKETS, MIN_GROUP, _event, _need_host, freedom_bucket
from .money import words_inr
from .store import REPO, Session

router = APIRouter()
IST = ZoneInfo("Asia/Kolkata")
MODE_WORD = {"call": "call", "video": "video call", "in_person": "meeting"}


def _first(name: str | None) -> str:
    return (name or "").strip().split(" ")[0][:40]


def _when(slot_iso: str) -> str:
    t = datetime.fromisoformat(slot_iso).astimezone(IST)
    return t.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")


def _session(session_id: str) -> Session:
    try:
        return REPO.get(session_id)
    except KeyError:
        raise HTTPException(404, "no such conversation") from None


# ---------------------------------------------------------------- 1. WhatsApp hand-off

def wa_text(s: Session, name: str | None) -> str:
    """The prefilled message: who is writing and about which meeting. No amounts, no advice, no numbers but time."""
    hi = f"Hi {_first(name)}," if _first(name) else "Hi,"
    me = _first(settings.HOST_NAME) or "your host"
    if s.booking:
        what = MODE_WORD.get(s.booking.get("mode", "call"), "call")
        return (f"{hi} this is {me} from the Hello60 talk. Our {what} is on {_when(s.booking['slot_iso'])} "
                f"India time. Reply here if you'd like to move it.")
    return (f"{hi} this is {me} from the Hello60 talk. I'm checking your numbers and will email them soon. "
            f"Reply here if a short call is easier.")


def wa_link(session_id: str) -> str:
    """The host's button, or nothing for people who didn't give a mobile with its consent."""
    c = REPO.contact(session_id)
    if not c or not c.phone:
        return ""
    return f"<a class=wa href='/host/wa/{html.escape(session_id)}'>Message on WhatsApp</a>"


@router.get("/host/wa/{session_id}")
def whatsapp(session_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    s = _session(session_id)
    c = REPO.contact(session_id)
    if not c or not c.phone:
        raise HTTPException(404, "no WhatsApp consent for this person")
    audit.record("whatsapp_opened", target=session_id)
    return RedirectResponse(f"https://wa.me/91{c.phone}?text={quote(wa_text(s, c.name))}", status_code=303)


# ---------------------------------------------------------------- 3. compliance record

def _consents(session_id: str) -> list[dict]:
    log = REPO.consent_log() if callable(getattr(REPO, "consent_log", None)) else getattr(REPO, "consent_log", [])
    return [{"purpose": r["purpose"], "action": r["action"], "at": str(r["at"])} for r in log
            if r["session_id"] == session_id]


def record(s: Session) -> dict:
    """Everything a compliance reviewer asks: what was shown, from where, under which rules, with whose consent."""
    prof = settings.active_profile()
    turns = []
    prompts: set[str] = set()
    for t in s.transcript:
        for m in t.get("model") or []:
            if m.get("prompt"):
                prompts.add(m["prompt"])
        turns.append({"turn": t["turn"], "at": t["at"], "said": t["in"], "stage": t["from"],
                      "tools": t.get("tools", []), "policy_blocks": t.get("policy", []),
                      "replies": [{"kind": o["kind"], "text": o.get("text"), "card": o.get("card"),
                                   "from": o.get("origin"), "sources": o.get("sources") or []} for o in t["out"]]})
    chain = audit.verify(REPO.audit_rows())
    return {"session_id": s.session_id, "event_id": s.event_id, "started": s.created_at.isoformat(),
            "host": {"name": settings.HOST_NAME, "profile": prof["label"], prof["registration_field"]: settings.HOST_REG_NO},
            "disclaimers_shown": settings.disclaimer_lines(), "never_said": prof.get("never_say", []),
            "deeper_look_allowed": settings.deeper_look(), "consent": _consents(s.session_id),
            "versions": {"assumptions": calc.ASSUMPTIONS_VERSION, "rules": len(settings.rules()), "model": settings.MODEL,
                         "prompts": sorted(prompts)},
            "booked": bool(s.booking), "turns": turns, "audit_chain_ok": chain.get("ok")}


@router.get("/host/record/{session_id}.json")
def record_json(session_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    r = record(_session(session_id))
    audit.record("record_viewed", target=session_id, form="json")
    return Response(json.dumps(r, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


@router.get("/host/record/{session_id}", response_class=HTMLResponse)
def record_page(session_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    r = record(_session(session_id))
    audit.record("record_viewed", target=session_id, form="page")
    e = html.escape
    rows = []
    for t in r["turns"]:
        out = "".join(f"<li>{e(o['text'] or '[' + str(o['card']) + ' card]')}"
                      f"{' <span class=s>source: ' + e(', '.join(o['sources'])) + '</span>' if o['sources'] else ''}"
                      f"{' <span class=s>(model wording)</span>' if o['from'] == 'model' else ''}</li>"
                      for o in t["replies"])
        blocks = f"<p class=s>Policy blocks: {e(', '.join(map(str, t['policy_blocks'])))}</p>" if t["policy_blocks"] else ""
        rows.append(f"<div class=b><p class=s>Turn {t['turn']} · {e(t['at'])}</p><p><b>Person:</b> {e(t['said'])}</p>"
                    f"<ul>{out}</ul>{blocks}</div>")
    v = r["versions"]
    head = (f"<p><b>Conversation</b> {e(r['session_id'])} at event {e(r['event_id'])}, started {e(r['started'])}.</p>"
            f"<p><b>Host:</b> {e(r['host']['name'])}, {e(r['host']['profile'])}.</p>"
            f"<p><b>Disclaimers shown:</b> {e(' · '.join(r['disclaimers_shown']))}</p>"
            f"<p><b>Consent:</b> {e('; '.join(c['purpose'] + ' (' + c['action'] + ', ' + c['at'] + ')' for c in r['consent']) or 'none given')}</p>"
            f"<p><b>Versions:</b> assumptions v{v['assumptions']}, {v['rules']} rules, model {e(v['model'])}, prompts "
            f"{e(', '.join(v['prompts']) or 'none used')}. Audit chain {'verifies' if r['audit_chain_ok'] else 'BROKEN'}.</p>"
            f"<p class=s>Contact details are not in this record. <a href='/host/record/{e(session_id)}.json'>JSON</a></p>")
    return _page("Compliance record", head + "".join(rows))


@router.get("/host/records/{event_id}.jsonl")
def records_export(event_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    rows = REPO.event_sessions(_event(event_id))
    audit.record("records_exported", target=event_id, rows=len(rows))
    body = "".join(json.dumps(record(s), ensure_ascii=False) + "\n" for s in rows)
    return Response(body, media_type="application/x-ndjson",
                    headers={"Content-Disposition": f'attachment; filename="hello60-records-{event_id}.jsonl"',
                             "Cache-Control": "no-store"})


# ---------------------------------------------------------------- 4. event report

def _minutes_to_book(s: Session) -> float | None:
    for t in s.transcript:
        if t.get("intent") == "booked":
            return (datetime.fromisoformat(t["at"]) - s.created_at).total_seconds() / 60
    return None


def report(event_id: str) -> dict:
    rows = REPO.event_sessions(event_id)
    joined = len(rows)
    answered = [s for s in rows if s.answers_confirmed and s.person]
    booked = [s for s in rows if s.booking]
    emailed = [s for s in rows if not s.booking and REPO.raw_contact(s.session_id)]   # count only; nothing opened
    asked = [s for s in rows if s.questions]
    planned = [s for s in rows if (s.plans or {}).get("goals") or (s.plans or {}).get("promise")]
    mins = [m for m in (_minutes_to_book(s) for s in booked) if m is not None]

    def rate(n: int, d: int) -> int | None:
        return round(100 * n / d) if d else None
    out = {"event_id": event_id, "event": REPO.event(event_id), "joined": joined, "answered": len(answered),
           "asked": len(asked), "planned": len(planned), "booked": len(booked), "emailed": len(emailed),
           "finish_rate": rate(len(answered), joined), "booking_rate": rate(len(booked), len(answered)),
           "contact_rate": rate(len(booked) + len(emailed), len(answered)),
           "median_minutes_to_book": round(statistics.median(mins)) if mins else None,
           "min_group": MIN_GROUP, "spread": None, "topics": None}
    if len(answered) >= MIN_GROUP:
        c = Counter(freedom_bucket(s.person) for s in answered)
        out["spread"] = [{"label": label, "count": c.get(label, 0)} for _, _, label in BUCKETS]
        titles = {k: t["title"] for k, t in settings.topics()["topics"].items()}
        tc = Counter(titles.get(q.get("topic"), "Other questions") for s in rows for q in s.questions)
        out["topics"] = [{"title": t, "count": n} for t, n in tc.most_common(5) if n >= 2]
    return out


DEFS = ("Finished: confirmed all five answers, out of everyone who opened the link. Booked: holds a meeting, out of "
        "those who finished. Contact: booked or asked for their numbers by email, out of those who finished.")


@router.get("/host/report", response_class=HTMLResponse)
def report_index(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    ids = sorted({e["event_id"] for e in REPO.events()} | {f["event_id"] for f in REPO.funnel()})
    e = html.escape

    def pct(x):
        return "-" if x is None else f"{x}%"
    rows = []
    for eid in ids:
        r = report(eid)
        rows.append(f"<tr><td><a href='/host/report/{e(eid)}'>{e((r['event'] or {}).get('title') or eid)}</a></td>"
                    f"<td>{r['joined']}</td><td>{pct(r['finish_rate'])}</td><td>{r['booked']}</td>"
                    f"<td>{pct(r['booking_rate'])}</td><td>{pct(r['contact_rate'])}</td></tr>")
    table = ("<table><tr><th>Event</th><th>Joined</th><th>Finished</th><th>Booked</th><th>Booking rate</th>"
             "<th>Contact rate</th></tr>" + "".join(rows) + "</table>") if rows else "<p>No events yet.</p>"
    return _page("Event reports", table + f"<p class=s>{DEFS}</p>")


@router.get("/host/report/{event_id}", response_class=HTMLResponse)
def report_page(event_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    r = report(_event(event_id))
    e = html.escape

    def pct(x):
        return "-" if x is None else f"{x}%"
    ev = r["event"] or {}
    title = ev.get("title") or event_id
    nums = (f"<table><tr><th>Opened the link</th><td>{r['joined']}</td></tr>"
            f"<tr><th>Finished the five answers</th><td>{r['answered']} ({pct(r['finish_rate'])})</td></tr>"
            f"<tr><th>Asked a question of their own</th><td>{r['asked']}</td></tr>"
            f"<tr><th>Made a plan (goal or promise)</th><td>{r['planned']}</td></tr>"
            f"<tr><th>Booked a meeting</th><td>{r['booked']} ({pct(r['booking_rate'])} of those who finished)</td></tr>"
            f"<tr><th>Asked for numbers by email</th><td>{r['emailed']}</td></tr>"
            f"<tr><th>Median minutes from opening to booking</th><td>{r['median_minutes_to_book'] if r['median_minutes_to_book'] is not None else '-'}</td></tr></table>")
    if r["spread"] is None:
        extra = f"<p class=s>The spread of freedom ages and the common questions show once {r['min_group']} people have finished.</p>"
    else:
        extra = ("<h2>When work could become optional (middle returns)</h2><table>" +
                 "".join(f"<tr><th>{e(b['label'])}</th><td>{b['count']}</td></tr>" for b in r["spread"]) + "</table>")
        if r["topics"]:
            extra += "<h2>What they asked most</h2><ul>" + "".join(f"<li>{e(t['title'])}: {t['count']}</li>" for t in r["topics"]) + "</ul>"
    ev_sum = fi_evals.summary()["evals"]
    passed, failed = sum(v["passed"] for v in ev_sum.values()), sum(v["failed"] for v in ev_sum.values())
    health = (f"<p class=s>Model wording checked by Future AGI since the server started: {passed} passed, "
              f"{failed} failed.</p>" if passed + failed else "")
    head = f"<h2>{e(title)}</h2><p class=s>{e(' · '.join(str(x) for x in (ev.get('city'), ev.get('starts_on')) if x))}</p>"
    return _page("Event report", head + nums + extra + health +
                 f"<p class=s>{DEFS}</p><p class=s><a href='/host/records/{e(event_id)}.jsonl'>Download compliance records (JSON lines)</a></p>")


# ---------------------------------------------------------------- 5. today: the call sheet

def today_rows(now: datetime | None = None) -> list[dict]:
    now = (now or datetime.now(IST)).astimezone(IST)
    end = (now + timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=2)                      # a meeting that started a little while ago still shows
    out = []
    for sid, slot in REPO.bookings():
        t = datetime.fromisoformat(slot).astimezone(IST)
        if not start <= t < end:
            continue
        try:
            s = REPO.get(sid)
        except KeyError:
            continue
        out.append({"session": s, "at": t, "contact": REPO.contact(sid)})
    return sorted(out, key=lambda r: r["at"])


def prep(s: Session) -> dict:
    p = s.person
    f = calc.freedom_range(p) if p else None
    cues = coach.knowledge().get("cues") or {}
    return {"numbers": (f"Age {p.age}, wants to stop at {p.stop_age}. Spends {words_inr(p.monthly_spend)} a month, saves "
                        f"{words_inr(p.monthly_saving)}, has {words_inr(p.savings_so_far)} saved.") if p else "",
            "freedom": ("" if not f else "Work optional only after 75." if f["earliest"] is None else
                        f"Work optional between {f['earliest']} and {f['latest'] or 'after 75'}."),
            "asked": [q["text"] for q in s.questions][:3],
            "raised": [cues[c]["label"] for c in s.cues if c in cues],
            "openers": coach.meeting_questions(s)[:2],
            "dont_say": settings.active_profile().get("never_say", [])}


@router.get("/host/today", response_class=HTMLResponse)
def today(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    rows = today_rows()
    e = html.escape
    if not rows:
        return _page("Today", "<p>No meetings today or tomorrow. New bookings appear here with their prep.</p>")
    cards = []
    for r in rows:
        s, c = r["session"], r["contact"]
        pr = prep(s)
        mode = MODE_WORD.get((s.booking or {}).get("mode", "call"), "call")
        li = lambda xs: "".join(f"<li>{e(x)}</li>" for x in xs)
        cards.append(
            f"<div class=b><h2>{e(r['at'].strftime('%a %d %b, %I:%M %p'))} · {e(mode)} · {e(c.name if c and c.name else 'Name not given')}</h2>"
            f"<p>{e(pr['numbers'])} {e(pr['freedom'])}</p>"
            + (f"<p><b>They asked</b></p><ul>{li(pr['asked'])}</ul>" if pr["asked"] else "")
            + (f"<p><b>They raised</b>: {e(', '.join(pr['raised']))}</p>" if pr["raised"] else "")
            + f"<p><b>Open with</b></p><ul>{li(pr['openers'])}</ul>"
            + (f"<p class=s>Don't say: {e(', '.join(pr['dont_say']))}.</p>" if pr["dont_say"] else "")
            + f"<p>{wa_link(s.session_id)} · <a href='/host/record/{e(s.session_id)}'>Compliance record</a></p></div>")
    audit.record("today_viewed", rows=len(rows))
    return _page("Today", "<p class=s>India time. Meetings today and tomorrow, in order.</p>" + "".join(cards))
