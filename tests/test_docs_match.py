"""Pankaj 10: one frozen set of rules. The spec and the formulas page must state the same numbers as the config
the code runs on, so the live rules and the documents can never disagree again."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
A = yaml.safe_load((ROOT / "config/assumptions.yaml").read_text())
FORMULAS = (ROOT / "docs/FORMULAS.md").read_text()
SPEC = (ROOT / "docs/SPEC.md").read_text()


def pct(x):
    return f"{x * 100:g}"


def test_return_bands_match_in_spec_and_formulas():
    eq, fx = A["equity"], A["fixed"]
    spec_eq = " / ".join(pct(eq[b]) for b in ("low", "mid", "high")) + "%"
    spec_fx = " / ".join(pct(fx[b]) for b in ("low", "mid", "high")) + "%"
    assert f"Equity {spec_eq}" in SPEC and f"fixed income {spec_fx}" in SPEC
    assert f"| {pct(eq['low'])}% / {pct(eq['mid'])}% / {pct(eq['high'])}% |" in FORMULAS
    assert f"| {pct(fx['low'])}% / {pct(fx['mid'])}% / {pct(fx['high'])}% |" in FORMULAS


def test_emergency_table_matches():
    rows = {"Salaried": "salaried", "Variable pay": "variable", "Self-employed or gig": "self_employed"}
    for label, key in rows.items():
        m = A["emergency_months"][key]
        row = f"| {label} | {m['single']} | {m['dual_income']} | {m['sole_earner']} | {m['single_parent']} |"
        assert row in FORMULAS, row
    lo = min(v for r in A["emergency_months"].values() for v in r.values())
    hi = max(v for r in A["emergency_months"].values() for v in r.values())
    assert f"{lo} to {hi} months" in SPEC


def test_versions_and_inflation_match():
    assert f"version {A['version']}" in FORMULAS and A["version"] == 4
    assert f"Inflation {pct(A['inflation'])}%" in SPEC
    assert re.search(rf"\| Inflation, living costs \| {pct(A['inflation'])}% a year", FORMULAS)
    assert "EMIs not included" not in SPEC and "spend + EMIs" not in FORMULAS
