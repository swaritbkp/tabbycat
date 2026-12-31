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
from datetime import UTC, date, datetime

from fastapi import APIRouter, Cookie, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import audit, calc, fi_evals, settings
from .dashboard import EVENT_OK, _ok, _page, call_first, copy_page, send_words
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
    ev = REPO.event(event_id) or {}
    name = " · ".join(html.escape(str(x)) for x in (ev.get("title") or event_id, ev.get("city")) if x)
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
    return _big(f"Pulse: {event_id}", f"<h1>Hello60 · {name} · live</h1><div class=nums>{nums}</div>"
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
    body = leads_csv()
    audit.record("leads_exported", rows=body.count("\n") - 1)
    return Response(body, media_type="text/csv; charset=utf-8",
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
    g = d.get("guard") or {}
    guard = (f"<div class=b><p class=w><b>Checked wording only.</b> The guard switched off the model's wording at "
             f"{html.escape(str(g['tripped_at']))} UTC: {html.escape(g['why'])}. People see the calculators' and "
             "templates' checked text until you clear it.</p><form method=post action=/host/quality/guard/clear>"
             "<button>I've looked: clear the guard</button></form></div>") if g.get("tripped_at") else (
             "<p class=s>Guard: watching. If Future AGI fails the model's wording too often in an hour, Hello60 "
             "switches to checked wording on its own and tells you here.</p>")
    return _page("Quality", guard + f"<div class=b><h2>Future AGI checks on the model's wording</h2><p>Evals: {state}. Every "
                 "polished letter is checked before it shows; a sample of reworded answers is checked afterwards. "
                 "Numbers never come from the model.</p><table><tr><th>Check</th><th>Passed</th><th>Failed</th>"
                 f"<th>No answer</th><th>Pass rate</th></tr>{rows}</table>"
                 "<form method=post action=/host/quality/test><p><button>Run the planted-error test</button> "
                 "<span class=s>One honest rewording and one with a made-up promise. The second should fail.</span>"
                 "</p></form></div>"
                 f"<div class=b><h2>Latest</h2><table><tr><th>Time (UTC)</th><th>What</th><th>Check</th><th>Result"
                 f"</th><th>Took</th><th>Note</th></tr>{latest}</table>"
                 f"{('<p class=s>Evals on Future AGI:</p><ul class=s>' + reg + '</ul>') if reg else ''}</div>"
                 f"{prompt_lab_html()}<p><a href=/host>Back</a></p>")


JOB_NAMES = {"read_reply": "Reading messy replies", "route_message": "Sorting free messages",
             "classify_question": "Sorting questions into topics", "answer_wording": "Rewording checked answers"}


def prompt_lab_html() -> str:
    from . import prompt_lab
    st, r = prompt_lab.STATE, prompt_lab.STATE["result"]
    head = ("<div class=b><h2>Prompt lab: new prompts against the old, on the live model</h2>"
            "<form method=post action=/host/quality/prompts><p><button>Measure the prompts</button> <span class=s>"
            f"{'Running now; refresh in a minute or two.' if st['running'] else 'About two minutes; scored by code, not by a model.'}"
            "</span></p></form>")
    if not r:
        return head + "</div>"
    if r.get("error"):
        return head + f"<p class=w>The last run stopped: {html.escape(r['error'])}.</p></div>"
    rows = ""
    for job, v in r["jobs"].items():
        new, old = v["new"], v["old"]
        o = f"{old['passed']} of {old['cases']} (v{old['version']})" if old else "-"
        rows += (f"<tr><td>{html.escape(JOB_NAMES.get(job, job))}</td><td>{o}</td>"
                 f"<td><b>{new['passed']} of {new['cases']}</b> (v{new['version']})</td></tr>")
        if new["misses"]:
            rows += "<tr><td colspan=3 class=s>Still missed: " + "; ".join(
                html.escape(f"{m['input']} -> {m['got']}") for m in new["misses"][:4]) + "</td></tr>"
    note = "" if r.get("model_live") else "<p class=w>No gateway key on this server, so no model calls were made.</p>"
    return head + (f"<p class=s>Run at {html.escape(r['at'])} UTC on {html.escape(r['model'])}, {r['seconds']} s.</p>"
                   f"{note}<table><tr><th>Job</th><th>Old prompt</th><th>New prompt</th></tr>{rows}</table></div>")


@router.post("/host/quality/prompts")
def quality_prompts(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    from . import prompt_lab
    if prompt_lab.start():
        audit.record("prompt_lab_run")
    return RedirectResponse("/host/quality", status_code=303)


@router.post("/host/quality/guard/clear")
def quality_guard_clear(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    fi_evals.clear_guard()
    audit.record("guard_cleared")
    return RedirectResponse("/host/quality", status_code=303)


@router.post("/host/quality/test")
def quality_test(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    for name, (checked, worded) in PLANTED.items():
        fi_evals.check_wording(checked, worded, f"planted-{name}", timeout=20.0)
    audit.record("quality_test")
    return RedirectResponse("/host/quality", status_code=303)


# ---------------------------------------------------------------- event setup

THEME_NONE = "general"


def event_form() -> str:
    topics = settings.topics()["topics"]
    opts = "".join(f"<option value={html.escape(k)}>{html.escape(t['title'])}</option>" for k, t in topics.items())
    rows = "".join(f"<tr><td>{html.escape(e['event_id'])}</td><td>{html.escape(e['title'])}</td>"
                   f"<td>{html.escape(e.get('city') or '')}</td><td>{html.escape(e.get('starts_on') or '')}</td>"
                   f"<td>{html.escape(topics.get(e.get('theme') or '', {}).get('title', 'General'))}</td></tr>"
                   for e in REPO.events())
    table = (f"<table><tr><th>Event</th><th>Title</th><th>City</th><th>Date</th><th>Theme</th></tr>{rows}</table>"
             if rows else "")
    return ("<form method=post action=/host/events class=b><p><b>Set up a talk</b> <span class=s>(the title, city "
            "and date go on the poster and the room pulse; the theme's question shows first in the chat)</span></p>"
            "<p><input type=text name=event_id required maxlength=40 pattern='[A-Za-z0-9_-]{1,40}' placeholder="
            "'jan10-ludhiana'> <input type=text name=title required maxlength=80 placeholder='Retire on your terms'> "
            "<input type=text name=city maxlength=40 placeholder=City> <input type=date name=starts_on> "
            f"<select name=theme><option value={THEME_NONE}>General</option>{opts}</select> <button>Save</button></p>"
            f"{table}</form>")


@router.post("/host/events")
def save_event(event_id: str = Form(...), title: str = Form(..., max_length=80), city: str = Form("", max_length=40),
               starts_on: str = Form(""), theme: str = Form(THEME_NONE), hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    _event(event_id)
    if theme != THEME_NONE and theme not in settings.topics()["topics"]:
        raise HTTPException(422, "unknown theme")
    try:
        day = date.fromisoformat(starts_on).isoformat() if starts_on else None
    except ValueError:
        raise HTTPException(422, "date as YYYY-MM-DD") from None
    REPO.save_event({"event_id": event_id, "title": title.strip(), "city": city.strip() or None, "starts_on": day,
                     "theme": None if theme == THEME_NONE else theme})
    audit.record("event_saved", event_id)
    return RedirectResponse("/host", status_code=303)


# ---------------------------------------------------------------- audit log

@router.get("/host/audit", response_class=HTMLResponse)
def audit_page(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    rows = REPO.audit_rows()
    v = audit.verify(rows)
    state = (f"<p class=why>Chain intact: {v['entries']} entries, each sealed with the hash of the one before.</p>"
             if v["ok"] else f"<p class=w>Chain broken at entry {v['broken_at']}: a row was changed or removed.</p>")
    body = "".join(f"<tr><td>{r['id']}</td><td>{html.escape(r['at'][:19])}</td><td>{html.escape(r['action'])}</td>"
                   f"<td>{html.escape(r['target'] or '')}</td><td class=s>{html.escape(r['hash'][:12])}</td></tr>"
                   for r in reversed(rows[-50:]))
    return _page("Audit log", f"<div class=b><h2>Audit log</h2>{state}<table><tr><th>#</th><th>Time (UTC)</th>"
                 f"<th>Action</th><th>On</th><th>Hash</th></tr>{body}</table></div><p><a href=/host>Back</a></p>")


@router.get("/host/audit.json")
def audit_json(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    return audit.verify(REPO.audit_rows())


# ---------------------------------------------------------------- ops

def ops() -> dict:
    from . import metrics, upkeep
    turns = metrics.total(metrics.TURNS)
    errors = metrics.total(metrics.ERRORS)
    llm = {k: metrics.total(metrics.LLM_CALLS, outcome=k) for k in ("ok", "all_failed", "breaker_open", "budget_spent")}
    calls = sum(llm.values())
    ev = fi_evals.summary()["evals"]
    judged = sum(v["passed"] + v["failed"] for v in ev.values())
    return {
        "turns": int(turns), "p50_ms": metrics.quantile(metrics.TURN_MS, 0.5),
        "p95_ms": metrics.quantile(metrics.TURN_MS, 0.95),
        "error_rate": round(100 * errors / turns, 2) if turns else None,
        "model_ok_rate": round(100 * llm["ok"] / calls, 1) if calls else None, "model_calls": int(calls),
        "eval_pass_rate": round(100 * sum(v["passed"] for v in ev.values()) / judged) if judged else None,
        "policy_blocks": int(metrics.total(metrics.POLICY, result="blocked")),
        "replays": int(metrics.total(metrics.REPLAYS)), "stale": int(metrics.total(metrics.STALE)),
        "jobs": upkeep.JOBS, "store": type(REPO).__name__, "webhook": _webhook_line(),
    }


def _webhook_line() -> str:
    from . import webhook
    if not webhook.enabled():
        return "off (set HELLO60_WEBHOOK_URL and HELLO60_WEBHOOK_SECRET)"
    st = REPO.webhook_stats()
    return f"{st['sent']} sent, {st['queued']} waiting, {st['failed']} failed; last: {st['last'] or '-'}"


@router.get("/host/ops", response_class=HTMLResponse)
def ops_page(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    d = ops()

    def f(v, unit=""):
        return "no data yet" if v is None else f"{v:g}{unit}" if isinstance(v, float) else f"{v}{unit}"
    rows = [("Turns answered since start", f(d["turns"])), ("Typical turn (p50)", f(d["p50_ms"], " ms or less")),
            ("Slow turns (p95)", f(d["p95_ms"], " ms or less")), ("Turns that hit an error", f(d["error_rate"], "%")),
            ("Model calls that worked", f(d["model_ok_rate"], "%") + f" of {d['model_calls']}"),
            ("Future AGI checks passed", f(d["eval_pass_rate"], "%")),
            ("Replies fixed by the policy check", f(d["policy_blocks"])),
            ("Double taps answered once", f(d["replays"])), ("Old buttons pressed", f(d["stale"])),
            ("Storage", d["store"]), ("CRM webhook", d["webhook"])]
    jobs = "".join(f"<tr><td>{html.escape(k)}</td><td>{html.escape(v.get('at', '-'))}</td>"
                   f"<td>{html.escape(v.get('result', 'skipped: another server ran it'))}</td>"
                   f"<td>{v.get('ms', '')}</td></tr>" for k, v in d["jobs"].items()) or \
        "<tr><td colspan=4>No job has run yet.</td></tr>"
    return _page("Ops", "<div class=b><h2>How Hello60 is running</h2><table>" + "".join(
        f"<tr><td>{a}</td><td>{html.escape(b)}</td></tr>" for a, b in rows) + "</table></div>"
        f"<div class=b><h2>Background jobs</h2><p class=s>Each runs on one server only, whoever holds its lock."
        f"</p><table><tr><th>Job</th><th>Last run (UTC)</th><th>Result</th><th>ms</th></tr>{jobs}</table></div>"
        "<p class=s>Counts and timings only, since this server started. <a href=/host>Back</a></p>")


# ---------------------------------------------------------------- follow-up drafts (R-FOLLOWUP-CONSENT)

def eligible_followups() -> list:
    """People who left an email, ticked the separate follow-up box, didn't book, and haven't had one yet."""
    out = []
    for e in REPO.funnel():                     # every event that has sessions
        for s in REPO.event_sessions(e["event_id"]):
            p = s.plans or {}
            if p.get("followup_ok") and not p.get("followup_sent") and not s.booking and s.person and \
                    s.session_id not in {x.session_id for x in out}:
                out.append(s)
    return out


def checked_followup(s) -> str:
    """The draft, from calculators and their own words only."""
    p = s.person
    f = calc.freedom_range(p)
    first = settings.HOST_NAME.split()[0]
    lines = ["Hello,", "", ("Thank you for coming to my talk and trying Hello60. This is the one follow-up you said "
                           "would be fine.")]
    own = next((q["text"] for q in s.questions if q.get("topic") is None), None) or \
        next((q["text"] for q in s.questions), None)
    if own:
        lines.append(f'You asked: "{own}". I would like to answer that properly, with your numbers in front of us.')
    else:
        when = calc_text(f["earliest"], f["latest"])
        lines.append(f"Your numbers suggested work could become optional around {when}. Ranges like that are worth "
                     "a closer look together.")
    pr = (s.plans or {}).get("promise")
    if pr:
        lines.append(f"You also promised yourself to raise your saving {round(100 * pr['step_up'])}% from "
                     f"{pr['month']}. I can help you keep it.")
    lines += [("If you'd like a short call, reply to this email with a time that suits you. If not, there's nothing "
               "to do and I won't write again."), "", first]
    return "\n".join(lines)


def calc_text(e, l) -> str:
    from .agent.tools import freedom_text
    return freedom_text(e, l)


@router.get("/host/followups", response_class=HTMLResponse)
def followups_page(hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    from .dashboard import check_answer  # noqa: F401 - same checks as briefs, used on send
    people = eligible_followups()
    cards = []
    for s in people:
        d = (s.plans or {}).get("followup_draft")
        sid = html.escape(s.session_id)
        if d:
            note = ("Polished by the model and passed every check." if d["origin"] == "model" else
                    f"Checked version{(' (' + html.escape(d.get('why') or '') + ')') if d.get('why') else ''}.")
            cards.append(f"<div class=b><p class=s>{html.escape(s.event_id)} · {note}</p>"
                         f"<form method=post action=/host/followups/{sid}/send><textarea name=text>"
                         f"{html.escape(d['text'])}</textarea><p><button>{send_words()[0]}</button> "
                         "<span class=s>Edits are checked for numbers Hello60 didn't calculate.</span></p></form></div>")
        else:
            cards.append(f"<div class=b><p>{html.escape(s.event_id)}: asked {len(s.questions)} question(s), "
                         f"{'made a promise' if (s.plans or {}).get('promise') else 'no promise'}.</p>"
                         f"<form method=post action=/host/followups/{sid}/draft><button>Draft a follow-up</button>"
                         "</form></div>")
    body = "".join(cards) or "<p>No one is waiting for a follow-up. People appear here only if they left an email " \
        "and ticked the separate follow-up box.</p>"
    return _page("Follow-ups", "<div class=b><h2>Follow-ups</h2><p class=s>One email each, only for people who said "
                 "yes to a follow-up. You approve every word; nothing is sent on its own.</p></div>" + body +
                 "<p><a href=/host>Back</a></p>")


def _eligible(session_id: str):
    try:
        s = REPO.get(session_id)
    except KeyError:
        raise HTTPException(404, "not found") from None
    p = s.plans or {}
    if not p.get("followup_ok") or p.get("followup_sent") or s.booking or not s.person:
        raise HTTPException(409, "no follow-up allowed for this person")
    return s


@router.post("/host/followups/{session_id}/draft")
def followup_draft(session_id: str, hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    from .letter import polish
    s = _eligible(session_id)
    d = polish(checked_followup(s), "followup_wording", "followup", 260)
    s.plans["followup_draft"] = {"text": d["text"], "checked": checked_followup(s), "origin": d["origin"],
                                 "why": d.get("why"), "checks": d["checks"]}
    REPO.save(s)
    audit.record("followup_drafted", session_id, origin=d["origin"])
    return RedirectResponse("/host/followups", status_code=303)


@router.post("/host/followups/{session_id}/send", response_class=HTMLResponse)
def followup_send(session_id: str, text: str = Form(..., max_length=3000), confirm: str | None = Form(default=None),
                  hello60_host: str | None = Cookie(default=None)):
    _need_host(hello60_host)
    from . import followup
    from .guard import number_guard
    s = _eligible(session_id)
    d = (s.plans or {}).get("followup_draft") or {}
    warnings = []
    if not number_guard(d.get("checked", "") + "\n" + d.get("text", ""), text):
        warnings.append("This email has a number Hello60 did not calculate. Check it before sending.")
    bad = [w for w in settings.active_profile().get("never_say", []) if w in text.lower()]
    if bad:
        warnings.append("Your licence profile does not allow these words: " + ", ".join(bad) + ".")
    if warnings and confirm != "yes":
        w = "".join(f"<p class=w>{html.escape(x)}</p>" for x in warnings)
        _, button, anyway = send_words()
        return _page("Check before sending", f"<div class=b>{w}<form method=post><textarea name=text>"
                     f"{html.escape(text)}</textarea><label><input type=checkbox name=confirm value=yes> {anyway}"
                     f"</label><p><button>{button}</button></p></form></div>")
    contact = REPO.contact(session_id)
    if contact is None:
        raise HTTPException(409, "no email on file")
    body = text.strip() + "\n\n" + "\n".join(settings.disclaimer_lines())
    subject = f"Following up on {settings.HOST_NAME.split()[0]}'s money talk"
    status = followup.send_email(contact.email, subject, body)
    s.plans["followup_sent"] = datetime.now(UTC).isoformat(timespec="seconds")
    s.plans.pop("followup_draft", None)
    REPO.save(s)
    REPO.log_consent(session_id, "one follow-up email", "used")
    audit.record("followup_sent" if status == "sent" else "followup_copied", session_id, warnings=len(warnings),
                 edited=text.strip() != d.get("text", "").strip())
    if status != "sent":                              # email off: the host copies it and sends it themselves
        return copy_page(contact.email, subject, body, "/host/followups")
    return RedirectResponse("/host/followups", status_code=303)
