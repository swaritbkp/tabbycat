"""Omega Memory in the chat: remember (only on a yes), come back with a code, update, forget one, forget me.

Two backends run the same tests: an in-process fake with the service's rules, and, when Node and the service's
packages are installed, the real TypeScript service (memory-service/) on Omega Memory, started for this test run.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from hello60 import limits, memory
from hello60.app import app
from hello60.store import REPO

c = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "memory-service"
CODE = re.compile(r"\b[A-Z]{5}(?:-[A-Z]{5}){3}\b")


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
        if path == "/v1/forget":
            found = self.people.get(body["person_id"], {}).pop(body["slot"], None) is not None
            return 200, {"slot": body["slot"], "found": found, "verified": True}
        if path == "/v1/forget-all":
            n = len(self.people.pop(body["person_id"], {}))
            self.codes = {h: p for h, p in self.codes.items() if p != body["person_id"]}
            return 200, {"erased": n, "verified": True}
        return 404, {"error": "not_found"}


class DownBackend:
    def call(self, path: str, body: dict) -> tuple[int, dict]:
        raise memory.MemoryDown("unreachable")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def real_service(tmp_path_factory):
    """The TypeScript service on Omega Memory, with a test-only token and data key made here."""
    if not shutil.which("node") or not (SERVICE / "node_modules" / "@future-agi" / "omega-memory").exists():
        pytest.skip("memory service packages not installed (cd memory-service && npm ci)")
    port, token = _free_port(), secrets.token_urlsafe(32)
    env = {**os.environ, "PORT": str(port), "HOST": "127.0.0.1", "MEMORY_SERVICE_TOKEN": token,
           "OMEGA_MEMORY_FILE_KEY": secrets.token_bytes(32).hex(), "MEMORY_DIR": str(tmp_path_factory.mktemp("mem"))}
    p = subprocess.Popen(["node", "src/main.ts"], cwd=SERVICE, env=env, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=0.5, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.fail("memory service did not start")
    yield memory.HttpBackend(url, token)
    p.terminate()
    p.wait(5)


@pytest.fixture(params=["fake", "omega"])
def backend(request, monkeypatch):
    b = FakeBackend() if request.param == "fake" else request.getfixturevalue("real_service")
    monkeypatch.setattr(memory, "BACKEND", b)
    monkeypatch.setitem(limits.RULES, "session", (10_000, 60))
    monkeypatch.setitem(limits.RULES, "ip", (100_000, 60))
    return b


class Chat:
    def __init__(self) -> None:
        self.sid = c.post("/sessions").json()["session_id"]
        self.last: dict = {}

    def __call__(self, text: str | None = None, **kw) -> dict:
        body = {"text": text} if text is not None else {}
        body.update(kw)
        r = c.post(f"/sessions/{self.sid}/turn", json=body)
        assert r.status_code == 200, r.text
        self.last = r.json()
        return self.last

    def tap(self, action: str, value: str | None = None) -> dict:
        return self(action=action, value=value)

    @property
    def said(self) -> str:
        return " | ".join(m.get("text") or "" for m in self.last["messages"])

    @property
    def stage(self) -> str:
        return self.last["stage"]

    def card(self, name: str) -> dict | None:
        return next((m["data"] for m in self.last["messages"] if m["kind"] == "card" and m["card"] == name), None)

    def chips(self) -> list[str]:
        return [x["id"] for x in self.last["chips"]]


def answered(ch: Chat, age="31", spend="60k", save="20k", saved="5 lakh", stop="55") -> Chat:
    ch.tap("hello")
    ch.tap("hello_start")
    for v in (age, spend, save, saved, stop):
        ch(v)
    ch.tap("equity", "about_half")
    ch.tap("confirm")
    return ch


def rows(ch: Chat) -> dict[str, str]:
    data = ch.card("readback")
    assert data, ch.said
    return dict(data["rows"])


def come_back(code: str) -> Chat:
    ch = Chat()
    ch.tap("hello")
    assert "memory_code" in ch.chips()
    ch.tap("memory_code")
    ch(code)
    return ch


# ---------------------------------------------------------------- the judge's test, start to finish

def test_new_person_changes_a_fact_comes_back_forgets_one_and_it_is_gone(backend):
    # 1. A stranger talks to it and says yes to being remembered.
    a = answered(Chat())
    assert a.stage == "remember" and "Should I remember" in a.said
    assert a.card("sixty"), "the numbers come first; remembering is offered after"
    a.tap("remember_yes")
    code = CODE.search(a.said).group(0)
    assert a.stage == "coach_offer"

    # 2. They change a fact. It is read back, confirmed, and replaces the old amount.
    a("I spend 70k now")
    assert a.stage == "readback" and rows(a)["You spend"] == "₹70,000 a month"
    a.tap("confirm")
    assert "updated what I remember" in a.said

    # 3. A new chat: the code brings the five answers back, and nothing is worked out until they confirm.
    b = come_back(code)
    assert b.stage == "readback" and "Welcome back" in b.said
    assert b.card("sixty") is None
    assert rows(b)["You spend"] == "₹70,000 a month" and rows(b)["Your age"] == "31"
    b.tap("confirm")
    assert b.card("sixty")

    # 4. They ask it to forget one fact. It confirms.
    b("forget my savings")
    assert "forgotten your savings so far" in b.said

    # 5. Another new chat: the savings are gone, so it asks for them; the rest is still there.
    d = come_back(code)
    assert d.stage == "saved", d.said
    d("6 lakh")
    assert d.stage == "readback"
    r = rows(d)
    assert r["Saved so far"] == "₹6,00,000" and r["You spend"] == "₹70,000 a month"
    d.tap("confirm")
    assert d.card("sixty")

    # 6. Forget me: everything goes, and the code stops working.
    d("forget me")
    assert "forgotten everything" in d.said
    e = come_back(code)
    assert e.stage == "code" and "didn't match" in e.said


# ---------------------------------------------------------------- remember: only on a yes, only the five

def test_the_default_is_no(backend):
    a = answered(Chat())
    a.tap("remember_no")
    assert a.stage == "coach_offer" and "won't keep" in a.said
    b = answered(Chat())
    b("what about my home loan?")                 # anything but a yes is a no
    assert b.stage in ("coach_offer", "free") and "won't keep" in b.said
    if isinstance(backend, FakeBackend):
        assert backend.people == {}


def test_only_the_five_answers_are_sent_never_name_email_or_phone(backend):
    a = answered(Chat())
    a.tap("remember_yes")
    if isinstance(backend, FakeBackend):
        sent = [b for p, b in backend.calls if p == "/v1/facts"]
        assert sent and set(sent[0]["facts"]) == {"age", "spend", "save", "saved", "stop"}
        assert set(sent[0]) == {"facts"}
        text = json.dumps(backend.calls)
        assert "@" not in text and "name" not in text


def test_the_code_is_never_kept_in_the_transcript(backend):
    a = answered(Chat())
    a.tap("remember_yes")
    code = CODE.search(a.said).group(0)
    b = come_back(code)
    for s in (REPO.get(a.sid), REPO.get(b.sid)):
        stored = json.dumps([s.transcript, s.seen, s.memory])
        assert code not in stored and code.replace("-", "") not in stored


def test_a_typed_code_at_the_start_works_too(backend):
    a = answered(Chat())
    a.tap("remember_yes")
    code = CODE.search(a.said).group(0)
    b = Chat()
    b.tap("hello")
    b(code.lower().replace("-", " "))
    assert b.stage == "readback" and "Welcome back" in b.said


def test_one_person_never_sees_another_persons_facts(backend):
    a = answered(Chat(), age="31", spend="60k")
    a.tap("remember_yes")
    code_a = CODE.search(a.said).group(0)
    b = answered(Chat(), age="44", spend="1.2 lakh")
    b.tap("remember_yes")
    code_b = CODE.search(b.said).group(0)
    assert rows(come_back(code_a))["Your age"] == "31"
    back_b = come_back(code_b)
    assert rows(back_b)["Your age"] == "44" and rows(back_b)["You spend"] == "₹1,20,000 a month"
    back_b.tap("confirm")
    back_b("forget me")
    assert rows(come_back(code_a))["You spend"] == "₹60,000 a month", "B's forget me leaves A alone"


def test_wrong_codes_are_limited(backend):
    ch = Chat()
    ch.tap("hello")
    ch.tap("memory_code")
    for _ in range(5):
        ch("ABCDE-FGHJK-MNPQR-STUVW")
        assert "didn't match" in ch.said
    ch("ABCDE-FGHJK-MNPQR-STUVW")
    assert "Too many tries" in ch.said
    ch.tap("code_fresh")
    assert ch.stage == "age"


def test_forget_with_nothing_remembered(backend):
    a = answered(Chat())
    a.tap("remember_no")
    a("forget my age")
    assert "nothing to forget" in a.said


# ---------------------------------------------------------------- when memory is down or off

def test_memory_down_the_chat_still_works(monkeypatch):
    monkeypatch.setattr(memory, "BACKEND", DownBackend())
    a = answered(Chat())
    assert a.card("sixty") and a.stage == "remember"
    a.tap("remember_yes")
    assert "can't remember things right now" in a.said and a.stage == "coach_offer"
    b = Chat()
    b.tap("hello")
    b.tap("memory_code")
    b("ABCDE-FGHJK-MNPQR-STUVW")
    assert "can't remember things right now" in b.said and b.stage == "age"


def test_memory_off_changes_nothing(monkeypatch):
    monkeypatch.setattr(memory, "BACKEND", None)
    a = answered(Chat())
    assert a.stage == "coach_offer"
    a2 = Chat()
    a2.tap("hello")
    assert "memory_code" not in a2.chips()
