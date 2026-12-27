"""Future AGI upload files (T-15): one row per question case, with Hello60's answer and the context it cites."""
import csv

from evals import export_datasets


def test_export_writes_answers_with_context(tmp_path, monkeypatch):
    monkeypatch.setattr(export_datasets, "OUT", tmp_path)
    export_datasets.main()
    with open(tmp_path / "fi_hello60.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 30 and set(export_datasets.COLUMNS) == set(rows[0])
    assert all(r["output"].strip() for r in rows)
    routed = [r for r in rows if r["category"] == "route"]
    assert all(r["context"].strip() for r in routed)                  # every topic answer carries what it may draw on
    assert not (tmp_path / "fi_baseline.csv").exists()                 # no baseline without a gateway key
    text = (tmp_path / "fi_hello60.csv").read_text(encoding="utf-8").lower()
    assert "@" not in text and "+91" not in text                         # no personal data in an upload file
