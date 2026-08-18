"""Object storage abstraction for orthomosaic uploads.

S3Store covers both AWS S3 and MinIO (S3-compatible). LocalStore is the
test/offline fallback that copies into a local directory and returns a
`file://` URI.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol


class ObjectStore(Protocol):
    def upload(self, local_path: Path, dest_key: str) -> str: ...

    def delete(self, dest_key: str) -> None: ...

    def presigned_url(self, dest_key: str, *, expires_in: int) -> str | None: ...


class S3Store:
    """boto3-backed S3 / MinIO uploader."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
        access_key: str | None = None,
        secret_key: str | None = None,
    ) -> None:
        import boto3
        from botocore.client import Config as BotoConfig

        kwargs: dict = {
            "region_name": region,
            "config": BotoConfig(signature_version="s3v4"),
        }
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        if access_key:
            kwargs["aws_access_key_id"] = access_key
        if secret_key:
            kwargs["aws_secret_access_key"] = secret_key

        self._client = boto3.client("s3", **kwargs)
        self._bucket = bucket
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception:
            try:
                self._client.create_bucket(Bucket=self._bucket)
            except Exception:
                # Surface only on actual upload — head_bucket can 403 on prod S3
                # even when the bucket exists (perms-on-bucket vs perms-on-object).
                pass

    def upload(self, local_path: Path, dest_key: str) -> str:
        self._client.upload_file(str(local_path), self._bucket, dest_key)
        return f"s3://{self._bucket}/{dest_key}"

    def delete(self, dest_key: str) -> None:
        # delete_object is idempotent — no error if the key is already gone.
        self._client.delete_object(Bucket=self._bucket, Key=dest_key)

    def presigned_url(self, dest_key: str, *, expires_in: int) -> str | None:
        """A time-limited HTTPS URL for ``dest_key``.

        Purely local: botocore computes a SigV4 signature without contacting S3,
        so this is cheap enough to call per-field on a response. It also does not
        check that the key EXISTS — a signed URL for a missing object signs fine
        and 404s when fetched, which is the same thing the unsigned URL did.
        """
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": dest_key},
            ExpiresIn=expires_in,
        )


class LocalStore:
    """Filesystem-backed store; returns `file://` URIs. Used in tests and
    when S3 is not configured."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def upload(self, local_path: Path, dest_key: str) -> str:
        import shutil

        dest = self.root / dest_key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(local_path, dest)
        return f"file://{dest.as_posix()}"

    def delete(self, dest_key: str) -> None:
        (self.root / dest_key).unlink(missing_ok=True)

    def presigned_url(self, dest_key: str, *, expires_in: int) -> str | None:
        """Always None — a ``file://`` URI cannot be signed or fetched by a
        browser. Callers treat None as "leave the URI alone", which keeps dev and
        test behaviour exactly as it was."""
        return None


def make_store_from_settings() -> ObjectStore:
    """Build the right store from Settings. Falls back to LocalStore when S3 is unset.

    Every S3 setting is `.strip()`-ed: env vars pasted into a dashboard often
    carry a trailing space/newline, and botocore rejects an endpoint URL with
    whitespace outright (`ValueError: Invalid endpoint`), which would 500 every
    upload (logos, defect photos, report images).
    """
    from app.core.config import get_settings

    s = get_settings()
    endpoint = (s.s3_endpoint or "").strip()
    bucket = (s.s3_bucket or "").strip()
    if not endpoint or not bucket:
        import tempfile
        return LocalStore(Path(tempfile.gettempdir()) / "terranova-uploads")
    return S3Store(
        bucket=bucket,
        endpoint_url=endpoint,
        region=(s.s3_region or "").strip() or "us-east-1",
        access_key=(s.s3_access_key or "").strip() or None,
        secret_key=(s.s3_secret_key or "").strip() or None,
    )
