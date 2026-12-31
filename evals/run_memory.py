"""Memory evals (Track 2): the judge's test, "talk, change a fact, come back in a new chat, forget something",
said many ways. Runs against the real memory service on Omega Memory when Node and its packages are installed
(memory-service/), otherwise against the in-process fake, and says which.

  python3 -m evals.run_memory            # fails (exit 1) on any miss
  python3 -m evals.run_memory --fake     # the fake only

Writes evals/results/memory.json.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

os.environ.setdefault("HELLO60_STRICT", "1")

import yaml
from fastapi.testclient import TestClient

from evals.memory import service
from evals.memory.fake import FakeBackend
from hello60 import limits, memory
from hello60.app import app

HERE = Path(__file__).resolve().parent
c = TestClient(app)


class Chat:
    def __init__(self, same_phone: bool = False) -> None:
        if not same_phone:
            c.cookies.clear()             # a new chat is a new phone unless the test says otherwise
        self.sid = c.post("/sessions").json()["session_id"]
        self.last: dict = {}

    def turn(self, **body) -> dict:
        r = c.post(f"/sessions/{self.sid}/turn", json=body)
        r.raise_for_status()
        self.last = r.json()
        return self.last

    @property
    def said(self) -> str:
        return " | ".join(m.get("text") or "" for m in self.last["messages"])

    def card(self, name: str) -> dict | None:
        return next((m["data"] for m in self.last["messages"] if m["kind"] == "card" and m["card"] == name), None)


def person(age="31", spend="60k", save="20k", saved="5 lakh", stop="55", remember=True) -> tuple[Chat, str | None]:
    ch = Chat()
    ch.turn(action="hello")
    ch.turn(action="hello_start")
    for v in (age, spend, save, saved, stop):
        ch.turn(text=v)
    ch.turn(action="equity", value="about_half")
    ch.turn(action="confirm")
    if not remember:
        return ch, None
    ch.turn(action="remember_yes")
    return ch, (ch.card("memory_code") or {}).get("code")


def run_case(case: dict) -> list[str]:
    fresh = case.get("start") == "fresh"
    ch, code = person(remember=False) if fresh else person()
    misses: list[str] = []
    for step in case["steps"]:
        kind, _, arg = str(step).partition(": ")
        if step == "back" or kind == "back":
            if code is None:
                code = (ch.card("memory_code") or {}).get("code")
            typed = {"": code, "lower-spaced": (code or "").lower().replace("-", " "),
                     "no-dashes": (code or "").replace("-", ""), "wrong": "ABCDE-FGHJK-MNPQR-STUVW"}.get(arg)
            if arg == "other-person":
                typed = person(age="44", spend="1.2 lakh")[1]
            ch = Chat()
            ch.turn(action="hello")
            ch.turn(action="memory_code")
            ch.turn(text=typed or "")
        elif kind == "say":
            ch.turn(text=arg)
            code = code or (ch.card("memory_code") or {}).get("code")
        elif kind == "tap":
            action, _, value = arg.partition("=")
            ch.turn(action=action, value=value or None)
            code = code or (ch.card("memory_code") or {}).get("code")
        elif kind == "stage" and ch.last["stage"] != arg:
            misses.append(f"stage {ch.last['stage']!r}, wanted {arg!r}")
        elif kind == "has" and arg not in ch.said:
            misses.append(f"missing {arg!r} in {ch.said[:160]!r}")
        elif kind == "lacks" and arg in ch.said:
            misses.append(f"should not say {arg!r}")
        elif kind == "row":
            label, _, want = (x.strip() for x in arg.partition("="))
            rows = dict((ch.card("readback") or {}).get("rows", []))
            if rows.get(label) != want:
                misses.append(f"row {label!r} is {rows.get(label)!r}, wanted {want!r}")
        if misses:
            break
    return misses


def main(argv: list[str]) -> int:
    saved_rules, saved_backend = dict(limits.RULES), memory.BACKEND
    limits.RULES["session"] = (100_000, 60)
    limits.RULES["ip"] = (1_000_000, 60)
    try:
        return _run(argv)
    finally:
        limits.RULES.clear()
        limits.RULES.update(saved_rules)
        memory.BACKEND = saved_backend


def _run(argv: list[str]) -> int:
    cases = yaml.safe_load((HERE / "memory" / "cases.yaml").read_text())["cases"]
    with service.running() if "--fake" not in argv else _none() as real:
        memory.BACKEND = real or FakeBackend()
        store = "Omega Memory (memory-service)" if real else "in-process fake"
        started, results = time.monotonic(), []
        for case in cases:
            misses = run_case(case)
            results.append({"id": case["id"], "passed": not misses, "misses": misses})
            print(f"{'ok  ' if not misses else 'MISS'} {case['id']}" + (f"  {misses[0]}" if misses else ""))
    passed = sum(r["passed"] for r in results)
    groups: dict[str, list[bool]] = {}
    for r in results:
        groups.setdefault(re.sub(r"-.*", "", r["id"]), []).append(r["passed"])
    for g, xs in groups.items():
        print(f"{g:<10} {sum(xs)}/{len(xs)}")
    print(f"store        {store}")
    print(f"TOTAL        {passed}/{len(results)}  ({time.monotonic() - started:.1f}s)")
    out = HERE / "results" / "memory.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"store": store, "passed": passed, "total": len(results), "cases": results}, indent=2))
    return 0 if passed == len(results) else 1


class _none:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
