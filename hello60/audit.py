"""A tamper-evident log of what the host does: sign in and out, read, approve and send briefs, export leads, run
checks, set up events, approve follow-ups. Each entry stores the SHA-256 of the entry before it, so changing or
deleting any row breaks every hash after it, and verify() names the first broken entry.

Entries never hold personal data: ids, counts and actions only.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

GENESIS = "0" * 64


def digest(prev_hash: str, at: str, actor: str, action: str, target: str | None, detail: dict[str, object]) -> str:
    body = json.dumps([prev_hash, at, actor, action, target or "", detail], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def verify(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """rows oldest first, each with at (ISO), actor, action, target, detail, prev_hash, hash."""
    prev = GENESIS
    for i, r in enumerate(rows):
        if r["prev_hash"] != prev or digest(prev, r["at"], r["actor"], r["action"], r["target"], r["detail"]) != r["hash"]:
            return {"ok": False, "entries": len(rows), "broken_at": r.get("id", i + 1)}
        prev = r["hash"]
    return {"ok": True, "entries": len(rows), "broken_at": None}


def record(action: str, target: str | None = None, actor: str = "host", **detail: object) -> None:
    from .store import REPO
    try:
        REPO.audit(actor, action, target, detail)
    except Exception:
        import logging
        logging.getLogger("hello60").exception("audit write failed", extra={"action": action})
