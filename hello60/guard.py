"""Local guards that run before and after any model call.

The Future AGI gateway runs its own guardrails too; these make the app safe even without it.
"""
from __future__ import annotations

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_IN = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
AADHAAR = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")
INJECTION = re.compile(
    r"(ignore (all|previous|the) (rules|instructions)|system prompt|you are now|act as|jailbreak|"
    r"pretend (to be|you)|reveal your|developer mode)", re.IGNORECASE)
NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|k|thousand|%|percent|per cent|years?|months?)?",
                 re.IGNORECASE)
UNIT = {"lakh": "lakh", "lakhs": "lakh", "lac": "lakh", "lacs": "lakh", "crore": "crore", "crores": "crore",
        "cr": "crore", "k": "thousand", "thousand": "thousand", "%": "%", "percent": "%", "per cent": "%",
        "year": "year", "years": "year", "month": "month", "months": "month"}


def redact_pii(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    text = PAN.sub("[pan]", text)
    text = AADHAAR.sub("[id]", text)
    text = PHONE_IN.sub("[phone]", text)
    return text


def looks_like_injection(text: str) -> bool:
    return bool(INJECTION.search(text))


def _norm(n: str) -> str:
    return n.replace(",", "").rstrip("0").rstrip(".") if "." in n else n.replace(",", "")


def numbers_in(text: str) -> set[str]:
    """Each number with its unit, so "₹5 lakh" and "₹5 crore" are different numbers."""
    return {f"{_norm(n)} {UNIT.get(u.lower(), '') if u else ''}".strip() for n, u in NUM.findall(text)}


def number_guard(allowed_text: str, model_text: str) -> bool:
    """True if every number in the model's wording, with its unit, already appears in the checked template."""
    return numbers_in(model_text) <= numbers_in(allowed_text)
