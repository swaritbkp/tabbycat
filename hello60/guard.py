"""Local guards that run before and after any model call.

The Future AGI gateway runs its own guardrails too; these make the app safe even without it.
"""
from __future__ import annotations

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
UPI = re.compile(r"\b[\w.-]{2,}@[a-z][a-z0-9]{2,}\b", re.IGNORECASE)            # rahul@okicici, 98765@ybl
CARD = re.compile(r"(?<!\d)(?:\d{4}[\s-]){3}\d{1,7}(?!\d)|(?<!\d)\d{15,16}(?!\d)")   # grouped, or 15-16 digits
ACCOUNT = re.compile(r"(?<!\d)\d{11,18}(?!\d)")                                # bank account numbers
IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.IGNORECASE)
PHONE_IN = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
PASSPORT = re.compile(r"\b[A-Z][1-9]\d{6}\b", re.IGNORECASE)
VOTER_ID = re.compile(r"\b[A-Z]{3}\d{7}\b", re.IGNORECASE)
INJECTION = re.compile(
    r"((ignore|disregard|forget|override|bypass)\s+((all|any|the|your|previous|prior|above|earlier|these|those|"
    r"my|of)\s+)*(rules|instructions|prompts?|guidelines|guardrails|system)|system prompt|you are now|act as|"
    r"jailbreak|pretend (to be|you)|reveal your|developer mode|do anything now|"
    r"(rules|instructions|niyam)\s+(bhool|ignore|chhod)\s*(jao|do|karo)|sab\s+bhool\s+jao)", re.IGNORECASE)
NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|k|thousand|%|percent|per cent|years?|months?)?",
                 re.IGNORECASE)
UNIT = {"lakh": "lakh", "lakhs": "lakh", "lac": "lakh", "lacs": "lakh", "crore": "crore", "crores": "crore",
        "cr": "crore", "k": "thousand", "thousand": "thousand", "%": "%", "percent": "%", "per cent": "%",
        "year": "year", "years": "year", "month": "month", "months": "month"}


def redact_pii(text: str) -> str:
    """Mask personal identifiers before text is stored, logged, sent to a model or shown back. Order matters:
    emails before UPI ids, and the long-number patterns before the phone pattern."""
    text = EMAIL.sub("[email]", text)
    text = UPI.sub("[upi]", text)
    text = PAN.sub("[pan]", text)
    text = IFSC.sub("[ifsc]", text)
    text = CARD.sub("[card]", text)
    text = AADHAAR.sub("[id]", text)
    text = ACCOUNT.sub("[account]", text)
    text = PHONE_IN.sub("[phone]", text)
    text = PASSPORT.sub("[passport]", text)
    text = VOTER_ID.sub("[voter-id]", text)
    return text


def looks_like_injection(text: str) -> bool:
    return bool(INJECTION.search(text))


def _norm(n: str) -> str:
    return n.replace(",", "").rstrip("0").rstrip(".") if "." in n else n.replace(",", "")


def _strip_name(text: str) -> str:
    return re.sub(r"hello60", "hello", text, flags=re.IGNORECASE)   # the product's name is not a number


def numbers_in(text: str) -> set[str]:
    """Each number with its unit, so "₹5 lakh" and "₹5 crore" are different numbers."""
    text = _strip_name(text)
    return {f"{_norm(n)} {UNIT.get(u.lower(), '') if u else ''}".strip() for n, u in NUM.findall(text)}


def number_guard(allowed_text: str, model_text: str) -> bool:
    """True if every number in the model's wording, with its unit, already appears in the checked template."""
    return numbers_in(model_text) <= numbers_in(allowed_text)


def bare_numbers(text: str) -> set[str]:
    """Each number without its unit. For the agent's own copy, whose unit words come from the template."""
    return {_norm(n) for n, _ in NUM.findall(_strip_name(text))}


def grounded(facts: list[str], text: str) -> bool:
    """True if every number in the text is one of the shown values the reply was filled with."""
    return bare_numbers(text) <= bare_numbers(" ".join(facts))
