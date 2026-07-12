"""make_store_from_settings — whitespace robustness + LocalStore fallback."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from app.ingestion import storage


def _settings(**kw):
    base = dict(
        s3_endpoint="",
        s3_bucket="",
        s3_region="us-east-1",
        s3_access_key="",
        s3_secret_key="",
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_make_store_strips_whitespace_from_s3_settings():
    """A trailing space on S3_ENDPOINT (common dashboard paste error) makes
    botocore raise `ValueError: Invalid endpoint` and 500 every upload. The
    factory must strip it."""
    captured: dict = {}

    class _FakeS3:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    with (
        patch.object(storage, "S3Store", _FakeS3),
        patch(
            "app.core.config.get_settings",
            return_value=_settings(
                s3_endpoint="https://s3.us-west-2.amazonaws.com  ",
                s3_bucket=" my-bucket \n",
                s3_access_key=" AKIA ",
                s3_secret_key=" secret ",
            ),
        ),
    ):
        store = storage.make_store_from_settings()

    assert isinstance(store, _FakeS3)
    assert captured["endpoint_url"] == "https://s3.us-west-2.amazonaws.com"
    assert captured["bucket"] == "my-bucket"
    assert captured["access_key"] == "AKIA"
    assert captured["secret_key"] == "secret"


def test_make_store_local_fallback_when_endpoint_only_whitespace():
    with patch(
        "app.core.config.get_settings",
        return_value=_settings(s3_endpoint="   ", s3_bucket="b"),
    ):
        store = storage.make_store_from_settings()
    assert isinstance(store, storage.LocalStore)
