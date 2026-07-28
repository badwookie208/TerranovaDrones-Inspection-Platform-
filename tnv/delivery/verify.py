"""Check that delivery credentials actually work, before a real customer run.

Saving a credential is not the same as it being correct. That distinction is
the whole point of this module: on 2026-07-28 the edge→cloud wire had two
correctly-matching secrets, a healthy cloud, and still could not carry a
single request (TLS interception on the operator workstation). Inspecting the
config said "fine"; only sending a request said otherwise.

So the Delivery-settings dialog verifies rather than merely saves. These are
deliberately Qt-free and side-effect-free — no email is sent, no object is
uploaded — so they can be unit-tested and driven from a background thread.

Contract: **never raises, never echoes a secret.** Every failure comes back
as a :class:`VerifyResult` with a plain-language ``summary`` safe to show the
operator verbatim (Strategic Priority #2: readable errors, no tracebacks).
"""
from __future__ import annotations

import logging
import smtplib
import socket
import ssl
from dataclasses import dataclass

from tnv.delivery.credentials import (
    AwsCredentials,
    SmtpCredentials,
    resolve_aws_credentials,
    resolve_smtp_credentials,
)

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class VerifyResult:
    """Outcome of a credential check. ``summary`` is operator-facing."""

    ok: bool
    summary: str
    hint: str = ""
    """Optional next action. Empty when the result speaks for itself."""


def _redact(text: str, *secrets: str) -> str:
    """Strip credential values out of text destined for the operator.

    The catch-all branches surface ``str(exc)`` so a surprising server still
    says something useful. Exception text is not under our control, and a
    library that echoes a request back could carry the secret with it — so
    the values are removed on the way out rather than trusted not to appear.
    Cheap insurance for a contract the module states outright.
    """
    for secret in secrets:
        if secret and len(secret) >= 4:
            text = text.replace(secret, "[redacted]")
    return text


def _tls_hint(exc: Exception) -> str:
    """TLS-interception failures are common enough here to name explicitly."""
    text = str(exc)
    if "CERTIFICATE_VERIFY_FAILED" in text or "certificate verify failed" in text:
        return (
            "This looks like TLS interception (antivirus or a corporate "
            "proxy re-signing the connection). Terranova already routes "
            "verification through the Windows certificate store; if this "
            "persists, exclude the server in your antivirus's SSL scanning."
        )
    return ""


def verify_smtp(
    creds: SmtpCredentials | None = None, *, timeout: float = _TIMEOUT_SECONDS,
) -> VerifyResult:
    """Connect, negotiate TLS, and log in. **Sends no email.**

    Mirrors :func:`tnv.delivery.send_email`'s connection logic exactly —
    implicit TLS on port 465, STARTTLS otherwise — so a pass here means a
    real send will connect the same way.
    """
    if creds is None:
        creds = resolve_smtp_credentials()
    if creds is None:
        return VerifyResult(
            ok=False,
            summary="Email isn't configured yet.",
            hint="Fill in the server, username, password and From address first.",
        )

    context = ssl.create_default_context()
    try:
        if creds.port == 465:
            with smtplib.SMTP_SSL(
                creds.host, creds.port, context=context, timeout=timeout,
            ) as server:
                server.login(creds.user, creds.password)
        else:
            with smtplib.SMTP(creds.host, creds.port, timeout=timeout) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(creds.user, creds.password)
    except smtplib.SMTPAuthenticationError:
        return VerifyResult(
            ok=False,
            summary="The server rejected that username and password.",
            hint=(
                "If this account uses multi-factor authentication, you may "
                "need an app password rather than the normal one."
            ),
        )
    except smtplib.SMTPNotSupportedError as exc:
        return VerifyResult(
            ok=False,
            summary="The server refused the secure-connection settings.",
            hint=_redact(
                f"Try port 465 instead of {creds.port}. ({exc})", creds.password
            ),
        )
    except (socket.gaierror, socket.herror):
        return VerifyResult(
            ok=False,
            summary=f"Couldn't find the server '{creds.host}'.",
            hint="Check the server address for a typo.",
        )
    except (TimeoutError, socket.timeout):
        return VerifyResult(
            ok=False,
            summary=f"'{creds.host}' didn't respond on port {creds.port}.",
            hint="Check the port, or whether a firewall is blocking it.",
        )
    except ssl.SSLError as exc:
        return VerifyResult(
            ok=False,
            summary="The secure connection to the mail server failed.",
            hint=_tls_hint(exc) or _redact(f"TLS error: {exc}", creds.password),
        )
    except (OSError, smtplib.SMTPException) as exc:
        # Catch-all so a surprising server never surfaces a traceback.
        logger.debug("SMTP verification failed", exc_info=True)
        return VerifyResult(
            ok=False,
            summary="Couldn't connect to the mail server.",
            hint=_tls_hint(exc) or _redact(str(exc), creds.password),
        )

    return VerifyResult(
        ok=True, summary=f"Signed in to {creds.host} as {creds.user}.",
    )


def verify_s3(bucket: str, creds: AwsCredentials | None = None) -> VerifyResult:
    """Confirm the bucket exists and these credentials can reach it.

    Uses ``head_bucket`` — a metadata read. **Uploads nothing.**
    """
    bucket = (bucket or "").strip()
    if not bucket:
        return VerifyResult(
            ok=False,
            summary="No S3 bucket to check.",
            hint=(
                "The bucket comes from the customer's profile "
                "([delivery].customer_s3_bucket in customer.toml)."
            ),
        )

    try:
        import boto3
        from botocore.exceptions import ClientError, NoCredentialsError
    except ImportError:
        return VerifyResult(
            ok=False,
            summary="The AWS libraries aren't installed in this environment.",
        )

    if creds is None:
        creds = resolve_aws_credentials()

    kwargs: dict[str, str] = {}
    if creds is not None:
        kwargs["aws_access_key_id"] = creds.access_key_id
        kwargs["aws_secret_access_key"] = creds.secret_access_key
        if creds.region:
            kwargs["region_name"] = creds.region

    try:
        session = boto3.session.Session(**kwargs)
        session.client("s3").head_bucket(Bucket=bucket)
    except NoCredentialsError:
        return VerifyResult(
            ok=False,
            summary="No AWS credentials are configured.",
            hint="Enter an access key and secret key above.",
        )
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "")).strip()
        if code in ("404", "NoSuchBucket"):
            return VerifyResult(
                ok=False,
                summary=f"Bucket '{bucket}' doesn't exist.",
                hint="Check the bucket name in the customer's profile.",
            )
        if code in ("403", "AccessDenied"):
            return VerifyResult(
                ok=False,
                summary=f"These credentials can't access '{bucket}'.",
                hint="The key is valid but lacks permission on this bucket.",
            )
        if code in ("401", "InvalidAccessKeyId", "SignatureDoesNotMatch"):
            return VerifyResult(
                ok=False,
                summary="AWS rejected that access key or secret key.",
                hint="Check both values for a typo or a trailing space.",
            )
        logger.debug("S3 verification failed", exc_info=True)
        return VerifyResult(
            ok=False, summary=f"AWS refused the request ({code or 'unknown error'}).",
        )
    except Exception as exc:  # never surface a traceback to the operator
        logger.debug("S3 verification failed", exc_info=True)
        secrets = (
            (creds.secret_access_key, creds.access_key_id) if creds else ()
        )
        return VerifyResult(
            ok=False,
            summary="Couldn't reach S3.",
            hint=_tls_hint(exc) or _redact(str(exc), *secrets),
        )

    return VerifyResult(ok=True, summary=f"Reached bucket '{bucket}'.")


__all__ = ["VerifyResult", "verify_s3", "verify_smtp"]
