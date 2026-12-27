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
    monthly_spend: str
    monthly_spend_period: Period = "month"
    monthly_saving: str
    monthly_saving_period: Period = "month"
    savings_so_far: str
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
    caveat: str


class QuestionIn(BaseModel):
    text: str = Field(min_length=2, max_length=500)
    topic_hint: str | None = None   # set when the person taps a topic chip


class AnswerPart(BaseModel):
    text: str
    cites: list[str] = []           # rule ids and calc ids


class TopicAnswerOut(BaseModel):
    session_id: str
    topic: str | None               # None = goes to the adviser
    general: AnswerPart | None
    yours: AnswerPart | None
    adviser: AnswerPart
    classifier: Literal["chip", "llm", "keyword", "adviser_rule"]


class SecondLookIn(BaseModel):
    liquid_cash: str = "0"
    emis: str = "0"
    loans_outstanding: str = "0"
    term_cover: str = "0"
    health_own: str = "0"
    health_employer: str = "0"
    dependants: int = Field(default=0, ge=0, le=10)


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


class EmailOptIn(BaseModel):
    email: EmailStr
    consent: bool


class BriefOut(BaseModel):
    brief_id: str
    session_id: str
    status: Literal["draft", "approved", "sent"]
    markdown: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
