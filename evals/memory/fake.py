"""The memory service's rules in Python, for tests and evals that run without Node: five answers only, hashed
codes, replace on update, verified erase, wrong-try limits. The real service is memory-service/."""
from __future__ import annotations

import hashlib
import json
import re
import secrets

from hello60 import memory


class FakeBackend:
    """The memory service's rules, in Python: five answers only, hashed codes, replace on update, verified erase."""

    def __init__(self) -> None:
        self.people: dict[str, dict] = {}
        self.codes: dict[str, str] = {}
        self.wrong: dict[str, int] = {}
        self.calls: list[tuple[str, dict]] = []

    def call(self, path: str, body: dict) -> tuple[int, dict]:
        self.calls.append((path, json.loads(json.dumps(body))))
        if path == "/v1/facts":
            assert set(body["facts"]) <= set(memory.SLOTS), body
            pid = body.get("person_id") or "p_" + secrets.token_hex(16)
            self.people.setdefault(pid, {}).update(body["facts"])
            return 200, {"person_id": pid, "saved": list(body["facts"])}
        if path == "/v1/codes":
            for h, p in list(self.codes.items()):
                if p == body["person_id"]:
                    del self.codes[h]
            code = "-".join("".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ") for _ in range(5)) for _ in range(4))
            self.codes[hashlib.sha256(code.replace("-", "").encode()).hexdigest()] = body["person_id"]
            return 200, {"code": code, "expires_at": "2027-01-28T00:00:00Z"}
        if path == "/v1/recall":
            if self.wrong.get(body["client"], 0) >= 5:
                return 429, {"error": "too_many_tries"}
            h = hashlib.sha256(re.sub(r"[\s-]", "", body["code"]).upper().encode()).hexdigest()
            pid = self.codes.get(h)
            if not pid:
                self.wrong[body["client"]] = self.wrong.get(body["client"], 0) + 1
                return 404, {"error": "no_match"}
            return 200, {"person_id": pid, "facts": dict(self.people.get(pid, {}))}
        if path == "/v1/facts/get":
            return 200, {"facts": dict(self.people.get(body["person_id"], {}))}
        if path == "/v1/forget":
            found = self.people.get(body["person_id"], {}).pop(body["slot"], None) is not None
            return 200, {"slot": body["slot"], "found": found, "verified": True}
        if path == "/v1/forget-all":
            n = len(self.people.pop(body["person_id"], {}))
            self.codes = {h: p for h, p in self.codes.items() if p != body["person_id"]}
            return 200, {"erased": n, "verified": True}
        return 404, {"error": "not_found"}
