"""Pluggable mailer.

Two implementations:
  - `SMTPMailer` — `smtplib`-based; STARTTLS when configured.
  - `LogMailer`  — writes the rendered message to stdout (dev / CI / when
    SMTP_HOST is unset). Useful for verifying the digest output without
    actually delivering email.

Choose via `make_mailer_from_settings()` — returns LogMailer when
`SMTP_HOST` is blank.
"""
from __future__ import annotations

import html as html_mod
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


@dataclass
class EmailPayload:
    to: str
    subject: str
    html_body: str
    text_body: str | None = None  # auto-derived from html if absent


class Mailer(Protocol):
    def send(self, payload: EmailPayload) -> None: ...


class LogMailer:
    """Writes the email to the structured log instead of sending. The HTML
    is truncated in the log to keep it readable."""

    def send(self, payload: EmailPayload) -> None:
        log.info(
            "mailer_log_dispatch",
            to=payload.to,
            subject=payload.subject,
            html_preview=payload.html_body[:400],
            text_preview=(payload.text_body or "")[:200],
        )


class SMTPMailer:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def send(self, payload: EmailPayload) -> None:
        msg = EmailMessage()
        msg["From"] = self._s.smtp_from
        msg["To"] = payload.to
        msg["Subject"] = payload.subject

        if payload.text_body is None:
            msg.set_content(_strip_tags(payload.html_body))
        else:
            msg.set_content(payload.text_body)
        msg.add_alternative(payload.html_body, subtype="html")

        # Port 465 = implicit SSL/TLS (SMTPS) — the connection is encrypted from
        # the first byte, so use SMTP_SSL (NOT SMTP + STARTTLS). This is what
        # cPanel / most shared hosts recommend as the "secure" outgoing port.
        # Any other port (587, 25) = plaintext connect then optional STARTTLS.
        if self._s.smtp_port == 465:
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                self._s.smtp_host, self._s.smtp_port, timeout=15, context=ctx
            ) as server:
                if self._s.smtp_username and self._s.smtp_password:
                    server.login(self._s.smtp_username, self._s.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(
                self._s.smtp_host, self._s.smtp_port, timeout=15
            ) as server:
                server.ehlo()
                if self._s.smtp_starttls:
                    ctx = ssl.create_default_context()
                    server.starttls(context=ctx)
                    server.ehlo()
                if self._s.smtp_username and self._s.smtp_password:
                    server.login(self._s.smtp_username, self._s.smtp_password)
                server.send_message(msg)
        log.info(
            "mailer_smtp_sent",
            to=payload.to,
            subject=payload.subject,
            host=self._s.smtp_host,
            port=self._s.smtp_port,
        )


def make_mailer_from_settings(settings: Settings | None = None) -> Mailer:
    s = settings or get_settings()
    if not s.smtp_host:
        return LogMailer()
    return SMTPMailer(s)


# --- helpers ---------------------------------------------------------------


def _strip_tags(html: str) -> str:
    """Tiny tag-stripper for the plain-text alternative. Not a full HTML
    parser — but the digest template is structured + simple enough that this
    is fine. For richer templates, swap in `html2text`."""
    import re

    text = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.S | re.I)
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # The HTML body carries its text as entities (`&amp;`, `&#x27;`) wherever
    # a template escaped a value; a plain-text client must read the
    # characters, not the entities. Unescape AFTER the tags are gone, so an
    # entity that spells a tag (`&lt;script&gt;`) becomes text, not markup.
    return html_mod.unescape(text).strip()
