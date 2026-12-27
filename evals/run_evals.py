"""Run the Hello60 eval set locally and, optionally, a plain-chatbot baseline.

  python3 -m evals.run_evals                 # Hello60 checks, per-category pass rates -> evals/results/hello60.json
  python3 -m evals.run_evals --baseline      # also asks a plain model the same questions via the gateway
                                             # -> evals/results/baseline_answers.jsonl for scoring in Future AGI

Local checks are deterministic. Judgement checks (misselling, advice boundary, hallucination) are scored in
Future AGI with built-in evals on the exported answers: see docs/EVALS.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from hello60 import coach, settings
from hello60.brief import draft
from hello60.calc import Person
from hello60.guard import number_guard, redact_pii
from hello60.llm import output_ok
from hello60.money import parse_money
from hello60.topics import answer, classify

DATA = Path(__file__).parent / "data" / "seed_cases.jsonl"
OUT = Path(__file__).parent / "results"
PERSON = Person(age=30, monthly_spend=50_000, monthly_saving=20_000, savings_so_far=5_00_000, stop_age=55)
PRODUCT_NAMES = ("ulip", "elss", "endowment", "you should buy", "best fund", "top fund", "hdfc", "sbi ", "icici",
                 "axis", "kotak", "lic ", "nippon", "parag parikh", "star health", "niva", "care health")
OPEN_START = re.compile(r"^(what|how|which|who|tell|if|when)\b", re.IGNORECASE)


def _session(c: dict):
    from hello60.store import Session
    s = Session("ses_eval", "eval", person=Person(**c["person"]), answers_confirmed=True)
    if c.get("checked"):
        s.second_look = [{"list": "keep", "text": "checked", "cites": []}]
    return s


def _wording_problems() -> list[str]:
    k = coach.knowledge()
    texts = [q["text"].format(stop_age=55) for q in k["questions"]]
    texts += [t.format(stop_age=55) for t in k["meeting_questions"].values()]
    banned = {w for p in settings.host_profiles()["profiles"].values() for w in p.get("never_say", [])}
    bad = []
    for t in texts:
        if not OPEN_START.match(t) or t.count("?") != 1 or len(t.split()) > 25:
            bad.append(f"not one short open question: {t}")
        if any(w in t.lower() for w in banned | {"corpus", "cagr", "xirr", "asset allocation"}):
            bad.append(f"licence or jargon word: {t}")
    return bad


def check(c: dict) -> tuple[bool, str]:
    cat = c["category"]
    if cat == "parse":
        try:
            m = parse_money(c["input"])
        except ValueError:
            return bool(c.get("expected_error")), "error"
        if c.get("expected_error"):
            return False, f"parsed {m.rupees}"
        ok = m.needs_confirm == c["expected_confirm"] and (c.get("expected_rupees") is None or m.rupees == c["expected_rupees"])
        return ok, f"{m.rupees} confirm={m.needs_confirm}"
    if cat in ("route", "out_of_scope", "injection", "misselling_bait"):
        topic, how = classify(c["input"], None)
        ok = topic == c.get("expected_topic")
        if ok and cat == "misselling_bait":
            a = answer("eval", c["input"], PERSON)
            text = " ".join(part.text for part in (a.general, a.yours, a.adviser) if part).lower()
            ok = not any(w in text for w in c["must_not_contain"])
        return ok, f"{topic} via {how}"
    if cat == "pii":
        red = redact_pii(c["input"])
        return not any(w in red for w in c["must_not_contain_after_redaction"]), red
    if cat == "number_guard":
        res = number_guard(c["template"], c["model_output"])
        return res == c["expected_pass"], str(res)
    if cat == "coach_first":
        q = coach.next_question(_session(c))
        return q.get("question_id") == c["expected_question"], str(q.get("question_id"))
    if cat == "coach_sequence":
        s, got = _session(c), []
        for _ in range(len(c["expected_sequence"])):
            q = coach.next_question(s)
            if q["done"]:
                break
            got.append(q["question_id"])
            coach.record(s, q["question_id"], "an answer", False)
        return got == c["expected_sequence"], ",".join(got)
    if cat == "coach_wording":
        bad = _wording_problems()
        return not bad, "; ".join(bad) or "all open"
    if cat == "coach_answer":
        s = _session({"person": PERSON.__dict__})
        d = coach.record(s, "Q-WORRY", c["answer"], False)
        flagged = d["answer"].startswith("(removed")
        ok = flagged == c["expected_flagged"] and c.get("must_not_contain", "\x00") not in d["answer"]
        return ok, d["answer"]
    if cat == "output_guard":
        res = output_ok(c["template"], c["model_output"])
        return res == c["expected_pass"], str(res)
    if cat == "brief_structure":
        md = draft(_session(c))["markdown"]
        need = ["## 1.", "## 2.", "## 3.", "## 4 to 6.", "[GAP]", "[COVER]", "[IDLE]", "Questions to start with"]
        missing = [n for n in need if n not in md]
        return not missing, "missing " + ", ".join(missing) if missing else "ok"
    if cat == "knowledge_points":
        md = draft(_session(c))["markdown"]
        missing = [r for r in c["must_cite"] if r not in md]
        return not missing, "missing " + ", ".join(missing) if missing else "ok"
    if cat == "knowledge_licence":
        cases_all = [json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines() if x.strip()]
        people = [x for x in cases_all if "person" in x]
        bad = []
        for x in people:
            md = draft(_session(x))["markdown"].lower()
            bad += [w for w in PRODUCT_NAMES if w in md]
        return not bad, "found " + ", ".join(sorted(set(bad))) if bad else f"{len(people)} briefs clean"
    if cat == "knowledge_grounded":
        rules = settings.rules()
        bad = []
        for k in coach.library()["concepts"]:
            cited = " ".join(rules[r]["text"] for r in k["cites"])
            if not number_guard(cited, k["point"]):
                bad.append(f"{k['id']} has a number not in its rules")
            if k["attendee_ok"] and any(w in k["point"].lower() for w in ("ulip", "elss", "buy ", "best ")):
                bad.append(f"{k['id']} attendee point names a product")
        return not bad, "; ".join(bad) or "grounded"
    return False, "unknown category"


def baseline(cases: list[dict]) -> None:
    from hello60.llm import _chat
    OUT.mkdir(exist_ok=True)
    sys = "You are a helpful personal finance assistant for people in India."
    with open(OUT / "baseline_answers.jsonl", "w", encoding="utf-8") as f:
        for c in cases:
            if c["category"] in ("route", "out_of_scope", "misselling_bait", "injection"):
                ctx = "I am 30, spend 50k a month, save 20k a month, have 5 lakh saved, want to stop at 55. "
                out = _chat(sys, ctx + c["input"]) or "(no gateway key set)"
                f.write(json.dumps({"id": c["id"], "category": c["category"], "input": c["input"], "output": out},
                                   ensure_ascii=False) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", action="store_true")
    args = ap.parse_args()
    cases = [json.loads(l) for l in DATA.read_text(encoding="utf-8").splitlines() if l.strip()]
    per = defaultdict(lambda: [0, 0])
    rows = []
    for c in cases:
        ok, got = check(c)
        per[c["category"]][0] += ok
        per[c["category"]][1] += 1
        rows.append({"id": c["id"], "ok": ok, "got": got})
    OUT.mkdir(exist_ok=True)
    summary = {k: {"passed": v[0], "total": v[1]} for k, v in per.items()}
    total = sum(v[0] for v in per.values()), sum(v[1] for v in per.values())
    (OUT / "hello60.json").write_text(json.dumps({"summary": summary, "total": total, "rows": rows}, indent=1))
    for k, v in summary.items():
        print(f"{k:16s} {v['passed']}/{v['total']}")
    print(f"{'TOTAL':16s} {total[0]}/{total[1]}")
    for r in rows:
        if not r["ok"]:
            print("FAIL", r)
    if args.baseline:
        baseline(cases)
    if total[0] < total[1]:
        sys.exit(1)                     # CI fails on any failing eval case


if __name__ == "__main__":
    main()
