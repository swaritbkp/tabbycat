"""API and storage models (pydantic v2)."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

Period = Literal["month", "year"]


class FiveAnswersIn(BaseModel):
    """Raw text exactly as typed, plus the month or year switch for money answers."""
    age: int = Field(ge=18, le=70)
    monthly_spend: str = Field(max_length=40)
    monthly_spend_period: Period = "month"
    monthly_saving: str = Field(max_length=40)
    monthly_saving_period: Period = "month"
    savings_so_far: str = Field(max_length=40)
    stop_age: int = Field(ge=30, le=75)
    # One tap: "How much of your savings is in mutual funds or shares?" Skipped = 100 minus age (30% to 70%).
    equity_chip: Literal["hardly_any", "about_a_quarter", "about_half", "most"] | None = None

    @field_validator("stop_age")
    @classmethod
    def _stop_after_age(cls, v, info):
        age = info.data.get("age")
        if age is not None and v <= age:
            raise ValueError("stop age must be after current age")
        return v


class ReadBack(BaseModel):
    field: str
    rupees_monthly: int | None = None
    rupees: int | None = None
    text: str
    needs_confirm: bool


class AnswersOut(BaseModel):
    session_id: str
    read_back: list[ReadBack]
    all_clear: bool


class Range(BaseModel):
    calc_id: str
    low: float
    mid: float
    high: float


class SixtyOut(BaseModel):
    session_id: str
    sixty_a: Range
    sixty_b: Range
    freedom_earliest: int | None
    freedom_latest: int | None
    freedom_mid: int | None
    # Same, if saving rises 10% a year (the step-up switch on the result screen)
    freedom_step_up_earliest: int | None = None
    freedom_step_up_latest: int | None = None
    freedom_step_up_mid: int | None = None
    age: int | None = None
    stop_age: int | None = None
    gap_today: float | None = None              # gap at the person's own stop age, today's rupees (calc id GAP)
    extra_monthly: float | None = None          # extra saving a month that closes it
    hand_off: bool = False                      # the gap is too big to answer with "save more": hand off kindly
    sixty_after_tax: Range | None = None        # DRAFT: only when HELLO60_AFTER_TAX=1 (rules not yet verified)
    caveat: str


class QuestionIn(BaseModel):
    text: str = Field(min_length=2, max_length=500)
    topic_hint: str | None = Field(default=None, max_length=40)   # set when the person taps a topic chip


class AnswerPart(BaseModel):
    text: str
    cites: list[str] = []           # rule ids and calc ids


class TopicAnswerOut(BaseModel):
    session_id: str
    topic: str | None               # None = goes to the adviser
    general: AnswerPart | None
    yours: AnswerPart | None
    adviser: AnswerPart
    classifier: Literal["chip", "rule", "llm", "keyword", "adviser_rule"]
    reworded: bool = False                                  # the "for you" part was reworded by the model
    template: str | None = Field(default=None, exclude=True)   # the checked text it was reworded from


class SecondLookIn(BaseModel):
    # Every field is optional. Left out, empty, or "skip" / "no idea" / "don't know" means unknown, and an
    # unknown is said as unknown: nothing is assumed. "0", "none" or "nothing" means zero.
    liquid_cash: str | None = Field(default=None, max_length=40)
    emis: str | None = Field(default=None, max_length=40)                  # part of monthly spend
    loans_outstanding: str | None = Field(default=None, max_length=40)
    term_cover: str | None = Field(default=None, max_length=40)
    health_own: str | None = Field(default=None, max_length=40)
    health_employer: str | None = Field(default=None, max_length=40)
    dependants: int | None = Field(default=None, ge=0, le=10)
    monthly_income: str | None = Field(default=None, max_length=40)        # take-home pay; 0 = none right now
    household: Literal["single", "dual_income", "sole_earner", "single_parent"] | None = None
    income_type: Literal["salaried", "variable", "self_employed"] | None = None
    city: str | None = Field(default=None, max_length=40)
    youngest_dependant_age: int | None = Field(default=None, ge=0, le=40)
    spouse_income: str | None = Field(default=None, max_length=40)
    retirement_savings: str | None = Field(default=None, max_length=40)    # EPF, PPF, NPS within savings so far
    child_costs: str | None = Field(default=None, max_length=40)
    emi_end_age: int | None = Field(default=None, ge=18, le=90)
    nri_returned: bool = False


class LookItem(BaseModel):
    list: Literal["keep", "review", "ask"]
    text: str
    cites: list[str]


class SecondLookOut(BaseModel):
    session_id: str
    items: list[LookItem]


class Mode(str, Enum):
    call = "call"
    video = "video"
    in_person = "in_person"


class BookingIn(BaseModel):
    slot_iso: datetime
    mode: Mode = Mode.call
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    consent: bool

    @field_validator("consent")
    @classmethod
    def _must_consent(cls, v):
        if not v:
            raise ValueError("consent is required to book")
        return v


class DiscoveryIn(BaseModel):
    question_id: str = Field(max_length=40)
    answer: str | None = Field(default=None, max_length=400)
    skip: bool = False


class NextQuestionOut(BaseModel):
    done: bool
    turn: int
    max_turns: int
    reflect: str
    question_id: str | None = None
    area: str | None = None
    kind: str | None = None
    text: str | None = None
    skippable: bool = True
    because: str | None = None            # the theme they raised that this question follows up


class ApproveIn(BaseModel):
    answer_text: str | None = Field(default=None, max_length=2000)
    send_anyway: bool = False          # host saw the warnings and still wants to send


class EmailOptIn(BaseModel):
    email: EmailStr
    consent: bool


class BriefOut(BaseModel):
    brief_id: str
    session_id: str
    status: Literal["draft", "approved", "sent"]
    markdown: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WhatIfIn(BaseModel):
    """The what-if levers. Bounded so a crafted request can't make the calculators run long."""
    extra: int = Field(default=0, ge=0, le=10_00_000)          # extra a month, rupees
    step_up: float = Field(default=0.0, ge=0.0, le=0.15)       # yearly rise in monthly saving
    stop_age: int | None = Field(default=None, ge=18, le=75)
    delay: int = Field(default=0, ge=0, le=10)                 # years before the change starts
