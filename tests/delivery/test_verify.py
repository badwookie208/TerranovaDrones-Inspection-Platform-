"""Credential verification (`tnv.delivery.verify`).

Saving a credential is not the same as it being correct — the 2026-07-28 TLS
incident had two correctly-matching secrets that still couldn't carry a
request. These checks exist so the operator learns that at config time rather
than partway through shipping to a customer.

Contract under test: never raises, never echoes a secret, and every failure
comes back as plain language an operator can act on.
"""
from __future__ import annotations

import smtplib
import socket
import ssl

import pytest

from tnv.delivery.credentials import AwsCredentials, SmtpCredentials
from tnv.delivery.verify import verify_s3, verify_smtp

_CREDS = SmtpCredentials(
    host="smtp.example.com", port=587, user="ops@example.com",
    password="sup3rs3cret", sender="ops@example.com",
)
_CREDS_SSL = SmtpCredentials(
    host="smtp.example.com", port=465, user="ops@example.com",
    password="sup3rs3cret", sender="ops@example.com",
)


class _FakeSMTP:
    """Records what happened; raises whatever the test asked for."""

    instances: list["_FakeSMTP"] = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port = host, port
        self.logged_in = False
        self.started_tls = False
        self.sent = 0
        self.raise_on_login: Exception | None = None
        _FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        pass

    def starttls(self, context=None):
        self.started_tls = True

    def login(self, user, password):
        if self.raise_on_login is not None:
            raise self.raise_on_login
        self.logged_in = True

    def send_message(self, msg):  # pragma: no cover - must never be called
        self.sent += 1


@pytest.fixture(autouse=True)
def _reset_fakes():
    _FakeSMTP.instances.clear()
    yield
    _FakeSMTP.instances.clear()


# --- SMTP ------------------------------------------------------------------


def test_smtp_success_logs_in_and_sends_nothing(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)

    result = verify_smtp(_CREDS)

    assert result.ok is True
    assert "smtp.example.com" in result.summary
    server = _FakeSMTP.instances[0]
    assert server.logged_in and server.started_tls
    assert server.sent == 0, "verification must never send an email"


def test_smtp_port_465_uses_implicit_tls(monkeypatch):
    """Must mirror send_email's branch, or a passing check would prove nothing
    about a real send."""
    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)

    assert verify_smtp(_CREDS_SSL).ok is True
    server = _FakeSMTP.instances[0]
    assert server.port == 465
    assert server.started_tls is False, "465 is implicit TLS, not STARTTLS"


def _smtp_raising(exc: Exception):
    def _factory(*args, **kwargs):
        server = _FakeSMTP(*args, **kwargs)
        server.raise_on_login = exc
        return server
    return _factory


@pytest.mark.parametrize(
    "exc, expected_fragment",
    [
        (smtplib.SMTPAuthenticationError(535, b"nope"), "rejected that username"),
        (smtplib.SMTPNotSupportedError("no starttls"), "secure-connection"),
        (ssl.SSLError("handshake failed"), "secure connection"),
        (smtplib.SMTPException("weird"), "Couldn't connect"),
        (OSError("connection reset"), "Couldn't connect"),
    ],
)
def test_smtp_failures_are_plain_language(monkeypatch, exc, expected_fragment):
    monkeypatch.setattr(smtplib, "SMTP", _smtp_raising(exc))

    result = verify_smtp(_CREDS)

    assert result.ok is False
    assert expected_fragment.lower() in result.summary.lower()


@pytest.mark.parametrize("exc", [socket.gaierror("no such host"), TimeoutError()])
def test_smtp_connection_failures_name_the_server(monkeypatch, exc):
    def _factory(*args, **kwargs):
        raise exc
    monkeypatch.setattr(smtplib, "SMTP", _factory)

    result = verify_smtp(_CREDS)

    assert result.ok is False
    assert "smtp.example.com" in result.summary


def test_smtp_tls_interception_is_named_explicitly(monkeypatch):
    """The Norton case: an operator should be told what it actually is."""
    monkeypatch.setattr(
        smtplib, "SMTP",
        _smtp_raising(ssl.SSLError("certificate verify failed: unable to get issuer")),
    )

    result = verify_smtp(_CREDS)

    assert result.ok is False
    assert "interception" in result.hint.lower() or "antivirus" in result.hint.lower()


def test_smtp_never_raises_on_an_unexpected_error(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", _smtp_raising(OSError("something odd")))

    result = verify_smtp(_CREDS)  # must not propagate
    assert result.ok is False


@pytest.mark.parametrize(
    "exc",
    [
        smtplib.SMTPAuthenticationError(535, b"bad"),
        ssl.SSLError("boom"),
        OSError("nope"),
    ],
)
def test_smtp_never_echoes_the_password(monkeypatch, exc):
    monkeypatch.setattr(smtplib, "SMTP", _smtp_raising(exc))

    result = verify_smtp(_CREDS)

    assert "sup3rs3cret" not in result.summary
    assert "sup3rs3cret" not in result.hint


def test_smtp_unconfigured_is_reported_not_attempted(monkeypatch):
    monkeypatch.setattr(
        "tnv.delivery.verify.resolve_smtp_credentials", lambda: None
    )

    result = verify_smtp()

    assert result.ok is False
    assert "isn't configured" in result.summary


# --- S3 --------------------------------------------------------------------

_AWS = AwsCredentials(
    access_key_id="AKIAX", secret_access_key="s3cr3taws", region="us-east-2",
)


def _install_fake_boto(monkeypatch, *, error=None):
    """Patch the boto3 session S3 client head_bucket call."""
    botocore_exceptions = pytest.importorskip("botocore.exceptions")

    class _Client:
        def head_bucket(self, Bucket):
            if error is not None:
                raise error
            return {}

    class _Session:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def client(self, name):
            return _Client()

    import boto3
    monkeypatch.setattr(boto3.session, "Session", _Session)
    return botocore_exceptions


def test_s3_success(monkeypatch):
    _install_fake_boto(monkeypatch)

    result = verify_s3("terranova-prod-storage", _AWS)

    assert result.ok is True
    assert "terranova-prod-storage" in result.summary


def test_s3_requires_a_bucket():
    result = verify_s3("   ", _AWS)

    assert result.ok is False
    assert "bucket" in result.summary.lower()


@pytest.mark.parametrize(
    "code, fragment",
    [
        ("404", "doesn't exist"),
        ("NoSuchBucket", "doesn't exist"),
        ("403", "can't access"),
        ("AccessDenied", "can't access"),
        ("InvalidAccessKeyId", "rejected that access key"),
        ("SignatureDoesNotMatch", "rejected that access key"),
    ],
)
def test_s3_client_errors_map_to_plain_language(monkeypatch, code, fragment):
    exceptions = pytest.importorskip("botocore.exceptions")
    err = exceptions.ClientError({"Error": {"Code": code}}, "HeadBucket")
    _install_fake_boto(monkeypatch, error=err)

    result = verify_s3("some-bucket", _AWS)

    assert result.ok is False
    assert fragment.lower() in result.summary.lower()


def test_s3_missing_credentials_is_reported(monkeypatch):
    exceptions = _install_fake_boto(monkeypatch)
    _install_fake_boto(monkeypatch, error=exceptions.NoCredentialsError())

    result = verify_s3("some-bucket", _AWS)

    assert result.ok is False
    assert "credentials" in result.summary.lower()


def test_s3_never_raises_on_an_unexpected_error(monkeypatch):
    _install_fake_boto(monkeypatch, error=RuntimeError("something odd happened"))

    result = verify_s3("some-bucket", _AWS)  # must not propagate

    assert result.ok is False
    assert "Couldn't reach S3" in result.summary


def test_s3_redacts_credentials_leaked_by_an_exception(monkeypatch):
    """The catch-all surfaces `str(exc)`, which is not under our control.

    A library that echoes the request back would otherwise put the secret key
    straight in front of the operator (and into any screenshot they send).
    """
    _install_fake_boto(
        monkeypatch,
        error=RuntimeError("request failed: key=AKIAX secret=s3cr3taws"),
    )

    result = verify_s3("some-bucket", _AWS)

    combined = f"{result.summary} {result.hint}"
    assert "s3cr3taws" not in combined
    assert "AKIAX" not in combined
    assert "[redacted]" in combined


def test_smtp_redacts_a_password_leaked_by_an_exception(monkeypatch):
    monkeypatch.setattr(
        smtplib, "SMTP",
        _smtp_raising(OSError("auth dump: PASS=sup3rs3cret")),
    )

    result = verify_smtp(_CREDS)

    combined = f"{result.summary} {result.hint}"
    assert "sup3rs3cret" not in combined
    assert "[redacted]" in combined
