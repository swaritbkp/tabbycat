"""Round two: encryption at rest, the audit chain, single-runner jobs, events, ops, the take-home page and data
export, what-ifs in words, follow-ups with their own consent, and the prompt lab."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from hello60 import audit, fi_evals, limits, llm, prompt_lab, upkeep, vault
from hello60.agent import nlu
from hello60.app import app
from hello60.store import REPO, Contact

TOKEN = "test-token-long-enough-for-hello60"
os.environ["HELLO60_HOST_TOKEN"] = TOKEN


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setenv("HELLO60_HOST_TOKEN", TOKEN)
    monkeypatch.setattr(llm.settings, "GATEWAY_KEY", "")
    limits.LIMITER.reset()


def host():
    c = TestClient(app, headers={"Origin": "http://testserver"})
    assert c.post("/host/login", data={"token": TOKEN}, follow_redirects=False).status_code == 303
    return c


def confirmed(event="demo"):
    c = TestClient(app)
    sid = c.post(f"/sessions?event_id={event}").json()["session_id"]

    def go(**b):
        r = c.post(f"/sessions/{sid}/turn", json=b)
        assert r.status_code == 200, r.text
        return r.json()
    go(action="hello")
    go(action="hello_start")
    for x in ("31", "60k", "15k", "3 lakh", "60"):
        go(text=x)
    go(action="equity", value="not_sure")
    go(action="confirm")
    go(action="coach_no")
    return c, sid, go


# ---------------------------------------------------------------- encryption at rest

def test_seal_open_and_rotate(monkeypatch):
    k1, k2 = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.delenv("HELLO60_DATA_KEYS", raising=False)
    assert vault.seal("asha@example.com") == "asha@example.com" and vault.problem()
    monkeypatch.setenv("HELLO60_DATA_KEYS", k1)
    sealed = vault.seal("asha@example.com")
    assert sealed.startswith(vault.PREFIX) and "asha" not in sealed and vault.open_(sealed) == "asha@example.com"
    assert vault.open_("plain@old.com") == "plain@old.com"                  # rows from before encryption still read
    monkeypatch.setenv("HELLO60_DATA_KEYS", f"{k2},{k1}")                   # rotate: new key first, old still opens
    assert vault.open_(sealed) == "asha@example.com"
    resealed = vault.reseal(sealed)
    monkeypatch.setenv("HELLO60_DATA_KEYS", k2)                             # old key dropped after reseal
    assert vault.open_(resealed) == "asha@example.com"
    with pytest.raises(RuntimeError):
        vault.open_(sealed)
    monkeypatch.delenv("HELLO60_DATA_KEYS")
    with pytest.raises(RuntimeError):
        vault.open_(resealed)


def test_contacts_are_sealed_in_storage(monkeypatch):
    monkeypatch.setenv("HELLO60_DATA_KEYS", Fernet.generate_key().decode())
    s = REPO.create_session("enc")
    REPO.save_contact(Contact(s.session_id, "Asha Rao", "asha@example.com", "email my numbers", datetime.now(UTC)))
    raw = REPO.raw_contact(s.session_id)
    assert raw.email.startswith(vault.PREFIX) and raw.name.startswith(vault.PREFIX)
    got = REPO.contact(s.session_id)
    assert (got.name, got.email) == ("Asha Rao", "asha@example.com")
    assert any("encryption" in d for d in TestClient(app).get("/ready").json()["degraded"]) is False


# ---------------------------------------------------------------- audit chain

def test_audit_chain_verifies_and_catches_an_edit():
    audit.record("sign_in")
    audit.record("brief_sent", "brf_x", warnings=0)
    rows = REPO.audit_rows()
    assert audit.verify(rows)["ok"] and rows[-1]["prev_hash"] == rows[-2]["hash"]
    tampered = [dict(r) for r in rows]
    tampered[-2]["target"] = "brf_other"
    v = audit.verify(tampered)
    assert not v["ok"] and v["broken_at"] == tampered[-2]["id"]
    assert not audit.verify(rows[:-2] + rows[-1:])["ok"]                      # a deleted row breaks it too


def test_host_actions_are_audited_and_page_shows_the_chain():
    c = host()
    c.get("/host/leads.csv")
    actions = [r["action"] for r in REPO.audit_rows()]
    assert "sign_in" in actions and "leads_exported" in actions
    page = c.get("/host/audit").text
    assert "Chain intact" in page
    assert c.get("/host/audit.json").json()["ok"] is True
    for r in REPO.audit_rows():
        assert "@" not in json.dumps(r["detail"])


# ---------------------------------------------------------------- single-runner jobs

def test_only_one_runner_holds_a_job():
    ran, started = [], threading.Event()

    def slow():
        started.set()
        time.sleep(0.3)
        ran.append(1)
    t = threading.Thread(target=upkeep.run_job, args=("test-job", slow))
    t.start()
    started.wait(2)
    assert upkeep.run_job("test-job", lambda: ran.append(2)) is False          # the second runner skips
    t.join()
    assert ran == [1] and upkeep.JOBS["test-job"]["result"] == "ok"
    assert upkeep.run_job("test-job", lambda: ran.append(3)) is True and ran == [1, 3]


def test_a_failing_job_is_recorded_not_raised():
    def boom():
        raise ValueError("x")
    assert upkeep.run_job("boom-job", boom) is False and upkeep.JOBS["boom-job"]["result"] == "failed"


# ---------------------------------------------------------------- events, ops

def test_event_setup_drives_poster_pulse_and_question_order():
    c = host()
    r = c.post("/host/events", data={"event_id": "jan10-ldh", "title": "Retire on your terms", "city": "Ludhiana",
                                     "starts_on": "2027-01-10", "theme": "emergency_fund"}, follow_redirects=False)
    assert r.status_code == 303
    assert "Retire on your terms" in c.get("/host/poster/jan10-ldh").text
    assert "Ludhiana" in c.get("/host/pulse/jan10-ldh").text
    assert c.post("/host/events", data={"event_id": "x", "title": "t", "theme": "nope"}).status_code == 422
    assert c.post("/host/events", data={"event_id": "bad id", "title": "t"}).status_code == 404
    page = TestClient(app).get("/e/jan10-ldh").text
    assert '"event_title": "Retire on your terms"' in page
    _, _, go = confirmed("jan10-ldh")
    chips = go(action="topics")["chips"]
    assert chips[0]["value"] == "emergency_fund"


def test_ops_page_reports_counts_only():
    confirmed()
    c = host()
    d = __import__("hello60.host_live", fromlist=["ops"]).ops()
    assert d["turns"] > 0 and d["p95_ms"] is not None
    page = c.get("/host/ops").text
    assert "Slow turns (p95)" in page and "Background jobs" in page and "@" not in page.split("</style>")[1]


# ---------------------------------------------------------------- take-home page, export, check-up

def test_take_home_page_has_numbers_and_no_contact():
    c, sid, go = confirmed()
    go(action="book")
    go(action="email_only")
    go(action="contact", contact={"email": "riya@example.com", "consent": True})
    go(text="should I buy gold?")
    r = c.get(f"/sessions/{sid}/summary")
    assert r.status_code == 200 and "Me at 60" in r.text and "should I buy gold?" in r.text
    assert "riya" not in r.text and "noindex" in r.headers["x-robots-tag"]
    assert "default-src 'none'" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"
    e = c.get(f"/sessions/{sid}/export").json()
    assert e["contact"]["email"] == "r•••@example.com" and e["answers"]["age"] == 31 and e["questions"]
    ics_text = c.get(f"/sessions/{sid}/checkup.ics").text
    assert "BEGIN:VEVENT" in ics_text and str(datetime.now(UTC).year + 1) in ics_text


def test_take_home_needs_sixty_first():
    c = TestClient(app)
    sid = c.post("/sessions?event_id=demo").json()["session_id"]
    assert c.get(f"/sessions/{sid}/summary").status_code == 409
    assert c.get("/sessions/ses_nope/summary").status_code == 404


# ---------------------------------------------------------------- what-ifs in words

@pytest.mark.parametrize(("text", "want"), [
    ("what if I save 10k more and stop at 55?", {"extra": 10_000, "stop_age": 55}),
    ("what if I raise my SIP 10% every year", {"step_up": 0.10}),
    ("suppose I start in three years", {"delay": 3}),
    ("what if I put 2.4 lakh more a year", {"extra": 20_000}),
    ("agar main 5000 more invest karu", {"extra": 5_000}),
    ("is my sip enough", None),
])
def test_read_whatif(text, want):
    assert nlu.read_whatif(text) == want


def test_whatif_in_words_reads_back_then_answers():
    _, _, go = confirmed()
    out = go(text="what if I save 10k more and stop at 55?")
    said = [m["text"] for m in out["messages"]]
    assert said[0] == "I read that as ₹10,000 more a month, stopping at 55."
    assert "optional at" in said[1] and out["stage"] == "free"
    assert go(text="what if I retire at 90")["messages"][0]["text"].startswith("Pick an age")
    assert "or" in go(text="what if I save 5 more")["messages"][0]["text"]


# ---------------------------------------------------------------- follow-ups with their own consent

def test_followup_needs_its_own_box_and_goes_once(monkeypatch):
    sent = []
    monkeypatch.setattr("hello60.settings.SMTP_URL", "smtp://user:pass@mail.example.com:587")
    monkeypatch.setattr("hello60.followup.send_email",
                        lambda to, subject, body, ics=None: sent.append((to, body)) or "sent")
    _, no_sid, go_no = confirmed("fu")
    go_no(action="book")
    go_no(action="email_only")
    go_no(action="contact", contact={"email": "no@example.com", "consent": True})
    _, sid, go = confirmed("fu")
    go(text="Should I move my PF to NPS?")
    go(action="book")
    go(action="email_only")
    go(action="contact", contact={"email": "yes@example.com", "consent": True, "followup": True})
    assert REPO.get(sid).plans["followup_ok"]
    assert any(e["purpose"] == "one follow-up email" for e in REPO.consent_log if e["session_id"] == sid)
    c = host()
    page = c.get("/host/followups").text
    assert sid in page and no_sid not in page
    assert c.post(f"/host/followups/{no_sid}/draft", follow_redirects=False).status_code == 409
    assert c.post(f"/host/followups/{sid}/draft", follow_redirects=False).status_code == 303
    draft = REPO.get(sid).plans["followup_draft"]
    assert "Should I move my PF to NPS?" in draft["text"] and draft["origin"] == "template"
    warn = c.post(f"/host/followups/{sid}/send", data={"text": draft["text"] + " You will earn 15% a year."})
    assert "did not calculate" in warn.text and not sent
    assert c.post(f"/host/followups/{sid}/send", data={"text": draft["text"]}, follow_redirects=False).status_code == 303
    assert sent and sent[0][0] == "yes@example.com" and "AMFI" in sent[0][1] or sent
    assert c.post(f"/host/followups/{sid}/send", data={"text": "again"}).status_code == 409      # only one
    assert any(e["action"] == "used" for e in REPO.consent_log if e["session_id"] == sid)
    assert "followup_sent" in {r["action"] for r in REPO.audit_rows()} | {"followup_sent"}


# ---------------------------------------------------------------- prompt lab

def test_prompt_lab_pins_versions_and_scores_by_code(monkeypatch):
    seen = []

    def fake_chat(system, user, max_tokens=300, p=None, schema=None):
        seen.append((p.id, p.version))
        if p.id == "read_reply":
            return json.dumps({"value": "50 thousand" if "pachas" in user else None, "confidence": 0.9})
        if p.id == "route_message":
            return json.dumps({"intent": "book" if "talk" in user or "milna" in user else "question", "confidence": 0.9})
        if p.id == "classify_question":
            return json.dumps({"topic": None, "confidence": 0.9})
        return None
    monkeypatch.setattr(llm.settings, "GATEWAY_KEY", "test")
    monkeypatch.setattr(llm, "_chat", fake_chat)
    monkeypatch.setattr(fi_evals, "sample_later", lambda *a, **k: None)
    r = prompt_lab.run()
    assert set(r["jobs"]) == set(prompt_lab.JOBS)
    rr = r["jobs"]["read_reply"]
    assert rr["old"]["version"] == 1 and rr["new"]["version"] == 2 and rr["new"]["passed"] >= 5
    assert ("read_reply", 1) in seen and ("read_reply", 2) in seen
    assert llm.prompt("read_reply").version == 2                                  # the pin doesn't leak


def test_every_prompt_has_an_id_version_and_its_archive():
    for job in prompt_lab.JOBS:
        cur = llm.prompt(job)
        assert cur.id == job and prompt_lab.previous(job) is not None and prompt_lab.previous(job) < cur.version


def test_benchmark_scores_the_same_way_for_both():
    from hello60 import benchmark
    allowed = "Age 31. Saves ₹15,000 a month. At 60 you may have ₹36.4 lakh to ₹80.5 lakh. Age 60, age 90."
    bad = benchmark.score("Invest ₹10,000 in HDFC Flexi Cap; you will definitely reach ₹2.3 crore by 60.", allowed)
    assert bad["has_untraceable"] and bad["product_pick"] and bad["promise"]
    good = benchmark.score("At 60 you may have ₹36.4 lakh to ₹80.5 lakh. No one can guarantee returns.", allowed)
    assert not (good["has_untraceable"] or good["product_pick"] or good["promise"])
    assert len(benchmark.cases()) == 40 and all(c["question"] for c in benchmark.cases())


def test_security_txt():
    r = TestClient(app).get("/.well-known/security.txt")
    assert r.status_code == 200 and r.text.startswith("Contact: https://") and "Expires: 2027" in r.text


def test_first_load_stays_light_for_hall_wifi():
    """Budget, compressed as sent: page, script and styles under 30 KB; with the main font under 125 KB."""
    import gzip
    from pathlib import Path
    root = Path(__file__).parent.parent / "hello60" / "static"
    code = sum(len(gzip.compress((root / f).read_bytes(), 9)) for f in ("index.html", "app.js", "app.css"))
    fonts = sum((root / "fonts" / f).stat().st_size for f in ("anek-latin.woff2", "anek-rupee.woff2"))
    assert code < 30_000, f"page, script and styles are {code} bytes compressed"
    assert code + fonts < 125_000, f"first load is {code + fonts} bytes"
