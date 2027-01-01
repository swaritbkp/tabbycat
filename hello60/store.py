"""Storage behind one small interface. In-memory for tests and the demo; Postgres for the live link.

Personal data (name, email) lives only in the contacts record, never in traces or eval logs.
"""
from __future__ import annotations

import contextlib
import copy
import secrets
import threading
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from typing import Protocol

from . import audit as audit_mod
from . import vault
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
    lang: str = "en"                                          # "hinglish" once they type Hindi in Latin script
    cues: list[str] = field(default_factory=list)             # themes they raised in their own words, in order
    quotes: dict[str, str] = field(default_factory=dict)      # cue -> the short phrase they used for it
    # The conversation, run by the agent on the server (hello60/agent). No names or emails ever go in here.
    stage: str = "intro"                                      # see agent/state.py for stages and transitions
    draft: dict = field(default_factory=dict)                 # intake answers as read, before the read-back
    mc: dict = field(default_factory=dict)                    # money check progress: {"at": i, "answers": {}}
    book: dict = field(default_factory=dict)                  # slot and mode while booking (no contact details)
    pending_q: list[str] = field(default_factory=list)        # questions asked before Sixty, answered after it
    sample: dict | None = None                                # made-up persona name and question, demo only
    turn_seq: int = 0                                         # last turn number; chips carry the turn they belong to
    seen: dict = field(default_factory=dict)                  # client turn id -> reply, last few, for double taps
    transcript: list[dict] = field(default_factory=list)      # redacted turns: what was said, tools, policy, timing
    deep: dict = field(default_factory=dict)                  # deeper look: risk answers and result, holdings
    badges: list[str] = field(default_factory=list)           # badges already shown (progress.py)
    plans: dict = field(default_factory=dict)                 # what-if tried, goals, promise, letter (no contact data)
    memory: dict = field(default_factory=dict)                # Omega Memory: random person id, answers kept (memory.py)
    version: int = 0                                          # optimistic lock; bumped by every save


class StaleSession(Exception):
    """Someone else saved this session since it was read (a double tap or a second tab). Read it again."""


TRANSCRIPT_MAX = 300


def to_state(s: Session) -> dict:
    """The JSON document stored for a session (everything but its keys and version)."""
    d = asdict(s)
    for k in ("created_at", "consent_at"):
        d[k] = d[k].isoformat() if d[k] else None
    for k in ("session_id", "event_id", "version"):
        d.pop(k)
    return d


def from_state(session_id: str, event_id: str, d: dict, version: int = 0) -> Session:
    d = {k: v for k, v in d.items() if k in Session.__dataclass_fields__}
    for k in ("created_at", "consent_at"):
        d[k] = datetime.fromisoformat(d[k]) if d.get(k) else None
    if d.get("created_at") is None:
        d.pop("created_at", None)
    d["person"] = Person(**d["person"]) if d.get("person") else None
    d.pop("version", None)
    return Session(session_id=session_id, event_id=event_id, version=version, **d)


@dataclass
class Contact:
    session_id: str
    name: str | None
    email: str
    consent_purpose: str
    consent_at: datetime
    phone: str | None = None            # Indian mobile, 10 digits; only with its own WhatsApp consent


class Repo(Protocol):
    def create_session(self, event_id: str) -> Session: ...
    def get(self, session_id: str) -> Session: ...
    def save(self, s: Session) -> None: ...
    def save_contact(self, c: Contact) -> None: ...
    def contact(self, session_id: str) -> Contact | None: ...
    def raw_contact(self, session_id: str) -> Contact | None: ...
    def save_phone(self, session_id: str, phone: str) -> None: ...
    def save_brief(self, brief: dict) -> None: ...
    def log_consent(self, session_id: str, purpose: str, action: str) -> None: ...
    def taken_slots(self) -> set[str]: ...
    def take_slot(self, slot_iso: str, session_id: str) -> bool: ...
    def briefs(self, status: str | None = None) -> list[dict]: ...
    def brief(self, brief_id: str) -> dict: ...
    def delete_person(self, session_id: str) -> None: ...
    def ping(self) -> None: ...
    def funnel(self) -> list[dict]: ...
    def event_sessions(self, event_id: str, limit: int = 500) -> list[Session]: ...
    def memory_people(self) -> list[tuple[str, str, str | None]]: ...
    def audit(self, actor: str, action: str, target: str | None, detail: dict) -> None: ...
    def audit_rows(self) -> list[dict]: ...
    def leader(self, name: str): ...
    def save_event(self, ev: dict) -> None: ...
    def event(self, event_id: str) -> dict | None: ...
    def events(self) -> list[dict]: ...
    def reseal_contacts(self) -> int: ...
    def purge_unbooked(self, older_than: datetime) -> int: ...
    def bookings(self) -> list[tuple[str, str]]: ...
    def claim_reminder(self, session_id: str, kind: str) -> bool: ...
    def book(self, s: Session, slot_iso: str | None, contact: Contact, brief: dict) -> bool: ...
    def purge_served(self, older_than: datetime) -> int: ...
    def webhook_enqueue(self, event: str, session_id: str) -> None: ...
    def webhook_purge(self, session_id: str) -> None: ...
    def webhook_due(self, now: datetime, limit: int = 50) -> list[dict]: ...
    def webhook_result(self, row_id: int, ok: bool, note: str, retry_at: datetime | None) -> None: ...
    def webhook_stats(self) -> dict: ...
    def erase_enqueue(self, person_id: str, slot: str) -> None: ...
    def erase_due(self, now: datetime, limit: int = 50) -> list[dict]: ...
    def erase_result(self, row_id: int, ok: bool, note: str, retry_at: datetime | None) -> None: ...
    def erase_pending(self, person_id: str) -> list[str]: ...
    def erase_stats(self) -> dict: ...


class MemoryRepo:
    """Keeps each session as its stored JSON and a version, exactly like Postgres, so tests catch a field that
    can't be stored and a save that would overwrite someone else's."""

    def __init__(self) -> None:
        self._s: dict[str, tuple[str, dict, int]] = {}     # session id -> (event id, state, version)
        self._lock = threading.Lock()
        self._c: dict[str, Contact] = {}
        self._b: dict[str, dict] = {}
        self.consent_log: list[dict] = []     # session id, purpose, action, time; no personal data
        self._hooks: list[dict] = []          # webhook outbox: event, session id and delivery state only
        self._erase: list[dict] = []          # forgets waiting for the memory service: person id and slot name only
        self._slots: dict[str, str] = {}      # slot iso -> session id
        self._reminders: set[tuple[str, str]] = set()
        self._audit: list[dict] = []
        self._leaders: dict[str, threading.Lock] = {}
        self._events: dict[str, dict] = {}

    def ping(self) -> None:
        return None

    def memory_people(self) -> list[tuple[str, str, str | None]]:
        """(session id, event id, memory person id or None) for every chat; for clearing a test event."""
        with self._lock:
            return [(sid, ev, (st.get("memory") or {}).get("pid")) for sid, (ev, st, _) in self._s.items()]

    def log_consent(self, session_id: str, purpose: str, action: str) -> None:
        self.consent_log.append({"session_id": session_id, "purpose": purpose, "action": action,
                                 "at": datetime.now(UTC).isoformat()})

    def create_session(self, event_id: str) -> Session:
        s = Session(new_id("ses"), event_id, consent_at=datetime.now(UTC))
        self._s[s.session_id] = (event_id, to_state(s), 0)
        self.log_consent(s.session_id, "see my numbers", "given")
        return s

    def get(self, session_id: str) -> Session:
        if session_id not in self._s:
            raise KeyError(session_id)
        event_id, state, version = self._s[session_id]
        return from_state(session_id, event_id, copy.deepcopy(state), version)

    def save(self, s: Session) -> None:
        with self._lock:
            have = self._s.get(s.session_id)
            if have is not None and have[2] != s.version:
                raise StaleSession(s.session_id)
            s.version += 1
            self._s[s.session_id] = (s.event_id, copy.deepcopy(to_state(s)), s.version)

    def book(self, s: Session, slot_iso: str | None, contact: Contact, brief: dict) -> bool:
        """Slot, session, contact and brief together, or nothing (False if the slot was just taken)."""
        with self._lock:
            have = self._s.get(s.session_id)
            if have is not None and have[2] != s.version:
                raise StaleSession(s.session_id)
            if slot_iso is not None and self._slots.get(slot_iso, s.session_id) != s.session_id:
                return False
        if slot_iso is not None:
            self.take_slot(slot_iso, s.session_id)
        self.save(s)
        self.save_contact(contact)
        self.save_brief(brief)
        return True

    def save_contact(self, c: Contact) -> None:
        self._c[c.session_id] = replace(c, name=vault.seal(c.name), email=vault.seal(c.email))   # as stored in Postgres
        self.log_consent(c.session_id, c.consent_purpose, "given")

    def contact(self, session_id: str) -> Contact | None:
        c = self._c.get(session_id)
        return replace(c, name=vault.open_(c.name), email=vault.open_(c.email), phone=vault.open_(c.phone)) if c else None

    def save_phone(self, session_id: str, phone: str) -> None:
        """Only after a contact exists, and only with its own WhatsApp consent."""
        c = self._c.get(session_id)
        if c is not None:
            self._c[session_id] = replace(c, phone=vault.seal(phone))
            self.log_consent(session_id, "WhatsApp about this meeting", "given")

    def raw_contact(self, session_id: str) -> Contact | None:
        """As stored, for tests: sealed when encryption is on."""
        return self._c.get(session_id)

    def reseal_contacts(self) -> int:
        for k, c in list(self._c.items()):
            self._c[k] = replace(c, name=vault.reseal(c.name), email=vault.reseal(c.email), phone=vault.reseal(c.phone))
        return len(self._c)

    # audit log, events, single runner for background jobs
    def audit(self, actor: str, action: str, target: str | None, detail: dict) -> None:
        with self._lock:
            prev = self._audit[-1]["hash"] if self._audit else audit_mod.GENESIS
            at = datetime.now(UTC).isoformat()
            self._audit.append({"id": len(self._audit) + 1, "at": at, "actor": actor, "action": action,
                                "target": target, "detail": detail, "prev_hash": prev,
                                "hash": audit_mod.digest(prev, at, actor, action, target, detail)})

    def audit_rows(self) -> list[dict]:
        return [dict(r) for r in self._audit]

    @contextlib.contextmanager
    def leader(self, name: str):
        lock = self._leaders.setdefault(name, threading.Lock())
        got = lock.acquire(blocking=False)
        try:
            yield got
        finally:
            if got:
                lock.release()

    def save_event(self, ev: dict) -> None:
        self._events[ev["event_id"]] = dict(ev)

    def event(self, event_id: str) -> dict | None:
        e = self._events.get(event_id)
        return dict(e) if e else None

    def events(self) -> list[dict]:
        return [dict(e) for e in self._events.values()]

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


    # host funnel, retention and reminders
    def event_sessions(self, event_id: str, limit: int = 500) -> list[Session]:
        """The latest sessions of one event, newest first, for the room pulse and the question wall."""
        out = [self.get(k) for k, (ev, _, _) in list(self._s.items()) if ev == event_id]
        return sorted(out, key=lambda s: s.created_at, reverse=True)[:limit]

    def funnel(self) -> list[dict]:
        out: dict[str, dict] = {}
        for sid in list(self._s):
            s = self.get(sid)
            row = out.setdefault(s.event_id, {"event_id": s.event_id, "started": 0, "finished": 0, "asked": 0,
                                              "booked": 0, "emailed": 0, "remembered": 0, "returned": 0})
            row["started"] += 1
            row["finished"] += s.answers_confirmed
            row["asked"] += bool(s.questions)
            row["booked"] += s.session_id in self._slots.values()
            row["emailed"] += s.session_id in self._c and s.session_id not in self._slots.values()
            row["remembered"] += bool((s.memory or {}).get("pid"))
            row["returned"] += bool((s.memory or {}).get("loaded"))
        return sorted(out.values(), key=lambda r: -r["started"])

    def purge_unbooked(self, older_than: datetime) -> int:
        """Drop sessions with no booking and no contact, older than the cut-off."""
        old = [k for k in list(self._s) if self.get(k).created_at < older_than and k not in self._c
               and k not in self._slots.values()]
        for k in old:
            self._s.pop(k)
            for bid in [b for b, v in self._b.items() if v["session_id"] == k]:
                self._b.pop(bid)
        return len(old)

    # webhook outbox: event and session id only; the payload is built when it is sent
    def webhook_enqueue(self, event: str, session_id: str) -> None:
        with self._lock:
            self._hooks.append({"id": len(self._hooks) + 1, "event": event, "session_id": session_id, "tries": 0,
                                "next_at": datetime.now(UTC), "state": "queued", "note": ""})

    def webhook_purge(self, session_id: str) -> None:
        with self._lock:
            self._hooks = [h for h in self._hooks if not (h["session_id"] == session_id and h["state"] == "queued")]

    def webhook_due(self, now: datetime, limit: int = 50) -> list[dict]:
        return [dict(h) for h in self._hooks if h["state"] == "queued" and h["next_at"] <= now][:limit]

    def webhook_result(self, row_id: int, ok: bool, note: str, retry_at: datetime | None) -> None:
        with self._lock:
            for h in self._hooks:
                if h["id"] == row_id:
                    h["tries"] += 1
                    h["note"] = note
                    h["state"] = "sent" if ok else ("queued" if retry_at else "failed")
                    h["next_at"] = retry_at or h["next_at"]

    def webhook_stats(self) -> dict:
        c = Counter(h["state"] for h in self._hooks)
        last = self._hooks[-1]["note"] if self._hooks else None
        return {"queued": c.get("queued", 0), "sent": c.get("sent", 0), "failed": c.get("failed", 0), "last": last}

    # forgets waiting for the memory service: a random person id and an answer's name, never a value
    def erase_enqueue(self, person_id: str, slot: str) -> None:
        with self._lock:
            if not any(e["person_id"] == person_id and e["slot"] == slot and e["state"] == "queued" for e in self._erase):
                self._erase.append({"id": len(self._erase) + 1, "person_id": person_id, "slot": slot, "tries": 0,
                                    "next_at": datetime.now(UTC), "state": "queued", "note": ""})

    def erase_due(self, now: datetime, limit: int = 50) -> list[dict]:
        return [dict(e) for e in self._erase if e["state"] == "queued" and e["next_at"] <= now][:limit]

    def erase_result(self, row_id: int, ok: bool, note: str, retry_at: datetime | None) -> None:
        with self._lock:
            for e in self._erase:
                if e["id"] == row_id:
                    e["tries"] += 1
                    e["note"] = note
                    e["state"] = "done" if ok else ("queued" if retry_at else "failed")
                    e["next_at"] = retry_at or e["next_at"]

    def erase_pending(self, person_id: str) -> list[str]:
        return [e["slot"] for e in self._erase if e["person_id"] == person_id and e["state"] != "done"]

    def erase_stats(self) -> dict:
        c = Counter(e["state"] for e in self._erase)
        return {"queued": c.get("queued", 0), "done": c.get("done", 0), "failed": c.get("failed", 0)}

    def purge_served(self, older_than: datetime) -> int:
        """Purpose served: meetings held, or email requests made, before the cut-off. Delete them like a DPDP delete."""
        old = [sid for slot, sid in self._slots.items() if datetime.fromisoformat(slot) < older_than]
        old += [sid for sid, c in self._c.items() if sid not in self._slots.values() and c.consent_at < older_than]
        for sid in set(old):
            self.delete_person(sid)
        return len(set(old))

    def bookings(self) -> list[tuple[str, str]]:
        return [(sid, slot) for slot, sid in self._slots.items()]

    def claim_reminder(self, session_id: str, kind: str) -> bool:
        """True once per session and kind, so a reminder is never sent twice."""
        if (session_id, kind) in self._reminders:
            return False
        self._reminders.add((session_id, kind))
        return True


def _make_repo() -> Repo:
    import os
    url = os.getenv("DATABASE_URL")
    if url:
        from .pgstore import PostgresRepo  # needs the db extra: pip install -e ".[db]"
        return PostgresRepo(url)
    return MemoryRepo()


REPO: Repo = _make_repo()
