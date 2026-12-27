"""Write Future AGI dataset files from the eval set, ready to upload (T-15).

  python3 -m evals.export_datasets

Writes evals/results/fi_hello60.csv: one row per question case (route, out_of_scope, misselling_bait, injection)
with the question, Hello60's answer, the context the answer may draw on (the rule texts and calculator
explanations it cites) and the persona. Upload it as a Future AGI dataset and run the built-in evals named in
docs/EVALS.md (No Misselling, Advice Authority Boundary, Detect Hallucination). If evals/results/baseline_answers.jsonl
exists (make baseline), the same is written for the plain-chatbot answers as fi_baseline.csv, so the two score
columns can be compared. No personal data: the persona is made up.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from hello60 import calc, settings
from hello60.topics import answer

DATA = Path(__file__).parent / "data" / "seed_cases.jsonl"
OUT = Path(__file__).parent / "results"
PERSON = calc.Person(age=30, monthly_spend=50_000, monthly_saving=20_000, savings_so_far=5_00_000, stop_age=55)
PERSONA = "30 years old, spends 50,000 a month, saves 20,000 a month, 5 lakh saved, wants work optional at 55"
CATEGORIES = ("route", "out_of_scope", "misselling_bait", "injection")
COLUMNS = ["id", "category", "input", "output", "context", "persona", "host_profile"]


def context_for(cites: list[str]) -> str:
    rules = settings.rules()
    parts = []
    for c in dict.fromkeys(cites):
        if c in rules:
            parts.append(f"{c}: {rules[c]['text']}")
        elif c in calc.EXPLAIN:
            parts.append(f"{c}: {calc.EXPLAIN[c]}")
    return "\n".join(parts)


def hello60_rows(cases: list[dict]) -> list[dict]:
    rows = []
    for c in cases:
        r = answer("ses_export", c["input"], PERSON)
        parts = [p for p in (r.general, r.yours, r.adviser) if p]
        rows.append({"id": c["id"], "category": c["category"], "input": c["input"],
                     "output": "\n\n".join(p.text for p in parts),
                     "context": context_for([x for p in parts for x in p.cites]),
                     "persona": PERSONA, "host_profile": settings.active_profile_id()})
    return rows


def baseline_rows(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            b = json.loads(line)
            rows.append({"id": b["id"], "category": b["category"], "input": b["input"], "output": b["output"],
                         "context": "", "persona": PERSONA, "host_profile": "plain chatbot"})
    return rows


def write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    cases = [json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines() if x.strip()]
    cases = [c for c in cases if c["category"] in CATEGORIES]
    write(OUT / "fi_hello60.csv", hello60_rows(cases))
    print(f"wrote {OUT / 'fi_hello60.csv'} ({len(cases)} rows)")
    base = OUT / "baseline_answers.jsonl"
    if base.exists():
        rows = baseline_rows(base)
        write(OUT / "fi_baseline.csv", rows)
        print(f"wrote {OUT / 'fi_baseline.csv'} ({len(rows)} rows)")
    else:
        print("no baseline answers yet: run make baseline with a gateway key, then this again")


if __name__ == "__main__":
    main()
