"""Postgres storage behind the same Repo interface as MemoryRepo (T-05).

Used when DATABASE_URL is set. The schema in db/schema.sql is applied on start (create if not exists).
A session's state is one JSON document; contacts is the only table with personal data; deleting a session
cascades to its contact, booking and briefs. The unique slot column makes double booking impossible even
with several app servers.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .calc import Person
from .store import Contact, Session, new_id

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def to_state(s: Session) -> dict:
    d = asdict(s)
    for k in ("created_at", "consent_at"):
        d[k] = d[k].isoformat() if d[k] else None
    d.pop("session_id")
    d.pop("event_id")
    return d


def from_state(session_id: str, event_id: str, d: dict) -> Session:
    d = dict(d)
    for k in ("created_at", "consent_at"):
        d[k] = datetime.fromisoformat(d[k]) if d.get(k) else None
    d["person"] = Person(**d["person"]) if d.get("person") else None
    return Session(session_id=session_id, event_id=event_id, **d)


def _jsonb(x: dict) -> Jsonb:
    return Jsonb(x, dumps=lambda o: json.dumps(o, default=str))


class PostgresRepo:
    def __init__(self, url: str) -> None:
        self.url = url
        self.pool = ConnectionPool(url, min_size=1, max_size=int(os.getenv("HELLO60_DB_POOL_MAX", "10")),
                                   timeout=5, kwargs={"row_factory": dict_row, "connect_timeout": 3},
                                   open=True, name="hello60")
        with self._conn() as c:
            c.execute(SCHEMA.read_text())

    def _conn(self):
        """A pooled connection; the block commits on success and rolls back on error."""
        return self.pool.connection()

    def ping(self) -> None:
        with self.pool.connection(timeout=2) as c:
            c.execute("select 1")

    # consent
    def log_consent(self, session_id: str, purpose: str, action: str, conn: psycopg.Connection | None = None) -> None:
        sql = "insert into consent_log (session_id, purpose, action) values (%s, %s, %s)"
        if conn is not None:
            conn.execute(sql, (session_id, purpose, action))
            return
        with self._conn() as c:
            c.execute(sql, (session_id, purpose, action))

    @property
    def consent_log(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("select session_id, purpose, action, at from consent_log order by id").fetchall()
        return [{**r, "at": r["at"].isoformat()} for r in rows]

    # sessions
    def create_session(self, event_id: str) -> Session:
        s = Session(new_id("ses"), event_id, consent_at=datetime.now(UTC))
        with self._conn() as c:
            c.execute("insert into sessions (session_id, event_id, state) values (%s, %s, %s)",
                      (s.session_id, event_id, _jsonb(to_state(s))))
            self.log_consent(s.session_id, "see my numbers", "given", c)
        return s

    def get(self, session_id: str) -> Session:
        with self._conn() as c:
            r = c.execute("select event_id, state from sessions where session_id = %s", (session_id,)).fetchone()
        if r is None:
            raise KeyError(session_id)
        return from_state(session_id, r["event_id"], r["state"])

    def save(self, s: Session) -> None:
        with self._conn() as c:
            c.execute("insert into sessions (session_id, event_id, state) values (%s, %s, %s) "
                      "on conflict (session_id) do update set state = excluded.state",
                      (s.session_id, s.event_id, _jsonb(to_state(s))))

    # contacts
    def save_contact(self, ct: Contact) -> None:
        with self._conn() as c:
            c.execute("insert into contacts (session_id, name, email, consent_purpose, consent_at) "
                      "values (%s, %s, %s, %s, %s) on conflict (session_id) do update set name = excluded.name, "
                      "email = excluded.email, consent_purpose = excluded.consent_purpose, "
                      "consent_at = excluded.consent_at",
                      (ct.session_id, ct.name, ct.email, ct.consent_purpose, ct.consent_at))
            self.log_consent(ct.session_id, ct.consent_purpose, "given", c)

    def contact(self, session_id: str) -> Contact | None:
        with self._conn() as c:
            r = c.execute("select * from contacts where session_id = %s", (session_id,)).fetchone()
        return Contact(**r) if r else None

    # briefs
    def save_brief(self, brief: dict) -> None:
        with self._conn() as c:
            c.execute("insert into briefs (brief_id, session_id, status, doc) values (%s, %s, %s, %s) "
                      "on conflict (brief_id) do update set status = excluded.status, doc = excluded.doc, "
                      "updated_at = now()",
                      (brief["brief_id"], brief["session_id"], brief["status"], _jsonb(brief)))

    def briefs(self, status: str | None = None) -> list[dict]:
        with self._conn() as c:
            if status is None:
                rows = c.execute("select doc from briefs order by updated_at desc").fetchall()
            else:
                rows = c.execute("select doc from briefs where status = %s order by updated_at desc",
                                 (status,)).fetchall()
        return [r["doc"] for r in rows]

    def brief(self, brief_id: str) -> dict:
        with self._conn() as c:
            r = c.execute("select doc from briefs where brief_id = %s", (brief_id,)).fetchone()
        if r is None:
            raise KeyError(brief_id)
        return r["doc"]

    # slots
    def taken_slots(self) -> set[str]:
        with self._conn() as c:
            return {r["slot"] for r in c.execute("select slot from bookings").fetchall()}

    def take_slot(self, slot_iso: str, session_id: str) -> bool:
        try:
            with self._conn() as c:
                c.execute("insert into bookings (session_id, slot) values (%s, %s) "
                          "on conflict (session_id) do update set slot = excluded.slot", (session_id, slot_iso))
            return True
        except psycopg.errors.UniqueViolation:
            return False

    # DPDP delete
    def delete_person(self, session_id: str) -> None:
        with self._conn() as c:
            c.execute("delete from sessions where session_id = %s", (session_id,))   # cascades
            self.log_consent(session_id, "all", "deleted", c)

    # host funnel, retention and reminders
    def funnel(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute(
                "select s.event_id, count(*) as started, "
                "count(*) filter (where (s.state->>'answers_confirmed')::boolean) as finished, "
                "count(*) filter (where jsonb_array_length(coalesce(s.state->'questions', '[]'::jsonb)) > 0) as asked, "
                "count(b.session_id) as booked, "
                "count(*) filter (where c.session_id is not null and b.session_id is null) as emailed "
                "from sessions s left join bookings b using (session_id) left join contacts c using (session_id) "
                "group by s.event_id order by started desc").fetchall()
        return [dict(r) for r in rows]

    def purge_unbooked(self, older_than: datetime) -> int:
        with self._conn() as c:
            cur = c.execute(
                "delete from sessions s where s.created_at < %s "
                "and not exists (select 1 from contacts c where c.session_id = s.session_id) "
                "and not exists (select 1 from bookings b where b.session_id = s.session_id)", (older_than,))
            return cur.rowcount

    def bookings(self) -> list[tuple[str, str]]:
        with self._conn() as c:
            return [(r["session_id"], r["slot"]) for r in c.execute("select session_id, slot from bookings")]

    def claim_reminder(self, session_id: str, kind: str) -> bool:
        with self._conn() as c:
            r = c.execute("insert into reminders (session_id, kind) values (%s, %s) on conflict do nothing "
                          "returning session_id", (session_id, kind)).fetchone()
        return r is not None
