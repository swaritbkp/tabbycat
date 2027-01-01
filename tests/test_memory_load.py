"""Pankaj's persona test, item 4 (Jan 1): eight people saying "forget me" at once stopped memory for everyone live
(15 of 24 got "I can't remember things right now"). Here 120 people are kept, then 8 forget at once while 8 others
save: with the app's own memory settings, nobody is told memory is down."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from evals.memory import service
from hello60 import memory

KEPT = 600             # this machine is about 4x faster than Railway: Pankaj measured 4.4 s at 120 there
FACTS = {"age": {"value": 35}, "spend": {"value": 60000, "period": "month"},
         "save": {"value": 20000, "period": "month"}, "saved": {"value": 500000}, "stop": {"value": 55},
         "equity": {"value": "about_half"}}
EXTRAS = {"dependants": {"count": 1, "youngest_age": 5}, "city": {"name": "Pune", "tier": "metro"}}


@pytest.fixture(scope="module")
def live_like(monkeypatch_module):
    with service.running() as b:
        if b is None:
            pytest.skip("memory service packages not installed (cd memory-service && npm ci)")
        app_backend = memory.HttpBackend(b.url, b.token)      # the timeout the app itself uses
        monkeypatch_module.setattr(memory, "BACKEND", app_backend)
        yield app_backend


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_eight_forgets_at_once_never_stop_memory_for_anyone(live_like):
    pids = [memory.save(None, FACTS, EXTRAS) for _ in range(KEPT)]
    leaving, others = pids[:8], pids[8:16]
    slowest = {"forget": 0.0, "save": 0.0}

    def forget(pid):
        t = time.monotonic()
        memory.forget_all(pid)
        slowest["forget"] = max(slowest["forget"], time.monotonic() - t)

    def save(pid):
        t = time.monotonic()
        memory.save(pid, {**FACTS, "spend": {"value": 61000, "period": "month"}}, {})
        slowest["save"] = max(slowest["save"], time.monotonic() - t)

    with ThreadPoolExecutor(16) as pool:
        jobs = [pool.submit(forget, p) for p in leaving] + [pool.submit(save, p) for p in others]
        errors = [type(e).__name__ for j in jobs if (e := j.exception(timeout=120)) is not None]
    print(f"\n{KEPT} kept, 8 forgets and 8 saves at once: slowest forget {slowest['forget']:.2f}s, "
          f"slowest save {slowest['save']:.2f}s")
    assert not errors, errors
