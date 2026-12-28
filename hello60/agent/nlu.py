"""Perceive: what did the person mean? One reader for everything people type, on the server only.

Deterministic rules come first (amounts, ages, skip, income, corrections, questions, yes and no, what they want
next). Only when the rules can't read a reply does the model get a try (llm.read_reply, llm.route_message), and
even then a number it reads is re-read by these rules and shown back to the person before it is used.

This replaces the browser's parse.js, so every client (phone, WhatsApp, voice) reads text the same way, and
every amount ends up as rupees through money.parse_money, the one place that does that arithmetic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..money import parse_money

UNIT = {"k": 1e3, "thousand": 1e3, "hazar": 1e3, "hazaar": 1e3, "l": 1e5, "lac": 1e5, "lakh": 1e5,
        "cr": 1e7, "crore": 1e7, "lpa": 1e5}
UNIT_WORD = {"k": "thousand", "hazar": "thousand", "hazaar": "thousand", "l": "lakh", "lac": "lakh",
             "lpa": "lakh", "cr": "crore"}
SPOKEN = {"dedh": 1.5, "dhai": 2.5, "sava": 1.25}
UNIT_RE = r"(k|thousands?|hazaa?r|lakhs?|lacs?|l|crores?|cr|lpa)"
ZERO = re.compile(r"^(0|zero|nil|none|nothing( yet| so far)?|no( savings| emis?| cover| loans?)?|nahi|nahin|"
                  r"kuch nahi|not yet|abhi nahi)[.!]?$", re.IGNORECASE)
QUESTIONY = re.compile(r"\?|^(what|how|why|should|is|are|can|could|will|would|when|which|do|does|kya|kaise|"
                       r"kitna|kitne|kab|kyun|kaun)\b", re.IGNORECASE)
SKIP = re.compile(r"^(skip|pass|no idea|not sure|don'?t know|dont know|dunno|idk|pata nahi|nahi pata|"
                  r"maloom nahi|-|\?)[.!]?$", re.IGNORECASE)
INCOME = re.compile(r"\b(ctc|salary|earn|earns|earning|income|package|lpa|take ?home|in hand|in-hand|kamata|"
                    r"kamati|kamate|kamai|tankhwah|tankha|pagaar)\b", re.IGNORECASE)
CORRECTION = re.compile(r"\b(actually|sorry|correction|i meant|i mean|no wait|wait,? no|galti|change( my)?)\b", re.IGNORECASE)
FIELDS = [
    ("saved", re.compile(r"\b(saved|savings so far|total savings|so far|jama|accumulated)\b", re.IGNORECASE)),
    ("save", re.compile(r"\b(save|saving|savings|invest|investing|sip|bachat|bachata|bachati)\b", re.IGNORECASE)),
    ("spend", re.compile(r"\b(spend|spending|spends|expenses?|kharcha|kharch|budget)\b", re.IGNORECASE)),
    ("stop", re.compile(r"\b(retire|retirement|stop( working)?|optional|quit)\b", re.IGNORECASE)),
    ("age", re.compile(r"\b(i'?m|i am|age|umar|years old)\b", re.IGNORECASE)),
]
YES = re.compile(r"^(y|yes|yeah|yep|yup|sure|ok|okay|correct|right|that'?s right|thats right|looks right|"
                 r"all good|perfect|haan|han|ha|ji|ji haan|sahi|sahi hai|theek|theek hai|bilkul|go|go ahead|"
                 r"let'?s go|let'?s start|start)\b", re.IGNORECASE)
NO = re.compile(r"^(n|no|nope|nah|not now|later|maybe later|skip|nahi|nahin|na|abhi nahi|baad mein)\b", re.IGNORECASE)
WANTS = [
    ("book", re.compile(r"\b(book|booking|appointment|schedule|call me|a call|meet|meeting|talk to|speak to|"
                        r"baat karni|milna)\b", re.IGNORECASE)),
    ("check", re.compile(r"\b(money check|second look|check my (cover|cash|insurance)|check (cover|cash))\b", re.IGNORECASE)),
    ("share", re.compile(r"\b(share|send (this|it) to|whatsapp)\b", re.IGNORECASE)),
    ("thanks", re.compile(r"^(thanks|thank you|thx|ty|dhanyavaad|shukriya|great,? thanks|cool|nice|ok thanks)\W*$",
                          re.IGNORECASE)),
    ("topics", re.compile(r"^(common questions|questions|topics|menu|options|help)\W*$", re.IGNORECASE)),
]
EN_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70}
NUMBER_WORDS = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
                          r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
                          r"eighty|ninety|hundred|thousand|lakh|lakhs|crore|half|quarter|dedh|dhai|sava|aadha|ek|do|"
                          r"teen|char|chaar|paanch|das|bees|tees|chalis|pachas|saath|sattar)\b", re.IGNORECASE)


@dataclass(frozen=True)
class MoneyRead:
    text: str              # canonical words for money.parse_money, e.g. "1.5 lakh"
    value: float           # rupees, as read
    sure: bool             # False for a bare small number: ask "thousand or lakh?"
    period: str | None     # "month", "year" or None
    range: bool = False    # "20-25k": the middle was taken, and the reply says so


def _unit(u: str | None) -> str | None:
    if not u:
        return None
    u = u.lower()
    if u in UNIT:
        return u
    s = u.removesuffix("s")
    return s if s in UNIT else None


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def read_money(raw: str | None) -> MoneyRead | None:
    """Find an amount in free text, or None. "2 kids, we spend 40k" reads as 40k: a number with a unit wins."""
    t = re.sub(r"₹|\brs\.?|\binr\b|\brupees?\b", " ", str(raw or "").lower().replace(",", "")).strip()
    period = ("year" if re.search(r"\b(year|yearly|annual|annually|per annum|pa|lpa|ctc|package|salary per year)\b", t)
              else "month" if re.search(r"\b(month|monthly|pm|mahina|mahine)\b", t) else None)
    if ZERO.match(t):
        return MoneyRead("0", 0, True, period)
    m = re.search(rf"\b(dedh|dhai|sava)\s*{UNIT_RE}\b", t)
    if m:
        u = _unit(m.group(2))
        return MoneyRead(f"{SPOKEN[m.group(1)]} {UNIT_WORD.get(u, u)}", SPOKEN[m.group(1)] * UNIT[u], True, period)
    parts = re.findall(rf"(\d+(?:\.\d+)?)\s*{UNIT_RE}\b", t)
    joined = re.search(rf"(\d+(?:\.\d+)?)\s*{UNIT_RE}\s*(?:and\s+)?(\d+(?:\.\d+)?)\s*{UNIT_RE}\b", t)
    if joined and len(parts) >= 2:                      # "2 lakh 50 thousand", "1 crore 20 lakh": add them up
        (a, ua), (b, ub) = parts[0], parts[1]
        ua, ub = _unit(ua), _unit(ub)
        if ua and ub and ua != "lpa" and ub != "lpa" and UNIT[ua] > UNIT[ub]:
            total = float(a) * UNIT[ua] + float(b) * UNIT[ub]
            big = UNIT_WORD.get(ua, ua)
            return MoneyRead(f"{_fmt(round(total / UNIT[ua], 4))} {big}", total, True, period)
    rg = re.search(rf"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*{UNIT_RE}?\b", t)
    if rg and _unit(rg.group(3)):
        u = _unit(rg.group(3))
        mid = (float(rg.group(1)) + float(rg.group(2))) / 2
        return MoneyRead(f"{_fmt(mid)} {UNIT_WORD.get(u, u)}", mid * UNIT[u], True,
                         "year" if u == "lpa" else period, True)
    found = list(re.finditer(rf"(\d+(?:\.\d+)?)\s*{UNIT_RE}?\b", t))
    if not found:
        return None
    m = next((x for x in found if _unit(x.group(2))), None) or max(found, key=lambda x: float(x.group(1)))
    num, u = float(m.group(1)), _unit(m.group(2))
    if not u and 0 < num < 1000:
        return MoneyRead(m.group(1), num, False, period)
    text = f"{m.group(1)} {UNIT_WORD.get(u, u)}" if u else m.group(1)
    return MoneyRead(text, num * (UNIT[u] if u else 1), True, "year" if u == "lpa" else period)


def rupees(r: MoneyRead) -> int:
    """The one conversion to rupees: the canonical words go through money.parse_money."""
    return parse_money(r.text).rupees


def read_age(raw: str | None) -> int | None:
    """Two digits ("I'm 29", "29yrs"), or words ("thirty one", "thirty-one"). "1985" is not an age."""
    t = str(raw or "")
    if re.search(rf"\d\s*{UNIT_RE}\b", t.lower()):   # "CTC 18 lakh" or "80k" is money, never an age
        return None
    m = re.search(r"(?<!\d)(\d{2})(?!\d)", t)
    if m:
        return int(m.group(1))
    w = re.search(r"\b(twenty|thirty|forty|fifty|sixty|seventy)(?:[\s-]+(one|two|three|four|five|six|seven|eight|"
                  r"nine))?\b", t.lower())
    if w:
        return EN_TENS[w.group(1)] + (EN_UNITS[w.group(2)] if w.group(2) else 0)
    return None


LOSS = re.compile(r"\b(passed away|passed on|died|death|demise|expired|lost my|no more with us|funeral|widow(?:ed)?|"
                  r"guzar gay[ea]|nahi rah[ea]|swargwas|chal bas[ea])\b", re.IGNORECASE)


def mentions_loss(raw: str | None) -> bool:
    """Someone has died: "my father passed away", "lost my husband last year". Code decides, before anything else."""
    return bool(LOSS.search(str(raw or "")))


def is_income(raw: str | None) -> bool:
    return bool(INCOME.search(str(raw or "")))


def is_question(raw: str | None) -> bool:
    t = str(raw or "").strip()
    return len(t) > 6 and bool(QUESTIONY.search(t))


def is_skip(raw: str | None) -> bool:
    return bool(SKIP.match(str(raw or "").strip()))


def is_yes(raw: str | None) -> bool:
    return bool(YES.match(str(raw or "").strip()))


def is_no(raw: str | None) -> bool:
    return bool(NO.match(str(raw or "").strip()))


def wants(raw: str | None) -> str | None:
    """What they want next, if they said so plainly: book, check, share, thanks or topics."""
    t = str(raw or "").strip()
    for name, rx in WANTS:
        if rx.search(t):
            return name
    return None


def read_correction(raw: str | None) -> tuple[str, str] | None:
    """("spend", text) for "actually I spend 60k". Money fields need an amount, ages need an age."""
    t = str(raw or "")
    if not CORRECTION.search(t):
        return None
    for field, rx in FIELDS:
        if not rx.search(t):
            continue
        if (read_age(t) is None) if field in ("age", "stop") else (read_money(t) is None):
            continue
        return field, t
    return None


def has_number_words(raw: str | None) -> bool:
    return bool(NUMBER_WORDS.search(str(raw or "")))


def digits_from(source: str, candidate: str) -> bool:
    """True if every digit run in the candidate is in the source, or the source spells numbers in words.

    Used on the model's reading of a reply: it may turn "thirty one" into "31", but it may not invent a number
    the person never typed."""
    got = set(re.findall(r"\d+(?:\.\d+)?", candidate.replace(",", "")))
    have = set(re.findall(r"\d+(?:\.\d+)?", source.replace(",", "")))
    return got <= have or has_number_words(source)


# ---------- what-if in words: "what if I save 10k more and stop at 55?" ----------

WHATIF_CUE = re.compile(r"\b(what if|what happens if|suppose|agar|if i (?:save|invest|put|stop|retire|start|raise|"
                        r"increase|wait)|kya hoga)\b", re.IGNORECASE)
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "a": 1, "an": 1}


def read_whatif(raw: str | None) -> dict | None:
    """The levers a what-if names, or None if it isn't a what-if. Each lever is read on its own, so "save 10k more
    and retire at 55" gives both. Amounts go through the same reader as the five answers."""
    t = str(raw or "").lower().replace(",", "")
    if not WHATIF_CUE.search(t):
        return None
    out: dict = {}
    m = re.search(r"(?:retire|stop(?:\s+working)?|quit)\s+(?:work(?:ing)?\s+)?(?:at|by)\s+(?:age\s+)?(\d{2})\b", t)
    if m:
        out["stop_age"] = int(m.group(1))
    m = re.search(r"(\d{1,2})\s*(?:%|percent|per cent)", t)
    if m and re.search(r"\b(raise|increase|step|grow|hike|every year|each year|a year|yearly|annual)", t):
        out["step_up"] = int(m.group(1)) / 100
    m = re.search(r"\b(?:start|begin|wait|delay|after|in)\s+(?:for\s+)?(\d{1,2}|one|two|three|four|five|six|seven|"
                  r"eight|nine|ten|a|an)\s+years?\b", t)
    if m:
        out["delay"] = int(m.group(1)) if m.group(1).isdigit() else NUM_WORDS[m.group(1)]
    m = (re.search(rf"(?:save|invest|put|sip|add|extra|more)\D{{0,20}}?(\d+(?:\.\d+)?\s*{UNIT_RE}?)", t) or
         re.search(rf"(\d+(?:\.\d+)?\s*{UNIT_RE}?)\s*(?:more|extra|additional)\b", t))
    if m and re.search(r"\b(more|extra|additional|another|add|increase)\b", t):
        r = read_money(m.group(1))
        yearly = bool(re.search(r"\b(a year|per year|yearly|annually|every year|each year)\b", t)) and "step_up" not in out
        if r is not None and r.sure:
            out["extra"] = rupees(r) // (12 if (r.period == "year" or yearly) else 1)
        elif r is not None:
            out["unsure_amount"] = r.text
    return out
