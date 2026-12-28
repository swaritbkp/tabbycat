"""The prompt lab: score each model job's current prompt against its previous version on the same cases, on the
live model, so a prompt change is measured, not assumed.

Cases: prompts/lab_cases.jsonl. Scoring is strict and done by code, never by a model:
- read_reply: the value must parse to the expected age or rupees (null means it must decline).
- route_message and classify_question: exact label (null means no topic).
- answer_wording: kept only if it passes the output guard (no new numbers, licence or product words) and stays
  under 90 words; a reply that falls back to the checked text counts as kept but not improved.
Run from the host's Quality page (on the server, where the gateway is reachable) or `python -m hello60.prompt_lab`.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from . import llm, settings
from .agent import nlu

CASES = settings.ROOT / "prompts" / "lab_cases.jsonl"     # shipped with the prompts, so the server has it
JOBS = ("read_reply", "route_message", "classify_question", "answer_wording")
STATE: dict = {"running": False, "result": None}
_lock = threading.Lock()


def cases() -> list[dict]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def previous(job: str) -> int | None:
    """The newest archived version older than the current one, or None."""
    cur = llm._load(job, None).version
    olds = sorted(int(p.stem.split("@")[1]) for p in (llm.PROMPTS / "archive").glob(f"{job}@*.md"))
    older = [v for v in olds if v < cur]
    return older[-1] if older else None


def _value(job: str, c: dict, out):
    if job == "read_reply":
        if out is None:
            return None
        if "age" in c["expect"]:
            return nlu.read_age(out)
        r = nlu.read_money(out)
        return nlu.rupees(r) if r is not None and r.sure else None
    return out


def score_one(job: str, c: dict) -> tuple[bool, str]:
    """(passed, what came back) for one case under whatever prompt versions are pinned now."""
    if job == "read_reply":
        out = llm.read_reply(c["input"], c["expect"])
    elif job == "route_message":
        out = llm.route_message(c["input"])
    elif job == "classify_question":
        r = llm.classify_llm(c["input"], list(settings.topics()["topics"]))
        out = None if r is None else (r[0] if r[1] >= 0.6 else None)
    else:
        text = llm.word_answer(c["input"])
        ok = llm.output_ok(c["input"], text) and len(text.split()) <= 90
        return ok and text != c["input"], text[:160]
    got = _value(job, c, out)
    if job == "classify_question" and r is None:
        return False, "no answer"
    if job == "route_message" and out is None and c["want"] != "other":
        return False, "no answer"
    return got == c["want"] or (job == "route_message" and out is None and c["want"] == "other"), str(out)


def run_version(job: str, version: int | None, cs: list[dict]) -> dict:
    token = llm.pinned.set({job: version} if version is not None else {})
    try:
        rows = [(c, *score_one(job, c)) for c in cs]
    finally:
        llm.pinned.reset(token)
    return {"version": version or llm._load(job, None).version, "passed": sum(r[1] for r in rows),
            "cases": len(rows), "misses": [{"input": r[0]["input"][:80], "got": r[2]} for r in rows if not r[1]][:8]}


def run() -> dict:
    """Old and new prompt for every job, on the live model. Takes a minute or two."""
    by_job: dict[str, list] = {}
    for c in cases():
        by_job.setdefault(c["job"], []).append(c)
    started = time.monotonic()
    out = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "model": settings.MODEL, "jobs": {}}

    def one(job: str) -> tuple[str, dict]:
        old = previous(job)
        return job, {"new": run_version(job, None, by_job[job]),
                     "old": run_version(job, old, by_job[job]) if old else None}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for job, res in pool.map(one, [j for j in JOBS if j in by_job]):
            out["jobs"][job] = res
    out["seconds"] = round(time.monotonic() - started)
    out["model_live"] = bool(settings.GATEWAY_KEY)
    return out


def start() -> bool:
    """Run in the background; False if a run is already going."""
    with _lock:
        if STATE["running"]:
            return False
        STATE["running"] = True

    def go():
        try:
            STATE["result"] = run()
        except Exception as e:  # noqa: BLE001 - shown on the Quality page
            STATE["result"] = {"error": type(e).__name__}
        finally:
            STATE["running"] = False
    threading.Thread(target=go, daemon=True, name="prompt-lab").start()
    return True


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
