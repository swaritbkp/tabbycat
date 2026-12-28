"""What goes in and out of one agent turn."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Origin = Literal["copy", "tool", "model", "disclosure", "person"]


class Msg(BaseModel):
    """One thing to show: a reply (say), a card, or a line shown as the person's own (a sample person's question)."""
    kind: Literal["say", "card", "me"]
    text: str | None = None
    label: str | None = None
    tone: Literal["", "quiet", "warn", "yours", "host"] = ""
    cites: list[str] = Field(default_factory=list)
    card: str | None = None
    data: dict | None = None
    origin: Origin = "copy"             # who wrote the words: agent copy, a tool, the model (checked), disclosures
    sources: list[str] = Field(default_factory=list)      # where its numbers came from
    key: str | None = Field(default=None, exclude=True)   # copy key, for the transcript
    facts: list[str] = Field(default_factory=list, exclude=True)    # shown values, for the grounding check
    template: str | None = Field(default=None, exclude=True)        # checked text the model reworded


class Chip(BaseModel):
    """A quick reply. id is the action sent back; client names a phone-only action (share, WhatsApp, copy)."""
    id: str
    label: str
    value: str | None = None
    primary: bool = False
    echo: bool = True                   # show the label as the person's message when tapped
    client: Literal["share", "samples", "whatif"] | None = None


class Input(BaseModel):
    kind: Literal["text", "age", "money", "email", "name", "none"] = "text"
    placeholder: str = "Type here"


class ContactIn(BaseModel):
    """Sent from the contact card only. Never written to the transcript, the logs or any model. Checked in the
    loop (consent ticked, a name for a booking, an email that looks right) so a slip gets a reply, not an error."""
    name: str | None = Field(default=None, max_length=80)
    email: str = Field(max_length=254)
    consent: bool = False
    followup: bool = False              # a separate, unticked box: one follow-up email from the host is fine
    phone: str | None = Field(default=None, max_length=20)   # optional; kept only with the WhatsApp box ticked
    whatsapp: bool = False              # its own unticked box: the host may WhatsApp about this meeting


class TurnIn(BaseModel):
    text: str | None = Field(default=None, max_length=500)
    action: str | None = Field(default=None, max_length=40, pattern=r"^[a-z_]+$")
    value: str | None = Field(default=None, max_length=200)
    contact: ContactIn | None = None
    turn: int | None = None             # the turn whose chip or card this came from
    turn_id: str | None = Field(default=None, max_length=64)   # client id for this turn; a repeat gets the first reply


class TurnOut(BaseModel):
    session_id: str
    turn: int
    stage: str
    messages: list[Msg]
    chips: list[Chip]
    input: Input
    progress: dict | None = None        # ring, badges, newly earned badges and whether to celebrate (progress.py)
    receipt: dict | None = None         # "how I got this": tools, formulas, rules, who wrote the words, checks
