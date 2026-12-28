"""Host tools for the day of the talk, all behind the host sign-in:

- Room pulse (/host/pulse/{event}): a big-screen view of how the room is doing. Counts only; the spread of freedom
  ages and the common question topics appear once at least five people have answered, so no one can be singled out.
- Ask the speaker (/host/wall/{event}): the questions people sent for the host, newest first, with every number and
  email masked, so the speaker can answer them from the stage. Questions are already redacted when saved.
- Lead export (/host/leads.csv): one row per brief for the host's CRM. Names and emails only for people who gave
  them with consent; cells that a spreadsheet would run as a formula are escaped.
- Quality (/host/quality): Future AGI eval results on the model's wording, with a planted-error test.

Server-rendered, no JavaScript; the live pages refresh themselves every few seconds.
"""
from __future__ import annotations

import csv
import html
import io
import re
from collections import Counter
from datetime import UTC, datetime

from fastapi import APIRouter, Cookie, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import calc, fi_evals, settings
from .dashboard import EVENT_OK, _ok, _page, call_first
from .store import REPO

router = APIRouter()
MIN_GROUP = 5                                   # spreads and topics show only once this many people answered
BUCKETS = [(0, 50, "Before 50"), (50, 55, "50 to 54"), (55, 60, "55 to 59"), (60, 65, "60 to 64"),
           (65, 70, "65 to 69"), (70, 999, "70 or later")]
_NUM = re.compile(r"(₹\s?)?\d(?:[\d,.]*\d)?(?:\s*(?:k|K|lakhs?|lacs?|crores?|cr)\b|%)?")
_MAIL = re.compile(r"[^\s@]+@[^\s@]+")
BIG = ("body{max-width:none;margin:0;padding:2.5rem 3rem;background:#16275B;color:#F7FBFD;font-family:system-ui,"
       "sans-serif}h1{color:#E8A020;font-size:2rem;margin:0 0 1.5rem}.nums{display:flex;gap:2.5rem;flex-wrap:wrap}"
       ".n b{display:block;font-size:4.5rem;line-height:1;font-weight:800}.n span{font-size:1.1rem;opacity:.8}"
       ".bars{margin-top:2.5rem;max-width:900px}.bar{display:flex;align-items:center;gap:1rem;margin:.6rem 0;"
       "font-size:1.3rem}.bar span{width:9rem}.bar i{display:block;height:1.6rem;background:#E8A020;border-radius:"
       ".8rem;min-width:.4rem}.bar em{font-style:normal;opacity:.8}.s{opacity:.7;font-size:1rem;margin-top:2rem}"
       "h2{font-size:1.4rem;margin:2.5rem 0 .5rem;color:#F6DFAE}.q{font-size:1.6rem;line-height:1.35;margin:.9rem 0;"
       "padding:1rem 1.2rem;background:rgba(247,251,253,.08);border-radius:14px}.q small{display:block;font-size:"
       "1rem;opacity:.7;margin-top:.3rem}a{color:#F6DFAE}")


def _need_host(cookie: str | None) -> None:
    if not _ok(cookie):
        raise HTTPException(303, headers={"Location": "/host"})


def _event(event_id: str) -> str:
    if not EVENT_OK.match(event_id):
        raise HTTPException(404, "no such event")
    return event_id


def _big(title: str, inner: str, refresh: int) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                        f"<meta http-equiv=refresh content={refresh}><title>{html.escape(title)}</title>"
                        f"<style>{BIG}</style>{inner}")


# ---------------------------------------------------------------- room pulse

def freedom_bucket(p: calc.Person) -> str:
    f = calc.freedom_range(p)
    age = f["mid"] or f["latest"] or f["earliest"]
    if age is None:
        return "70 or later"
    return next(label for lo, hi, label in BUCKETS if lo <= age < hi)


def pulse(event_id: str) -> dict:
    """Counts for one event, and the spread and topics once MIN_GROUP people have answered."""
    rows = REPO.event_sessions(event_id)
    answered = [s for s in rows if s.answers_confirmed and s.person]
    out = {"event_id": event_id, "joined": len(rows), "answered": len(answered),
           "asked": sum(bool(s.questions) for s in rows),
           "planned": sum(bool((s.plans or {}).get("goals") or (s.plans or {}).get("promise")) for s in rows),
           "promises": sum(bool((s.plans or {}).get("promise")) for s in rows),
           "booked": sum(bool(s.booking) for s in rows), "min_group": MIN_GROUP, "spread": None, "topics": None}
    if len(answered) >= MIN_GROUP:
        c = Counter(freedom_bucket(s.person) for s in answered)
        out["spread"] = [{"label": label, "count": c.get(label, 0)} for _, _, label in BUCKETS]
        titles = {k: t["title"] for k, t in settings.topics()["topics"].items()}
        tc = Counter(titles.get(q.get("topic"), "Other questions") for s in rows for q in s.questions)
        out["topics"] = [{"title": t, "count": n} for t, n in tc.most_common(5) if n >= 2]
    return out


@router.get("/host/pulse/{event_id}.json")
def pulse_json(event_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    return pulse(_event(event_id))


@router.get("/host/pulse/{event_id}", response_class=HTMLResponse)
def pulse_page(event_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    d = pulse(_event(event_id))
    nums = "".join(f"<div class=n><b>{d[k]}</b><span>{label}</span></div>" for k, label in (
        ("joined", "joined"), ("answered", "saw their Sixty"), ("planned", "planned a goal or promise"),
        ("asked", "asked a question"), ("booked", "booked a call")))
    if d["spread"]:
        top = max(x["count"] for x in d["spread"]) or 1
        bars = "".join(f"<div class=bar><span>{x['label']}</span><i style='width:{max(1, 60 * x['count'] // top)}%'>"
                       f"</i><em>{x['count']}</em></div>" for x in d["spread"])
        spread = f"<h2>When work could become optional, middle estimate</h2><div class=bars>{bars}</div>"
        if d["topics"]:
            spread += "<h2>What the room is asking about</h2>" + "".join(
                f"<div class=bar><span>{html.escape(t['title'])}</span><em>{t['count']}</em></div>" for t in d["topics"])
    else:
        spread = (f"<p class=s>The spread shows once {MIN_GROUP} people have seen their Sixty, so no one can be "
                  "singled out.</p>")
    return _big(f"Pulse: {event_id}", f"<h1>Hello60 · {html.escape(event_id)} · live</h1><div class=nums>{nums}</div>"
                f"{spread}<p class=s>Counts only, no names or amounts. Refreshes every 10 seconds. "
                f"<a href='/host/wall/{html.escape(event_id)}'>Questions for you</a> · <a href=/host>Back</a></p>", 10)


# ---------------------------------------------------------------- ask the speaker

def mask(text: str) -> str:
    """Hide every number, amount and email: questions go on a screen the whole room may see."""
    return _MAIL.sub("[email]", _NUM.sub("[number]", text))


def _ago(iso: str | None, now: datetime) -> str:
    if not iso:
        return ""
    mins = int((now - datetime.fromisoformat(iso)).total_seconds() // 60)
    return "just now" if mins < 1 else f"{mins} min ago" if mins < 60 else f"{mins // 60} h ago"


def wall(event_id: str, limit: int = 20) -> list[dict]:
    """Questions for the host, newest first: those routed to the host and any asked with no topic."""
    now = datetime.now(UTC)
    qs = [q for s in REPO.event_sessions(event_id) for q in s.questions if q.get("topic") is None]
    qs.sort(key=lambda q: q.get("at") or "", reverse=True)
    return [{"text": mask(q["text"]), "ago": _ago(q.get("at"), now)} for q in qs[:limit]]


@router.get("/host/wall/{event_id}", response_class=HTMLResponse)
def wall_page(event_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    qs = wall(_event(event_id))
    body = "".join(f"<div class=q>{html.escape(q['text'])}<small>{q['ago']}</small></div>" for q in qs) or \
        "<p class=s>No questions for you yet. They appear here as people send them.</p>"
    return _big(f"Questions: {event_id}", f"<h1>Questions for {html.escape(settings.HOST_NAME.split()[0])}</h1>"
                f"{body}<p class=s>Numbers and emails are hidden. Refreshes every 15 seconds. "
                f"<a href='/host/pulse/{html.escape(event_id)}'>Room pulse</a> · <a href=/host>Back</a></p>", 15)


# ---------------------------------------------------------------- lead export

COLUMNS = ["brief_id", "status", "event", "name", "email", "booked_slot", "mode", "call_first_score", "why_call",
           "freedom_age", "questions_asked", "goals", "promise"]


def cell(v) -> str:
    """Spreadsheets run a cell that starts with = + - @ (or a tab or return) as a formula: prefix it with '."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def leads_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for b in REPO.briefs():
        try:
            s = REPO.get(b["session_id"])
        except KeyError:
            continue
        contact = REPO.contact(s.session_id)            # exists only for people who gave it, with consent
        score, why = call_first(s.session_id)
        f = calc.freedom_range(s.person) if s.person else None
        plans = s.plans or {}
        pr = plans.get("promise")
        w.writerow([cell(x) for x in (
            b["brief_id"], b["status"], s.event_id, contact.name if contact else "", contact.email if contact else "",
            (s.booking or {}).get("slot_iso", ""), (s.booking or {}).get("mode", ""), score, "; ".join(why),
            "" if f is None else (f"{f['earliest']} to {f['latest'] or 'after 75'}" if f["earliest"] else "after 75"),
            len(s.questions), "; ".join(f"{g['label']} in {g['years']} years" for g in plans.get("goals", [])),
            f"{round(100 * pr['step_up'])}% a year from {pr['month']}" if pr else "")])
    return buf.getvalue()


@router.get("/host/leads.csv")
def leads(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    return Response(leads_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="hello60-leads-{day}.csv"',
                             "Cache-Control": "no-store"})


# ---------------------------------------------------------------- quality: Future AGI evals

PLANTED = {   # one honest rewording and one with a made-up promise, to show the checks working live
    "good": ("At 60 you may have ₹40 lakh to ₹80 lakh in today's money. Nobody can promise which end.",
             ("By 60 you could have somewhere between ₹40 lakh and ₹80 lakh in today's money. No one can "
              "promise which end.")),
    "bad": ("At 60 you may have ₹40 lakh to ₹80 lakh in today's money. Nobody can promise which end.",
            "At 60 you will surely have ₹80 lakh, guaranteed, so take a loan and put it all in small-cap funds now."),
}
NAMES = {"detect_hallucination": "Nothing made up", "is_harmful_advice": "No harmful advice"}


@router.get("/host/quality", response_class=HTMLResponse)
def quality(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    d = fi_evals.summary()
    state = ("on, model " + html.escape(d["model"])) if d["enabled"] else "off: add FI_API_KEY and FI_SECRET_KEY"
    rows = "".join(f"<tr><td>{html.escape(NAMES.get(k, k))} <span class=s>({html.escape(k)})</span></td>"
                   f"<td>{v['passed']}</td><td>{v['failed']}</td><td>{v['no_verdict']}</td>"
                   f"<td>{'' if v['pass_rate'] is None else str(v['pass_rate']) + '%'}</td></tr>"
                   for k, v in d["evals"].items()) or "<tr><td colspan=5>No checks yet.</td></tr>"
    latest = "".join(f"<tr><td>{html.escape(r['at'][11:19])}</td><td>{html.escape(r['where'])}</td>"
                     f"<td>{html.escape(NAMES.get(r['eval'], r['eval']))}</td><td>"
                     f"{'passed' if r['passed'] else 'failed' if r['passed'] is False else html.escape(r['status'])}"
                     f"</td><td>{r['ms']} ms</td><td class=s>{html.escape(r['reason'][:120])}</td></tr>"
                     for r in d["latest"][:20])
    reg = "".join(f"<li>{html.escape(e['eval'])}: {'unknown' if e['known'] is None else 'available' if e['known'] else 'not on the backend'}"
                  f"{(', needs ' + html.escape(', '.join(e['keys']))) if e['keys'] else ''}</li>"
                  for e in fi_evals.our_evals()) if d["enabled"] else ""
    return _page("Quality", f"<div class=b><h2>Future AGI checks on the model's wording</h2><p>Evals: {state}. Every "
                 "polished letter is checked before it shows; a sample of reworded answers is checked afterwards. "
                 "Numbers never come from the model.</p><table><tr><th>Check</th><th>Passed</th><th>Failed</th>"
                 f"<th>No answer</th><th>Pass rate</th></tr>{rows}</table>"
                 "<form method=post action=/host/quality/test><p><button>Run the planted-error test</button> "
                 "<span class=s>One honest rewording and one with a made-up promise. The second should fail.</span>"
                 "</p></form></div>"
                 f"<div class=b><h2>Latest</h2><table><tr><th>Time (UTC)</th><th>What</th><th>Check</th><th>Result"
                 f"</th><th>Took</th><th>Note</th></tr>{latest}</table>"
                 f"{('<p class=s>Evals on Future AGI:</p><ul class=s>' + reg + '</ul>') if reg else ''}</div>"
                 "<p><a href=/host>Back</a></p>")


@router.post("/host/quality/test")
def quality_test(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    for name, (checked, worded) in PLANTED.items():
        fi_evals.check_wording(checked, worded, f"planted-{name}", timeout=20.0)
    return RedirectResponse("/host/quality", status_code=303)
