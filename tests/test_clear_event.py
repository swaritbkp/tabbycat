"""Clearing Pankaj's crowd-test people under event heldout from live memory (Jan 1): only people whose every chat is
under that event are erased; anyone also seen under another event is kept. A dry run changes nothing."""
from __future__ import annotations

from evals.memory.fake import FakeBackend
from hello60 import clear_event, memory
from hello60.store import MemoryRepo


def _person(fake: FakeBackend) -> str:
    return memory.save(None, {"age": {"value": 30}}, {})


def test_only_people_seen_only_under_the_event_are_erased(monkeypatch):
    fake = FakeBackend()
    monkeypatch.setattr(memory, "BACKEND", fake)
    repo = MemoryRepo()
    only_test, also_real, real = _person(fake), _person(fake), _person(fake)
    for event, pid in (("heldout", only_test), ("heldout", only_test), ("heldout", also_real), ("demo", also_real),
                       ("demo", real)):
        s = repo.create_session(event)
        s.memory["pid"] = pid
        repo.save(s)
    repo.create_session("heldout")                        # a test chat that kept nothing

    plan = clear_event.plan(repo, "heldout")
    assert plan == {"chats": 4, "chats_with_memory": 3, "people": 2, "kept_seen_elsewhere": 1, "to_erase": 1}
    assert len(fake.people) == 3, "a dry run changes nothing"

    done = clear_event.run(repo, "heldout")
    assert done["erased"] == 1 and done["failed"] == 0
    assert only_test not in fake.people and also_real in fake.people and real in fake.people
