"""Typed validation of every config and knowledge file, with cross-references. Run at start and in CI.

  python -m hello60.config_check      # exits 1 and lists every problem

A bad edit to a YAML file (a rule id that does not exist, a misspelt signal, a profile without disclaimers)
fails here, before it can reach a person.
"""
from __future__ import annotations

import sys
from datetime import date, time
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import settings


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^R-[A-Z0-9-]+$")
    text: str = Field(min_length=10)
    source: str
    type: Literal["method", "assumption", "official_data", "official_rate", "regulation"]
    status: Literal["draft", "verified"]
    source_url: str | None = None
    evidence: str | None = None
    checked_on: date | None = None
    check_next: str | None = None
    valid_until: date | None = None
    suggested_text: str | None = None
    verified_by: str | None = None
    verified_on: date | None = None


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    label: str
    host_noun: str
    registration_field: str
    check_name: str
    lists: dict[Literal["keep", "review", "ask"], str]
    brief_title: str
    may_show_plan_after_approval: bool
    deeper_look: bool = False
    disclaimers: list[str] = Field(min_length=1)
    never_say: list[str] = []


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    calc: list[str]
    rules: list[str]
    adviser_when: list[str]
    examples: list[str] = Field(min_length=2)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^Q-[A-Z0-9-]+$")
    area: str
    kind: Literal["situation", "problem", "implication", "need_payoff"]
    signal: str
    text: str
    text_hinglish: str | None = None
    why: str


class CueQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^Q-CUE-[A-Z0-9-]+$")
    kind: Literal["situation", "problem", "implication", "need_payoff"]
    text: str
    text_hinglish: str
    why: str


class Cue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    area: str
    words: list[str] = Field(min_length=1)
    question: CueQuestion


class Concept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^K-[A-Z0-9-]+$")
    area: str
    when: list[str] = Field(min_length=1)
    point: str
    cites: list[str] = Field(min_length=1)
    attendee_ok: bool


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: time
    end: time


class MarketFact(BaseModel):
    label: str = Field(min_length=3)
    value: str = Field(min_length=1)
    as_of: date
    expires: date
    source: str = Field(min_length=3)
    url: str = Field(pattern=r"^https://")


def problems() -> list[str]:
    from .coach import SIGNALS
    out: list[str] = []

    def load(rel: str) -> dict:
        return yaml.safe_load((settings.ROOT / rel).read_text(encoding="utf-8"))

    def check(model, data, where):
        try:
            return model.model_validate(data)
        except ValidationError as e:
            out.append(f"{where}: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
            return None

    for k, f in load("config/market_facts.yaml")["facts"].items():
        m = check(MarketFact, f, f"market_facts/{k}")
        if m and m.expires < m.as_of:
            out.append(f"market_facts/{k}: expires before it was read")
    rules = {r["id"]: check(Rule, r, f"rules/{r.get('id')}") for r in load("rules/rules.yaml")["rules"]}
    if len(rules) != len(load("rules/rules.yaml")["rules"]):
        out.append("rules: duplicate ids")
    for rid, r in rules.items():
        if r and r.type in ("regulation", "official_rate", "official_data") and not (r.source_url or "").startswith(
                "https://"):
            out.append(f"rules/{rid}: outside source needs an https source_url")
        if r and r.status == "verified" and not (r.verified_by and r.verified_on):
            out.append(f"rules/{rid}: verified needs verified_by and verified_on")

    hp = load("config/host_profiles.yaml")
    for pid, p in hp["profiles"].items():
        check(Profile, p, f"host_profiles/{pid}")
    if hp["active"] not in hp["profiles"]:
        out.append("host_profiles: active profile not defined")

    tp = load("config/topics.yaml")
    for tid, t in tp["topics"].items():
        if check(Topic, t, f"topics/{tid}"):
            out += [f"topics/{tid}: unknown rule {r}" for r in t["rules"] if r not in rules]

    for fid, f in (tp.get("facts") or {}).items():
        if not f.get("title") or not f.get("rules"):
            out.append(f"topics/facts/{fid}: needs a title and rules")
        out += [f"topics/facts/{fid}: unknown rule {r}" for r in f.get("rules", []) if r not in rules]

    pl = load("knowledge/planning.yaml")
    areas = {a["id"] for a in pl["areas"]}
    for q in pl["questions"]:
        if check(Question, q, f"planning/{q.get('id')}"):
            if q["area"] not in areas:
                out.append(f"planning/{q['id']}: unknown area {q['area']}")
            if q["signal"] not in SIGNALS:
                out.append(f"planning/{q['id']}: unknown signal {q['signal']}")
    for cid, c in (pl.get("cues") or {}).items():
        if check(Cue, c, f"planning/cues/{cid}") and c["area"] not in areas:
            out.append(f"planning/cues/{cid}: unknown area {c['area']}")
    out += [f"planning/meeting_questions: unknown signal {k}" for k in pl["meeting_questions"]
            if k not in SIGNALS | {"tax"}]

    lib = load("knowledge/library.yaml")
    if not isinstance(lib.get("version"), int):
        out.append("library: version must be an integer")
    ids = [c["id"] for c in lib["concepts"]]
    if len(ids) != len(set(ids)):
        out.append("library: duplicate concept ids")
    for c in lib["concepts"]:
        if check(Concept, c, f"library/{c.get('id')}"):
            out += [f"library/{c['id']}: unknown rule {r}" for r in c["cites"] if r not in rules]
            out += [f"library/{c['id']}: unknown signal {w}" for w in c["when"] if w not in SIGNALS]
            if c["area"] not in areas:
                out.append(f"library/{c['id']}: unknown area {c['area']}")

    av = load("config/host_availability.yaml")
    for day, wins in (av.get("weekly") or {}).items():
        for w in wins or []:
            win = check(Window, {"start": w[0], "end": w[1]} if isinstance(w, list) and len(w) == 2 else w,
                        f"availability/{day}")
            if win and win.start >= win.end:
                out.append(f"availability/{day}: window ends before it starts")
    return out


def main() -> None:
    found = problems()
    for p in found:
        print("CONFIG", p)
    print(f"config check: {len(found)} problem(s)")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
