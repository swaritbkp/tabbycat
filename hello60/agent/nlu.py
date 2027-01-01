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
from itertools import pairwise

from ..money import parse_money

UNIT = {"k": 1e3, "thousand": 1e3, "hazar": 1e3, "hazaar": 1e3, "l": 1e5, "lac": 1e5, "lakh": 1e5,
        "cr": 1e7, "crore": 1e7, "lpa": 1e5}
UNIT_WORD = {"k": "thousand", "hazar": "thousand", "hazaar": "thousand", "l": "lakh", "lac": "lakh",
             "lpa": "lakh", "cr": "crore"}
# Hindi counting, 1 to 99, as people spell it on a phone. Read only when a unit follows ("do lakh"), because "do",
# "bara" and "sola" mean other things in other places.
HINDI = {w: n for n, words in {
    1: "ek", 2: "do", 3: "teen tin", 4: "char chaar", 5: "paanch panch", 6: "che chhe chah chhah", 7: "saat",
    8: "aath", 9: "nau", 10: "das dus", 11: "gyarah gyara", 12: "barah baarah bara", 13: "terah tera",
    14: "chaudah chauda", 15: "pandrah pandra", 16: "solah sola", 17: "satrah satra", 18: "atharah athara attharah",
    19: "unnis", 20: "bees bis", 21: "ikkis", 22: "bais baais", 23: "teis", 24: "chaubis", 25: "pachis pachees pacchis",
    26: "chhabbis chabbis", 27: "sattais", 28: "atthais athais", 29: "untis", 30: "tees tis", 31: "ikattis",
    32: "battis", 33: "taintis", 34: "chauntis", 35: "paintis", 36: "chhattis chattis", 37: "saintis", 38: "adtis",
    39: "untalis", 40: "chalis chalees chaalis", 41: "iktalis", 42: "bayalis", 43: "taintalis", 44: "chauvalis",
    45: "paintalis", 46: "chhiyalis", 47: "saintalis", 48: "adtalis", 49: "unchas", 50: "pachas pachaas",
    51: "ikyavan", 52: "bavan bawan", 53: "tirpan", 54: "chauvan", 55: "pachpan", 56: "chhappan chappan",
    57: "sattavan", 58: "atthavan", 59: "unsath", 60: "saath sath", 61: "iksath", 62: "basath", 63: "tirsath",
    64: "chausath", 65: "painsath", 66: "chhiyasath", 67: "sadsath", 68: "adsath", 69: "unhattar", 70: "sattar",
    71: "ikhattar", 72: "bahattar", 73: "tihattar", 74: "chauhattar", 75: "pachhattar pachattar pichattar",
    76: "chhihattar", 77: "satattar", 78: "athhattar", 79: "unasi", 80: "assi", 85: "pachasi", 90: "nabbe",
    95: "pachanve", 99: "ninyanve"}.items() for w in words.split()}
SPOKEN = {"dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "aadha": 0.5, "adha": 0.5, "sava": 1.25, "pauna": 0.75, "paune": 0.75}
QUARTERS = {"paune": -0.25, "sava": 0.25, "sadhe": 0.5, "saadhe": 0.5}     # "paune do" is a quarter less than two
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
    ("age", re.compile(r"\b(i'?m|i am|age|umar|years old|turned)\b", re.IGNORECASE)),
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
EN_COUNT = EN_UNITS | {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
                       "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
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
    parts: tuple[int, ...] = ()    # "7 lakh in PF and 3 lakh in FD": what was added up, and the reply shows it
    unclear: bool = False  # several amounts that can't safely be made into one: ask for one total, never pick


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


NUM_RE = r"(\d+(?:\.\d+)?)"
WORD_UNIT = r"(?=\s*(?:thousands?|hazaa?r|lakhs?|lacs?|crores?)\b)"
_ALT = "|".join
_COUNT_RE = rf"(\d+(?:\.\d+)?|{_ALT(sorted({**HINDI, **EN_COUNT}, key=len, reverse=True))})"
_TENS_RE = rf"\b({_ALT(EN_TENS | {'eighty': 80, 'ninety': 90})})(?:[\s-]+({_ALT(EN_UNITS)}))?{WORD_UNIT}"
_AMOUNT = re.compile(rf"(?<![\d.]){NUM_RE}\s*{UNIT_RE}?(?![\w%]|\.\d)")
_ADDS = re.compile(r"\b(and|plus|aur|also)\b|[+&]", re.IGNORECASE)
_EITHER = re.compile(r"\b(or|ya|not|nahi|nahin|earlier|before|previously|used to|instead|but|was|were|went|gone|rose|"
                     r"increased|minus|less|except)\b", re.IGNORECASE)
_WITHIN = re.compile(r"\b(including|includes|incl|inclusive of|of which|out of which|in which)\b", re.IGNORECASE)
_ONE_KIND = [re.compile(p) for p in (r"\b(spend|spending|expenses?|kharcha)\b", r"\b(save|saving|invest|investing)\b",
                                     r"\b(earn|earning|income|salary)\b")]
_YEARLY = r"\b(year|yearly|annual|annually|per annum|pa|lpa|ctc|package|salary per year)\b"
_MONTHLY = r"\b(month|monthly|pm|mahina|mahine)\b"


def _count(w: str) -> float:
    return HINDI.get(w) or EN_COUNT.get(w) or float(w)


def spoken_to_digits(t: str) -> str:
    """"paune do lakh" to "1.75 lakh", "pachpan hazaar" to "55 hazaar", "forty five thousand" to "45 thousand"."""
    t = re.sub(rf"\b({_ALT(QUARTERS)})\s+{_COUNT_RE}{WORD_UNIT}",
               lambda m: _fmt(_count(m.group(2)) + QUARTERS[m.group(1)]), t)
    t = re.sub(rf"\b({_ALT(SPOKEN)}){WORD_UNIT}", lambda m: _fmt(SPOKEN[m.group(1)]), t)
    t = re.sub(rf"\b{_COUNT_RE}\s+and\s+a\s+half{WORD_UNIT}", lambda m: _fmt(_count(m.group(1)) + 0.5), t)
    t = re.sub(rf"\bhalf\s+(?:a|an)\s+(?={UNIT_RE}\b)", "0.5 ", t)
    t = re.sub(_TENS_RE, lambda m: str({**EN_TENS, "eighty": 80, "ninety": 90}[m.group(1)] +
                                       (EN_UNITS[m.group(2)] if m.group(2) else 0)), t)
    return re.sub(rf"\b{_COUNT_RE}{WORD_UNIT}", lambda m: _fmt(_count(m.group(1))), t)


def _words(value: float) -> str:
    """Plain rupees that money.parse_money reads back to the same value."""
    return str(round(value))


def _read_range(t: str, period: str | None) -> tuple[MoneyRead, int, int] | None:
    """"20-25k", "20k to 30k", "between 15 and 18 thousand": the middle, marked as a range."""
    side = rf"{NUM_RE}\s*{UNIT_RE}?"
    m = (re.search(rf"\bbetween\s+{side}\s*(?:and|to|-|–)\s*{side}(?!\w)", t) or
         re.search(rf"(?<![\d.]){side}\s*(?:-|–|to|se)\s*{side}(?!\w)", t))
    if not m:
        return None
    a, ua, b, ub = float(m.group(1)), _unit(m.group(2)), float(m.group(3)), _unit(m.group(4))
    if not ub and (ua or a < 1000 or b < 1000):
        return None
    lo, hi = a * UNIT.get(ua or ub or "", 1), b * UNIT.get(ub or "", 1)
    if lo > hi:
        return None
    mid = (lo + hi) / 2
    return MoneyRead(_words(mid), mid, True, "year" if "lpa" in (ua, ub) else period, True), m.start(), m.end()


def _amounts(t: str) -> list[tuple[float, int, int]]:
    """Every amount in the text with its place: "2 lakh 50 thousand" is one, a year such as 2019 is none."""
    out: list[tuple[float, int, int]] = []
    last_unit = 0.0
    for m in _AMOUNT.finditer(t):
        num, u = float(m.group(1)), _unit(m.group(2))
        if not u and (num < 1000 or 1950 <= num < 2100):
            continue
        size = UNIT[u] if u else 1
        if (out and u and u != "lpa" and last_unit > size and num * size < last_unit
                and not t[out[-1][2]:m.start()].strip()):
            out[-1] = (out[-1][0] + num * size, out[-1][1], m.end())
        else:
            out.append((num * size, m.start(), m.end()))
        last_unit = size if u != "lpa" else 0.0
    return out


def _combine(t: str, found: list[tuple[float, int, int]], period: str | None) -> MoneyRead:
    """Several amounts in one reply: add them when they are plainly parts, otherwise say it's unclear."""
    unclear = MoneyRead("", 0, False, period, unclear=True)
    values = [v for v, _, _ in found]
    gaps = [t[a[2]:b[1]] for a, b in pairwise(found)]
    if _WITHIN.search(gaps[0]) and len(found) == 2 and values[0] >= values[1]:
        return MoneyRead(_words(values[0]), values[0], True, period)            # "60k including 18k EMI"
    whole = bool(re.search(r"\b(total|altogether|in all|kul)\b", t))
    if whole and len(values) >= 3 and max(values) * 2 == sum(values):           # the total and its parts
        return MoneyRead(_words(max(values)), max(values), True, period)
    mixed = bool(re.search(_YEARLY, t) and re.search(_MONTHLY, t))
    if (mixed or _EITHER.search(t[found[0][1]:]) or sum(bool(rx.search(t)) for rx in _ONE_KIND) > 1
            or whole or not _ADDS.search(gaps[-1])
            or not all(_ADDS.search(g) or "," in g for g in gaps)):
        return unclear
    total = sum(values)
    return MoneyRead(_words(total), total, True, period, parts=tuple(round(v) for v in values))


def read_money(raw: str | None) -> MoneyRead | None:
    """Find an amount in free text, or None. "2 kids, we spend 40k" reads as 40k: a number with a unit wins."""
    t = re.sub(r"(?<=\d),(?=\d)", "", str(raw or "").lower())
    t = spoken_to_digits(re.sub(r"₹|\brs\.?|\binr\b|\brupees?\b", " ", t)).strip()
    period = "year" if re.search(_YEARLY, t) else "month" if re.search(_MONTHLY, t) else None
    if ZERO.match(t):
        return MoneyRead("0", 0, True, period)
    if re.search(r"\d{16}", t):                          # not an amount anyone means
        return None
    ranged = _read_range(t, period)
    found = _amounts(t)
    if ranged:
        inside = [f for f in found if ranged[1] <= f[1] < ranged[2]]
        moved = re.search(r"\b(went|gone|rose|increased|raised)\b", t)
        return MoneyRead("", 0, False, period, unclear=True) if moved or len(found) > len(inside) else ranged[0]
    if len(found) > 1:
        return _combine(t, found, period)
    if found:
        value, a, b = found[0]
        return MoneyRead(_words(value), value, True, "year" if "lpa" in t[a:b] else period)
    small = [float(m.group(1)) for m in _AMOUNT.finditer(t)]
    if not small:
        return None
    num = max(small)
    return MoneyRead(_fmt(num), num, not 0 < num < 1000, period)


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


def read_years(raw: str | None) -> int | None:
    """A number of years: "2", "5 years", "in 3 yrs", "five", "twelve years", "twenty five". Money is never years."""
    t = str(raw or "").lower()
    if re.search(rf"\d\s*{UNIT_RE}\b", t):
        return None
    m = re.search(r"(?<![\d.])(\d{1,2})(?![\d.])", t)
    if m:
        return int(m.group(1))
    w = re.search(r"\b(twenty|thirty)(?:[\s-]+(one|two|three|four|five|six|seven|eight|nine))?\b", t)
    if w:
        return EN_TENS[w.group(1)] + (EN_UNITS[w.group(2)] if w.group(2) else 0)
    w = re.search(r"\b(" + "|".join(EN_COUNT) + r")\b", t)
    return EN_COUNT[w.group(1)] if w else None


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


def is_enough(raw: str | None) -> bool:
    """"That's enough", typed instead of tapped."""
    return bool(re.match(r"^(ok(?:ay)?,? )?(that'?s|thats|that is|this is)? ?(enough|all|it|bas)( for now| now| thanks)?[.!]?$",
                         str(raw or "").strip(), re.IGNORECASE))


def wants(raw: str | None) -> str | None:
    """What they want next, if they said so plainly: book, check, share, thanks or topics."""
    t = str(raw or "").strip()
    for name, rx in WANTS:
        if rx.search(t):
            return name
    return None


# A fact that changed, said as a plain statement: "I spend 70k now", "my expenses went up to 70k", "update my
# savings to 9 lakh", "I turned 32". A question or a what-if is never one.
CHANGED_NOW = re.compile(r"^\s*(i|we|my|our|mera|meri|mere|hamara|hamari|main|hum)\b.*\b(now|these days|nowadays|"
                         r"any ?more|this year|currently|ab|abhi)\b", re.IGNORECASE)
CHANGE_VERB = re.compile(r"\b(update|change|set|make it|went up|gone up|go up|came down|come down|went down|gone down|"
                         r"increased|decreased|rose|dropped|fell|raised|reduced|cut|is now|are now|has become|became|"
                         r"turned|bumped|moved to|badh|badha|ghat|ghata)\b", re.IGNORECASE)
FROM_TO = re.compile(r"\bfrom\b.+?\bto\b(?P<new>.+)$", re.IGNORECASE)


def _new_value(t: str) -> str:
    """"went up from 60k to 70k" -> the part after "to", so the new amount is the one read."""
    m = FROM_TO.search(t)
    return m.group("new") if m else t


BY = re.compile(r"\bby\b(?P<amt>.+?)(?=\s+to\s+(?:₹|rs\.?\s*|inr\s*)?\d|$)", re.IGNORECASE)
# "went up by 10k to 70k" or "went up to 70k by 10k": the amount it is now, which wins over the difference.
TO_NOW = re.compile(r"\bto\s+(?P<new>(?:₹|rs\.?\s*|inr\s*)?\d.*?)(?=\s+by\b|$)", re.IGNORECASE)
UP = re.compile(r"\b(up|increas\w*|rose|rise|raised?|grew|grown|more|added|hiked?|badh\w*|higher)\b", re.IGNORECASE)
DOWN = re.compile(r"\b(down|decreas\w*|dropped|drop|fell|fall|cut|reduc\w*|less|lower\w*|ghat\w*)\b", re.IGNORECASE)
# "I now spend 5k on petrol": an amount for one item, which must never replace the home's whole spend.
ITEM = re.compile(r"\d[\d.,]*\s*(k|lakh|lac|thousand|crore|cr)?\b[^.?!]*?\b(on|for|towards)\s+(?!(a|an|the|per|each|"
                  r"every|everything|all|total|home|household|living|family|my family|us|month|year|now)\b)[a-z]",
                  re.IGNORECASE)


@dataclass(frozen=True)
class Change:
    """A changed answer: the field, the text holding the amount, and how it applies: "to" (the new amount), "up" or
    "down" (by that much), or "item" (one item's cost, not the field's total)."""
    field: str
    text: str
    mode: str = "to"


# Pankaj (Jan 1): pay, or a budget for one event, is never spend, save or savings, whatever the model picked.
EVENT_BUDGET = re.compile(r"\b(shaadi|shadi|wedding|marriage|vivah|trip|travel|vacation|holiday|tour|car|bike|house|"
                          r"flat|plot|home loan|education|padhai|college|school|fees?|party|function)\b[^.?!]{0,30}"
                          r"\bbudget\b|\bbudget\b[^.?!]{0,20}\b(for|of)\s+(the\s+|my\s+|her\s+|his\s+)?"
                          r"(shaadi|wedding|marriage|trip|vacation|holiday|car|house|flat|education|college)\b",
                          re.IGNORECASE)
FIELD_WORD = re.compile(r"\b(spend|spending|spends|expenses?|kharcha|kharch|save|saving|savings|invest|investing|sip|"
                        r"bachat|bachata|bachati|saved|so far|jama)\b", re.IGNORECASE)


# An amount said on its own, as the answer to a question: "30k", "₹30,000", "around 30k a month", "30 hazaar".
BARE_AMOUNT = re.compile(r"^(?:about|around|approx\.?|roughly|lagbhag|takriban|abhi|now|ab)?\s*(?:₹|rs\.?\s*)?"
                         r"\d[\d,]*(?:\.\d+)?\s*(?:k|thousand|hazaa?r|lakhs?|lacs?|l)?\s*"
                         r"(?:a month|per month|/month|monthly|mahina|mahine|har mahine|pm)?\s*(?:hai|now|ab)?\s*[.!]?$",
                         re.IGNORECASE)


def about_pay(raw: str | None) -> bool:
    """Their pay, with no spend or saving word: "meri salary 2.4 nahi, 2.8 lakh hai", "ab in-hand 1.2 lakh hai"."""
    t = str(raw or "")
    return bool(INCOME.search(t)) and not FIELD_WORD.search(t) and read_money(t) is not None


def read_change(raw: str | None, field: str | None = None) -> Change | None:
    """A changed answer in their words. With field (the model chose it), the rules still read the amount; without,
    the message must also say it changed ("actually", "now", "went up", ...). Questions and what-ifs never count.
    Pay is its own kind ("pay"), and a budget for one event is not a change at all."""
    t = str(raw or "")
    if about_pay(t):
        return Change("pay", t, "pay")
    if EVENT_BUDGET.search(t):
        return None
    if field is None:
        plain = not is_question(t) and not WHATIF_CUE.search(t)
        if not CORRECTION.search(t) and not (plain and (CHANGED_NOW.search(t) or CHANGE_VERB.search(t))):
            return None
    by = BY.search(t)
    for f, rx in FIELDS:
        if field is not None and f != field:
            continue
        if field is None and not rx.search(t):
            continue
        if f in ("spend", "save") and ITEM.search(t):
            return Change(f, t, "item")
        now = TO_NOW.search(t) if by else None
        if by and now and f not in ("age", "stop") and read_money(now.group("new")) is not None:
            new = now.group("new")
            return Change("saved" if f == "save" and _total_savings(t, new) else f, new, "to")
        if by and f not in ("age", "stop") and read_money(by.group("amt")) is not None:
            head = t[:by.start()]
            way = "up" if UP.search(head) else "down" if DOWN.search(head) else None
            if way is None:
                return None
            target = "saved" if f == "save" and _total_savings(t, by.group("amt")) else f
            return Change(target, by.group("amt"), way)
        new = _new_value(t)
        if (read_age(new) is None) if f in ("age", "stop") else (read_money(new) is None):
            continue
        return Change("saved" if f == "save" and _total_savings(t, new) else f, new, "to")
    return None


def _total_savings(t: str, amount: str) -> bool:
    """"My savings" with no "a month" is the total saved, not the monthly saving."""
    m = read_money(amount)
    return bool(re.search(r"\bsavings\b", t, re.IGNORECASE)) and not re.search(
        r"\b(save|saving|sip|invest\w*)\b", t, re.IGNORECASE) and m is not None and m.period is None


def read_correction(raw: str | None) -> tuple[str, str] | None:
    """("spend", text) for "actually I spend 60k", "I spend 70k now" or "my expenses went up to 70k"."""
    c = read_change(raw)
    return (c.field, c.text) if c else None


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


# "never invest another rupee", "stop my SIP", "no more saving": the opposite of saving more.
NO_NEW_SAVING = re.compile(
    r"\b(?:never|not|don'?t|do not|won'?t|without)\b(?:(?!\band\b)[^.?]){0,12}\b(?:invest|investing|save|saving|"
    r"put(?:ting)? in|add|adding)\b|\bstop(?:ped)?\s+(?:my\s+)?(?:invest|saving|sip)|"
    r"\bno (?:more|new|further|fresh) (?:invest|saving|sip)", re.IGNORECASE)
_WHATIF_SAVE = rf"{NUM_RE}\s*{UNIT_RE}?(?![\w%]|\.\d|\s*(?:%|percent|per cent|years?|yrs?)\b)"
_WHATIF_FILL = (r"(?:\s+(?:of|by|about|around|say|just|maybe|a|my|sip|saving|savings|investment|investments|"
                r"monthly|only))*\s+")


def no_new_saving(raw: str | None) -> bool:
    """A what-if about saving nothing more: "suppose I never invest another rupee, is it enough?"."""
    t = str(raw or "")
    return bool(re.search(r"\b(if i|suppose|agar)\b", t, re.IGNORECASE) and NO_NEW_SAVING.search(t)
                and not re.search(r"\b(should|market|for (?:\d+|a|one|two|three) (?:months?|years?))\b", t, re.IGNORECASE))


def says_how_often(raw: str | None) -> bool:
    """"5 lakh more a month" says how often; "5 lakh more" doesn't, and could be a one-time amount."""
    return bool(re.search(r"\b(a|per|every|each) (month|year)\b|\b(monthly|yearly|sip)\b", str(raw or ""), re.IGNORECASE))


def read_whatif(raw: str | None) -> dict | None:
    """The levers a what-if names, or None if it isn't a what-if. Each lever is read on its own, so "save 10k more
    and retire at 55" gives both. Amounts go through the same reader as the five answers."""
    t = str(raw or "").lower().replace(",", "")
    if not WHATIF_CUE.search(t) or NO_NEW_SAVING.search(t):
        return None
    t = spoken_to_digits(t)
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
    # The amount must sit next to the word that makes it extra: "is 18 lakh enough" is not 18 lakh more.
    to = re.search(rf"\b(?:save|saving|savings|invest|sip|increase|raise|step up)\b[^.?\d]{{0,25}}\bto\s+{_WHATIF_SAVE}", t)
    m = (to or re.search(rf"\b(?:extra|additional|another|more|add|increase|raise){_WHATIF_FILL}{_WHATIF_SAVE}", t) or
         re.search(rf"{_WHATIF_SAVE}\s*(?:(?:a|per|every|each) (?:month|year)\s+)?(?:more|extra|additional)\b(?!\s+than)", t))
    if m:
        r = read_money(f"{m.group(1)} {m.group(2) or ''}")
        yearly = bool(re.search(r"\b(a year|per year|yearly|annually|every year|each year)\b", t)) and "step_up" not in out
        if r is not None and r.sure:
            out["save_total" if to else "extra"] = rupees(r) // (12 if (r.period == "year" or yearly) else 1)
        elif r is not None:
            out["unsure_amount"] = r.text
    return out


# ---------- memory (memory.py): "forget my savings", "forget me", "what do you remember?", "remember me" ----------

# Without the model, only a plain request to forget counts: it starts with the verb (after "please", "can you"...)
# and names what to forget. "If I stop saving...", "can I delete my loan", "forget about retirement" and "don't keep
# me waiting" are not requests. Every forget is asked first anyway.
FORGET_REQUEST = re.compile(r"^\s*(please\s+|kindly\s+|can you\s+|could you\s+|pls\s+)?(forget|erase|delete|remove|"
                            r"wipe|drop|clear|unsave)\s+(?!about\b|it\b|that\b)(?P<what>.+)$|^\s*(please\s+)?"
                            r"(don'?t|do not|stop|no longer)\s+(?:(?:remember(?:ing)?)\s+(?P<what2>(me|my|anything|everything|what)\b.*)|"
                            r"(?:stor(?:e|ing)|sav(?:e|ing)|keep(?:ing)?)\s+(?P<what4>(my|anything|everything)\b.*))$|(?P<what3>^\s*(sab|sab kuch|mera data)\s+"
                            r"(bhool|mita|hata)\w*.*)$", re.IGNORECASE)
FORGET_ALL = re.compile(r"\b(me|everything|all of it|all my (answers|data|details|numbers)|"
                        r"my (data|details|answers|numbers|memory|record|records|info\w*)|about me|what you (know|have|"
                        r"remember|kept)|whatever you (know|have|remember|kept)|sab kuch|sab)\b", re.IGNORECASE)
FORGET_SLOTS = [
    ("stop", re.compile(r"\b(stop(ping)? age|stop working|retire\w* age|retire\w*|optional|freedom age)\b", re.IGNORECASE)),
    ("saved", re.compile(r"\b(savings|saved|so far|corpus|total|jama|nest egg)\b", re.IGNORECASE)),
    ("save", re.compile(r"\b(saving|save|sips?|invest\w*|bachat|monthly saving)\b", re.IGNORECASE)),
    ("spend", re.compile(r"\b(spend\w*|expenses?|kharch\w*|budget)\b", re.IGNORECASE)),
    ("age", re.compile(r"\b(age|how old|umar)\b(?! (i'?d|to|when|work))", re.IGNORECASE)),
    ("equity", re.compile(r"\b(shares?|equity|stocks?)\b", re.IGNORECASE)),
    # plan details kept with the same consent (memory v2)
    ("dependants", re.compile(r"\b(kids?|children|child|daughters?|sons?|family|dependants?)\b", re.IGNORECASE)),
    ("city", re.compile(r"\b(city|where i live|location)\b", re.IGNORECASE)),
    ("goals", re.compile(r"\b(goals?)\b", re.IGNORECASE)),
    ("pledge", re.compile(r"\b(promise|pledge|step[- ]?up)\b", re.IGNORECASE)),
    ("risk", re.compile(r"\b(risk( profile)?)\b", re.IGNORECASE)),
    ("holdings", re.compile(r"\b(holdings|what i own|my funds|my investments|portfolio)\b", re.IGNORECASE)),
    ("topics", re.compile(r"\b(topics|my questions|what i asked)\b", re.IGNORECASE)),
]


# Pankaj (Jan 1): a short message that plainly asks to forget the person, anywhere in it, in English or Hinglish
# ("Mera sab data mita do, forget me please", "Please meri saari details delete kar do, forget me"). The model that
# reads forget requests doesn't run during the five questions, so these rules must catch them there.
FORGET_ME = re.compile(r"\bforget me\b(?!\s+not)|\b(delete|erase|wipe|remove)\s+(all\s+)?(of\s+)?(my|meri|mera|mere)\s+"
                       r"(info\w*|data|details|record\w*|everything)\b|\b(data|details|info|sab kuch|sab)\s+"
                       r"(mita|delete|hata|bhool|clear)\w*(\s+(do|dijiye|kar\s+do|kardo|jao|jaiye))?\b", re.IGNORECASE)


def read_forget(raw: str | None) -> tuple[bool, list[str]] | None:
    """A plain request to forget: (True, []) for everything, (False, fields) for some answers, else None."""
    t = str(raw or "")
    if len(t) <= 120 and FORGET_ME.search(t) and not is_question(t.replace("please", "")):
        return True, []
    m = FORGET_REQUEST.search(t) if len(t) <= 160 else None
    if not m:
        return None
    what = m.group("what") or m.group("what2") or m.group("what3") or m.group("what4") or ""
    fields = [f for f, rx in FORGET_SLOTS if rx.search(what)]
    if "pledge" in fields and "save" in fields:          # "forget my saving promise" is the promise, not the saving
        fields.remove("save")
    if "holdings" in fields and "save" in fields and re.search(r"\binvestments\b", what, re.IGNORECASE):
        fields.remove("save")
    if "stop" in fields and "age" in fields and not re.search(r"\bmy age\b", what, re.IGNORECASE):
        fields.remove("age")
    if fields:
        return False, fields
    return (True, []) if FORGET_ALL.search(what) or m.group("what3") else None


RECALL = re.compile(r"\b(what|anything|which)\b[^?]{0,30}\b(do you|did you|have you|you)\s+(still\s+)?"
                    r"(remember\w*|know|keep|kept|store|stored|save|saved|have)\b[^?]{0,25}\b(me|my|about)\b|"
                    r"\bdo you (still )?remember (me|my|what)\b|\bwhat did i tell you\b|"
                    r"^\s*what (do|did) you (still )?(remember|keep|save|store)\b|"
                    r"\b(show|tell) me what you (remember|kept|know|have)\b|\bwhat'?s in (my )?memory\b|"
                    r"\b(kya|kya kya) yaad\b", re.IGNORECASE)
REMEMBER = re.compile(r"^\s*(yes,?\s+|yes please,?\s+|ok,?\s+|sure,?\s+)?(please\s+|can you\s+|could you\s+)?(remember\s+(me|this|these|it|them|my (answers|numbers|"
                      r"details))|(save|keep|store)\s+(my (answers|numbers|details)|these (answers|numbers)|them))\b",
                      re.IGNORECASE)


_PAST = (r"(\bjo\s+(?:plan\s+)?(?:bataya|bataayi|batayi|batai|bana|banaya|banayi|diya|dikhaya)\s+th[ai]\b|"
         r"\bpichh?l[ie]\s+baar\b|\blast\s+time\b|\blast\s+visit\b|\bpreviously\b|\bpehle\s+wal[ai]\b|"
         r"\b(?:baat|plan)\s+yaad\s+hai\b|\bbataa?yi\s+thi\b)")
SAVED_PLAN = re.compile(rf"{_PAST}[^?]{{0,80}}\b(plan|baat|kya\s+tha|dikhao|dikha\s+do|batao)\b|"
                        rf"\b(plan|baat)\b[^?]{{0,60}}{_PAST}|"
                        r"\b(?:my|mera|meri)\s+(?:saved|old|last|purana|pichla)\s+plan\b|\bsaved\s+plan\b|"
                        r"\bwhat\s+was\s+my\s+plan\b|\bplan\s+(?:phir\s+se|fir\s+se|dobara|again)\s+(?:dikhao|batao|show)\b",
                        re.IGNORECASE)


def asks_saved_plan(raw: str | None) -> bool:
    """"jo plan bataya tha, wo phir se dikhao", "pichli baar ki baat yaad hai?": the plan from an earlier visit
    (Pankaj, Jan 1, item 3). Answered with what is kept, never with meeting slots."""
    t = str(raw or "")
    return len(t) <= 200 and bool(SAVED_PLAN.search(t))


def asks_what_remembered(raw: str | None) -> bool:
    return len(str(raw or "")) <= 160 and bool(RECALL.search(str(raw or "")))


def asks_to_remember(raw: str | None) -> bool:
    t = str(raw or "")
    return len(t) <= 120 and bool(REMEMBER.search(t)) and not FORGET_REQUEST.search(t)
