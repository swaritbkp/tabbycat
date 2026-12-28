"""Signed webhooks to the host's CRM (docs/MUST_BUY.md, feature 2).

Events: lead.booked, lead.emailed, lead.deleted. Off unless HELLO60_WEBHOOK_URL and HELLO60_WEBHOOK_SECRET are set.

- The outbox keeps only the event, the session id and delivery state; the payload is built at send time from live
  data, so a person deleted in between is never sent, and contact fields are included only where they gave them.
- Signature: X-Hello60-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<body>" with the secret>.
  A receiver checks the HMAC and that t is within five minutes, which stops a replay.
- Delivery: one background runner (advisory lock), five tries with backoff (1, 2, 4, 8, 16 minutes).
- Only https, and never to a private, loopback, link-local or reserved address, so the URL can't reach our own network.
- A DPDP delete drops anything still queued for that person and sends lead.deleted with the session id alone.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import socket
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import httpx

from . import calc, settings
from .store import REPO

EVENTS = ("lead.booked", "lead.emailed", "lead.deleted")
MAX_TRIES = 5


def url() -> str:
    return os.getenv("HELLO60_WEBHOOK_URL", "").strip()


def secret() -> str:
    return os.getenv("HELLO60_WEBHOOK_SECRET", "").strip()


def enabled() -> bool:
    return bool(url() and secret())


def sign(body: bytes, key: str, t: int | None = None) -> str:
    t = int(time.time()) if t is None else t
    mac = hmac.new(key.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={t},v1={mac}"


def verify(body: bytes, header: str, key: str, now: int | None = None, tolerance: int = 300) -> bool:
    """For receivers, and for our tests: the HMAC matches and the timestamp is fresh."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        t = int(parts["t"])
    except (ValueError, KeyError):
        return False
    now = int(time.time()) if now is None else now
    return abs(now - t) <= tolerance and hmac.compare_digest(sign(body, key, t), header)


def safe_target(target: str) -> str | None:
    """None if fine; otherwise why it is refused."""
    u = urlparse(target)
    if u.scheme != "https" or not u.hostname:
        return "only https addresses"
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return "the address doesn't resolve"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return "a private or internal address"
    return None


def enqueue(event: str, session_id: str) -> None:
    if event not in EVENTS or not enabled():
        return
    if event == "lead.deleted":
        REPO.webhook_purge(session_id)
    REPO.webhook_enqueue(event, session_id)


def payload(event: str, session_id: str, delivery: str) -> dict | None:
    """Built at send time. None if the person is gone (except for lead.deleted, which carries the id alone)."""
    base = {"event": event, "delivery": delivery, "session_id": session_id,
            "sent_at": datetime.now(UTC).isoformat(timespec="seconds"), "host_profile": settings.active_profile_id()}
    if event == "lead.deleted":
        return base
    try:
        s = REPO.get(session_id)
    except KeyError:
        return None
    c = REPO.contact(session_id)                        # exists only for people who gave it, with consent
    p = s.person
    f = calc.freedom_range(p) if p else None
    return {**base, "event_id": s.event_id,
            "contact": {"name": c.name, "email": c.email, "consent": c.consent_purpose,
                        "whatsapp_ok": bool(c.phone)} if c else None,
            "booking": s.booking,
            "answers": {"age": p.age, "monthly_spend": p.monthly_spend, "monthly_saving": p.monthly_saving,
                        "savings_so_far": p.savings_so_far, "stop_age": p.stop_age} if p else None,
            "work_optional": {"earliest": f["earliest"], "latest": f["latest"]} if f else None,
            "questions": [q["text"] for q in s.questions],
            "plans": {"goals": [g["label"] for g in (s.plans or {}).get("goals", [])],
                      "promise": bool((s.plans or {}).get("promise"))},
            "record_url": f"{public}/host/record/{session_id}" if (public := os.getenv("HELLO60_PUBLIC_URL", "").rstrip("/"))
            else None}


def deliver_due(client: httpx.Client | None = None, now: datetime | None = None) -> dict:
    """Send what is due. Returns counts, for the ops page and tests."""
    now = now or datetime.now(UTC)
    sent = failed = 0
    if not enabled():
        return {"sent": 0, "failed": 0}
    why = safe_target(url())
    own = client is None
    client = client or httpx.Client(timeout=5, follow_redirects=False)
    try:
        for row in REPO.webhook_due(now):
            if why:
                REPO.webhook_result(row["id"], False, f"refused: {why}", None)
                failed += 1
                continue
            body_obj = payload(row["event"], row["session_id"], f"wh_{row['id']}")
            if body_obj is None:
                REPO.webhook_result(row["id"], True, "person deleted before sending; nothing sent", None)
                continue
            body = json.dumps(body_obj, ensure_ascii=False, separators=(",", ":")).encode()
            try:
                r = client.post(url(), content=body, headers={
                    "Content-Type": "application/json", "User-Agent": "Hello60-Webhook/1",
                    "X-Hello60-Event": row["event"], "X-Hello60-Delivery": f"wh_{row['id']}",
                    "X-Hello60-Signature": sign(body, secret())})
                ok, note = 200 <= r.status_code < 300, f"http {r.status_code}"
            except httpx.HTTPError as e:
                ok, note = False, type(e).__name__
            tries = row["tries"] + 1
            retry_at = None if ok or tries >= MAX_TRIES else now + timedelta(minutes=2 ** (tries - 1))
            REPO.webhook_result(row["id"], ok, note, retry_at)
            sent += ok
            failed += not ok
    finally:
        if own:
            client.close()
    return {"sent": sent, "failed": failed}
