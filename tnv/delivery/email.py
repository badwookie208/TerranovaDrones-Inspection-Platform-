from __future__ import annotations

"""SMTP email delivery for customer deliverables.

Two modes:

* Link mode — the body carries a pre-signed S3 URL (typical when
  the HTML portal is large or the customer prefers a click-to-view
  flow). No attachments.
* Attachment mode — the HTML is attached directly to the email
  (size-capped; SMTP attachment caps are vendor-specific but 10 MB
  is the safe default below which everything we ship today fits).

Uses Python's stdlib :mod:`smtplib` + :mod:`email` — no external
dependency. Credentials come from environment variables only:

* ``TNV_SMTP_HOST`` (e.g. ``smtp.office365.com``)
* ``TNV_SMTP_PORT`` (587 for STARTTLS, 465 for SMTPS)
* ``TNV_SMTP_USER``
* ``TNV_SMTP_PASSWORD``
* ``TNV_SMTP_FROM`` (the From: header value)

The credential values are never logged, never written to disk, and
never flow into a Finding / audit log / Streamlit session state.
Only the From / To / subject / channel name appear in the audit
trail.
"""

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

logger = logging.getLogger(__name__)


_DEFAULT_ATTACHMENT_CAP_BYTES = 10 * 1024 * 1024  # 10 MB


@dataclass(frozen=True)
class EmailResult:
    """What :func:`send_email` did."""

    recipient: str
    subject: str
    mode: str
    """``"link"`` or ``"attachment"``."""
    attachments: tuple[str, ...]
    """File names attached (empty in link mode)."""


@dataclass(frozen=True)
class _SmtpConfig:
    host: str
    port: int
    user: str
    password: str
    sender: str


def _read_smtp_config() -> _SmtpConfig:
    """Resolve SMTP settings, or raise with an operator-actionable message.

    Credentials come from :mod:`tnv.delivery.credentials` — the machine-local
    ``~/.tnv/delivery.toml`` written by the Delivery-settings dialog, with the
    ``TNV_SMTP_*`` environment variables still honoured as an override for CI
    and scripted runs.

    The error names the missing *fields* and the screen that fixes them, not
    the environment variables. Telling a week-one operator to "set
    TNV_SMTP_PASSWORD" is the Priority-#2 violation this store exists to
    remove (gap-review C2).
    """
    from tnv.delivery.credentials import (
        resolve_smtp_credentials,
        smtp_missing_fields,
    )

    creds = resolve_smtp_credentials()
    if creds is None:
        missing = ", ".join(smtp_missing_fields())
        raise RuntimeError(
            f"Email delivery isn't set up yet — missing: {missing}. "
            "Fill it in with the 'Delivery settings…' button on the "
            "Deliver panel."
        )
    return _SmtpConfig(
        host=creds.host,
        port=creds.port,
        user=creds.user,
        password=creds.password,
        sender=creds.sender,
    )


def send_email(
    *,
    recipient: str,
    subject: str,
    body: str,
    attachments: list[Path] | None = None,
    attachment_cap_bytes: int = _DEFAULT_ATTACHMENT_CAP_BYTES,
) -> EmailResult:
    """Send ``body`` to ``recipient`` over SMTP.

    Parameters
    ----------
    recipient:
        Customer email address. Read from ``customer.toml``'s
        ``[contacts.primary].email`` upstream; the caller is
        responsible for verifying the address is the one the
        customer expects.
    subject:
        Email subject line.
    body:
        Plain-text body. The signed-link mode passes the URL in
        here; the attachment mode passes a short cover note.
    attachments:
        Optional list of files to attach. Each is added as
        ``application/octet-stream`` with the filename preserved.
        Empty list / ``None`` means link mode.
    attachment_cap_bytes:
        Reject if the total attachment payload exceeds this. Default
        10 MB — below the safe SMTP attachment limit for most
        vendors.

    Returns
    -------
    EmailResult

    Raises
    ------
    RuntimeError
        On missing SMTP env vars or oversize attachment payload.
    Exception
        Any smtplib / SSL error propagates. Strict-mode contract.
    """
    if not recipient.strip():
        raise ValueError("send_email: recipient is required")
    if not subject.strip():
        raise ValueError("send_email: subject is required")

    config = _read_smtp_config()

    msg = EmailMessage()
    msg["From"] = config.sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    attached_names: list[str] = []
    if attachments:
        total = 0
        for path in attachments:
            path = Path(path)
            if not path.is_file():
                raise ValueError(f"send_email: attachment not found: {path}")
            data = path.read_bytes()
            total += len(data)
            if total > attachment_cap_bytes:
                raise RuntimeError(
                    f"send_email: total attachment payload exceeds "
                    f"{attachment_cap_bytes} bytes — use signed-link mode instead"
                )
            msg.add_attachment(
                data,
                maintype="application",
                subtype="octet-stream",
                filename=path.name,
            )
            attached_names.append(path.name)

    context = ssl.create_default_context()
    if config.port == 465:
        with smtplib.SMTP_SSL(config.host, config.port, context=context) as server:
            server.login(config.user, config.password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(config.host, config.port) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(config.user, config.password)
            server.send_message(msg)

    return EmailResult(
        recipient=recipient,
        subject=subject,
        mode="attachment" if attached_names else "link",
        attachments=tuple(attached_names),
    )
