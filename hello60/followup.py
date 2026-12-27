"""Follow-up that earns trust: the adviser-approved answer within an hour, an agenda the day before,
a written summary after. Nothing is sent without the adviser's approval. Email only (SMS needs TRAI DLT).
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlparse

from . import settings


def send_email(to: str, subject: str, body: str, ics: str | None = None) -> str:
    """Send via SMTP if HELLO60_SMTP_URL is set (smtp://user:pass@host:port), else print. Returns 'sent' or 'printed'."""
    if not settings.SMTP_URL:
        print(f"--- email to {to}: {subject}\n{body}\n{'[meeting.ics attached]' if ics else ''}\n---")
        return "printed"
    if any(c in (to + subject) for c in "\r\n"):
        raise ValueError("line breaks are not allowed in an email address or subject")
    u = urlparse(settings.SMTP_URL)
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = u.username, to, subject
    msg.set_content(body)
    if ics:
        msg.add_attachment(ics.encode(), maintype="text", subtype="calendar", filename="meeting.ics")
    tls = ssl.create_default_context()           # verifies the mail server's certificate and name
    if u.scheme == "smtps":
        with smtplib.SMTP_SSL(u.hostname, u.port or 465, context=tls, timeout=10) as s:
            s.login(u.username, u.password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(u.hostname, u.port or 587, timeout=10) as s:
            s.starttls(context=tls)              # never log in or send in the clear
            s.login(u.username, u.password)
            s.send_message(msg)
    return "sent"


def approved_answer_email(answer_text: str) -> tuple[str, str]:
    host = settings.HOST_NAME
    subject = f"The answer to your question, from {host}"
    body = (f"Hello,\n\nThank you for your question at today's talk. {host} has checked this answer:\n\n"
            f"{answer_text}\n\nNothing here asks you to buy or change anything. If you'd like to go through your "
            f"numbers together, reply to this email.\n\n{host}\n" + "\n".join(settings.disclaimer_lines()))
    return subject, body
