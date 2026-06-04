from __future__ import annotations

"""Tests for the S3 upload + presign layer.

boto3's session/client are monkeypatched out — we never make a real
AWS call. The test verifies the call shape (bucket, key, presign
parameters) and the response shape that flows back into the audit
log via :mod:`tnv.delivery.ship`.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from tnv.delivery.s3_link import _MAX_TTL_DAYS, upload_and_sign


class _FakeS3Client:
    def __init__(self) -> None:
        self.uploaded: list[tuple[str, str, str]] = []
        self.presign_calls: list[dict] = []

    def upload_file(self, local: str, bucket: str, key: str) -> None:
        self.uploaded.append((local, bucket, key))

    def generate_presigned_url(self, ClientMethod: str, Params: dict, ExpiresIn: int) -> str:
        self.presign_calls.append(
            {"method": ClientMethod, "params": Params, "expires_in": ExpiresIn}
        )
        return f"https://example-bucket.s3.us-east-1.amazonaws.com/{Params['Key']}?signature=fake"


class _FakeSession:
    def __init__(self, region_name: str | None = None):
        self.region_name = region_name or "us-east-1"
        self.client_calls: list[str] = []
        self._s3 = _FakeS3Client()

    def client(self, name: str):
        self.client_calls.append(name)
        return self._s3


@pytest.fixture
def fake_boto3(monkeypatch):
    """Patch boto3.session.Session to return our fake."""
    import boto3

    fake_session = _FakeSession()

    def _session_factory(*args, **kwargs):
        return fake_session

    monkeypatch.setattr(boto3.session, "Session", _session_factory)
    return fake_session


@pytest.fixture
def two_artifacts(tmp_path: Path) -> list[Path]:
    html = tmp_path / "acme-2026-06-15-customer-portal.html"
    html.write_text("<html>portal</html>", encoding="utf-8")
    pdf = tmp_path / "acme-2026-06-15-inspection-report.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake report")
    return [html, pdf]


def test_upload_and_sign_uploads_every_artifact(fake_boto3, two_artifacts):
    result = upload_and_sign(
        two_artifacts,
        bucket="acme-deliverables",
        key_prefix="2026-06-15",
        ttl_days=3,
    )
    assert result.bucket == "acme-deliverables"
    uploaded = fake_boto3._s3.uploaded
    assert len(uploaded) == 2
    assert uploaded[0][1] == "acme-deliverables"
    assert uploaded[0][2] == "2026-06-15/acme-2026-06-15-customer-portal.html"
    assert uploaded[1][2] == "2026-06-15/acme-2026-06-15-inspection-report.pdf"
    # Keys preserved in order.
    assert result.keys == (
        "2026-06-15/acme-2026-06-15-customer-portal.html",
        "2026-06-15/acme-2026-06-15-inspection-report.pdf",
    )


def test_signed_url_is_for_the_primary_artifact(fake_boto3, two_artifacts):
    result = upload_and_sign(
        two_artifacts,
        bucket="acme-deliverables",
        key_prefix="prefix",
        ttl_days=1,
    )
    presign = fake_boto3._s3.presign_calls[0]
    assert presign["method"] == "get_object"
    assert presign["params"]["Bucket"] == "acme-deliverables"
    # Signed URL targets the HTML, not the PDF.
    assert presign["params"]["Key"].endswith("customer-portal.html")
    assert "customer-portal.html" in result.signed_url


def test_ttl_translated_to_expires_in_seconds(fake_boto3, two_artifacts):
    upload_and_sign(
        two_artifacts,
        bucket="acme",
        key_prefix="x",
        ttl_days=2,
    )
    presign = fake_boto3._s3.presign_calls[0]
    assert presign["expires_in"] == 2 * 86400


def test_ttl_clamped_to_aws_sigv4_max(fake_boto3, two_artifacts, caplog):
    """Customer.toml can request 30 days; AWS SigV4 caps at 7."""
    caplog.set_level("WARNING")
    upload_and_sign(
        two_artifacts,
        bucket="acme",
        key_prefix="x",
        ttl_days=30,
    )
    presign = fake_boto3._s3.presign_calls[0]
    assert presign["expires_in"] == _MAX_TTL_DAYS * 86400
    assert any("clamped" in r.message for r in caplog.records)


def test_empty_artifacts_raises(fake_boto3):
    with pytest.raises(ValueError, match="no artifacts"):
        upload_and_sign([], bucket="acme", key_prefix="x", ttl_days=1)


def test_missing_local_file_raises(fake_boto3, tmp_path: Path):
    with pytest.raises(ValueError, match="not found"):
        upload_and_sign(
            [tmp_path / "nowhere.html"],
            bucket="acme",
            key_prefix="x",
            ttl_days=1,
        )


def test_missing_bucket_raises(fake_boto3, two_artifacts):
    with pytest.raises(ValueError, match="bucket"):
        upload_and_sign(two_artifacts, bucket="", key_prefix="x", ttl_days=1)


def test_empty_key_prefix_keeps_file_at_bucket_root(fake_boto3, two_artifacts):
    result = upload_and_sign(
        two_artifacts,
        bucket="acme",
        key_prefix="",
        ttl_days=1,
    )
    # No leading "/" stripped from empty prefix.
    assert result.keys[0] == "acme-2026-06-15-customer-portal.html"


def test_result_carries_expires_at_iso8601_utc(fake_boto3, two_artifacts):
    result = upload_and_sign(
        two_artifacts,
        bucket="acme",
        key_prefix="x",
        ttl_days=1,
    )
    assert result.expires_at_utc.endswith("Z")
    assert "T" in result.expires_at_utc
