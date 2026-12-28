"""Contact details encrypted at rest (names and emails, the only personal data Hello60 keeps).

Keys come only from the environment, HELLO60_DATA_KEYS: one or more Fernet keys separated by commas, newest first.
New values are sealed with the first key; any listed key opens old ones, so a key can be rotated by putting a new
one in front and, once `python -m hello60.vault reseal` has run, dropping the old one. The host makes a key with:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
Without a key, values are stored as given and /ready reports it. Values written before encryption was turned on
stay readable and are sealed the next time they are saved (or all at once with `reseal`).
"""
from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

PREFIX = "enc:v1:"


def _keys() -> list[str]:
    return [k.strip() for k in os.getenv("HELLO60_DATA_KEYS", "").split(",") if k.strip()]


def enabled() -> bool:
    return bool(_keys())


def _box() -> MultiFernet | None:
    ks = _keys()
    return MultiFernet([Fernet(k.encode()) for k in ks]) if ks else None


def seal(value: str | None) -> str | None:
    if value is None or value.startswith(PREFIX):
        return value
    box = _box()
    return value if box is None else PREFIX + box.encrypt(value.encode()).decode()


def open_(value: str | None) -> str | None:
    if value is None or not value.startswith(PREFIX):
        return value
    box = _box()
    if box is None:
        raise RuntimeError("contact details are encrypted but HELLO60_DATA_KEYS is not set")
    try:
        return box.decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken as e:
        raise RuntimeError("no key in HELLO60_DATA_KEYS opens this value") from e


def reseal(value: str | None) -> str | None:
    """Sealed with the newest key, whatever it was sealed with (or plain) before."""
    return seal(open_(value))


def problem() -> str | None:
    """For /ready: None when keys are set and valid."""
    if not enabled():
        return "contact encryption off: set HELLO60_DATA_KEYS"
    try:
        _box()
    except Exception:  # noqa: BLE001
        return "HELLO60_DATA_KEYS is not a valid Fernet key list"
    return None


if __name__ == "__main__":       # python -m hello60.vault reseal
    import sys

    from .store import REPO
    if sys.argv[1:] == ["reseal"]:
        print(f"resealed {REPO.reseal_contacts()} contact(s)")
