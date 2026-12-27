from datetime import UTC, date, datetime

from hello60 import settings

OUTSIDE = {"official_data", "official_rate", "regulation"}


def test_outside_rules_have_a_source_link_and_stay_draft_until_verified():
    for r in settings.rules().values():
        if r["type"] in OUTSIDE:
            assert r.get("source_url", "").startswith("https://"), r["id"]
        if r["status"] == "verified":
            assert r.get("verified_by") and r.get("verified_on"), r["id"]


def test_no_expired_figure_marked_verified():
    for r in settings.rules().values():
        if r.get("valid_until") and r["status"] == "verified":
            assert date.fromisoformat(str(r["valid_until"])) >= datetime.now(UTC).date(), f"{r['id']} needs a fresh figure"
