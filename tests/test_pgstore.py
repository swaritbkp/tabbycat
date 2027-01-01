"""Postgres-only checks (T-05). Skipped unless DATABASE_URL is set; CI runs them against a real Postgres."""
import os
from datetime import UTC, datetime

import pytest

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="needs DATABASE_URL")


def _repo():
    from hello60.pgstore import PostgresRepo
    return PostgresRepo(os.environ["DATABASE_URL"])


def test_round_trip_keeps_answers():
    from hello60.calc import Person
    r = _repo()
    s = r.create_session("evt_1")
    s.person = Person(age=31, monthly_spend=60000, monthly_saving=25000, savings_so_far=800000, equity_share=0.6)
    s.questions.append({"text": "q", "topic": "sip"})
    s.answers_confirmed = True
    r.save(s)
    back = r.get(s.session_id)
    assert back.person == s.person and back.questions == s.questions and back.answers_confirmed
    assert back.consent_at == s.consent_at


def test_delete_cascades_and_log_has_no_personal_data():
    from hello60.store import Contact
    r = _repo()
    s = r.create_session("evt_1")
    r.save_contact(Contact(s.session_id, "Asha", "asha@example.com", "receive the answer by email",
                           datetime.now(UTC)))
    r.save_brief({"brief_id": "brf_t1", "session_id": s.session_id, "status": "draft", "markdown": "x"})
    assert r.take_slot("2027-01-05T11:00:00+05:30", s.session_id)
    r.delete_person(s.session_id)
    with pytest.raises(KeyError):
        r.get(s.session_id)
    assert r.contact(s.session_id) is None and "2027-01-05T11:00:00+05:30" not in r.taken_slots()
    with pytest.raises(KeyError):
        r.brief("brf_t1")
    log = [e for e in r.consent_log if e["session_id"] == s.session_id]
    assert log[-1]["action"] == "deleted" and "asha" not in str(log).lower()


def test_two_servers_cannot_double_book():
    a, b = _repo(), _repo()              # two app servers on one database
    s1, s2 = a.create_session("e"), b.create_session("e")
    slot = "2027-01-06T15:00:00+05:30"
    assert a.take_slot(slot, s1.session_id)
    assert not b.take_slot(slot, s2.session_id)
    assert a.take_slot("2027-01-06T15:20:00+05:30", s1.session_id)   # re-booking frees the old slot
    assert b.take_slot(slot, s2.session_id)


def test_only_contacts_holds_email_columns():
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        rows = c.execute("select table_name from information_schema.columns "
                         "where column_name in ('email','name') and table_schema = 'public'").fetchall()
    assert {r[0] for r in rows} == {"contacts"}


def test_memory_people_lists_each_chat_with_its_event_and_memory_id():
    r = _repo()
    s = r.create_session("heldout-pg-test")
    s.memory["pid"] = "p_test_only"
    r.save(s)
    rows = {(ev, pid) for sid, ev, pid in r.memory_people() if sid == s.session_id}
    assert rows == {("heldout-pg-test", "p_test_only")}
    r.delete_person(s.session_id)
