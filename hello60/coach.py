"""Discovery coach: after the numbers, ask one open question at a time, the way a good planner would.

The questions come from knowledge/planning.yaml (six-step process, planning areas, SPIN discovery). Which one
to ask is chosen by signals computed from the calculators, so a person whose cash is short is asked about
cash first, and a person with a gap to their stop age is asked which trade-off feels easier.

It also follows the person: themes they raise in their own words (a child, a home, parents, a wedding, a
business, job worries, market falls, stopping early) are picked up as cues from their questions and coach
answers, played back in their words, and the matching question is asked next. If they type Hindi in Latin
script, the coach answers in Hinglish.

What the coach does not do: state facts, give numbers it did not get from the calculators, name products, or
call a model. Answers are stored in the person's own words (PII redacted) and go only to the host's brief.
The loop is bounded by coach_max_turns, and the person can skip any question.
"""
from __future__ import annotations

import re
from functools import lru_cache

import yaml

from . import calc, settings
from .guard import looks_like_injection, redact_pii
from .money import words_inr
from .store import Session

ANSWER_MAX = 400


SIGNALS = frozenset({"always", "emergency_short", "has_dependants", "term_gap", "health_employer_only",
                     "health_low", "idle_cash", "emi_heavy", "near_stop", "goal_gap", "step_up_helps",
                     "negative_surplus", "zero_savings", "variable_income", "single_parent", "nri_returned",
                     "already_free", "age_55_plus"})
NEAR_STOP_YEARS = 10


@lru_cache
def knowledge() -> dict:
    return yaml.safe_load((settings.ROOT / "knowledge" / "planning.yaml").read_text(encoding="utf-8"))


@lru_cache
def library() -> dict:
    return yaml.safe_load((settings.ROOT / "knowledge" / "library.yaml").read_text(encoding="utf-8"))


# Common Hindi words typed in Latin script. Two or more in one message means the person writes Hinglish.
HINGLISH = frozenset(["hai", "hain", "kya", "kaise", "kitna", "kitne", "kitni", "mera", "meri", "mere", "mujhe", "hum", "humein", "aap", "aapka", "apna", "apni", "nahi", "nahin", "bhi", "aur", "ya", "toh", "to", "ki", "ka", "ke", "ko", "se", "mein", "par", "chahiye", "chahta", "chahti", "karna", "karte", "kar", "raha", "rahi", "paisa", "paise", "bachana", "bachat", "ghar", "beti", "beta", "bachche", "shaadi", "naukri", "kab", "abhi", "bahut", "thoda", "zyada", "kuch", "sab", "wala", "wali", "lagta", "lagega", "hoga", "hogi", "tha", "thi"])
QUOTE_WORDS = 8


# A "?" anywhere, or an opening word that only starts a question. "What", "when" and "how" are left out on purpose:
# answers often start with them ("When I retire, I want...").
QUESTION = re.compile(r"\?|^(should|can|could|is|are|do|does|will|would|which|kya|kaise|kitna|kitne|kab|kyun|kaun)\b",
                      re.IGNORECASE)


def is_question(text: str) -> bool:
    """True when they asked something rather than answered."""
    return bool(QUESTION.search(text.strip()))


def is_hinglish(text: str) -> bool:
    words = re.findall(r"[a-z]+", text.lower())
    return sum(w in HINGLISH for w in words) >= 2 and not re.search(r"[\u0900-\u097f]", text)


def find_cues(text: str) -> list[tuple[str, str]]:
    """Themes in their words: (cue id, the short phrase around the word they used)."""
    low = text.lower()
    found = []
    for cid, c in (knowledge().get("cues") or {}).items():
        for w in c["words"]:
            m = re.search(rf"\b{re.escape(w)}\b", low)
            if m:
                found.append((cid, _phrase(text, m.start(), m.end())))
                break
    return found


def _phrase(text: str, start: int, end: int) -> str:
    """A few of their own words around the match, for playing back."""
    before = text[:start].split()[-3:]
    after = text[end:].split()[:QUOTE_WORDS - 4]
    words = before + [text[start:end]] + after
    return " ".join(words).strip(" .,!?;:").strip()


def notice(s: Session, text: str) -> None:
    """Called with anything the person types in their own words: language and themes are remembered."""
    if not text:
        return
    if is_hinglish(text):
        s.lang = "hinglish"
    for cid, quote in find_cues(text):
        if cid not in s.cues:
            s.cues.append(cid)
            s.quotes[cid] = quote


def _text(q: dict, s: Session) -> str:
    t = q.get("text_hinglish") if s.lang == "hinglish" and q.get("text_hinglish") else q["text"]
    return t.format(stop_age=s.person.stop_age)


def signals(s: Session) -> set[str]:
    """Which planning signals hold for this person. Every signal comes from a calculator output."""
    p = s.person
    out = {"always"}
    if p is None:
        return out
    checked = bool(s.second_look)
    # only facts they gave: an unknown (None) never triggers a signal
    if checked and p.liquid_cash is not None and calc.idle_cash(p)["short"] > 0:
        out.add("emergency_short")
    if checked and p.dependants:
        out.add("has_dependants")
        if (calc.cover_check(p)["term_gap"] or 0) > 0:
            out.add("term_gap")
    if checked and p.health_employer and p.health_own == 0:
        out.add("health_employer_only")
    if checked and calc.health_need(p)["total_gap"] > 0:
        out.add("health_low")
    if checked and p.liquid_cash is not None and calc.idle_cash(p)["idle"] > 0:
        out.add("idle_cash")
    debt = calc.debt_check(p)
    if checked and debt["level"] in ("heavy", "stress"):
        out.add("emi_heavy")
    if debt["negative_surplus"]:
        out.add("negative_surplus")
    if p.savings_so_far <= 0:
        out.add("zero_savings")
    if p.income_type in ("variable", "self_employed"):
        out.add("variable_income")
    if calc.household(p) == "single_parent":
        out.add("single_parent")
    if p.nri_returned:
        out.add("nri_returned")
    if p.age >= 55:
        out.add("age_55_plus")
    if calc.already_free(p):
        out.add("already_free")
    if p.stop_age - p.age <= NEAR_STOP_YEARS:
        out.add("near_stop")
    if calc.gap_to_goal(p)["gap"] > 0 and "already_free" not in out:
        out.add("goal_gap")
    base, stepped = calc.freedom_age(p, "mid"), calc.freedom_age(p, "mid", calc.STEP_UP)
    if stepped is not None and (base is None or base - stepped >= 2):
        out.add("step_up_helps")
    return out


def reflect(s: Session, cue: str | None = None) -> str:
    """Say back what they told us, with their own confirmed numbers or their own words, before asking."""
    p = s.person
    hi = s.lang == "hinglish"
    if cue and s.quotes.get(cue):
        said = s.quotes[cue]
        return f'Aapne kaha "{said}". Yeh note kar liya.' if hi else f'You said "{said}". I\'ve noted that.'
    if not s.discovery:
        if hi:
            return (f"Aap {p.age} ke hain, ghar ka kharcha lagbhag {words_inr(p.monthly_spend)} mahina, bachat "
                    f"lagbhag {words_inr(p.monthly_saving)} mahina, aur {p.stop_age} par kaam chhodne ka option chahiye.")
        return (f"You're {p.age}, your home runs on about {words_inr(p.monthly_spend)} a month, you save about "
                f"{words_inr(p.monthly_saving)} a month, and you'd like the choice to stop working at {p.stop_age}.")
    last = s.discovery[-1]
    if last["skipped"]:
        return "Koi baat nahi, woh chhod dete hain." if hi else "No problem, we can leave that one."
    return "Shukriya, isse madad milti hai." if hi else "Thank you, that helps."


def _cue_questions(s: Session, asked: set[str]) -> list[tuple[str, dict]]:
    cues = knowledge().get("cues") or {}
    return [(cid, cues[cid]["question"]) for cid in s.cues if cid in cues and cues[cid]["question"]["id"] not in asked]


def next_question(s: Session) -> dict:
    k = knowledge()
    max_turns = k["coach_max_turns"]
    asked = {d["question_id"] for d in s.discovery}
    if len(s.discovery) >= max_turns:
        return {"done": True, "turn": len(s.discovery), "max_turns": max_turns,
                "reflect": (f"Shukriya. Aapke jawab {settings.active_profile()['host_noun']} ke liye note kar liye."
                            if s.lang == "hinglish" else
                            f"Thank you. I've noted your answers for {settings.active_profile()['host_noun']}.")}
    base = {"turn": len(s.discovery) + 1, "max_turns": max_turns, "skippable": True, "done": False}
    follow = _cue_questions(s, asked)
    if follow:                                    # what they raised themselves comes first
        cid, q = follow[0]
        area = k["cues"][cid]["area"]
        return {**base, "question_id": q["id"], "area": area, "kind": q["kind"], "reflect": reflect(s, cid),
                "text": _text(q, s), "because": k["cues"][cid]["label"]}
    have = signals(s)
    for q in k["questions"]:
        if q["id"] not in asked and q["signal"] in have:
            return {**base, "question_id": q["id"], "area": q["area"], "kind": q["kind"],
                    "reflect": reflect(s), "text": _text(q, s)}
    return {"done": True, "turn": len(s.discovery), "max_turns": max_turns,
            "reflect": "Shukriya." if s.lang == "hinglish" else "Thank you."}


def _find_question(question_id: str) -> tuple[dict, str] | None:
    k = knowledge()
    for q in k["questions"]:
        if q["id"] == question_id:
            return q, q["area"]
    for c in (k.get("cues") or {}).values():
        if c["question"]["id"] == question_id:
            return c["question"], c["area"]
    return None


def record(s: Session, question_id: str, answer: str | None, skipped: bool) -> dict:
    found = _find_question(question_id)
    if found is None:
        raise KeyError(question_id)
    q, area = found
    if any(d["question_id"] == question_id for d in s.discovery):
        raise ValueError("already answered")
    text = "" if skipped or not answer else redact_pii(answer.strip()[:ANSWER_MAX])
    flagged = bool(text) and looks_like_injection(text)
    if text and not flagged:
        notice(s, text)
    s.discovery.append({"question_id": q["id"], "area": area, "kind": q["kind"],
                        "question": q["text"].format(stop_age=s.person.stop_age),
                        "answer": "(removed: read like instructions to the tool)" if flagged else text,
                        "skipped": skipped or not text, "why": q["why"]})
    return s.discovery[-1]


def points_by_area(s: Session, general: int = 2, most: int = 3) -> dict[str, list[dict]]:
    """Knowledge points for the host's brief, cited. Points triggered by this person's own signals come first
    (up to `most` per area); general points fill in only while an area has fewer than `general`."""
    have, out = signals(s), {}
    specific = have - {"always"}
    for c in library()["concepts"]:
        if set(c["when"]) & specific and len(out.setdefault(c["area"], [])) < most:
            out[c["area"]].append(c)
    for c in library()["concepts"]:
        area = out.setdefault(c["area"], [])
        if "always" in c["when"] and c not in area and len(area) < general:
            area.append(c)
    return out


def meeting_questions(s: Session) -> list[str]:
    """SPIN questions for the host's first meeting, chosen by the same signals, at most three."""
    mq, have = knowledge()["meeting_questions"], signals(s)
    order = ["negative_surplus", "emi_heavy", "emergency_short", "term_gap", "health_employer_only",
             "already_free", "goal_gap", "step_up_helps", "always"]
    return [mq[k].format(stop_age=s.person.stop_age) for k in order if k in have][:3]
