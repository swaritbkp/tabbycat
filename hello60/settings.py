"""Settings from environment and config files. No secrets in code; see .env.example."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _yaml(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))


@lru_cache
def topics() -> dict:
    return _yaml("config/topics.yaml")


@lru_cache
def host_profiles() -> dict:
    return _yaml("config/host_profiles.yaml")


@lru_cache
def availability() -> dict:
    return _yaml("config/host_availability.yaml")


@lru_cache
def rules() -> dict[str, dict]:
    return {r["id"]: r for r in _yaml("rules/rules.yaml")["rules"]}


def active_profile_id() -> str:
    return os.getenv("HELLO60_PROFILE") or host_profiles()["active"]


def active_profile() -> dict:
    pid = active_profile_id()
    prof = host_profiles()["profiles"][pid]
    if not prof.get("enabled"):
        raise RuntimeError(f"profile {pid} is disabled")
    return prof


def deeper_look() -> bool:
    """The optional risk profile and statement upload: only where the host may advise on a portfolio."""
    return bool(active_profile().get("deeper_look", False))


def disclaimer_lines() -> list[str]:
    return [d.format(registration_no=HOST_REG_NO, host_name=HOST_NAME) for d in active_profile()["disclaimers"]]


GATEWAY_URL = os.getenv("FI_GATEWAY_URL", "https://gateway.futureagi.com/v1")
GATEWAY_KEY = os.getenv("FI_GATEWAY_KEY", "")
MODEL = os.getenv("HELLO60_MODEL", "gpt-4o-mini")
MODEL_FALLBACKS = tuple(m for m in os.getenv("HELLO60_MODEL_FALLBACKS", "").split(",") if m)  # tried in order
DATABASE_URL = os.getenv("DATABASE_URL", "")          # empty = in-memory store
HOST_NAME = os.getenv("HELLO60_HOST_NAME", "Neha Sharma")         # demo host
HOST_REG_NO = os.getenv("HELLO60_HOST_REG_NO", "000000")      # placeholder for the demo
AFTER_TAX = os.getenv("HELLO60_AFTER_TAX") == "1"     # draft after-tax view; off until the tax rules are verified
SMTP_URL = os.getenv("HELLO60_SMTP_URL", "")          # empty = print emails to the console
