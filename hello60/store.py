"""Storage behind one small interface. In-memory for tests and the demo; Postgres for the live link.

Personal data (name, email) lives only in the contacts record, never in traces or eval logs.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from .calc import Person


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(12)}"   # random, unguessable


@dataclass
class Session:
    session_id: str
    event_id: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    person: Person | None = None
    answers_confirmed: bool = False
    pending_confirm: list[str] = field(default_factory=list)   # fields whose numbers must be confirmed
    questions: list[dict] = field(default_factory=list)       # question text, topic, answer parts
    second_look: list[dict] = field(default_factory=list)
    booking: dict | None = None                               # slot, mode (no contact details here)
    consent_at: datetime | None = None
    discovery: list[dict] = field(default_factory=list)       # coach questions and answers, in their words


@dataclass
class Contact:
    session_id: str
    name: str | None
    email: str
    consent_purpose: str
    consent_at: datetime


class Repo(Protocol):
    def create_session(self, event_id: str) -> Session: ...
    def get(self, session_id: str) -> Session: ...
    def save(self, s: Session) -> None: ...
    def save_contact(self, c: Contact) -> None: ...
    def contact(self, session_id: str) -> Contact | None: ...
    def save_brief(self, brief: dict) -> None: ...
    def log_consent(self, session_id: str, purpose: str, action: str) -> None: ...
    def taken_slots(self) -> set[str]: ...
    def take_slot(self, slot_iso: str, session_id: str) -> bool: ...
    def briefs(self, status: str | None = None) -> list[dict]: ...
    def brief(self, brief_id: str) -> dict: ...
    def delete_person(self, session_id: str) -> None: ...
    def ping(self) -> None: ...


class MemoryRepo:
    def __init__(self) -> None:
        self._s: dict[str, Session] = {}
        self._c: dict[str, Contact] = {}
        self._b: dict[str, dict] = {}
        self.consent_log: list[dict] = []     # session id, purpose, action, time; no personal data
        self._slots: dict[str, str] = {}      # slot iso -> session id

    def ping(self) -> None:
        return None

    def log_consent(self, session_id: str, purpose: str, action: str) -> None:
        self.consent_log.append({"session_id": session_id, "purpose": purpose, "action": action,
                                 "at": datetime.now(UTC).isoformat()})

    def create_session(self, event_id: str) -> Session:
        s = Session(new_id("ses"), event_id, consent_at=datetime.now(UTC))
        self._s[s.session_id] = s
        self.log_consent(s.session_id, "see my numbers", "given")
        return s

    def get(self, session_id: str) -> Session:
        if session_id not in self._s:
            raise KeyError(session_id)
        return self._s[session_id]

    def save(self, s: Session) -> None:
        self._s[s.session_id] = s

    def save_contact(self, c: Contact) -> None:
        self._c[c.session_id] = c
        self.log_consent(c.session_id, c.consent_purpose, "given")

    def contact(self, session_id: str) -> Contact | None:
        return self._c.get(session_id)

    def save_brief(self, brief: dict) -> None:
        self._b[brief["brief_id"]] = brief

    def taken_slots(self) -> set[str]:
        return set(self._slots)

    def take_slot(self, slot_iso: str, session_id: str) -> bool:
        """False if someone else already holds the slot. A session re-booking frees its old slot."""
        if self._slots.get(slot_iso, session_id) != session_id:
            return False
        for k in [k for k, v in self._slots.items() if v == session_id]:
            self._slots.pop(k)
        self._slots[slot_iso] = session_id
        return True

    def briefs(self, status: str | None = None) -> list[dict]:
        return [b for b in self._b.values() if status is None or b["status"] == status]

    def brief(self, brief_id: str) -> dict:
        return self._b[brief_id]

    def delete_person(self, session_id: str) -> None:
        """DPDP delete: drop contact and personal answers; keep nothing that identifies the person."""
        self._c.pop(session_id, None)
        self._s.pop(session_id, None)
        for k in [k for k, v in self._slots.items() if v == session_id]:
            self._slots.pop(k)
        self.log_consent(session_id, "all", "deleted")
        for bid in [k for k, b in self._b.items() if b["session_id"] == session_id]:
            self._b.pop(bid)


def _make_repo() -> Repo:
    import os
    url = os.getenv("DATABASE_URL")
    if url:
        from .pgstore import PostgresRepo  # needs the db extra: pip install -e ".[db]"
        return PostgresRepo(url)
    return MemoryRepo()


REPO: Repo = _make_repo()
