from __future__ import annotations

from pathlib import Path

import pytest

from tnv.delivery import credentials


@pytest.fixture(autouse=True)
def isolated_delivery_credentials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point the machine-local credentials file at an empty tmp dir.

    :func:`tnv.delivery.credentials.resolve_cloud_publish_secret` reads
    ``~/.tnv/delivery.toml`` — real operator-machine state. Without this
    fixture, every delivery test would silently pick up the credentials
    of whoever runs the suite: green on CI (no such file) and wrong on
    the operator's own laptop, where the real secret would override the
    fixture's ``customer.toml`` value. Autouse so a future test can't
    forget it.

    Yields the (initially absent) credentials path, so a test that
    *wants* to exercise the machine-local source can just write to it.
    """
    cred_path = tmp_path / "dot-tnv" / "delivery.toml"
    monkeypatch.setattr(credentials, "resolve_credentials_path", lambda: cred_path)
    monkeypatch.delenv(credentials.ENV_CLOUD_PUBLISH_SECRET, raising=False)
    return cred_path
