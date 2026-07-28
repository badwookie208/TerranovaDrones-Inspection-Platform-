"""Machine-local delivery credentials.

The credentials the delivery channels need are **operator-machine
state**, not customer state: they authenticate *this workstation* to a
service, they're identical across every customer the operator serves,
and they must never enter version control. ``customers/`` is a tracked
directory mirrored to GitHub, so a secret written into a
``customer.toml`` is a secret published to the remote.

Storage layout: ``~/.tnv/delivery.toml`` — the same per-OS-user
convention already used by :mod:`tnv.last_aircraft_cache`
(``~/.tnv/last_aircraft.toml``) and the DJI SDK locator
(``~/.tnv/dji_sdk.toml``)::

    # ~/.tnv/delivery.toml
    [cloud_publish]
    secret = "…"

    [smtp]
    host = "smtp.office365.com"
    port = 587
    user = "ops@example.com"
    password = "…"
    from = "ops@example.com"

    [aws]
    access_key_id = "AKIA…"
    secret_access_key = "…"
    region = "us-east-2"

This file is the single machine-local home for every delivery credential
(gap-review C2). It is chosen over ``QSettings`` because the ``tnv`` CLI
must read the same configuration without importing Qt, and over the OS
credential manager because non-secret settings (host, port, region) want
a file anyway and one store beats two. It is **plaintext**, which is no
worse than the ``TNV_SMTP_*`` environment variables it replaces — those
also leak into child processes and crash dumps — but it is not a secret
vault: it deserves the same handling as any credential file.

Resolution order for the cloud-publish shared secret, highest first:

1. ``$TNV_CLOUD_PUBLISH_SECRET`` — for CI and for scripts driving many
   sites non-interactively. Deliberately NOT the daily-flow mechanism
   (Strategic Priority #2: no env vars in the operator's daily flow).
2. ``~/.tnv/delivery.toml``'s ``[cloud_publish].secret`` — **the
   operator path**, and the file the delivery-settings dialog (gap-review
   C2) will read and write once it exists.
3. ``[delivery.cloud_publish].secret`` in ``customer.toml`` —
   back-compat for existing configs and test fixtures. Supported, but a
   value here is logged as a warning: it means a live credential is
   sitting in a tracked file.

The machine-local file deliberately outranks ``customer.toml`` so that a
placeholder or stale value committed by someone else cannot override the
real credential on the operator's own machine.

Contract: reads never raise. A missing or malformed file resolves to the
next source in the order above, exactly like a missing one.
"""
from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

logger = logging.getLogger(__name__)

ENV_CLOUD_PUBLISH_SECRET = "TNV_CLOUD_PUBLISH_SECRET"
"""Env-var override for the cloud-publish shared secret (CI / scripted runs)."""

_CLOUD_PUBLISH_SECTION = "cloud_publish"


def resolve_credentials_path() -> Path:
    """Return ``~/.tnv/delivery.toml`` resolved against the OS user's home.

    The file is never created by this module — it's written by the
    operator (or, later, by the delivery-settings dialog). A missing file
    is an ordinary "not configured here" state, not an error.
    """
    return Path.home() / ".tnv" / "delivery.toml"


def load_delivery_credentials() -> dict[str, Any]:
    """Return the parsed ``~/.tnv/delivery.toml``, or ``{}``.

    Best-effort: a missing file, an unreadable file, and a malformed file
    all resolve to ``{}`` so a broken credentials file degrades to
    "unconfigured" rather than breaking a delivery run. The parse failure
    is logged at WARNING (a malformed file is usually a typo the operator
    wants to know about); a merely-absent file logs nothing.

    Decoded as ``utf-8-sig`` so a **UTF-8 BOM is tolerated**. This file is
    hand-created by an operator on Windows, where the obvious ways to write
    it — ``Out-File``, ``>``, Notepad's "UTF-8" — all emit a BOM. Feeding
    that to ``tomllib.load`` (which reads bytes) fails with the maximally
    unhelpful "Invalid statement (at line 1, column 1)" while the file
    looks perfect on screen. The operator did nothing wrong, so this reads
    the file rather than blaming them (Strategic Priority #2).
    """
    path = resolve_credentials_path()
    if not path.is_file():
        return {}
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning(
            "delivery credentials: could not read %s (%s) — treating as "
            "unconfigured. The file must be UTF-8 text.",
            path, exc,
        )
        return {}
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        logger.warning(
            "delivery credentials: could not parse %s (%s) — treating as "
            "unconfigured; check the file for a TOML syntax error",
            path, exc,
        )
        return {}
    return doc if isinstance(doc, dict) else {}


def resolve_cloud_publish_secret(cloud_cfg: Mapping[str, Any] | None = None) -> str:
    """Return the cloud-publish shared secret, or ``""`` if unconfigured.

    *cloud_cfg* is the ``[delivery.cloud_publish]`` block from
    ``customer.toml`` — consulted last, only for back-compat. See the
    module docstring for the full precedence order.

    The returned value is used two ways depending on how the *cloud* is
    configured (see :mod:`tnv.delivery.saas`): as the HMAC key for the
    ``X-Terranova-Signature`` service token when the backend has
    ``EDGE_INGEST_SHARED_SECRET`` set, and as the ``Authorization:
    Bearer`` value otherwise. Both come from this one resolution, so the
    two call sites in :mod:`tnv.delivery.ship` cannot drift apart.
    """
    from_env = os.environ.get(ENV_CLOUD_PUBLISH_SECRET, "").strip()
    if from_env:
        return from_env

    section = load_delivery_credentials().get(_CLOUD_PUBLISH_SECTION)
    if isinstance(section, Mapping):
        from_file = section.get("secret")
        if isinstance(from_file, str) and from_file.strip():
            return from_file.strip()

    if isinstance(cloud_cfg, Mapping):
        from_customer_toml = cloud_cfg.get("secret")
        if isinstance(from_customer_toml, str) and from_customer_toml.strip():
            logger.warning(
                "delivery credentials: using the cloud-publish secret from "
                "customer.toml. customers/ is version-controlled — move this "
                "value to %s under [cloud_publish].secret and delete it from "
                "the committed file.",
                resolve_credentials_path(),
            )
            return from_customer_toml.strip()

    return ""


# ---------------------------------------------------------------------------
# SMTP + AWS (gap-review C2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SmtpCredentials:
    """Everything :func:`tnv.delivery.email.send_email` needs to connect."""

    host: str
    port: int
    user: str
    password: str
    sender: str


@dataclass(frozen=True)
class AwsCredentials:
    """Explicit S3 credentials. ``region`` may be empty (boto3 resolves it)."""

    access_key_id: str
    secret_access_key: str
    region: str


#: (env var, TOML key, operator-facing label) for each required SMTP field.
#: The label is what a person sees — never the env-var name (Priority #2:
#: an operator should not have to know an env var exists).
_SMTP_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("TNV_SMTP_HOST", "host", "Server"),
    ("TNV_SMTP_USER", "user", "Username"),
    ("TNV_SMTP_PASSWORD", "password", "Password"),
    ("TNV_SMTP_FROM", "from", "From address"),
)

_DEFAULT_SMTP_PORT = 587


def _section(name: str) -> Mapping[str, Any]:
    block = load_delivery_credentials().get(name)
    return block if isinstance(block, Mapping) else {}


def _field(env_var: str, block: Mapping[str, Any], key: str) -> str:
    """Env var wins, then the machine-local file. Matches the cloud-publish
    precedence so there is one rule to remember."""
    from_env = os.environ.get(env_var, "").strip()
    if from_env:
        return from_env
    value = block.get(key)
    return value.strip() if isinstance(value, str) else ""


def smtp_missing_fields() -> tuple[str, ...]:
    """Operator-facing labels of the SMTP fields that aren't configured.

    Empty tuple means email delivery is ready to attempt. Port is excluded:
    it always has a working default (587/STARTTLS).
    """
    block = _section("smtp")
    return tuple(
        label for env_var, key, label in _SMTP_FIELDS
        if not _field(env_var, block, key)
    )


def resolve_smtp_credentials() -> SmtpCredentials | None:
    """Return complete SMTP credentials, or ``None`` if any field is missing.

    ``None`` rather than an exception: the caller decides whether a missing
    configuration is fatal (``send_email``) or merely something to report in
    a readiness panel.
    """
    block = _section("smtp")
    if smtp_missing_fields():
        return None

    raw_port = os.environ.get("TNV_SMTP_PORT", "").strip() or block.get("port")
    try:
        port = int(raw_port) if raw_port not in (None, "") else _DEFAULT_SMTP_PORT
    except (TypeError, ValueError):
        logger.warning(
            "delivery credentials: SMTP port %r is not a number — using %d",
            raw_port, _DEFAULT_SMTP_PORT,
        )
        port = _DEFAULT_SMTP_PORT

    return SmtpCredentials(
        host=_field("TNV_SMTP_HOST", block, "host"),
        port=port,
        user=_field("TNV_SMTP_USER", block, "user"),
        password=_field("TNV_SMTP_PASSWORD", block, "password"),
        sender=_field("TNV_SMTP_FROM", block, "from"),
    )


def resolve_aws_credentials() -> AwsCredentials | None:
    """Return explicit S3 credentials, or ``None`` to use boto3's own chain.

    ``None`` is a perfectly good outcome — it means "nothing configured
    here", and boto3 falls back to ``~/.aws/credentials``, the environment,
    or an instance profile exactly as it did before this store existed.
    Never returns a half-filled pair: both the key id and the secret must be
    present, or the whole thing is treated as unconfigured.
    """
    block = _section("aws")
    key_id = _field("AWS_ACCESS_KEY_ID", block, "access_key_id")
    secret = _field("AWS_SECRET_ACCESS_KEY", block, "secret_access_key")
    if not key_id or not secret:
        return None
    return AwsCredentials(
        access_key_id=key_id,
        secret_access_key=secret,
        region=_field("AWS_REGION", block, "region"),
    )


#: Where the AWS CLI keeps its configuration. Presence of either file means
#: this machine has been set up with `aws configure` (or `aws sso login`), so
#: boto3's own chain will find something at ship time.
_AWS_CONFIG_FILES: tuple[tuple[str, str], ...] = (
    ("AWS_SHARED_CREDENTIALS_FILE", "~/.aws/credentials"),
    ("AWS_CONFIG_FILE", "~/.aws/config"),
)


def aws_credentials_available() -> bool:
    """True when something can supply S3 credentials. **Purely local.**

    Checks this store (which already covers ``AWS_ACCESS_KEY_ID`` /
    ``AWS_SECRET_ACCESS_KEY`` via the env-first precedence), then whether the
    AWS CLI's own config files exist.

    It deliberately does NOT ask botocore to resolve its default chain.
    Measured 2026-07-28: ``Session().get_credentials()`` takes **2.2 seconds**
    on an unconfigured machine because it probes the EC2 instance-metadata
    service over the network and waits for the timeout. The Deliver panel
    calls this on every refresh and every checkbox toggle, so that is a
    two-second UI freeze per click — for a check whose whole job is to be
    cheap enough to run while painting a panel.

    Trade-off, stated plainly: a host whose ONLY credential source is an EC2
    instance profile or container role reads as "not configured" here and
    Ship stays disabled. That is not the operator-workstation scenario this
    app ships for (a Windows laptop in the field), and it is recoverable in
    seconds — the panel says what's missing and the settings dialog takes
    explicit keys. A guaranteed freeze on every click is the worse bug.
    """
    if resolve_aws_credentials() is not None:
        return True
    for env_var, default in _AWS_CONFIG_FILES:
        raw = os.environ.get(env_var) or default
        try:
            if Path(raw).expanduser().is_file():
                return True
        except (OSError, RuntimeError):  # pragma: no cover - odd HOME values
            continue
    return False


@dataclass(frozen=True)
class ChannelReadiness:
    """Whether a delivery channel can be attempted, and what's missing.

    Consumed by the Deliver panel to pre-flight the Ship button instead of
    letting the operator discover a missing credential partway through
    shipping a real customer deliverable.
    """

    channel: str
    ready: bool
    missing: tuple[str, ...]
    summary: str
    """One plain-language line. Safe to show verbatim in the GUI."""


def delivery_readiness(channel: str) -> ChannelReadiness:
    """Report whether *channel* has the credentials it needs.

    Local inspection only — reads this store and checks for the AWS CLI's
    config files; never opens a socket (see
    :func:`aws_credentials_available` for why that matters). Cheap enough to
    call on every panel refresh.

    "Ready" means "we have what we need to try". Whether the credentials are
    *correct* is what the settings dialog's Verify buttons are for — the two
    questions are genuinely different, and conflating them is how config
    that looks right gets trusted.
    """
    if channel == "email":
        missing = smtp_missing_fields()
        return ChannelReadiness(
            channel=channel,
            ready=not missing,
            missing=missing,
            summary=(
                "Email delivery is configured."
                if not missing
                else "Email delivery needs: " + ", ".join(missing)
            ),
        )

    if channel == "signed_link":
        available = aws_credentials_available()
        return ChannelReadiness(
            channel=channel,
            ready=available,
            missing=() if available else ("AWS access key", "AWS secret key"),
            summary=(
                "S3 delivery is configured."
                if available
                else "S3 delivery needs AWS credentials."
            ),
        )

    # Unknown channels (e.g. cmms_webhook) carry their own config in
    # customer.toml; nothing machine-local to pre-flight.
    return ChannelReadiness(
        channel=channel,
        ready=True,
        missing=(),
        summary=f"No machine-local credentials required for {channel}.",
    )


# ---------------------------------------------------------------------------
# Writing (the settings dialog's back end)
# ---------------------------------------------------------------------------


def save_delivery_credentials(doc: Mapping[str, Any]) -> Path:
    """Write *doc* to ``~/.tnv/delivery.toml`` atomically. Returns the path.

    Atomic via temp-file + :func:`os.replace` so an interrupted save cannot
    leave the operator with a half-written credentials file — the failure
    mode would be a delivery that stops working for no visible reason.

    Written as UTF-8 **without a BOM**: ``tomllib`` reads bytes, and a BOM
    makes it fail at "line 1, column 1" on a file that looks perfect (hit
    for real on 2026-07-28). Unlike the read path, this raises — a settings
    dialog must tell the operator their credentials were not saved.
    """
    import tempfile

    import tomli_w

    path = resolve_credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".delivery.", suffix=".toml.tmp", dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            tomli_w.dump(dict(doc), f)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:  # pragma: no cover - best-effort
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best-effort
            pass
        raise

    try:
        # Owner-only where it means something. On Windows this is close to a
        # no-op (ACLs govern), so it is a courtesy, not a security control.
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover - platform-dependent
        pass
    return path


__all__ = [
    "AwsCredentials",
    "ChannelReadiness",
    "ENV_CLOUD_PUBLISH_SECRET",
    "SmtpCredentials",
    "aws_credentials_available",
    "delivery_readiness",
    "load_delivery_credentials",
    "resolve_aws_credentials",
    "resolve_cloud_publish_secret",
    "resolve_credentials_path",
    "resolve_smtp_credentials",
    "save_delivery_credentials",
    "smtp_missing_fields",
]
