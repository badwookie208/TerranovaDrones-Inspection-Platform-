from __future__ import annotations

"""S3 upload + pre-signed URL generation for customer deliverables.

Uses boto3's default credential chain (env / instance profile /
``~/.aws/credentials``). Never logs the credential values; only
the bucket / key / expiry are written to the audit log.

The presigned URL grants short-lived GET access. Default expiry
comes from ``customer.toml``'s ``[delivery].secure_link_ttl_days``
field; v1 caps at 7 days to keep the signed-URL TTL within the AWS
SigV4 maximum (7 days for SDK-signed URLs).
"""

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


_MAX_TTL_DAYS = 7
"""AWS SigV4 caps SDK-signed URLs at 7 days. Customer.toml can
request longer; we clamp here and the audit log records the
clamped value."""


@dataclass(frozen=True)
class UploadResult:
    """What :func:`upload_and_sign` did."""

    bucket: str
    keys: tuple[str, ...]
    """One key per artifact uploaded. Stable order: HTML first,
    then PDF if present."""
    signed_url: str
    """Pre-signed GET URL for the primary artifact (the HTML)."""
    expires_at_utc: str
    """ISO 8601 UTC timestamp for when the signed URL expires."""
    region: str
    """The boto3-resolved region (env / config). Logged for audit."""


def upload_and_sign(
    artifacts: list[Path],
    *,
    bucket: str,
    key_prefix: str,
    ttl_days: int,
    region: str | None = None,
) -> UploadResult:
    """Upload ``artifacts`` to ``s3://{bucket}/{key_prefix}/<filename>``
    and return a presigned GET URL for the first one (the HTML by
    convention).

    Parameters
    ----------
    artifacts:
        Local paths to the files to upload, in priority order. The
        first one is the one the signed URL points at.
    bucket:
        S3 bucket name. Read from ``customer.toml`` upstream.
    key_prefix:
        Object-key prefix (no leading or trailing slash). Read from
        ``customer.toml`` upstream — typically the customer slug or
        a per-site path.
    ttl_days:
        Number of days the signed URL is valid. Clamped to
        :data:`_MAX_TTL_DAYS` (AWS SigV4 limit) — clamp is logged.
    region:
        Optional explicit region override. Defaults to boto3's
        resolved region (``AWS_REGION`` env / ``~/.aws/config``).

    Returns
    -------
    UploadResult

    Raises
    ------
    ValueError
        On empty ``artifacts``, missing local files, or empty bucket.
    Exception
        Any boto3 / S3 error propagates. Strict-mode contract — the
        operator must see real send failures.
    """
    if not artifacts:
        raise ValueError("upload_and_sign: no artifacts to upload")
    if not bucket:
        raise ValueError("upload_and_sign: bucket name is required")
    for path in artifacts:
        if not Path(path).is_file():
            raise ValueError(f"upload_and_sign: artifact not found: {path}")

    import boto3

    clamped_ttl = max(1, min(int(ttl_days), _MAX_TTL_DAYS))
    if clamped_ttl != ttl_days:
        logger.warning(
            "upload_and_sign: TTL %d days clamped to %d (AWS SigV4 max)",
            ttl_days,
            clamped_ttl,
        )
    expiry_seconds = clamped_ttl * 86400

    # Explicit credentials from the machine-local store (written by the
    # Delivery-settings dialog) when configured; otherwise boto3's own chain
    # (~/.aws/credentials, environment, instance profile) exactly as before.
    from tnv.delivery.credentials import resolve_aws_credentials

    stored = resolve_aws_credentials()
    session_kwargs: dict[str, str] = {}
    if region:
        session_kwargs["region_name"] = region
    if stored is not None:
        session_kwargs["aws_access_key_id"] = stored.access_key_id
        session_kwargs["aws_secret_access_key"] = stored.secret_access_key
        if stored.region and "region_name" not in session_kwargs:
            session_kwargs["region_name"] = stored.region

    session = boto3.session.Session(**session_kwargs)
    resolved_region = session.region_name or os.environ.get("AWS_REGION", "us-east-1")
    s3 = session.client("s3")

    keys: list[str] = []
    clean_prefix = (key_prefix or "").strip("/")
    for path in artifacts:
        key = f"{clean_prefix}/{Path(path).name}" if clean_prefix else Path(path).name
        s3.upload_file(str(path), bucket, key)
        keys.append(key)

    primary_key = keys[0]
    signed_url = s3.generate_presigned_url(
        ClientMethod="get_object",
        Params={"Bucket": bucket, "Key": primary_key},
        ExpiresIn=expiry_seconds,
    )
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=expiry_seconds)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    return UploadResult(
        bucket=bucket,
        keys=tuple(keys),
        signed_url=signed_url,
        expires_at_utc=expires_at,
        region=resolved_region,
    )
