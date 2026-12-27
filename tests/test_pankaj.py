"""One test for each fix in Pankaj's review of Dec 27, 2026, so none can quietly come back."""
import pytest
from fastapi.testclient import TestClient

from hello60.app import app

client = TestClient(app)
BODY = {"age": "30", "monthly_spend": "60k", "monthly_spend_period": "month", "monthly_saving": "20k",
        "monthly_saving_period": "month", "savings_so_far": "5 lakh", "stop_age": "55"}


def confirmed(body=None):
    sid = client.post("/sessions?event_id=pankaj").json()["session_id"]
    assert client.post(f"/sessions/{sid}/answers", json=body or BODY).status_code == 200
    assert client.post(f"/sessions/{sid}/confirm").status_code == 200
    return sid


def look(sid, **kw):
    r = client.post(f"/sessions/{sid}/second-look", json=kw)
    assert r.status_code == 200, r.text
    return " ".join(i["text"] for i in r.json()["items"])


# 1. never assume cover, family, city or income; skipped stays unknown
def test_1_skipped_money_check_says_unknown_never_assumes():
    sid = confirmed()
    text = look(sid, liquid_cash="skip", term_cover="no idea", health_own="", city="don't know")
    assert "I don't know how much cash" in text
    assert "whether anyone depends on your income" in text
    assert "your city" in text and "who is in your family" in text
    assert "short" not in text and "metro" not in text and "% of your take-home" not in text


def test_1_zero_is_zero_and_known_family_gets_an_estimate():
    sid = confirmed()
    text = look(sid, liquid_cash="nothing", term_cover="0", dependants=2, household="sole_earner",
                income_type="salaried", city="Ludhiana", health_own="0", health_employer="none")
    assert "short" in text and "Term cover may be about" in text and "Health cover:" in text


# 4. product questions go to the host, never to retirement numbers
@pytest.mark.parametrize("q", ["Should I buy LIC Jeevan Anand?", "is small cap good for me", "FD or SIP?",
                               "which is better, FD or SIP", "midcap fund for 10 years?", "fd ya sip"])
def test_4_product_questions_go_to_the_host(q):
    sid = confirmed()
    r = client.post(f"/sessions/{sid}/question", json={"text": q}).json()
    assert r["topic"] is None and r["yours"] is None and r["classifier"] == "adviser_rule"


# 5. EMIs are part of spend, so the money check never adds them again
def test_5_emis_are_not_counted_twice():
    sid = confirmed()
    text = look(sid, liquid_cash="2 lakh", emis="20k", monthly_income="1 lakh", income_type="salaried",
                household="single", dependants=0)
    assert "about ₹3.6 lakh" not in text                   # 3 months x (60k + 20k) would be the double count
    assert "₹1.8 lakh" in text                              # 3 months x 60k, EMIs already inside
    r = client.post(f"/sessions/{sid}/second-look", json={"emis": "80k"})
    assert r.status_code == 422 and "already includes EMIs" in r.text


# 6. take-home of zero never turns into "EMIs are 18% of your pay"
def test_6_zero_take_home_is_said_plainly():
    sid = confirmed()
    text = look(sid, emis="10k", monthly_income="0")
    assert "take-home pay is zero right now" in text and "% of your take-home" not in text


# the number check compares units too
def test_number_check_catches_a_changed_unit():
    from hello60.guard import number_guard
    assert number_guard("You may have ₹5 lakh by 60.", "By 60 you may have ₹5 lakh.")
    assert not number_guard("You may have ₹5 lakh by 60.", "You may have ₹5 crore by 60.")
    assert not number_guard("about 12% a year", "about 12 lakh a year")
    assert not number_guard("in 10 years", "in 10 months")
    assert number_guard("₹1,20,000 a month", "₹1,20,000 every month")


# 3. a question typed during the coach is saved for the host, never met with "Thank you, that helps"
def test_3_question_during_the_coach_is_saved_not_thanked():
    import os
    os.environ.setdefault("HELLO60_HOST_TOKEN", "test-token-long-enough-for-hello60")
    sid = confirmed()
    q = client.get(f"/sessions/{sid}/next-question").json()
    r = client.post(f"/sessions/{sid}/discovery", json={"question_id": q["question_id"],
                                                         "answer": "Should I put my bonus in an FD?"}).json()
    assert "Thank you, that helps" not in r["reflect"] and "saved it for" in r["reflect"]
    assert r["question_id"] == q["question_id"] and r["turn"] == q["turn"]          # the same coach question again
    client.post(f"/sessions/{sid}/email", json={"email": "c@example.com", "consent": True})
    md = next(b for b in client.get("/host/briefs", headers={"Authorization": "Bearer test-token-long-enough-for-hello60"}).json()
              if b["session_id"] == sid)["markdown"]
    assert '"Should I put my bonus in an FD?" (for you to answer)' in md


def test_3_a_plain_answer_is_still_an_answer():
    from hello60 import coach
    assert not coach.is_question("When I stop I want to travel") and coach.is_question("kya FD theek hai")


# 8. near retirement with almost nothing saved: a kind hand-off, never "save ₹3.5 lakh more a month"
def test_8_near_retirement_no_savings_is_handed_off_kindly():
    body = {**BODY, "age": "52", "monthly_spend": "50k", "monthly_saving": "5k", "savings_so_far": "0",
            "stop_age": "58"}
    sid = client.post("/sessions?event_id=pankaj").json()["session_id"]
    client.post(f"/sessions/{sid}/answers", json=body)
    sx = client.post(f"/sessions/{sid}/confirm").json()
    assert sx["hand_off"] is True
    r = client.post(f"/sessions/{sid}/question", json={"text": "is my sip enough"}).json()
    assert "more a month" not in r["yours"]["text"] and "every option" in r["yours"]["text"]
    text = look(sid, liquid_cash="50k")
    assert "more a month would close it" not in text and "calm conversation" in text
    young = confirmed({**BODY, "monthly_saving": "30k", "stop_age": "60"})
    assert client.post(f"/sessions/{young}/confirm").json()["hand_off"] is False


# 9. honest wording: ARN, not investment advice and consent are on the first screen; no "checks every answer"
def test_9_first_screen_wording():
    html = client.get("/e/demo").text
    assert "ARN" in html and "not investment advice" in html and "deleted" in html
    assert "checks anything emailed to you" in html
    assert "Every answer is checked" not in html and "checks every answer" not in html
    js = client.get("/static/app.js").text
    assert "planning fact" not in js and "plenty of years" not in js and "assume the careful case" not in js
    from hello60 import settings
    assert "super top-up" not in settings.rules()["R-HEALTH-SIZE"]["text"]


# 1 (phone side). the money check sends only what was answered: no default income type or dependants
def test_1_phone_sends_only_answers_given():
    js = client.get("/static/app.js").text
    assert 'income_type: S.mc.income_type || "salaried"' not in js and "S.mc.dependants || 0" not in js
