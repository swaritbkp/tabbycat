"""The memory service's rules in Python, for tests and evals that run without Node: six answers and structured
extras only, hashed codes and device tokens, one earlier revision kept for what changed, verified erase, wrong-try
limits, a journal by key name only. The real service is memory-service/."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import UTC, datetime

from hello60 import memory


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class FakeBackend:
    """The memory service's rules, in Python."""

    def __init__(self) -> None:
        self.people: dict[str, dict] = {}          # pid -> the six answers kept now
        self.meta: dict[str, dict] = {}            # pid -> {"extras", "since", "revision", "at", "previous"}
        self.codes: dict[str, str] = {}
        self.devices: dict[str, str] = {}
        self.wrong: dict[str, int] = {}
        self.events: dict[str, list[dict]] = {}
        self.calls: list[tuple[str, dict]] = []

    def _log(self, pid: str, op: str, keys: list[str], extra: dict | None = None) -> None:
        self.events.setdefault(pid, []).append({"at": _now(), "op": op, "keys": keys, **({"extra": extra} if extra else {})})

    def _profile(self, pid: str) -> dict:
        if pid not in self.people:
            return {"facts": {}, "extras": {}, "since": {}, "revision": 0, "at": "", "previous": None}
        return json.loads(json.dumps({"facts": self.people[pid], **self.meta[pid]}))

    def _lookup(self, table: dict, key: str, client: str) -> tuple[int, dict]:
        if self.wrong.get(client, 0) >= 5:
            return 429, {"error": "too_many_tries"}
        pid = table.get(key)
        if not pid:
            self.wrong[client] = self.wrong.get(client, 0) + 1
            return 404, {"error": "no_match"}
        self._log(pid, "recalled_by_code" if table is self.codes else "recalled_by_device", [])
        return 200, {"person_id": pid, **self._profile(pid)}

    def call(self, path: str, body: dict) -> tuple[int, dict]:
        self.calls.append((path, json.loads(json.dumps(body))))
        if path == "/v1/facts":
            facts, extras = body.get("facts") or {}, body.get("extras") or {}
            assert facts or extras, body
            assert set(facts) <= set(memory.SLOTS), body
            assert set(extras) <= set(memory.EXTRAS), body
            pid = body.get("person_id") or "p_" + secrets.token_hex(16)
            old = self._profile(pid) if pid in self.people else None
            cur = old or {"facts": {}, "extras": {}, "since": {}, "revision": 0}
            changed = [k for k, v in {**facts, **extras}.items()
                       if (cur["facts"] if k in memory.SLOTS else cur["extras"]).get(k) != v]
            if not changed:
                return 200, {"person_id": pid, "saved": []}
            prev = {"facts": cur["facts"], "extras": cur["extras"], "at": cur.get("at")} if old else None
            cur["facts"] = {**cur["facts"], **facts}
            cur["extras"] = {**cur["extras"], **extras}
            for k in changed:
                cur["since"][k] = _now()
            cur.update(revision=cur["revision"] + 1, at=_now(), previous=prev)
            self.people[pid] = cur.pop("facts")
            self.meta[pid] = cur
            self._log(pid, "changed" if old else "remembered", changed)
            return 200, {"person_id": pid, "saved": changed}
        if path == "/v1/codes":
            self.codes = {h: p for h, p in self.codes.items() if p != body["person_id"]}
            code = "-".join("".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ") for _ in range(5)) for _ in range(4))
            self.codes[hashlib.sha256(code.replace("-", "").encode()).hexdigest()] = body["person_id"]
            self._log(body["person_id"], "code_issued", [])
            return 200, {"code": code, "expires_at": "2027-01-28T00:00:00Z"}
        if path == "/v1/recall":
            h = hashlib.sha256(re.sub(r"[\s-]", "", body["code"]).upper().encode()).hexdigest()
            return self._lookup(self.codes, h, body["client"])
        if path == "/v1/devices":
            self.devices = {h: p for h, p in self.devices.items() if p != body["person_id"]}
            token = "d_" + (secrets.token_urlsafe(40).replace("=", "") + "A" * 43)[:43]
            self.devices[hashlib.sha256(token.encode()).hexdigest()] = body["person_id"]
            self._log(body["person_id"], "device_saved", [])
            return 200, {"token": token, "expires_at": "2027-01-28T00:00:00Z"}
        if path == "/v1/devices/recall":
            return self._lookup(self.devices, hashlib.sha256(body["token"].encode()).hexdigest(), body["client"])
        if path == "/v1/devices/forget":
            n = len([p for p in self.devices.values() if p == body["person_id"]])
            self.devices = {h: p for h, p in self.devices.items() if p != body["person_id"]}
            return 200, {"erased": n, "verified": True}
        if path == "/v1/facts/get":
            return 200, self._profile(body["person_id"])
        if path == "/v1/forget":
            pid, slot = body["person_id"], body["slot"]
            found = False
            if pid in self.people:
                m = self.meta[pid]
                where = self.people[pid] if slot in memory.SLOTS else m["extras"]
                found = where.pop(slot, None) is not None
                m["since"].pop(slot, None)
                if found:
                    m["previous"] = None                # every revision that held it is erased
                    self._log(body["person_id"], "forgot", [slot], {"verified": True})
            return 200, {"slot": slot, "found": found, "verified": True}
        if path == "/v1/forget-all":
            pid = body["person_id"]
            p, m = self.people.pop(pid, None), self.meta.pop(pid, None)
            n = (len(p) + len(m["extras"])) if p is not None and m else 0
            self.codes = {h: q for h, q in self.codes.items() if q != pid}
            self.devices = {h: q for h, q in self.devices.items() if q != pid}
            events = len(self.events.pop(pid, []))
            return 200, {"erased": n, "verified": True, "events": events}
        if path == "/v1/history":
            return 200, {"events": list(self.events.get(body["person_id"], [])), "chain": {"ok": True, "checked": 1}}
        if path == "/v1/export":
            p = self._profile(body["person_id"])
            return 200, {"bundle": {"format": "fake-portable", "records": [p] if p["revision"] else []},
                         "verified": True, "violations": 0, "records": 1 if p["revision"] else 0}
        return 404, {"error": "not_found"}
