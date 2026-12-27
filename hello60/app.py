"""Hello60 API (FastAPI). Run: uvicorn hello60.app:app --reload

Attendee: POST /sessions -> /answers -> /confirm -> /question (repeat) -> /second-look -> /next-question and
          /discovery (up to 3) -> /booking or /email
Demo:     POST /sessions/demo/{persona_id} (preloaded made-up persona, no typing)
Host (distributor, RM or adviser): GET /host/briefs, POST /host/briefs/{id}/approve (bearer token)
"""
from __future__ import annotations

import hmac
import json
import os
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response

from . import brief as brief_mod
from . import calc, coach, followup, ics, second_look, settings, slots, topics, upkeep
from .engine import run_planning_engine
from .guard import looks_like_injection, redact_pii
from .limits import MAX_QUESTIONS, AbuseLimits, bad_json_is_400
from .llm import current_session
from .money import parse_money, to_monthly
from .obs import Idempotency, RequestLog, unhandled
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
    Range,
    ReadBack,
    SecondLookIn,
    SecondLookOut,
    SixtyOut,
    TopicAnswerOut,
)
from .store import REPO, Contact
from .tracing import step

_problems = __import__("hello60.config_check", fromlist=["problems"]).problems()
if _problems:                                   # fail fast: never serve people from a broken config
    raise RuntimeError("config check failed: " + "; ".join(_problems))

app = FastAPI(title="Hello60", version="0.8.0", lifespan=upkeep.lifespan)
app.add_middleware(Idempotency)                 # innermost: runs after limits, so replays still count
app.add_middleware(AbuseLimits)
app.add_middleware(RequestLog)                  # second outermost: every request gets an id and one log line
app.add_middleware(GZipMiddleware, minimum_size=1024)   # outermost: compress pages, scripts and large JSON
app.add_exception_handler(RequestValidationError, bad_json_is_400)
app.add_exception_handler(Exception, unhandled)
UNKNOWN = __import__("re").compile(r"^(skip|pass|no idea|not sure|don'?t know|dont know|dunno|pata nahi|"
                                   r"nahi pata|maloom nahi|-|\?)[.!]?$", __import__("re").IGNORECASE)
CAVEAT = "Ranges use assumed returns and 6% inflation. They are illustrations, not promises."
PERSONAS = settings.ROOT / "demo" / "personas.json"


def _session(session_id: str):
    try:
        return REPO.get(session_id)
    except KeyError:
        raise HTTPException(404, "session not found")


def host_auth(authorization: str = Header(default="")):
    token = os.getenv("HELLO60_HOST_TOKEN", "")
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
        degraded.append("email: printed to console")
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
    if x.get("second_look"):                        # money check answers the persona would give
        for k, v in x["second_look"].items():
            setattr(s.person, k, v)
        s.second_look = [i.model_dump() for i in second_look.build(s.person)]
    REPO.save(s)
    return {"session_id": s.session_id, "persona": x["name"], "question": x["question"]}


@app.post("/sessions/{session_id}/answers", response_model=AnswersOut)
def answers(session_id: str, body: FiveAnswersIn):
    s = _session(session_id)
    with step("five_answers", age=body.age, stop_age=body.stop_age):
        out, values, pending = [], {}, []
        for field, period in [("monthly_spend", body.monthly_spend_period),
                              ("monthly_saving", body.monthly_saving_period), ("savings_so_far", None)]:
            try:
                m = parse_money(getattr(body, field))
            except ValueError:
                raise HTTPException(422, f"could not read {field}: please type a number, like 45k or 1.5 lakh")
            if m.needs_confirm:
                pending.append(field)
            if field == "savings_so_far":
                values[field] = m.rupees
                out.append(ReadBack(field=field, rupees=m.rupees, text=m.read_back(), needs_confirm=m.needs_confirm))
            else:
                monthly = to_monthly(m, period)
                values[field] = monthly
                out.append(ReadBack(field=field, rupees_monthly=monthly, text=m.read_back(),
                                    needs_confirm=m.needs_confirm))
        eq_share = calc.equity_share_from_chip(body.equity_chip) if body.equity_chip else None
        s.person = calc.Person(age=body.age, stop_age=body.stop_age, equity_share=eq_share, **values)
        s.answers_confirmed = False
        s.pending_confirm = pending
        REPO.save(s)
    return AnswersOut(session_id=session_id, read_back=out, all_clear=not pending)


@app.post("/sessions/{session_id}/confirm", response_model=SixtyOut)
def confirm(session_id: str):
    s = _session(session_id)
    if s.person is None:
        raise HTTPException(409, "answers first")
    if s.pending_confirm:
        raise HTTPException(409, f"please re-enter with a unit (for example 1.5 lakh): {', '.join(s.pending_confirm)}")
    with step("your_sixty"):
        s.answers_confirmed = True
        REPO.save(s)
        r = run_planning_engine(s.person)
    rng = lambda d: Range(calc_id=d["id"], low=d["low"], mid=d["mid"], high=d["high"])
    f = r["freedom"]
    return SixtyOut(session_id=session_id, sixty_a=rng(r["sixty_a"]), sixty_b=rng(r["sixty_b"]),
                    freedom_earliest=f["earliest"], freedom_latest=f["latest"], freedom_mid=f["mid"],
                    freedom_step_up_earliest=r["freedom_step_up"]["high"],
                    freedom_step_up_latest=r["freedom_step_up"]["low"], freedom_step_up_mid=r["freedom_step_up"]["mid"],
                    age=s.person.age, stop_age=s.person.stop_age, gap_today=r["gap"]["gap_today"], extra_monthly=r["gap"]["extra_monthly"],
                    hand_off=calc.needs_hand_off(s.person),
                    sixty_after_tax=rng(calc.sixty_after_tax(s.person)) if settings.AFTER_TAX else None,
                    caveat=CAVEAT + " " + calc.assumptions_summary(s.person))


@app.post("/sessions/{session_id}/question", response_model=TopicAnswerOut)
def question(session_id: str, body: QuestionIn):
    s = _session(session_id)
    if not s.answers_confirmed:
        raise HTTPException(409, "confirm answers first")
    if len(s.questions) >= MAX_QUESTIONS:
        raise HTTPException(429, f"{MAX_QUESTIONS} questions is the limit here; {settings.HOST_NAME} can take "
                                 "the rest when you meet")
    token = current_session.set(session_id)          # per-session model budget
    try:
        with step("ask_your_question"):
            ans = topics.answer(session_id, body.text, s.person, body.topic_hint)
    finally:
        current_session.reset(token)
    with step("save_question"):
        if not looks_like_injection(body.text):
            coach.notice(s, redact_pii(body.text))           # their themes and language steer the coach
        s.questions.append({"text": body.text, "topic": ans.topic, "yours": ans.yours.text if ans.yours else None})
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
        # say so, and ask the same coach question again. (The phone also answers it first where it can.)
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
    if not s.answers_confirmed:
        raise HTTPException(409, "confirm answers first")
    p = s.person
    with step("money_check", dependants=body.dependants):
        for f in ["liquid_cash", "emis", "loans_outstanding", "term_cover", "health_own", "health_employer",
                  "monthly_income", "spouse_income", "retirement_savings", "child_costs"]:
            raw = getattr(body, f)
            if raw is None or not raw.strip() or UNKNOWN.match(raw.strip()):
                if f in ("spouse_income", "child_costs"):
                    continue                          # these stay 0 unless given; 0 changes nothing
                setattr(p, f, None)                   # unknown stays unknown
                continue
            try:
                m = parse_money(raw)
            except ValueError:
                raise HTTPException(422, f"could not read {f}: please type a number, like 80k")
            if m.needs_confirm:
                raise HTTPException(422, f"{f}: {m.note}")
            setattr(p, f, m.rupees)
        if p.retirement_savings is not None and p.retirement_savings > p.savings_so_far:
            raise HTTPException(422, "retirement_savings is part of savings so far, so it can't be larger")
        if p.child_costs > p.monthly_spend:
            raise HTTPException(422, "child_costs is part of monthly spend, so it can't be larger")
        if p.emis and p.emis > p.monthly_spend:
            raise HTTPException(422, "your monthly spend already includes EMIs, so EMIs can't be larger than it. "
                                     "Please check either number")
        p.dependants = body.dependants
        p.household, p.income_type, p.nri_returned = body.household, body.income_type, body.nri_returned
        p.youngest_dependant_age, p.emi_end_age = body.youngest_dependant_age, body.emi_end_age
        if body.household == "single_parent" and p.dependants == 0:
            raise HTTPException(422, "a single parent has at least one dependant")
        if body.city and not UNKNOWN.match(body.city.strip()):
            p.city_tier = calc.city_tier(body.city)
        items = second_look.build(p)
        s.second_look = [i.model_dump() for i in items]
        REPO.save(s)
    return SecondLookOut(session_id=session_id, items=items)


@app.post("/sessions/{session_id}/booking")
def booking(session_id: str, body: BookingIn):
    s = _session(session_id)
    if not s.answers_confirmed:
        raise HTTPException(409, "confirm answers first")
    taken = REPO.taken_slots() - {(s.booking or {}).get("slot_iso")}
    match = next((x for x in slots.offered(taken=taken) if x == body.slot_iso), None)
    if match is None:
        raise HTTPException(409, "that slot is no longer free; pick another from /slots")
    slot_iso = match.isoformat()
    if not REPO.take_slot(slot_iso, session_id):
        raise HTTPException(409, "that slot was just taken; pick another from /slots")
    s.booking = {"slot_iso": slot_iso, "mode": body.mode.value}
    REPO.save(s)
    REPO.save_contact(Contact(session_id, body.name, body.email, "book a meeting and receive the answer",
                              datetime.now(UTC)))
    b = brief_mod.draft(s)
    REPO.save_brief(b)
    return {"booked": True, "brief_id": b["brief_id"]}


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


@app.post("/sessions/{session_id}/email")
def email_only(session_id: str, body: EmailOptIn):
    if not body.consent:
        raise HTTPException(422, "consent is required")
    s = _session(session_id)
    if not s.answers_confirmed:
        raise HTTPException(409, "confirm answers first")
    REPO.save_contact(Contact(session_id, None, body.email, "receive the answer by email", datetime.now(UTC)))
    b = brief_mod.draft(s)
    REPO.save_brief(b)
    return {"saved": True, "brief_id": b["brief_id"]}


@app.delete("/sessions/{session_id}")
def delete(session_id: str):
    """DPDP delete. The random session id is the person's key; no account needed."""
    REPO.delete_person(session_id)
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
        subject, body = followup.approved_answer_email(text)
        cal = _booking_ics(s.session_id, s.booking) if s.booking else None
        status = followup.send_email(contact.email, subject, body, ics=cal)
        b["status"] = "sent"
    REPO.save_brief(b)
    return {"status": b["status"], "email": status}


from .dashboard import router as dashboard_router

app.include_router(dashboard_router)

from . import web

web.mount(app)
