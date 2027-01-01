"""Clear the memory of test people under one event (Pankaj, Jan 1: his crowd test left people under "heldout").

    python -m hello60.clear_event heldout          # a dry run: counts only, changes nothing
    python -m hello60.clear_event heldout --yes    # erase them

A person is erased only when every chat that holds their memory id is under that event: anyone also seen under
another event is kept. Each erase is Omega Memory's verified forget-all, the same as "forget me" in the chat. Only
counts are printed: never an id or an answer.
"""
from __future__ import annotations

import sys

from . import memory
from .store import REPO, Repo


def _people(repo: Repo, event_id: str) -> tuple[int, int, set[str], set[str]]:
    rows = repo.memory_people()
    chats = [r for r in rows if r[1] == event_id]
    here = {pid for _, _, pid in chats if pid}
    elsewhere = {pid for _, ev, pid in rows if pid and ev != event_id}
    return len(chats), sum(1 for _, _, pid in chats if pid), here, elsewhere


def plan(repo: Repo, event_id: str) -> dict:
    chats, with_memory, here, elsewhere = _people(repo, event_id)
    return {"chats": chats, "chats_with_memory": with_memory, "people": len(here),
            "kept_seen_elsewhere": len(here & elsewhere), "to_erase": len(here - elsewhere)}


def run(repo: Repo, event_id: str) -> dict:
    _, _, here, elsewhere = _people(repo, event_id)
    erased = failed = 0
    for pid in sorted(here - elsewhere):
        try:
            memory.forget_all(pid)
            erased += 1
        except memory.MemoryDown:
            failed += 1
    return {"erased": erased, "failed": failed, "kept_seen_elsewhere": len(here & elsewhere)}


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    event_id = argv[0]
    print("plan", plan(REPO, event_id))
    if "--yes" not in argv:
        print("dry run: nothing changed (add --yes to erase)")
        return 0
    print("done", run(REPO, event_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
