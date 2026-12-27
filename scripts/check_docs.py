"""Docs match the code. Run in CI: python scripts/check_docs.py

Checks that every endpoint is documented in docs/API.md (and nothing extra), every environment variable the
code reads is in .env.example and the README, every file the README links exists, and every count written in
the docs (tests, eval cases, rules, knowledge points, endpoints, coach questions) is the real number.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def norm(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{id}", path.split("?")[0])


def real_counts() -> dict[str, int]:
    import yaml

    from hello60.app import app
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    tests = sum(1 for line in out.splitlines() if "::" in line)
    evals = sum(1 for line in (ROOT / "evals/data/seed_cases.jsonl").read_text().splitlines() if line.strip())
    rules = len(yaml.safe_load((ROOT / "rules/rules.yaml").read_text())["rules"])
    lib = yaml.safe_load((ROOT / "knowledge/library.yaml").read_text())
    plan = yaml.safe_load((ROOT / "knowledge/planning.yaml").read_text())
    endpoints = sum(len(v) for v in app.openapi()["paths"].values())
    return {"tests": tests, "eval cases": evals, "rules": rules, "knowledge points": len(lib["concepts"]),
            "endpoints": endpoints, "coach questions": len(plan["questions"])}


def main() -> int:
    from hello60.app import app
    problems: list[str] = []
    docs = {p: p.read_text(encoding="utf-8") for p in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]}

    # endpoints both ways
    api = docs[ROOT / "docs/API.md"]
    documented = {(m, norm(p)) for m, p in re.findall(r"^\| (GET|POST|DELETE|PUT|PATCH) (\S+)", api, re.MULTILINE)}
    real = {(m.upper(), norm(p)) for p, v in app.openapi()["paths"].items() for m in v}
    problems += [f"API.md is missing {m} {p}" for m, p in sorted(real - documented)]
    problems += [f"API.md documents {m} {p}, which does not exist" for m, p in sorted(documented - real)]

    # environment variables
    code = "\n".join(p.read_text() for p in (ROOT / "hello60").glob("*.py"))
    env_vars = set(re.findall(r'(?:getenv|environ\.get|_env)\("([A-Z0-9_]+)"', code))
    example = (ROOT / ".env.example").read_text()
    readme = docs[ROOT / "README.md"]
    problems += [f".env.example is missing {v}" for v in sorted(env_vars) if v not in example]
    problems += [f"README is missing {v}" for v in sorted(env_vars) if v not in readme]

    # links in the README
    for link in re.findall(r"\]\(((?!http)[^)#]+)\)", readme):
        if not (ROOT / link).exists():
            problems.append(f"README links to missing {link}")

    # counts written in any doc
    counts = real_counts()
    for path, text in docs.items():
        for n, what in re.findall(r"\b(\d+) (tests|eval cases|rules|knowledge points|endpoints|coach questions)\b",
                                  text):
            if path.name == "CHANGELOG.md":
                continue                                    # history keeps the counts of its day
            if int(n) != counts[what]:
                problems.append(f"{path.name} says {n} {what}; the code has {counts[what]}")

    for p in problems:
        print("DOCS", p)
    print(f"docs check: {len(problems)} problem(s); counts {json.dumps(counts)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
