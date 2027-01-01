"""Postgres storage behind the same Repo interface as MemoryRepo (T-05).

Used when DATABASE_URL is set. The schema in db/schema.sql is applied on start (create if not exists).
A session's state is one JSON document; contacts is the only table with personal data; deleting a session
cascades to its contact, booking and briefs. The unique slot column makes double booking impossible even
with several app servers.
"""
from __future__ import annotations

import contextlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from . import audit as audit_mod
from . import vault
from .store import Contact, Session, StaleSession, from_state, new_id, to_state

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"




def _jsonb(x: dict) -> Jsonb:
    return Jsonb(x, dumps=lambda o: json.dumps(o, default=str))


class PostgresRepo:
    def __init__(self, url: str) -> None:
        self.url = url
        self.pool = ConnectionPool(url, min_size=1, max_size=int(os.getenv("HELLO60_DB_POOL_MAX", "10")),
                                   timeout=5, kwargs={"row_factory": dict_row, "connect_timeout": 3},
                                   open=True, name="hello60")
        with self._conn() as c:                   # one server at a time applies the schema: no deadlocks at boot
            c.execute("select pg_advisory_xact_lock(hashtext('hello60:schema'))")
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
            c.execute("insert into sessions (session_id, event_id, state, version) values (%s, %s, %s, 0)",
                      (s.session_id, event_id, _jsonb(to_state(s))))
            self.log_consent(s.session_id, "see my numbers", "given", c)
        return s

    def get(self, session_id: str) -> Session:
        with self._conn() as c:
            r = c.execute("select event_id, state, version from sessions where session_id = %s",
                          (session_id,)).fetchone()
        if r is None:
            raise KeyError(session_id)
        return from_state(session_id, r["event_id"], r["state"], r["version"])

    def save(self, s: Session, conn: psycopg.Connection | None = None) -> None:
        """Compare-and-swap on the version: a save based on an old read raises StaleSession, never overwrites."""
        if conn is None:
            with self._conn() as c:
                return self.save(s, c)
        cur = conn.execute("update sessions set state = %s, version = version + 1 "
                           "where session_id = %s and version = %s",
                           (_jsonb(to_state(s)), s.session_id, s.version))
        if cur.rowcount == 0:
            exists = conn.execute("select 1 from sessions where session_id = %s", (s.session_id,)).fetchone()
            if exists:
                raise StaleSession(s.session_id)
            conn.execute("insert into sessions (session_id, event_id, state, version) values (%s, %s, %s, 1)",
                         (s.session_id, s.event_id, _jsonb(to_state(s))))
        s.version += 1

    def book(self, s: Session, slot_iso: str | None, contact: Contact, brief: dict) -> bool:
        """Slot, session, contact, consent and brief in one transaction: all of them or none."""
        before = s.version
        try:
            with self._conn() as c:
                if slot_iso is not None:
                    c.execute("insert into bookings (session_id, slot) values (%s, %s) "
                              "on conflict (session_id) do update set slot = excluded.slot", (s.session_id, slot_iso))
                self.save(s, c)
                self._contact(c, contact)
                self._brief(c, brief)
            return True
        except psycopg.errors.UniqueViolation:
            s.version = before                      # the transaction rolled back, so the save did too
            return False
        except Exception:
            s.version = before
            raise

    # contacts
    def save_contact(self, ct: Contact) -> None:
        with self._conn() as c:
            self._contact(c, ct)

    def _contact(self, c: psycopg.Connection, ct: Contact) -> None:
        c.execute("insert into contacts (session_id, name, email, consent_purpose, consent_at) "
                  "values (%s, %s, %s, %s, %s) on conflict (session_id) do update set name = excluded.name, "
                  "email = excluded.email, consent_purpose = excluded.consent_purpose, "
                  "consent_at = excluded.consent_at",
                  (ct.session_id, vault.seal(ct.name), vault.seal(ct.email), ct.consent_purpose, ct.consent_at))
        self.log_consent(ct.session_id, ct.consent_purpose, "given", c)

    def contact(self, session_id: str) -> Contact | None:
        with self._conn() as c:
            r = c.execute("select * from contacts where session_id = %s", (session_id,)).fetchone()
        if not r:
            return None
        return Contact(**{**r, "name": vault.open_(r["name"]), "email": vault.open_(r["email"]),
                          "phone": vault.open_(r.get("phone"))})

    def save_phone(self, session_id: str, phone: str) -> None:
        """Only after a contact exists, and only with its own WhatsApp consent."""
        with self._conn() as c:
            cur = c.execute("update contacts set phone = %s where session_id = %s", (vault.seal(phone), session_id))
            if cur.rowcount:
                self.log_consent(session_id, "WhatsApp about this meeting", "given", c)

    def raw_contact(self, session_id: str) -> Contact | None:
        with self._conn() as c:
            r = c.execute("select * from contacts where session_id = %s", (session_id,)).fetchone()
        return Contact(**r) if r else None

    def reseal_contacts(self) -> int:
        with self._conn() as c:
            rows = c.execute("select session_id, name, email, phone from contacts for update").fetchall()
            for r in rows:
                c.execute("update contacts set name = %s, email = %s, phone = %s where session_id = %s",
                          (vault.reseal(r["name"]), vault.reseal(r["email"]), vault.reseal(r["phone"]), r["session_id"]))
        return len(rows)

    # audit log, events, single runner for background jobs
    def audit(self, actor: str, action: str, target: str | None, detail: dict) -> None:
        with self._conn() as c:
            c.execute("select pg_advisory_xact_lock(hashtext('hello60:audit'))")     # one writer at a time
            last = c.execute("select hash from audit_log order by id desc limit 1").fetchone()
            prev = last["hash"] if last else audit_mod.GENESIS
            at = datetime.now(UTC).isoformat()
            c.execute("insert into audit_log (at, actor, action, target, detail, prev_hash, hash) "
                      "values (%s, %s, %s, %s, %s, %s, %s)",
                      (at, actor, action, target, _jsonb(detail), prev,
                       audit_mod.digest(prev, at, actor, action, target, detail)))

    def audit_rows(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("select id, at, actor, action, target, detail, prev_hash, hash from audit_log "
                             "order by id").fetchall()
        return [dict(r) for r in rows]

    @contextlib.contextmanager
    def leader(self, name: str):
        """Only one server runs a background job at a time: a session-level advisory lock on its own connection."""
        with self.pool.connection() as c:
            got = c.execute("select pg_try_advisory_lock(hashtext(%s)) as ok", (f"hello60:{name}",)).fetchone()["ok"]
            try:
                yield got
            finally:
                if got:
                    c.execute("select pg_advisory_unlock(hashtext(%s))", (f"hello60:{name}",))

    def save_event(self, ev: dict) -> None:
        with self._conn() as c:
            c.execute("insert into events (event_id, title, starts_on, city, theme) values (%s, %s, %s, %s, %s) "
                      "on conflict (event_id) do update set title = excluded.title, starts_on = excluded.starts_on, "
                      "city = excluded.city, theme = excluded.theme",
                      (ev["event_id"], ev["title"], ev.get("starts_on"), ev.get("city"), ev.get("theme")))

    def event(self, event_id: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("select event_id, title, starts_on, city, theme from events where event_id = %s",
                          (event_id,)).fetchone()
        return {**r, "starts_on": r["starts_on"].isoformat() if r["starts_on"] else None} if r else None

    def events(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("select event_id, title, starts_on, city, theme from events order by created_at desc"
                             ).fetchall()
        return [{**r, "starts_on": r["starts_on"].isoformat() if r["starts_on"] else None} for r in rows]

    # briefs
    def save_brief(self, brief: dict) -> None:
        with self._conn() as c:
            self._brief(c, brief)

    def _brief(self, c: psycopg.Connection, brief: dict) -> None:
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
    # webhook outbox: event and session id only; the payload is built when it is sent
    def webhook_enqueue(self, event: str, session_id: str) -> None:
        with self._conn() as c:
            c.execute("insert into webhook_outbox (event, session_id) values (%s, %s)", (event, session_id))

    def webhook_purge(self, session_id: str) -> None:
        with self._conn() as c:
            c.execute("delete from webhook_outbox where session_id = %s and state = 'queued'", (session_id,))

    def webhook_due(self, now: datetime, limit: int = 50) -> list[dict]:
        with self._conn() as c:
            return c.execute("select id, event, session_id, tries from webhook_outbox where state = 'queued' and "
                             "next_at <= %s order by id limit %s", (now, limit)).fetchall()

    def webhook_result(self, row_id: int, ok: bool, note: str, retry_at: datetime | None) -> None:
        state = "sent" if ok else ("queued" if retry_at else "failed")
        with self._conn() as c:
            c.execute("update webhook_outbox set tries = tries + 1, note = %s, state = %s, "
                      "next_at = coalesce(%s, next_at) where id = %s", (note[:200], state, retry_at, row_id))

    def webhook_stats(self) -> dict:
        with self._conn() as c:
            rows = c.execute("select state, count(*) as n from webhook_outbox group by state").fetchall()
            last = c.execute("select note from webhook_outbox where tries > 0 order by id desc limit 1").fetchone()
        n = {r["state"]: r["n"] for r in rows}
        return {"queued": n.get("queued", 0), "sent": n.get("sent", 0), "failed": n.get("failed", 0),
                "last": last["note"] if last else None}

    # forgets waiting for the memory service: a random person id and an answer's name, never a value
    def erase_enqueue(self, person_id: str, slot: str) -> None:
        with self._conn() as c:
            c.execute("insert into memory_erase_queue (person_id, slot) select %s, %s where not exists (select 1 from "
                      "memory_erase_queue where person_id = %s and slot = %s and state = 'queued')",
                      (person_id, slot, person_id, slot))

    def erase_due(self, now: datetime, limit: int = 50) -> list[dict]:
        with self._conn() as c:
            return c.execute("select id, person_id, slot, tries from memory_erase_queue where state = 'queued' and "
                             "next_at <= %s order by id limit %s for update skip locked", (now, limit)).fetchall()

    def erase_result(self, row_id: int, ok: bool, note: str, retry_at: datetime | None) -> None:
        state = "done" if ok else ("queued" if retry_at else "failed")
        with self._conn() as c:
            c.execute("update memory_erase_queue set tries = tries + 1, note = %s, state = %s, "
                      "next_at = coalesce(%s, next_at) where id = %s", (note[:200], state, retry_at, row_id))

    def erase_pending(self, person_id: str) -> list[str]:
        with self._conn() as c:
            rows = c.execute("select slot from memory_erase_queue where person_id = %s and state <> 'done'",
                             (person_id,)).fetchall()
        return [r["slot"] for r in rows]

    def erase_stats(self) -> dict:
        with self._conn() as c:
            rows = c.execute("select state, count(*) as n from memory_erase_queue group by state").fetchall()
        n = {r["state"]: r["n"] for r in rows}
        return {"queued": n.get("queued", 0), "done": n.get("done", 0), "failed": n.get("failed", 0)}

    def delete_person(self, session_id: str) -> None:
        with self._conn() as c:
            c.execute("delete from sessions where session_id = %s", (session_id,))   # cascades
            self.log_consent(session_id, "all", "deleted", c)

    # host funnel, retention and reminders
    def memory_people(self) -> list[tuple[str, str, str | None]]:
        """(session id, event id, memory person id or None) for every chat; for clearing a test event."""
        with self._conn() as c:
            rows = c.execute("select session_id, event_id, state->'memory'->>'pid' as pid from sessions").fetchall()
        return [(r["session_id"], r["event_id"], r["pid"]) for r in rows]

    def event_sessions(self, event_id: str, limit: int = 500) -> list[Session]:
        with self._conn() as c:
            rows = c.execute("select session_id, event_id, state, version from sessions where event_id = %s "
                             "order by created_at desc limit %s", (event_id, limit)).fetchall()
        return [from_state(r["session_id"], r["event_id"], r["state"], r["version"]) for r in rows]

    def funnel(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute(
                "select s.event_id, count(*) as started, "
                "count(*) filter (where (s.state->>'answers_confirmed')::boolean) as finished, "
                "count(*) filter (where jsonb_array_length(coalesce(s.state->'questions', '[]'::jsonb)) > 0) as asked, "
                "count(b.session_id) as booked, "
                "count(*) filter (where c.session_id is not null and b.session_id is null) as emailed, "
                "count(*) filter (where s.state->'memory'->>'pid' is not null) as remembered, "
                "count(*) filter (where (s.state->'memory'->>'loaded')::boolean) as returned "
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

    def purge_served(self, older_than: datetime) -> int:
        """Purpose served: meetings held, or email requests made, before the cut-off. Cascades like a DPDP delete."""
        with self._conn() as c:
            rows = c.execute(
                "delete from sessions s where exists (select 1 from bookings b where b.session_id = s.session_id "
                "and b.slot::timestamptz < %s) or (not exists (select 1 from bookings b where b.session_id = "
                "s.session_id) and exists (select 1 from contacts k where k.session_id = s.session_id and "
                "k.consent_at < %s)) returning session_id", (older_than, older_than)).fetchall()
            for r in rows:
                self.log_consent(r["session_id"], "all", "deleted", c)
        return len(rows)

    def bookings(self) -> list[tuple[str, str]]:
        with self._conn() as c:
            return [(r["session_id"], r["slot"]) for r in c.execute("select session_id, slot from bookings")]

    def claim_reminder(self, session_id: str, kind: str) -> bool:
        with self._conn() as c:
            r = c.execute("insert into reminders (session_id, kind) values (%s, %s) on conflict do nothing "
                          "returning session_id", (session_id, kind)).fetchone()
        return r is not None
