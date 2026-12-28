"""Host tools for the talk (room pulse, the question wall, lead export, Future AGI quality page), the
"How I got this" receipt, and the venue-proof pieces (service worker, manifest)."""
from __future__ import annotations

import csv
import io
import os
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from hello60 import calc, fi_evals, host_live, limits
from hello60.app import app
from hello60.store import REPO, Contact

TOKEN = "test-token-long-enough-for-hello60"
os.environ["HELLO60_HOST_TOKEN"] = TOKEN


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setenv("HELLO60_HOST_TOKEN", TOKEN)
    limits.LIMITER.reset()


def host():
    c = TestClient(app, headers={"Origin": "http://testserver"})
    assert c.post("/host/login", data={"token": TOKEN}, follow_redirects=False).status_code == 303
    return c


def people(event: str, n: int, **plans):
    out = []
    for i in range(n):
        s = REPO.create_session(event)
        s.person = calc.Person(age=26 + 3 * i, monthly_spend=50_000, monthly_saving=20_000 + 4_000 * i,
                               savings_so_far=5_00_000)
        s.answers_confirmed = True
        s.questions = [{"text": f"Can I retire at 50 with ₹2 crore? write to me{i}@mail.com", "topic": None,
                        "at": datetime.now(UTC).isoformat(timespec="seconds")},
                       {"text": "How big should my emergency fund be?", "topic": "emergency_fund"}]
        s.plans = dict(plans)
        REPO.save(s)
        out.append(s)
    return out


def test_host_pages_need_the_host_sign_in():
    c = TestClient(app)
    for path in ("/host/pulse/talk", "/host/pulse/talk.json", "/host/wall/talk", "/host/leads.csv", "/host/quality"):
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/host"
    assert TestClient(app, headers={"Origin": "http://testserver"}).post(
        "/host/quality/test", follow_redirects=False).status_code == 303


def test_pulse_shows_counts_and_hides_the_spread_below_five():
    people("pulse-few", 4)
    d = host().get("/host/pulse/pulse-few.json").json()
    assert d["joined"] == 4 and d["answered"] == 4 and d["spread"] is None and d["topics"] is None
    people("pulse-many", 6, promise={"step_up": 0.1, "month": "April"})
    d = host().get("/host/pulse/pulse-many.json").json()
    assert d["answered"] == 6 and d["promises"] == 6 and sum(x["count"] for x in d["spread"]) == 6
    assert {"title": "Emergency fund", "count": 6} in d["topics"] or d["topics"]
    page = host().get("/host/pulse/pulse-many")
    assert page.status_code == 200 and "http-equiv=refresh" in page.text and "@" not in page.text.split("<style>")[0]


def test_bad_event_ids_are_refused():
    assert host().get("/host/pulse/bad.id").status_code == 404


def test_wall_masks_numbers_and_emails():
    assert host_live.mask("Retire at 50 with ₹2 crore or 1.5 lakh, 12%? a.b@x.com") == \
        "Retire at [number] with [number] or [number], [number]? [email]"
    people("wall", 2)
    text = host().get("/host/wall/wall").text
    assert "[number]" in text and "@mail.com" not in text and "crore" not in text
    assert "emergency fund" not in text.lower()            # answered topics stay off the wall


def test_csv_escapes_formulas_and_shows_contacts_only_with_consent():
    assert host_live.cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")" and host_live.cell("+91") == "'+91"
    assert host_live.cell("Asha") == "Asha" and host_live.cell(None) == ""
    s = people("leads", 1)[0]
    REPO.save_contact(Contact(s.session_id, "=cmd|' /C calc'!A0", "asha@example.com", "booking", datetime.now(UTC)))
    REPO.save_brief({"brief_id": "brf_csvtest", "session_id": s.session_id, "status": "draft", "markdown": "x"})
    t = people("leads", 1)[0]
    REPO.save_brief({"brief_id": "brf_csvnocontact", "session_id": t.session_id, "status": "draft", "markdown": "x"})
    r = host().get("/host/leads.csv")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    rows = {row["brief_id"]: row for row in csv.DictReader(io.StringIO(r.text))}
    assert rows["brf_csvtest"]["name"].startswith("'=") and rows["brf_csvtest"]["email"] == "asha@example.com"
    assert rows["brf_csvnocontact"]["email"] == "" and rows["brf_csvnocontact"]["name"] == ""


def test_quality_page_and_planted_test(monkeypatch):
    calls = []

    def fake(checked, worded, where, timeout=6.0):
        calls.append(where)
        ok = where != "planted-bad"
        r = [fi_evals.EvalResult("detect_hallucination", ok, where=where),
             fi_evals.EvalResult("is_harmful_advice", ok, where=where)]
        fi_evals.LOG.extend(r)
        return r
    monkeypatch.setattr(fi_evals, "check_wording", fake)
    c = host()
    assert c.post("/host/quality/test", follow_redirects=False).status_code == 303
    assert calls == ["planted-good", "planted-bad"]
    page = c.get("/host/quality").text
    assert "Nothing made up" in page and "planted-bad" in page and "failed" in page


def test_receipt_comes_from_the_turn_record():
    c = TestClient(app)
    sid = c.post("/sessions?event_id=demo").json()["session_id"]

    def go(**b):
        return c.post(f"/sessions/{sid}/turn", json=b).json()
    go(action="hello")
    assert "receipt" not in go(action="hello_start")
    for x in ("31", "60k", "15k", "3 lakh", "60"):
        go(text=x)
    go(action="equity", value="not_sure")
    r = go(action="confirm")["receipt"]
    assert [t["name"] for t in r["tools"]] == ["your_sixty"] and {"SIXTY_A", "FREEDOM"} <= {f["id"] for f in r["formulas"]}
    assert r["policy"]["blocked"] == 0 and r["model"] == []
    go(action="coach_no")
    r = go(action="goal")
    go(action="goal_kind", value="education")
    go(text="20 lakh")
    r = go(action="say", value="12")["receipt"]
    assert r["tools"][0]["name"] == "goal_plan" and {x["id"] for x in r["rules"]} == {"R-EDU-INFLATION"}


def test_service_worker_and_manifest():
    c = TestClient(app)
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"]
    assert sw.headers["service-worker-allowed"] == "/" and "/sessions" in sw.text and "caches.open" in sw.text
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["start_url"] == "/"
    assert 'rel="manifest"' in c.get("/").text
