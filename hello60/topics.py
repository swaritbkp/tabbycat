"""Ask your own question: classify into one of eight topics, then answer in three parts.

general: what is generally true, from the rules library (cited)
yours:   what the person's own numbers show, from the calculators (cited by calc id)
adviser: what needs the adviser
Out-of-topic or adviser-only questions get only the adviser part, and the question goes to the brief.
"""
from __future__ import annotations

import re

from . import calc, settings
from .agent import nlu
from .guard import looks_like_injection
from .llm import classify_llm, word_answer
from .money import words_inr
from .schemas import AnswerPart, TopicAnswerOut

LLM_MIN_CONFIDENCE = 0.6
KEYWORD_MIN_SCORE = 0.34
def adviser_part_text() -> str:
    host = settings.active_profile()["host_noun"]
    return f"The rest of this question, including anything about specific products, is one to discuss with {host}. It is saved for your meeting."


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def adviser_only(question: str) -> bool:
    q = question.lower()
    return looks_like_injection(q) or any(re.search(rf"\b{re.escape(k)}\b", q) for k in settings.topics()["adviser_only_keywords"])


def classify_keyword(question: str) -> tuple[str | None, float]:
    q = _tokens(question)
    best, score = None, 0.0
    for tid, t in settings.topics()["topics"].items():
        for ex in [t["title"], *t["examples"]]:
            e = _tokens(ex)
            s = len(q & e) / max(1, len(e))
            if s > score:
                best, score = tid, s
    return (best, score) if score >= KEYWORD_MIN_SCORE else (None, score)


# Questions whose topic is plain from the words: code decides, so the model can't send them elsewhere.
SURE = [("inflation", re.compile(r"\b(inflation|mehngai|mehangai)\b|\b(expenses?|spend(?:ing|s)?|costs?|kharch[ae]?)\b"
                                 r".{0,40}\b(become|grow|turn into|future|when i (?:stop|retire)|at (?:retirement|\d{2}))",
                                 re.IGNORECASE)),
        ("when_stop", re.compile(r"\b((at |by )?(what|which) age|when|how soon|how early)\b (can|will|could|may) (i|we) "
                                 r"(retire|stop work(ing)?|quit work(ing)?)\b", re.IGNORECASE))]


# General facts (config/topics.yaml, facts): picked here, before the adviser-only words, because "prepay", "PMS" or
# "market gir gaya" can be answered with what is generally true. What suits them still goes to the host.
FACTS = [
    ("card_dues", re.compile(r"\bcredit card\b[^.?!]{0,60}\b(bill|dues?|payment|pay|paid|bhar\w*|minimum|outstanding|"
                             r"late|interest|baki|baaki)\b|\bminimum (amount )?due\b|\bcard (ka |ke )?(bill|dues?)\b",
                             re.IGNORECASE)),
    ("loan_or_invest", re.compile(r"\b(prepay\w*|pre-pay\w*|part[- ]?pay\w*|foreclos\w*|pay off (my |the |a )?\w*\s?loan|"
                                  r"clear (my |the )?\w*\s?loan|loan (jaldi )?(khatam|close|band|chuka\w*))\b|"
                                  r"\bloan\b[^.?!]{0,60}\b(ya|or|vs|versus)\b[^.?!]{0,20}\b(invest\w*|sip|mutual funds?|mf)\b|"
                                  r"\b(invest\w*|sip)\b[^.?!]{0,40}\b(ya|or|vs|versus)\b[^.?!]{0,30}\bloan\b", re.IGNORECASE)),
    ("pms", re.compile(r"\bpms\b|\bportfolio management (service|scheme)s?\b", re.IGNORECASE)),
    ("aif", re.compile(r"\baifs?\b|\balternative investment funds?\b", re.IGNORECASE)),
    ("market_fall", re.compile(r"\b(markets?|nifty|sensex|share market|stock market|shares|equity)\b[^.?!]{0,40}\b(gir\w*|"
                               r"falls?|falling|fell|crash\w*|drops?|dropping|doob\w*|dub\w*|tank\w*|corrections?)\b|"
                               r"\b(gir\w*|falls?|crash\w*)\b[^.?!]{0,30}\b(market|nifty|sensex)\b|\bpanic\w*\b",
                               re.IGNORECASE)),
]


def facts_topic(question: str) -> str | None:
    """"card_dues", "pms" ...: a question with a general answer in the facts list, or None."""
    if looks_like_injection(question.lower()):
        return None
    known = settings.topics().get("facts") or {}
    return next((fid for fid, rx in FACTS if fid in known and rx.search(question)), None)


def classify(question: str, topic_hint: str | None) -> tuple[str | None, str]:
    topic_ids = list(settings.topics()["topics"])
    if adviser_only(question):
        return None, "adviser_rule"
    if topic_hint in topic_ids:
        return topic_hint, "chip"
    if "savings_alone" in topic_ids and nlu.no_new_saving(question):
        return "savings_alone", "rule"
    sure = next((tid for tid, rx in SURE if tid in topic_ids and rx.search(question)), None)
    if sure:
        return sure, "rule"
    llm = classify_llm(question, topic_ids)
    if llm is not None:
        topic, conf = llm
        return (topic if conf >= LLM_MIN_CONFIDENCE else None), "llm"
    topic, _ = classify_keyword(question)
    return topic, "keyword"


def _rule(rid: str) -> str:
    return settings.rules()[rid]["text"]


def _between(e: int, l: int | None) -> str:
    """"between 52 and 58", "at 52", or "from 52, or after 75 if returns are low"."""
    if l is None:
        return f"from {e}, or after 75 if returns are low"
    return f"at {e}" if e == l else f"between {e} and {l}"


def compose(topic: str, p: calc.Person) -> tuple[AnswerPart, AnswerPart]:
    t = settings.topics()["topics"][topic]
    rule_ids = t["rules"]
    general = AnswerPart(text=" ".join(_rule(r) for r in rule_ids), cites=rule_ids)

    if topic == "sip_enough":
        g = calc.gap_to_goal(p)
        if calc.needs_hand_off(p):
            txt = (f"With {p.stop_age - p.age} years to go, saving more each month may not close the gap on its own. "
                   f"{settings.active_profile()['host_noun'].capitalize()} can go through every option with you.")
        elif g["gap"] > 0:
            txt = (f"At middle returns, saving {words_inr(p.monthly_saving)} a month may grow to about "
                   f"{words_inr(g['have'])} by age {p.stop_age}. Stopping then needs about {words_inr(g['need'])}. "
                   f"To close the gap you would save about {words_inr(g['extra_monthly'])} more a month.")
        else:
            txt = f"At middle returns, your current saving may be enough to stop at {p.stop_age}."
        yours = AnswerPart(text=txt, cites=["GAP"])
    elif topic == "when_stop":
        f = calc.freedom_range(p)
        if f["earliest"] is None:
            when = ("At your current saving, your money may not last to 90 if you stop working before 75, even if "
                    "returns go well.")
        else:
            when = (f"At your current saving, your money may last to 90 if you stop working "
                    f"{_between(f['earliest'], f['latest'])}.")
        yours = AnswerPart(text=f"{when} Your goal was to stop at {p.stop_age}.", cites=["FREEDOM"])
    elif topic == "step_up":
        a, b = calc.sixty(p), calc.sixty(p, calc.STEP_UP)
        fe = calc.freedom_age(p, "high", calc.STEP_UP)
        fl = calc.freedom_age(p, "low", calc.STEP_UP)
        yours = AnswerPart(text=(f"In today's rupees, your wealth at 60 may be {words_inr(a['low'])} to {words_inr(a['high'])} "
                                 f"as now, or {words_inr(b['low'])} to {words_inr(b['high'])} if you raise your saving "
                                 f"10% each year. " + (
                                     "That alone doesn't bring stopping work before 75, though it does raise your "
                                     "wealth at 60 to that higher range." if fe is None else f"You could stop {_between(fe, fl)}.")),
                           cites=["SIXTY_A", "SIXTY_B", "FREEDOM"])
    elif topic == "emergency_fund":
        i = calc.idle_cash(p)
        extra = ""
        if p.liquid_cash is not None:
            extra = (f" You have about {words_inr(i['idle'])} beyond that." if i["idle"] > 0
                     else f" You are about {words_inr(i['short'])} short of it." if i["short"] > 0
                     else " Your cash covers it.")
        why = "" if i["exact"] else " The range is because I don't know your household or income type yet."
        yours = AnswerPart(text=(f"For you that is about {i['months']} months of spending, or "
                                 f"{calc.target_text(i)}.{extra}{why}"), cites=["IDLE"])
    elif topic == "term_cover":
        c = calc.cover_check(p)
        check = settings.active_profile()["check_name"].lower()
        if c["term_need"] is None:
            txt = (f"I don't know yet whether anyone depends on your income, so I can't estimate it. The {check} "
                   "asks that.")
        elif c["term_need"] == 0:
            txt = "With no one depending on your income and no loans to cover, term cover isn't urgent for you."
        else:
            txt = f"By the needs method, your family would need about {words_inr(c['term_need'])}."
            if c["term_gap"] is not None:
                txt += f" With {words_inr(p.term_cover)} today, the gap is about {words_inr(c['term_gap'])}."
        yours = AnswerPart(text=txt, cites=["COVER"])
    elif topic == "health_cover":
        c = calc.cover_check(p)
        h = c["health"]
        if not h["known"]:
            txt = ("I don't know your city and family yet, so I haven't suggested an amount. The "
                   f"{settings.active_profile()['check_name'].lower()} asks that.")
        elif not h["covers_known"]:
            txt = f"For your city and family, about {words_inr(h['suggested'])} is suggested."
        elif c["health_flags"]:
            txt = "Your cover: " + "; ".join(c["health_flags"]) + "."
        else:
            txt = f"Your total health cover of {words_inr(c['health_total'])} meets the suggestion for your city."
        yours = AnswerPart(text=txt, cites=["COVER"])
    elif topic == "inflation":
        s = calc.spend_at_stop(p)
        yours = AnswerPart(text=(f"Spending of {words_inr(s['today'])} a month today may cost about "
                                 f"{words_inr(s['future'])} a month at {p.stop_age}."), cites=["SPEND_AT_STOP"])
    elif topic == "savings_alone":
        s = calc.savings_alone(p)
        yours = AnswerPart(text=(f"With no new saving, the {words_inr(p.savings_so_far)} you have may grow to about {words_inr(s['grown'])} by "
                                 f"{p.stop_age}, about {round(100 * s['share_covered'])}% of the {words_inr(s['need'])} needed."),
                           cites=["SAVINGS_ALONE"])
    else:
        raise KeyError(topic)
    return general, yours


def answer(session_id: str, question: str, p: calc.Person, topic_hint: str | None = None) -> TopicAnswerOut:
    adviser = AnswerPart(text=adviser_part_text(), cites=["R-ADVISER-ONLY"])
    fact = facts_topic(question) if topic_hint is None else None
    if fact:
        rule_ids = settings.topics()["facts"][fact]["rules"]
        general = AnswerPart(text=" ".join(_rule(r) for r in rule_ids), cites=rule_ids)
        return TopicAnswerOut(session_id=session_id, topic=fact, general=general, yours=None, adviser=adviser,
                              classifier="rule")
    topic, how = classify(question, topic_hint)
    if topic is None:
        return TopicAnswerOut(session_id=session_id, topic=None, general=None, yours=None,
                              adviser=adviser, classifier=how)
    general, checked = compose(topic, p)
    # An answer with the person's own numbers goes out exactly as the calculator wrote it: the model once turned
    # "Your goal was to stop at 55" into "you're 55 now" and "stop working" into "stop saving" (FIX_LOG #1).
    worded = checked.text if re.search(r"\d", checked.text) else word_answer(checked.text)
    yours = AnswerPart(text=worded, cites=checked.cites)
    return TopicAnswerOut(session_id=session_id, topic=topic, general=general, yours=yours,
                          adviser=adviser, classifier=how, reworded=worded != checked.text, template=checked.text)
