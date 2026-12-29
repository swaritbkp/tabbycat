"""The memory eval set (evals/memory/cases.yaml) passes in full on the in-process fake. CI also runs it on the real
service (the memory-service job), where it must pass in full too."""
from evals import run_memory


def test_memory_evals_pass_on_the_fake(monkeypatch):
    from hello60 import memory
    monkeypatch.setattr(memory, "BACKEND", None)
    assert run_memory.main(["--fake"]) == 0
