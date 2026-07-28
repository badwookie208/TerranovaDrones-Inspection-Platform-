from __future__ import annotations

"""Tests for the SMTP send layer.

``smtplib`` is monkeypatched; the test verifies the call shape
(host/port/EHLO/STARTTLS/login/send_message) without making a real
SMTP connection.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from tnv.delivery.email import _DEFAULT_ATTACHMENT_CAP_BYTES, send_email


class _FakeSmtpServer:
    """Spy that captures every step we'd take with a real SMTP server."""

    def __init__(self, host: str, port: int, *args, **kwargs):
        self.host = host
        self.port = port
        self.ehlo_calls = 0
        self.starttls_called = False
        self.login_user: str | None = None
        self.login_password: str | None = None
        self.sent_messages: list = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        self.ehlo_calls += 1

    def starttls(self, context=None):
        self.starttls_called = True

    def login(self, user, password):
        self.login_user = user
        self.login_password = password

    def send_message(self, msg):
        self.sent_messages.append(msg)


@pytest.fixture
def fake_smtp(monkeypatch):
    """Patch both smtplib.SMTP and smtplib.SMTP_SSL to record-only
    fakes. The test grabs the instance via the returned holder."""
    import smtplib

    holder: dict = {"server": None, "kind": None}

    def _make_smtp(host, port, *args, **kwargs):
        srv = _FakeSmtpServer(host, port)
        holder["server"] = srv
        holder["kind"] = "smtp"
        return srv

    def _make_smtp_ssl(host, port, *args, **kwargs):
        srv = _FakeSmtpServer(host, port)
        holder["server"] = srv
        holder["kind"] = "smtp_ssl"
        return srv

    monkeypatch.setattr(smtplib, "SMTP", _make_smtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _make_smtp_ssl)
    return holder


@pytest.fixture
def smtp_env(monkeypatch):
    monkeypatch.setenv("TNV_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("TNV_SMTP_PORT", "587")
    monkeypatch.setenv("TNV_SMTP_USER", "ops@example.com")
    monkeypatch.setenv("TNV_SMTP_PASSWORD", "secret-do-not-log")
    monkeypatch.setenv("TNV_SMTP_FROM", "ops@example.com")


def test_link_mode_sends_body_with_no_attachments(fake_smtp, smtp_env):
    result = send_email(
        recipient="customer@acme.example",
        subject="Inspection report ready",
        body="Click: https://signed.example/abc",
    )
    assert result.mode == "link"
    assert result.attachments == ()
    assert result.recipient == "customer@acme.example"
    srv = fake_smtp["server"]
    assert srv.host == "smtp.example.com" and srv.port == 587
    assert srv.starttls_called is True
    assert srv.login_user == "ops@example.com"
    assert srv.login_password == "secret-do-not-log"
    assert len(srv.sent_messages) == 1


def test_attachment_mode_adds_payload(fake_smtp, smtp_env, tmp_path: Path):
    html = tmp_path / "acme-portal.html"
    html.write_text("<html>x</html>", encoding="utf-8")
    result = send_email(
        recipient="customer@acme.example",
        subject="Inspection report",
        body="See attached.",
        attachments=[html],
    )
    assert result.mode == "attachment"
    assert result.attachments == ("acme-portal.html",)


def test_port_465_uses_smtp_ssl(fake_smtp, monkeypatch):
    monkeypatch.setenv("TNV_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("TNV_SMTP_PORT", "465")
    monkeypatch.setenv("TNV_SMTP_USER", "ops")
    monkeypatch.setenv("TNV_SMTP_PASSWORD", "pw")
    monkeypatch.setenv("TNV_SMTP_FROM", "ops@example.com")
    send_email(
        recipient="c@example.com", subject="s", body="b"
    )
    assert fake_smtp["kind"] == "smtp_ssl"


def test_attachment_payload_cap_enforced(fake_smtp, smtp_env, tmp_path: Path):
    big = tmp_path / "big.bin"
    big.write_bytes(b"x" * 1024)
    with pytest.raises(RuntimeError, match="attachment payload exceeds"):
        send_email(
            recipient="c@example.com",
            subject="s",
            body="b",
            attachments=[big, big, big, big],
            attachment_cap_bytes=2048,
        )


def test_missing_attachment_file_raises(fake_smtp, smtp_env, tmp_path: Path):
    with pytest.raises(ValueError, match="not found"):
        send_email(
            recipient="c@example.com",
            subject="s",
            body="b",
            attachments=[tmp_path / "missing.html"],
        )


def test_missing_recipient_raises(fake_smtp, smtp_env):
    with pytest.raises(ValueError, match="recipient"):
        send_email(recipient="   ", subject="s", body="b")


def test_missing_subject_raises(fake_smtp, smtp_env):
    with pytest.raises(ValueError, match="subject"):
        send_email(recipient="c@example.com", subject="", body="b")


def test_unconfigured_smtp_raises_listing_every_missing_field(fake_smtp, monkeypatch):
    """Lists every missing field at once, not one-at-a-time across retries —
    and names FIELDS plus the screen that fixes them, not env vars.

    Gap-review C2: telling a week-one operator to "set TNV_SMTP_PASSWORD" is
    the Priority-#2 violation the credentials store exists to remove. The
    original assertion here required the env-var names to be in the message,
    so it pinned exactly the behaviour we were asked to delete.
    """
    for name in ("TNV_SMTP_HOST", "TNV_SMTP_USER", "TNV_SMTP_PASSWORD",
                 "TNV_SMTP_FROM"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(RuntimeError) as excinfo:
        send_email(recipient="c@example.com", subject="s", body="b")

    msg = str(excinfo.value)
    for label in ("Server", "Username", "Password", "From address"):
        assert label in msg, f"{label} missing from the operator-facing error"
    assert "Delivery settings" in msg, "must point at the screen that fixes it"
    assert "TNV_" not in msg, "must not send the operator to an env var"


def test_smtp_password_never_appears_in_email_result(fake_smtp, smtp_env):
    """Strict posture: the password from env doesn't echo into the
    result dataclass or any returned string."""
    result = send_email(
        recipient="customer@acme.example",
        subject="Inspection report",
        body="See link.",
    )
    flattened = (
        f"{result.recipient}|{result.subject}|{result.mode}|"
        f"{','.join(result.attachments)}"
    )
    assert "secret-do-not-log" not in flattened
