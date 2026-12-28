"""What Hello60 can do, once, for both the REST API and the agent.

The REST endpoints (app.py) and the agent's tools (agent/tools.py) call these functions, so there is one
implementation of each step: read the answers back, work out Sixty, answer a question, run the money check,
book a meeting, send numbers by email. Each raises Problem with an HTTP status and a plain message.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime

from . import brief as brief_mod
from . import calc, coach, second_look, settings, slots, topics
from .engine import run_planning_engine
from .guard import looks_like_injection, redact_pii
from .limits import MAX_QUESTIONS
from .money import parse_money, to_monthly
from .schemas import Range, ReadBack, SixtyOut, TopicAnswerOut
from .store import REPO, Contact, Session
from .tracing import current_session

UNKNOWN = re.compile(r"^(skip|pass|no idea|not sure|don'?t know|dont know|dunno|idk|pata nahi|nahi pata|"
                     r"maloom nahi|-|\?)[.!]?$", re.IGNORECASE)
CAVEAT = "Ranges use assumed returns and 6% inflation. They are illustrations, not promises."
MONEY_FIELDS = ("liquid_cash", "emis", "loans_outstanding", "term_cover", "health_own", "health_employer",
                "monthly_income", "spouse_income", "retirement_savings", "child_costs")


class Problem(Exception):
    def __init__(self, status: int, message: str | dict):
        super().__init__(message if isinstance(message, str) else str(message))
        self.status, self.message = status, message


def read_answers(s: Session, *, age: int, stop_age: int, spend: str, spend_period: str, save: str,
                 save_period: str, saved: str, equity: str | None) -> tuple[list[ReadBack], list[str]]:
    """Parse the five money answers, set the person, and say each one back. Nothing is used until confirmed."""
    out, values, pending = [], {}, []
    for field, raw, period in [("monthly_spend", spend, spend_period), ("monthly_saving", save, save_period),
                               ("savings_so_far", saved, None)]:
        try:
            m = parse_money(raw)
        except ValueError:
            raise Problem(422, f"could not read {field}: please type a number, like 45k or 1.5 lakh")
        if m.needs_confirm:
            pending.append(field)
        if period is None:
            values[field] = m.rupees
            out.append(ReadBack(field=field, rupees=m.rupees, text=m.read_back(), needs_confirm=m.needs_confirm))
        else:
            monthly = to_monthly(m, period)
            values[field] = monthly
            out.append(ReadBack(field=field, rupees_monthly=monthly, text=m.read_back(),
                                needs_confirm=m.needs_confirm))
    eq_share = calc.equity_share_from_chip(equity) if equity else None
    s.person = calc.Person(age=age, stop_age=stop_age, equity_share=eq_share, **values)
    s.answers_confirmed = False
    s.pending_confirm = pending
    return out, pending


def sixty(s: Session) -> SixtyOut:
    """Confirm the answers and work out Sixty, the freedom age range and the gap."""
    if s.person is None:
        raise Problem(409, "answers first")
    if s.pending_confirm:
        raise Problem(409, f"please re-enter with a unit (for example 1.5 lakh): {', '.join(s.pending_confirm)}")
    s.answers_confirmed = True
    r = run_planning_engine(s.person)
    rng = lambda d: Range(calc_id=d["id"], low=d["low"], mid=d["mid"], high=d["high"])
    f, su = r["freedom"], r["freedom_step_up"]
    return SixtyOut(session_id=s.session_id, sixty_a=rng(r["sixty_a"]), sixty_b=rng(r["sixty_b"]),
                    freedom_earliest=f["earliest"], freedom_latest=f["latest"], freedom_mid=f["mid"],
                    freedom_step_up_earliest=su["high"], freedom_step_up_latest=su["low"],
                    freedom_step_up_mid=su["mid"], age=s.person.age, stop_age=s.person.stop_age,
                    gap_today=r["gap"]["gap_today"], extra_monthly=r["gap"]["extra_monthly"],
                    hand_off=calc.needs_hand_off(s.person),
                    sixty_after_tax=rng(calc.sixty_after_tax(s.person)) if settings.AFTER_TAX else None,
                    caveat=CAVEAT + " " + calc.assumptions_summary(s.person))


def ask(s: Session, text: str, topic_hint: str | None = None, during: str | None = None) -> TopicAnswerOut:
    """Answer their own question in three parts and keep it for the host's brief."""
    if not s.answers_confirmed:
        raise Problem(409, "confirm answers first")
    if len(s.questions) >= MAX_QUESTIONS:
        raise Problem(429, f"{MAX_QUESTIONS} questions is the limit here; {settings.HOST_NAME} can take "
                           "the rest when you meet")
    token = current_session.set(s.session_id)
    try:
        ans = topics.answer(s.session_id, text, s.person, topic_hint)
    finally:
        current_session.reset(token)
    clean = redact_pii(text.strip()[:500])
    if not looks_like_injection(clean):
        coach.notice(s, clean)                      # their themes and language steer the coach
    q = {"text": clean, "topic": ans.topic, "yours": ans.yours.text if ans.yours else None,
         "at": datetime.now(UTC).isoformat(timespec="seconds")}
    if during:
        q["during"] = during
    s.questions.append(q)
    return ans


def money_check(s: Session, raw: dict, *, dependants: int | None, household: str | None,
                income_type: str | None, city: str | None, nri_returned: bool = False,
                youngest_dependant_age: int | None = None, emi_end_age: int | None = None) -> list:
    """Cash, cover and family. Skipped answers stay unknown and are said to be unknown, never guessed."""
    if not s.answers_confirmed:
        raise Problem(409, "confirm answers first")
    p = s.person
    for f in MONEY_FIELDS:
        value = raw.get(f)
        if value is None or not str(value).strip() or UNKNOWN.match(str(value).strip()):
            if f in ("spouse_income", "child_costs"):
                continue                            # these stay 0 unless given; 0 changes nothing
            setattr(p, f, None)                     # unknown stays unknown
            continue
        try:
            m = parse_money(str(value))
        except ValueError:
            raise Problem(422, f"could not read {f}: please type a number, like 80k")
        if m.needs_confirm:
            raise Problem(422, f"{f}: {m.note}")
        setattr(p, f, m.rupees)
    if p.retirement_savings is not None and p.retirement_savings > p.savings_so_far:
        raise Problem(422, "retirement_savings is part of savings so far, so it can't be larger")
    if p.child_costs > p.monthly_spend:
        raise Problem(422, "child_costs is part of monthly spend, so it can't be larger")
    if p.emis and p.emis > p.monthly_spend:
        raise Problem(422, "your monthly spend already includes EMIs, so EMIs can't be larger than it. "
                           "Please check either number")
    if household == "single_parent" and dependants == 0:
        raise Problem(422, "a single parent has at least one dependant")
    p.dependants = dependants
    p.household, p.income_type, p.nri_returned = household, income_type, nri_returned
    p.youngest_dependant_age, p.emi_end_age = youngest_dependant_age, emi_end_age
    if city and not UNKNOWN.match(city.strip()):
        p.city_tier = calc.city_tier(city)
    items = second_look.build(p)
    s.second_look = [i.model_dump() for i in items]
    return items


def free_slots(s: Session | None = None) -> list[datetime]:
    taken = REPO.taken_slots() - {((s.booking or {}).get("slot_iso") if s else None)}
    return slots.offered(taken=taken)


def book(s: Session, slot_iso: datetime | str, mode: str, name: str, email: str) -> str:
    """Hold the slot and save the contact, consent and brief together. Returns the brief id."""
    if not s.answers_confirmed:
        raise Problem(409, "confirm answers first")
    want = datetime.fromisoformat(slot_iso) if isinstance(slot_iso, str) else slot_iso
    match = next((x for x in free_slots(s) if x == want), None)
    if match is None:
        raise Problem(409, "that slot is no longer free; pick another from /slots")
    s.booking = {"slot_iso": match.isoformat(), "mode": mode}
    b = brief_mod.draft(s)
    contact = Contact(s.session_id, name, email, "book a meeting and receive the answer", datetime.now(UTC))
    if not REPO.book(s, match.isoformat(), contact, b):
        s.booking = None
        raise Problem(409, "that slot was just taken; pick another from /slots")
    return b["brief_id"]


def email_only(s: Session, email: str) -> str:
    if not s.answers_confirmed:
        raise Problem(409, "confirm answers first")
    b = brief_mod.draft(s)
    contact = Contact(s.session_id, None, email, "receive the answer by email", datetime.now(UTC))
    REPO.book(s, None, contact, b)
    return b["brief_id"]
