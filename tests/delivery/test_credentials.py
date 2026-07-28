"""Resolution order for the cloud-publish shared secret.

The credential must never live in ``customers/`` (a tracked directory
mirrored to GitHub), so the operator path is the machine-local
``~/.tnv/delivery.toml``. These tests pin the precedence and the
never-raises contract; the ``isolated_delivery_credentials`` autouse
fixture in ``conftest.py`` supplies the tmp credentials path.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest

from tnv.delivery.credentials import (
    ENV_CLOUD_PUBLISH_SECRET,
    load_delivery_credentials,
    resolve_cloud_publish_secret,
    resolve_credentials_path,
)


def _write_machine_secret(cred_path: Path, secret: str) -> None:
    cred_path.parent.mkdir(parents=True, exist_ok=True)
    cred_path.write_text(
        f'[cloud_publish]\nsecret = "{secret}"\n', encoding="utf-8",
    )


# --- precedence ------------------------------------------------------------


def test_env_var_wins_over_everything(
    isolated_delivery_credentials: Path, monkeypatch: pytest.MonkeyPatch,
):
    _write_machine_secret(isolated_delivery_credentials, "from-machine-file")
    monkeypatch.setenv(ENV_CLOUD_PUBLISH_SECRET, "from-env")

    assert resolve_cloud_publish_secret({"secret": "from-customer-toml"}) == "from-env"


def test_machine_file_outranks_customer_toml(isolated_delivery_credentials: Path):
    """A placeholder someone committed to customer.toml must not shadow the
    operator's real credential."""
    _write_machine_secret(isolated_delivery_credentials, "from-machine-file")

    assert (
        resolve_cloud_publish_secret({"secret": "committed-placeholder"})
        == "from-machine-file"
    )


def test_customer_toml_is_the_back_compat_fallback(
    isolated_delivery_credentials: Path, caplog: pytest.LogCaptureFixture,
):
    with caplog.at_level(logging.WARNING):
        assert resolve_cloud_publish_secret({"secret": "legacy"}) == "legacy"

    # The operator needs to be told a live credential is in a tracked file.
    assert "customer.toml" in caplog.text
    assert "version-controlled" in caplog.text
    # ...without the warning itself leaking the secret into the log.
    assert "legacy" not in caplog.text


def test_no_source_configured_resolves_empty(isolated_delivery_credentials: Path):
    assert resolve_cloud_publish_secret({}) == ""
    assert resolve_cloud_publish_secret(None) == ""
    assert resolve_cloud_publish_secret() == ""


# --- the never-raises contract --------------------------------------------


def test_malformed_credentials_file_falls_through_and_warns(
    isolated_delivery_credentials: Path, caplog: pytest.LogCaptureFixture,
):
    isolated_delivery_credentials.parent.mkdir(parents=True, exist_ok=True)
    isolated_delivery_credentials.write_text("[cloud_publish\nsecret =", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        # Degrades to the next source rather than breaking the delivery run.
        assert resolve_cloud_publish_secret({"secret": "legacy"}) == "legacy"

    assert "syntax error" in caplog.text


def test_utf8_bom_is_tolerated(isolated_delivery_credentials: Path):
    """A BOM must not break the file.

    Every obvious way to create this file on Windows writes UTF-8 *with* a
    BOM — ``Out-File -Encoding utf8``, ``>``, Notepad. ``tomllib.load``
    reads bytes, so the BOM reaches the parser and fails at line 1 column 1
    while the file looks perfect on screen. Hit for real on 2026-07-28 by
    an operator following this runbook's own command.
    """
    isolated_delivery_credentials.parent.mkdir(parents=True, exist_ok=True)
    isolated_delivery_credentials.write_bytes(
        b"\xef\xbb\xbf" + b'[cloud_publish]\nsecret = "bom-prefixed"\n'
    )

    assert resolve_cloud_publish_secret({}) == "bom-prefixed"


def test_utf16_file_degrades_without_raising(
    isolated_delivery_credentials: Path, caplog: pytest.LogCaptureFixture,
):
    """``Out-File -Encoding unicode`` produces UTF-16 — undecodable as
    UTF-8. Must warn and resolve to unconfigured, never raise into a
    delivery run."""
    isolated_delivery_credentials.parent.mkdir(parents=True, exist_ok=True)
    isolated_delivery_credentials.write_bytes(
        '[cloud_publish]\nsecret = "x"\n'.encode("utf-16")
    )

    with caplog.at_level(logging.WARNING):
        assert resolve_cloud_publish_secret({}) == ""

    assert "must be UTF-8" in caplog.text


def test_missing_credentials_file_is_silent(
    isolated_delivery_credentials: Path, caplog: pytest.LogCaptureFixture,
):
    assert not isolated_delivery_credentials.exists()

    with caplog.at_level(logging.WARNING):
        assert load_delivery_credentials() == {}

    assert caplog.text == ""


@pytest.mark.parametrize(
    "doc",
    [
        "",                                       # empty file
        "[cloud_publish]\n",                      # section, no secret
        '[cloud_publish]\nsecret = ""\n',         # empty secret
        '[cloud_publish]\nsecret = "   "\n',      # whitespace-only secret
        "[cloud_publish]\nsecret = 12345\n",      # wrong type
        'cloud_publish = "not-a-table"\n',        # wrong shape
    ],
)
def test_unusable_machine_values_fall_through_to_customer_toml(
    isolated_delivery_credentials: Path, doc: str,
):
    isolated_delivery_credentials.parent.mkdir(parents=True, exist_ok=True)
    isolated_delivery_credentials.write_text(doc, encoding="utf-8")

    assert resolve_cloud_publish_secret({"secret": "legacy"}) == "legacy"


@pytest.mark.parametrize("cloud_cfg", [{"secret": ""}, {"secret": "  "}, {"secret": None},
                                       {"secret": 7}, {"url": "https://x.invalid"}])
def test_unusable_customer_toml_values_resolve_empty(
    isolated_delivery_credentials: Path, cloud_cfg: dict,
):
    assert resolve_cloud_publish_secret(cloud_cfg) == ""


def test_values_are_stripped(
    isolated_delivery_credentials: Path, monkeypatch: pytest.MonkeyPatch,
):
    """A secret pasted into a config file or env var commonly carries
    trailing whitespace/newline — which would silently break the HMAC
    compare against the cloud."""
    monkeypatch.setenv(ENV_CLOUD_PUBLISH_SECRET, "  padded-env  ")
    assert resolve_cloud_publish_secret({}) == "padded-env"

    monkeypatch.delenv(ENV_CLOUD_PUBLISH_SECRET)
    _write_machine_secret(isolated_delivery_credentials, "  padded-file  ")
    assert resolve_cloud_publish_secret({}) == "padded-file"


# --- the documented path ---------------------------------------------------


def test_credentials_path_is_the_documented_dot_tnv_location(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
):
    """Pins the runbook's instruction to the code. ``~/.tnv/`` is the
    established per-user tnv config dir (last_aircraft.toml, dji_sdk.toml)."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))

    assert resolve_credentials_path() == tmp_path / ".tnv" / "delivery.toml"
