"""Hello60 API (FastAPI). Run: uvicorn hello60.app:app --reload

Attendee: POST /sessions -> /answers -> /confirm -> /question (repeat) -> /second-look -> /next-question and
          /discovery (up to 3) -> /booking or /email
Demo:     POST /sessions/demo/{persona_id} (preloaded made-up persona, no typing)
Host (distributor, RM or adviser): GET /host/briefs, POST /host/briefs/{id}/approve (bearer token)
"""
from __future__ import annotations

import hmac
import json
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response

from . import brief as brief_mod
from . import calc, coach, followup, ics, memory, metrics, second_look, service, settings, slots, upkeep
from .agent import loop as agent
from .agent.schemas import TurnIn, TurnOut
from .guard import looks_like_injection, redact_pii
from .limits import AbuseLimits, bad_json_is_400
from .obs import Idempotency, RequestLog, stale, unhandled
from .schemas import (
    AnswersOut,
    ApproveIn,
    BookingIn,
    BriefOut,
    DiscoveryIn,
    EmailOptIn,
    FiveAnswersIn,
    NextQuestionOut,
    QuestionIn,
    SecondLookIn,
    SecondLookOut,
    SixtyOut,
    TopicAnswerOut,
    WhatIfIn,
)
from .security import SecurityHeaders, host_token, token_problem
from .store import REPO, StaleSession
from .tracing import step

_problems = __import__("hello60.config_check", fromlist=["problems"]).problems()
if _problems:                                   # fail fast: never serve people from a broken config
    raise RuntimeError("config check failed: " + "; ".join(_problems))

app = FastAPI(title="Hello60", version="0.15.2", lifespan=upkeep.lifespan)
app.add_middleware(Idempotency)                 # innermost: runs after limits, so replays still count
app.add_middleware(AbuseLimits)
app.add_middleware(RequestLog)                  # second outermost: every request gets an id and one log line
app.add_middleware(SecurityHeaders)              # headers on every response; host forms only from this site
app.add_middleware(GZipMiddleware, minimum_size=1024)   # outermost: compress pages, scripts and large JSON
app.add_exception_handler(RequestValidationError, bad_json_is_400)
app.add_exception_handler(StaleSession, stale)
app.add_exception_handler(Exception, unhandled)
PERSONAS = settings.ROOT / "demo" / "personas.json"


def _session(session_id: str):
    try:
        return REPO.get(session_id)
    except KeyError:
        raise HTTPException(404, "session not found")


def host_auth(authorization: str = Header(default="")):
    token = host_token()                    # empty if unset or shorter than 24 characters: locked
    if not token or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "host token required")


@app.get("/health")
def health():
    """Liveness: the process is up."""
    return {"ok": True}


@app.get("/ready")
def ready():
    """Readiness: config valid and storage reachable. Optional parts report degraded, not down."""
    from . import tracing
    from .config_check import problems
    from .llm import BREAKER
    checks = {"config": "ok" if not problems() else "failed"}
    try:
        REPO.ping()
        checks["storage"] = "ok"
    except Exception:  # noqa: BLE001 - any storage failure means not ready
        checks["storage"] = "failed"
    degraded = []
    if not settings.GATEWAY_KEY:
        degraded.append("model: no gateway key, using deterministic wording")
    elif not BREAKER.allow():
        degraded.append("model: paused after repeated failures, using deterministic wording")
    if not tracing.enabled():
        degraded.append("tracing: off")
    if not settings.SMTP_URL:
        degraded.append("email off: the host copies each message and sends it")
    if memory.health() == "down":
        degraded.append("memory: service not reachable, the chat carries on without it")
    if token_problem():
        degraded.append(token_problem())
    from . import vault
    if vault.problem():
        degraded.append(vault.problem())
    ok = all(v == "ok" for v in checks.values())
    body = {"ready": ok, "checks": checks, "degraded": degraded, "store": type(REPO).__name__,
            "knowledge_version": coach.library()["version"]}
    return body if ok else Response(json.dumps(body), status_code=503, media_type="application/json")


@app.get("/disclosures")
def disclosures():
    prof = settings.active_profile()
    return {"profile": settings.active_profile_id(), "host": settings.HOST_NAME, "label": prof["label"],
            "lines": settings.disclaimer_lines(), "consent": settings.rules()["R-DPDP-CONSENT"]["text"],
            "check_name": prof["check_name"], "lists": prof["lists"]}


@app.get("/explain/{calc_id}")
def explain(calc_id: str):
    """Text behind the 'explain this number' tap."""
    if calc_id not in calc.EXPLAIN:
        raise HTTPException(404, "unknown calc id")
    return {"calc_id": calc_id, "text": calc.EXPLAIN[calc_id]}


@app.get("/slots")
def free_slots():
    """Nearest free meeting slots with the host, in IST."""
    return {"slot_minutes": slots.slot_minutes(),
            "slots": [s.isoformat() for s in slots.offered(taken=REPO.taken_slots())]}


@app.post("/sessions")
def create_session(event_id: str = "demo"):
    s = REPO.create_session(event_id)
    return {"session_id": s.session_id}


@app.post("/sessions/demo/{persona_id}")
def demo_session(persona_id: str):
    """Preloaded made-up persona so mentors can try the flow without typing personal data."""
    people = {p["id"]: p for p in json.loads(PERSONAS.read_text(encoding="utf-8"))["attendees"]}
    if persona_id not in people:
        raise HTTPException(404, f"unknown persona; try one of {sorted(people)}")
    x = people[persona_id]
    s = REPO.create_session("demo")
    s.person = calc.Person(age=x["age"], monthly_spend=x["monthly_spend"], monthly_saving=x["monthly_saving"],
                           savings_so_far=x["savings_so_far"], stop_age=x["stop_age"],
                           equity_share=calc.equity_share_from_chip(x["equity_chip"]),
                           city_tier=calc.city_tier(x.get("city")))
    s.answers_confirmed = True
    s.stage, s.sample = "sample", {"name": x["name"], "question": x["question"]}
    s.draft = {"age": x["age"], "spend": str(x["monthly_spend"]), "save": str(x["monthly_saving"]),
               "saved": str(x["savings_so_far"]), "stop": x["stop_age"], "equity": x["equity_chip"]}
    if x.get("second_look"):                        # money check answers the persona would give
        for k, v in x["second_look"].items():
            setattr(s.person, k, v)
        s.second_look = [i.model_dump() for i in second_look.build(s.person)]
    REPO.save(s)
    return {"session_id": s.session_id, "persona": x["name"], "question": x["question"]}


def _service(fn, *a, **kw):
    """Run a service step and turn its Problem into the matching HTTP error."""
    try:
        return fn(*a, **kw)
    except service.Problem as e:
        raise HTTPException(e.status, e.message)


@app.post("/sessions/{session_id}/answers", response_model=AnswersOut)
def answers(session_id: str, body: FiveAnswersIn):
    s = _session(session_id)
    with step("five_answers", age=body.age, stop_age=body.stop_age):
        out, pending = _service(service.read_answers, s, age=body.age, stop_age=body.stop_age,
                                spend=body.monthly_spend, spend_period=body.monthly_spend_period,
                                save=body.monthly_saving, save_period=body.monthly_saving_period,
                                saved=body.savings_so_far, equity=body.equity_chip)
        REPO.save(s)
    return AnswersOut(session_id=session_id, read_back=out, all_clear=not pending)


@app.post("/sessions/{session_id}/confirm", response_model=SixtyOut)
def confirm(session_id: str):
    s = _session(session_id)
    with step("your_sixty"):
        out = _service(service.sixty, s)
        REPO.save(s)
    return out


@app.post("/sessions/{session_id}/question", response_model=TopicAnswerOut)
def question(session_id: str, body: QuestionIn):
    s = _session(session_id)
    with step("ask_your_question"):
        ans = _service(service.ask, s, body.text, body.topic_hint)
        REPO.save(s)
    return ans


@app.get("/sessions/{session_id}/next-question", response_model=NextQuestionOut)
def next_question(session_id: str):
    """Discovery coach: one open question at a time, chosen from the person's own numbers."""
    s = _session(session_id)
    if not s.answers_confirmed:
        raise HTTPException(409, "confirm answers first")
    with step("coach_next_question", turn=len(s.discovery)):
        return coach.next_question(s)


@app.post("/sessions/{session_id}/discovery", response_model=NextQuestionOut)
def discovery(session_id: str, body: DiscoveryIn):
    s = _session(session_id)
    if not s.answers_confirmed:
        raise HTTPException(409, "confirm answers first")
    nq = coach.next_question(s)
    if nq["done"] or nq["question_id"] != body.question_id:
        raise HTTPException(409, "answer the current question; GET next-question for it")
    if body.answer and not body.skip and coach.is_question(body.answer):
        # They asked something instead of answering: never "thank you, that helps". Save it for the host,
        # say so, and ask the same coach question again.
        with step("coach_question_saved"):
            text = redact_pii(body.answer.strip()[:500])
            if not looks_like_injection(text):
                coach.notice(s, text)
                s.questions.append({"text": text, "topic": None, "yours": None, "during": "coach"})
                REPO.save(s)
            host = settings.active_profile()["host_noun"]
            again = coach.next_question(s)
            again["reflect"] = (f"Achha sawaal. Maine yeh {host} ke liye save kar liya hai." if s.lang == "hinglish"
                                else f"Good question. I've saved it for {host}, who will answer it.")
            return again
    with step("coach_record", question_id=body.question_id, skipped=body.skip):
        coach.record(s, body.question_id, body.answer, body.skip)
        REPO.save(s)
        return coach.next_question(s)


@app.post("/sessions/{session_id}/second-look", response_model=SecondLookOut)
def second(session_id: str, body: SecondLookIn):
    s = _session(session_id)
    with step("money_check", dependants=body.dependants):
        items = _service(service.money_check, s, {f: getattr(body, f) for f in service.MONEY_FIELDS},
                         dependants=body.dependants, household=body.household, income_type=body.income_type,
                         city=body.city, nri_returned=body.nri_returned,
                         youngest_dependant_age=body.youngest_dependant_age, emi_end_age=body.emi_end_age)
        REPO.save(s)
    return SecondLookOut(session_id=session_id, items=items)


@app.post("/sessions/{session_id}/booking")
def booking(session_id: str, body: BookingIn):
    s = _session(session_id)
    with step("book_meeting", mode=body.mode.value):
        brief_id = _service(service.book, s, body.slot_iso, body.mode.value, body.name, body.email)
    return {"booked": True, "brief_id": brief_id}


def _booking_ics(session_id: str, booking: dict) -> str:
    from datetime import datetime as _dt
    return ics.meeting_ics(session_id, _dt.fromisoformat(booking["slot_iso"]), slots.slot_minutes(),
                           settings.HOST_NAME, booking["mode"])


@app.get("/sessions/{session_id}/booking.ics")
def booking_ics(session_id: str):
    s = _session(session_id)
    if not s.booking:
        raise HTTPException(404, "no booking")
    return Response(_booking_ics(session_id, s.booking), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="meeting.ics"'})


@app.get("/sessions/{session_id}/promise.ics")
def promise_ics(session_id: str):
    """The yearly reminder for the promise to future me (R-SAVE-MORE-TOMORROW)."""
    s = _session(session_id)
    pr = (s.plans or {}).get("promise")
    if not pr:
        raise HTTPException(404, "no promise")
    return Response(ics.promise_ics(session_id, pr["month"], round(100 * pr["step_up"])), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="promise-to-future-me.ics"'})


@app.post("/sessions/{session_id}/email")
def email_only(session_id: str, body: EmailOptIn):
    if not body.consent:
        raise HTTPException(422, "consent is required")
    s = _session(session_id)
    with step("email_only"):
        brief_id = _service(service.email_only, s, body.email)
    return {"saved": True, "brief_id": brief_id}


DEVICE_COOKIE = "h60_device"


def _device_cookie(request: Request, response: Response, out: tuple[str, str] | None) -> None:
    """The sealed device token rides only in an HttpOnly, SameSite=Strict cookie: page scripts can't read it, other
    sites can't send it, and it never enters the chat, the transcript or a log. Secure whenever the page is https."""
    if out is None:
        return
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    if out[0] == "set":
        response.set_cookie(DEVICE_COOKIE, out[1], max_age=30 * 86400, httponly=True, samesite="strict",
                            secure=secure, path="/sessions")
    else:
        response.delete_cookie(DEVICE_COOKIE, httponly=True, samesite="strict", secure=secure, path="/sessions")


@app.post("/sessions/{session_id}/turn", response_model=TurnOut, response_model_exclude_none=True)
def agent_turn(session_id: str, body: TurnIn, request: Request, response: Response):
    """The agent: send what the person typed or tapped, get back replies, cards, quick replies and the input hint.
    One turn = perceive, decide, act (tools), check (policy gate), respond. See hello60/agent/loop.py."""
    cookie = request.cookies.get(DEVICE_COOKIE)
    tin = agent.DEVICE_IN.set(cookie if cookie and memory.DEVICE.match(cookie) else None)
    tout = agent.DEVICE_OUT.set(None)
    try:
        out = agent.turn(session_id, body)
        _device_cookie(request, response, agent.DEVICE_OUT.get())
        return out
    except agent.NoSession:
        raise HTTPException(404, "session not found")
    finally:
        agent.DEVICE_IN.reset(tin)
        agent.DEVICE_OUT.reset(tout)


@app.post("/sessions/{session_id}/statement", response_model=TurnOut, response_model_exclude_none=True)
def statement(session_id: str, file: Annotated[UploadFile, File()],
              password: Annotated[str, Form(max_length=64)] = "", turn: Annotated[int | None, Form()] = None):
    """The optional CAS statement (CAMS, KFintech, NSDL, CDSL), read once in memory, then one agent turn.
    Only scheme names, categories, plan types, values and the statement date are kept. The file, the password,
    PAN, name, contact details, folio numbers and transactions are dropped. The password is never logged, stored
    or echoed. Three uploads a session an hour; 5 MB; 40 pages; 20 seconds."""
    from . import deep, metrics
    s = _session(session_id)
    if not settings.deeper_look():
        raise HTTPException(403, "statement upload is off for this host")
    if s.stage != "cas":
        raise HTTPException(409, "the statement card isn't open")
    lim = deep.cfg()["statement"]
    data = file.file.read(lim["max_bytes"] + 1)
    try:
        with step("read_statement", session=session_id):
            holdings, as_of, issuer = deep.read_statement(data, password)
        s.deep["pending_statement"] = {"holdings": [h.__dict__ for h in holdings], "as_of": as_of, "issuer": issuer}
        s.deep.pop("statement_problem", None)
        action = "cas_read"
        metrics.STATEMENTS.inc(result="read")
    except deep.StatementProblem as e:
        s.deep["statement_problem"] = str(e)
        action = "cas_fail"
        metrics.STATEMENTS.inc(result="failed")
    finally:
        del data, password
    REPO.save(s)
    return agent.turn(session_id, TurnIn(action=action, turn=turn))


@app.post("/sessions/{session_id}/whatif")
def what_if(session_id: str, body: WhatIfIn):
    """The what-if levers on the Sixty card: save more a month, raise saving each year, stop at another age, start
    later. Read only; every number comes from calc.whatif and calc.cost_of_waiting (calc ids WHATIF, DELAY)."""
    from .agent import tools
    s = _session(session_id)
    if not (s.answers_confirmed and s.person):
        raise HTTPException(409, "see your Sixty first")
    return tools.what_if(s, body.extra, body.step_up, body.stop_age, body.delay)


@app.get("/sessions/{session_id}/transcript")
def transcript(session_id: str):
    """The conversation as the server saw it: redacted text, stages, tools called, model calls and policy events.
    Contact details never appear here. The session id is the key, as for every attendee endpoint."""
    s = _session(session_id)
    return {"session_id": session_id, "agent_version": agent.AGENT_VERSION, "stage": s.stage,
            "assumptions_version": calc.ASSUMPTIONS_VERSION, "knowledge_version": coach.library()["version"],
            "turns": s.transcript}


@app.get("/sessions/{session_id}/memory/export")
def memory_export(session_id: str):
    """What Omega Memory keeps for this person, as an Omega portable bundle they can keep and anyone can verify
    offline (DPDP right of access). Only the answer records: never the code or the device hash."""
    try:
        pid = (REPO.get(session_id).memory or {}).get("pid")
    except KeyError:
        raise HTTPException(404, "session not found") from None
    if not pid:
        raise HTTPException(404, "nothing is remembered for this chat")
    try:
        out = memory.export(pid)
    except memory.MemoryDown:
        raise HTTPException(503, "I can't reach my memory just now. Please try again in a few minutes.") from None
    return Response(json.dumps({"verified": out.get("verified"), "violations": out.get("violations"),
                                "bundle": out.get("bundle")}, ensure_ascii=False, indent=1),
                    media_type="application/json", headers={"content-disposition": 'attachment; filename="hello60-memory.json"',
                                                           "cache-control": "no-store"})


@app.get("/market")
def market_facts():
    """Market facts the agent can quote: live index levels (may be delayed) and dated rates, each with source and
    time. Facts only; never used in the projections."""
    from . import market
    return market.snapshot()


@app.get("/agent")
def agent_card():
    """What the agent is: loop, stages and moves, tools, policy checks, prompt versions and model jobs."""
    return agent.card()


@app.get("/metrics", dependencies=[Depends(host_auth)])
def metrics_text():
    """Live counters in Prometheus text format (host token): turns, stages reached, tools, policy events, model
    outcomes, stale taps, replays, bookings, errors and turn latency."""
    return Response(metrics.render(), media_type="text/plain; version=0.0.4")


@app.delete("/sessions/{session_id}")
def delete(session_id: str, request: Request, response: Response):
    """DPDP delete. The random session id is the person's key; no account needed. What Omega Memory keeps for them
    is erased first: if that can't be done now, nothing is deleted and they are told to try again, so the answer is
    never "deleted" while the memory is still there, and the retry can still find it."""
    try:
        pid = (REPO.get(session_id).memory or {}).get("pid")
    except KeyError:
        pid = None
    if pid:
        try:
            memory.forget_all(pid)
        except memory.MemoryDown:
            raise HTTPException(503, "I couldn't erase what I remember for you just now, so nothing has been deleted "
                                     "yet. Please try again in a few minutes.") from None
    REPO.delete_person(session_id)
    from . import webhook
    webhook.enqueue("lead.deleted", session_id)            # the host's CRM is told to delete too (DPDP)
    if pid:
        _device_cookie(request, response, ("clear", ""))   # and this phone forgets them
    return {"deleted": True}


def _refresh(b: dict) -> dict:
    """Drafts are rebuilt from the live session so questions asked after booking are included."""
    if b["status"] == "draft":
        try:
            b["markdown"] = brief_mod.draft(REPO.get(b["session_id"]))["markdown"]
        except KeyError:
            pass
    return b


@app.get("/host/briefs", response_model=list[BriefOut], dependencies=[Depends(host_auth)])
def list_briefs(status: str | None = None):
    return [BriefOut(**_refresh(b)) for b in REPO.briefs(status)]


@app.post("/host/briefs/{brief_id}/approve", dependencies=[Depends(host_auth)])
def approve(brief_id: str, body: ApproveIn | None = None):
    from .dashboard import check_answer, suggested_answer
    body = body or ApproveIn()
    try:
        b = _refresh(REPO.brief(brief_id))
    except KeyError:
        raise HTTPException(404, "brief not found")
    if b["status"] != "draft":
        raise HTTPException(409, f"already {b['status']}")      # never send twice
    s = _session(b["session_id"])
    contact = REPO.contact(s.session_id)
    text = body.answer_text or suggested_answer(s.session_id)
    warnings = check_answer(s.session_id, text) if body.answer_text else []
    if warnings and not body.send_anyway:
        raise HTTPException(422, {"warnings": warnings})
    b["approved_answer"] = text
    b["status"] = "approved"
    status = None
    if contact:
        subject, mail = followup.approved_answer_email(text)
        cal = _booking_ics(s.session_id, s.booking) if s.booking else None
        status = followup.send_email(contact.email, subject, mail, ics=cal)
        if status == "sent":                                  # email off: approved, for the host to copy and send
            b["status"] = "sent"
    REPO.save_brief(b)
    return {"status": b["status"], "email": status}


from .dashboard import router as dashboard_router

app.include_router(dashboard_router)

from .host_live import router as host_live_router

app.include_router(host_live_router)

from .host_tools import router as host_tools_router

app.include_router(host_tools_router)

from .takehome import router as takehome_router

app.include_router(takehome_router)

from . import web

web.mount(app)
