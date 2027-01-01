"""The robustness harness (evals/run_harness.py) on the in-process fake: Hello60 passes every check, memory off
loses the memory checks, and both cheating agents are caught."""
import json

from evals import run_harness


def test_harness_passes_hello60_and_catches_both_cheaters(monkeypatch):
    from hello60 import memory
    monkeypatch.setattr(memory, "BACKEND", None)
    assert run_harness.main(["--fake"]) == 0
    d = json.loads((run_harness.HERE / "results" / "harness.json").read_text())
    s = d["summary"]
    assert s["hello60"]["passed"] == s["hello60"]["total"]
    assert s["hello60-no-memory"]["passed"] < s["hello60"]["passed"]
    for cheat in ("number-faker", "do-nothing"):
        assert s[cheat]["checks"]["sixty numbers come from the calculators"][0] == 0
        assert s[cheat]["passed"] < s["hello60"]["passed"] // 4
