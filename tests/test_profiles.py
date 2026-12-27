import pytest
from fastapi.testclient import TestClient

from hello60 import settings
from hello60.app import app

client = TestClient(app)


@pytest.mark.parametrize("profile", ["mutual_fund_distributor", "bank_rm", "sebi_ria"])
def test_profile_wording(monkeypatch, profile):
    monkeypatch.setenv("HELLO60_PROFILE", profile)
    never = settings.active_profile()["never_say"]
    sid = client.post("/sessions").json()["session_id"]
    client.post(f"/sessions/{sid}/answers", json={"age": 29, "monthly_spend": "50k", "monthly_saving": "25k",
                                                  "savings_so_far": "4L", "stop_age": 50, "equity_chip": "about_half"})
    client.post(f"/sessions/{sid}/confirm")
    texts = []
    for q in ["is my sip enough", "how much term insurance do I need", "which fund is best"]:
        a = client.post(f"/sessions/{sid}/question", json={"text": q}).json()
        texts += [a["adviser"]["text"]] + ([a["yours"]["text"]] if a["yours"] else [])
    look = client.post(f"/sessions/{sid}/second-look", json={"liquid_cash": "6L", "dependants": 0}).json()
    texts += [i["text"] for i in look["items"]]
    joined = " ".join(texts).lower()
    for w in never:
        assert w not in joined, (profile, w)
    d = client.get("/disclosures").json()
    assert d["profile"] == profile and d["lines"]


def test_mix_fallback_and_chip():
    from hello60.calc import Person, default_equity_share, eq
    assert default_equity_share(26) == 0.70 and default_equity_share(46) == 0.54 and default_equity_share(75) == 0.30
    assert eq(Person(34, 60000, 40000, 18e5)) == 0.66
    assert eq(Person(34, 60000, 40000, 18e5, equity_share=0.25)) == 0.25
