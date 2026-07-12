"""SMTPMailer transport selection — implicit SSL (465) vs STARTTLS (587)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from app.services.mailer import EmailPayload, SMTPMailer


def _settings(port: int):
    return SimpleNamespace(
        smtp_host="mail.terranovadrones.com",
        smtp_port=port,
        smtp_username="info@terranovadrones.com",
        smtp_password="pw",
        smtp_starttls=True,
        smtp_from="Terranova <info@terranovadrones.com>",
    )


_PAYLOAD = EmailPayload(to="x@example.com", subject="s", html_body="<p>hi</p>")


def test_port_465_uses_implicit_ssl_not_starttls():
    with (
        patch("app.services.mailer.smtplib.SMTP_SSL") as ssl_cls,
        patch("app.services.mailer.smtplib.SMTP") as smtp_cls,
    ):
        server = ssl_cls.return_value.__enter__.return_value
        SMTPMailer(_settings(465)).send(_PAYLOAD)
        # Implicit-SSL transport chosen; plaintext SMTP never touched.
        ssl_cls.assert_called_once()
        smtp_cls.assert_not_called()
        server.starttls.assert_not_called()  # SMTP_SSL has no starttls step
        server.login.assert_called_once_with(
            "info@terranovadrones.com", "pw"
        )
        server.send_message.assert_called_once()


def test_port_587_uses_starttls_not_implicit_ssl():
    with (
        patch("app.services.mailer.smtplib.SMTP") as smtp_cls,
        patch("app.services.mailer.smtplib.SMTP_SSL") as ssl_cls,
    ):
        server = smtp_cls.return_value.__enter__.return_value
        SMTPMailer(_settings(587)).send(_PAYLOAD)
        smtp_cls.assert_called_once()
        ssl_cls.assert_not_called()
        server.starttls.assert_called_once()
        server.login.assert_called_once()
        server.send_message.assert_called_once()
