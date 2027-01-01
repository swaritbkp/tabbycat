"""Facts a person drops in passing, read by rules: "my daughter is 5", "I moved to Pune", "my name is Rahul",
"what's my blood group?", "55 or 58". Each one gets a clear outcome, so nothing they say is silently lost:

    family(raw)      -> {"count": n | None, "ages": [..]}    kept (dependants and the youngest's age)
    city(raw)        -> ("Pune", "metro") | ("Dubai", None)  kept when it's a city we know, else asked again
    not_kept(raw)    -> "name" | "contact" | "health" | ...   never kept; they're told what is, and why
    asks_about(raw)  -> "age" | "city" | ... | "?blood group" a question about themselves; "?x" is one we can't know
    either(raw)      -> ("stop", "55", "58")                  two values at once; asked which, never guessed

All pure: no model, no store. The model never decides any of these; the rules are narrow on purpose, and anything
they don't match goes on to the usual handling.
"""
from __future__ import annotations

import re

from .. import calc
from . import nlu

COUNT = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "a": 1, "an": 1, "ek": 1, "do": 2, "teen": 3}
KID = r"(?:daughters?|sons?|kids?|child|children|babies|baby|boys?|girls?|twins|beti|beta|bachche|bacche)"
_AGE_AFTER = re.compile(rf"\b{KID}\s+(?:is|are|was|turned|just turned|has turned|aged|who is|who's)?\s*(?:now\s+)?"
                        rf"(\d{{1,2}}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b(?!\s*(?:k|lakh|%))",
                        re.IGNORECASE)
_AGE_BEFORE = re.compile(rf"\b(\d{{1,2}})[\s-]*(?:years?|yrs?|yr)?[\s-]*old\s+{KID}", re.IGNORECASE)
_HAVE = re.compile(rf"\b(?:i|we)\s+(?:have|got|have got)\s+(\d|one|two|three|four|five|a|an)\s+{KID}", re.IGNORECASE)
_NO_KIDS = re.compile(r"\b(?:i|we)\s+(?:have|got)\s+no\s+(?:kids|children|dependants)\b|\bno (?:kids|children) yet\b",
                      re.IGNORECASE)
_MINE = re.compile(rf"\b(?:my|our|mera|meri|mere)\b.*\b{KID}", re.IGNORECASE)
_NUMW = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_LIST = rf"(?P<ages>{_NUMW}(?:\s*(?:,|and|&)\s*{_NUMW})*)\b(?!\s*(?:k|lakh|%|years? of))"
_ADJ = r"(?:(?:little|elder|older|younger|eldest|youngest|only|baby|two|three|four|twin)\s+)*"
_POSS = r"\b(?:my|our|mera|meri|mere)\s+"
_OWN_KID = re.compile(rf"{_POSS}{_ADJ}{KID}\b(?!')", re.IGNORECASE)
_OWN_AGES = re.compile(rf"{_POSS}{_ADJ}{KID}\b(?!')\s*,?\s*(?:is|are|was|were|turned|just turned|has turned|aged|who is|"
                       rf"who's|who are)?\s*(?:now\s+)?(?:aged\s+)?{_LIST}", re.IGNORECASE)
_OWN_BEFORE = re.compile(rf"{_POSS}(?P<ages>\d{{1,2}})[\s-]*(?:years?|yrs?|yr)?[\s-]*old\s+{KID}", re.IGNORECASE)
_HAVE_AGES = re.compile(rf"\b(?:i|we)\s+(?:have|got|have got)\s+(?:\d|one|two|three|four|five|a|an)\s+{KID}\s*,?\s*"
                        rf"(?:aged|who are|who is|of ages?)\s+{_LIST}", re.IGNORECASE)
_HAVE_BEFORE = re.compile(rf"\b(?:i|we)\s+(?:have|got|have got)\s+(?:a|an|one)\s+(?P<ages>\d{{1,2}})[\s-]*"
                          rf"(?:years?|yrs?|yr)?[\s-]*old\s+{KID}", re.IGNORECASE)
_GROWN = re.compile(r"\b(?:earning|earn|working|employed|have jobs|has a job|settled|independent|married)\b",
                    re.IGNORECASE)
_SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12}

_MOVED = re.compile(r"\b(?:moved|shifted|relocated|moving|shifting|relocating|transferred)\s+(?:back\s+)?to\s+"
                    r"([A-Za-z][A-Za-z .]{1,30}?)(?:\s+(?:now|recently|last \w+|this \w+|for work))?\s*[.!]?$", re.IGNORECASE)
_LIVE = re.compile(r"\b(?:i|we)\s+(?:live|stay|am based|are based|'m based|'re based|work and live)\s+in\s+"
                   r"([A-Za-z][A-Za-z .]{1,30}?)(?:\s+(?:now|these days))?\s*[.!]?$", re.IGNORECASE)
_NOW_IN = re.compile(r"\b(?:i'?m|i am|we'?re|we are)\s+(?:now\s+)?in\s+([A-Za-z][A-Za-z .]{1,30}?)\s+now\s*[.!]?$",
                     re.IGNORECASE)

_NOT_KEPT = [
    ("name", re.compile(r"\b(my name is|my name's|i am called|i'm called|call me|mera naam|this is \w+ here)\b", re.IGNORECASE)),
    ("contact", re.compile(r"\bmy\s+(e-?mail|phone|mobile|cell|number|whatsapp|address|home address)(\s+(number|id))?\s+(is|:)",
                           re.IGNORECASE)),
    ("id", re.compile(r"\bmy\s+(pan|aadhaa?r|passport|bank account|account number|ifsc|upi)(\s+(number|id|card))?\s+(is|:)", re.IGNORECASE)),
    ("health", re.compile(r"\b(my blood group|blood group is|i (have|am|was|got) (diabetic|diabetes|bp|high bp|blood pressure|"
                          r"cancer|asthma|thyroid|depression|anxiety|pregnant)|diagnosed with)\b", re.IGNORECASE)),
    ("work", re.compile(r"\b(i work (at|for|in|as)|my (job|company|employer|boss|designation|office) is|"
                        r"i am an? (doctor|engineer|teacher|lawyer|nurse|developer|manager|banker|consultant|analyst))\b", re.IGNORECASE)),
    ("belief", re.compile(r"\b(my (religion|caste|party)|i (vote|voted) for)\b", re.IGNORECASE)),
    ("taste", re.compile(r"\bmy (favou?rite|fav)\b", re.IGNORECASE)),
]

_SELF_Q = re.compile(r"^\s*(?:and\s+)?(?:so\s+)?(?:what(?:'s| is| was| are)|do you (?:know|remember|have)|tell me|remind me(?: of)?)"
                     r"\s+(?:my|mera|meri|mere)\s+([a-z' ]{2,30}?)\s*\??\s*$", re.IGNORECASE)
_HOW_OLD_ME = re.compile(r"^\s*how old am i\s*\??\s*$", re.IGNORECASE)
_HOW_OLD_KID = re.compile(rf"^\s*how old (?:is|are) my {KID}\s*\??\s*$", re.IGNORECASE)
_HOW_MANY_KIDS = re.compile(rf"^\s*how many {KID} do (?:i|we) have\s*\??\s*$", re.IGNORECASE)
_WHERE_LIVE = re.compile(r"^\s*(?:where do i live|which city (?:do i live in|am i in))\s*\??\s*$", re.IGNORECASE)
_WHAT_NAME = re.compile(r"^\s*(?:who am i|what(?:'s| is) my name|do you know my name|mera naam kya hai)\s*\??\s*$", re.IGNORECASE)
NOUNS = {
    "age": "age", "spend": "spend", "spending": "spend", "expenses": "spend", "monthly spend": "spend",
    "home spend": "spend", "budget": "spend", "saving": "save", "monthly saving": "save", "sip": "save",
    "savings": "saved", "savings so far": "saved", "total savings": "saved", "retirement age": "stop",
    "stop age": "stop", "goal age": "stop", "target age": "stop", "equity": "equity", "share in equity": "equity",
    "city": "city", "location": "city", "family": "dependants", "kids": "dependants", "children": "dependants",
    "dependants": "dependants", "daughter's age": "dependants", "son's age": "dependants", "goal": "goals",
    "goals": "goals", "promise": "pledge", "pledge": "pledge", "saving promise": "pledge", "risk": "risk",
    "risk profile": "risk", "holdings": "holdings", "investments": "holdings",
}
# Things about Hello60's own output, not about them: those go to the usual answers, never to "I don't know".
PRODUCT = re.compile(r"\b(sixty|plan|gap|freedom|range|corpus|target|result|score|code|return code|number|numbers|"
                     r"options?|next step|meeting|booking|call|letter|check|brief|report)\b", re.IGNORECASE)


def _n(w: str) -> int | None:
    w = w.lower()
    return int(w) if w.isdigit() else _SMALL.get(w) or COUNT.get(w)


def family(raw: str | None) -> dict | None:
    """Their own children and their ages (Pankaj 5). "my friend's daughter" is someone else's; the possessive has to
    sit right before the child word. Each age named is one child, so "are 25 and 28" is two. grown is True when an age
    is 18 or more or the words say they earn, so the chat asks whether they still depend on this income."""
    t = str(raw or "")
    if _NO_KIDS.search(t):
        return {"count": 0, "ages": [], "grown": False}
    ages: list[int] = []
    taken: list[tuple[int, int]] = []
    for rx in (_OWN_AGES, _OWN_BEFORE, _HAVE_AGES, _HAVE_BEFORE):
        for m in rx.finditer(t):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append(m.span())
            ages += [a for a in (_n(w) for w in re.split(r"\s*(?:,|and|&)\s*", m.group("ages").strip())) if a is not None]
    ages = [a for a in ages if 0 <= a <= 40]
    have = _HAVE.search(t)
    count = _n(have.group(1)) if have else 1 if _HAVE_BEFORE.search(t) else None
    if count is None and not ages:
        return None
    if count is not None and count > 10:
        return None
    own = any(_OWN_KID.search(t[a:b]) or _HAVE.search(t[a:b]) or _HAVE_BEFORE.search(t[a:b]) for a, b in taken) or have
    grown = any(a >= 18 for a in ages) or bool(own and _GROWN.search(t))
    return {"count": count, "ages": ages, "grown": grown}


def city(raw: str | None) -> tuple[str, str | None] | None:
    """Where they live now: ("Pune", "metro"), or (name, None) for a place outside the city lists."""
    t = str(raw or "").strip()
    m = _MOVED.search(t) or _LIVE.search(t) or _NOW_IN.search(t)
    if not m:
        return None
    name = re.sub(r"\s+", " ", m.group(1)).strip(" .").lower()
    if not name or len(name.split()) > 3 or name in ("a new city", "another city", "a new place", "the city"):
        return None
    tier = "metro" if name in calc.METRO else "tier2" if name in calc.TIER2 else None
    return name.title(), tier


_PLAIN_AGE = re.compile(r"^\s*(?:i'?m|i\s+am|my\s+age\s+is|age)\s+(\d{2})(?:\s*(?:years?|yrs?)(?:\s+old)?)?"
                        r"(?:\s*(?:now|btw|by the way|actually|already|[,.!]))*\s*$", re.IGNORECASE)


def plain_age(raw: str | None) -> int | None:
    """"I'm 61", "my age is 61", "I am 61 years old": an age said on its own, with no "actually"."""
    m = _PLAIN_AGE.match(str(raw or ""))
    return int(m.group(1)) if m else None


def not_kept(raw: str | None) -> str | None:
    t = str(raw or "")
    return next((kind for kind, rx in _NOT_KEPT if rx.search(t)), None)


def asks_about(raw: str | None) -> str | None:
    """What they ask about themselves: a slot or extra name, or "?thing" for something Hello60 never keeps."""
    t = str(raw or "").strip()
    if _HOW_OLD_ME.match(t):
        return "age"
    if _HOW_OLD_KID.match(t) or _HOW_MANY_KIDS.match(t):
        return "dependants"
    if _WHERE_LIVE.match(t):
        return "city"
    if _WHAT_NAME.match(t):
        return "?name"
    m = _SELF_Q.match(t)
    if not m:
        return None
    noun = re.sub(r"\s+", " ", m.group(1).strip().lower())
    if noun in NOUNS:
        return NOUNS[noun]
    if PRODUCT.search(noun):
        return None
    return "?" + noun


_TWO = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?\s*(?:k|lakh|lakhs|l|thousand|cr|crore)?)\s*(?:or|ya|/|or maybe|maybe)\s*"
                  r"(\d+(?:\.\d+)?\s*(?:k|lakh|lakhs|l|thousand|cr|crore)?)(?![\d.])", re.IGNORECASE)


def either(raw: str | None, field_hint: str | None = None) -> tuple[str, str, str] | None:
    """"55 or 58", "50 or 60k a month": two values for one answer. The field comes from the words, else the hint."""
    t = str(raw or "")
    m = _TWO.search(t)
    if not m:
        return None
    field = next((f for f, rx in nlu.FIELDS if rx.search(t)), field_hint)
    if field is None:
        return None
    a, b = m.group(1).strip(), m.group(2).strip()
    if field in ("age", "stop"):
        x, y = nlu.read_age(a), nlu.read_age(b)
        if x is None or y is None or x == y:
            return None
        return field, str(x), str(y)
    unit = re.search(r"(k|lakh|lakhs|l|thousand|cr|crore)$", b, re.IGNORECASE)
    if unit and not re.search(r"[a-z]$", a, re.IGNORECASE):
        a = a + " " + unit.group(1)                     # "50 or 60k" means 50k or 60k
    ra, rb = nlu.read_money(a), nlu.read_money(b)
    if ra is None or rb is None or nlu.rupees(ra) == nlu.rupees(rb):
        return None
    return field, a, b
