"""SMTP + AWS credentials and per-channel readiness (gap-review C2).

Before this, delivery credentials existed only as `TNV_SMTP_*` environment
variables and boto3's default chain, with no way to set them from the GUI and
no pre-flight: a week-one operator ticked the DLP checklist, clicked Ship on a
real customer deliverable, and only then learned SMTP wasn't configured.

The `isolated_delivery_credentials` autouse fixture (conftest.py) points the
store at a tmp path so these never read the operator's real machine state.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from tnv.delivery.credentials import (
    aws_credentials_available,
    delivery_readiness,
    resolve_aws_credentials,
    resolve_smtp_credentials,
    save_delivery_credentials,
    smtp_missing_fields,
)

_SMTP_ENV = (
    "TNV_SMTP_HOST", "TNV_SMTP_PORT", "TNV_SMTP_USER",
    "TNV_SMTP_PASSWORD", "TNV_SMTP_FROM",
)
_AWS_ENV = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")


@pytest.fixture(autouse=True)
def _no_ambient_delivery_env(monkeypatch: pytest.MonkeyPatch):
    """A developer with real SMTP/AWS env vars must not change these results."""
    for name in _SMTP_ENV + _AWS_ENV:
        monkeypatch.delenv(name, raising=False)


def _write(cred_path: Path, body: str) -> None:
    cred_path.parent.mkdir(parents=True, exist_ok=True)
    cred_path.write_text(body, encoding="utf-8")


_FULL_SMTP = """
[smtp]
host = "smtp.office365.com"
port = 465
user = "ops@example.com"
password = "s3cret"
from = "ops@example.com"
"""


# --- SMTP ------------------------------------------------------------------


def test_smtp_resolves_from_the_machine_local_file(isolated_delivery_credentials: Path):
    _write(isolated_delivery_credentials, _FULL_SMTP)

    creds = resolve_smtp_credentials()
    assert creds is not None
    assert creds.host == "smtp.office365.com"
    assert creds.port == 465
    assert creds.user == "ops@example.com"
    assert creds.password == "s3cret"
    assert creds.sender == "ops@example.com"
    assert smtp_missing_fields() == ()


def test_smtp_port_defaults_to_587_when_absent(isolated_delivery_credentials: Path):
    _write(isolated_delivery_credentials, _FULL_SMTP.replace("port = 465\n", ""))

    creds = resolve_smtp_credentials()
    assert creds is not None and creds.port == 587


def test_smtp_non_numeric_port_falls_back_rather_than_raising(
    isolated_delivery_credentials: Path,
):
    """A typo'd port must not blow up a delivery run mid-ship."""
    _write(isolated_delivery_credentials, _FULL_SMTP.replace("465", '"not-a-port"'))

    creds = resolve_smtp_credentials()
    assert creds is not None and creds.port == 587


def test_env_vars_still_override_the_file(
    isolated_delivery_credentials: Path, monkeypatch: pytest.MonkeyPatch,
):
    """CI and scripted runs keep working — same precedence as cloud_publish."""
    _write(isolated_delivery_credentials, _FULL_SMTP)
    monkeypatch.setenv("TNV_SMTP_HOST", "smtp.from-env.example")

    creds = resolve_smtp_credentials()
    assert creds is not None
    assert creds.host == "smtp.from-env.example"
    assert creds.user == "ops@example.com", "unset env fields fall back to the file"


def test_partial_smtp_config_is_not_usable(isolated_delivery_credentials: Path):
    _write(isolated_delivery_credentials, '[smtp]\nhost = "smtp.example"\n')

    assert resolve_smtp_credentials() is None
    assert set(smtp_missing_fields()) == {"Username", "Password", "From address"}


def test_missing_fields_are_operator_labels_not_env_var_names(
    isolated_delivery_credentials: Path,
):
    """Priority #2: an operator must never be told to set an env var."""
    missing = smtp_missing_fields()

    assert missing, "nothing configured — expected every field to be reported"
    for label in missing:
        assert "TNV_" not in label
        assert label.upper() != label, f"{label!r} reads like an env var, not a label"


# --- AWS -------------------------------------------------------------------


def test_aws_resolves_from_the_file(isolated_delivery_credentials: Path):
    _write(
        isolated_delivery_credentials,
        '[aws]\naccess_key_id = "AKIAX"\nsecret_access_key = "shh"\nregion = "us-east-2"\n',
    )

    creds = resolve_aws_credentials()
    assert creds is not None
    assert (creds.access_key_id, creds.secret_access_key, creds.region) == (
        "AKIAX", "shh", "us-east-2",
    )
    assert aws_credentials_available() is True


def test_half_configured_aws_is_treated_as_unconfigured(
    isolated_delivery_credentials: Path,
):
    """A key id with no secret must fall back to boto3's chain, not produce a
    broken half-pair that fails deep inside botocore."""
    _write(isolated_delivery_credentials, '[aws]\naccess_key_id = "AKIAX"\n')

    assert resolve_aws_credentials() is None


def test_aws_availability_never_asks_botocore(
    isolated_delivery_credentials: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
):
    """Regression: this must stay a purely local check.

    Measured 2026-07-28, `boto3.session.Session().get_credentials()` took
    **2.2 seconds** on an unconfigured machine — it probes the EC2
    instance-metadata service over the network and waits for the timeout.
    The Deliver panel calls this on every refresh and every checkbox toggle,
    so reintroducing it means a two-second UI freeze per click.
    """
    import boto3

    def _explode(*args, **kwargs):
        raise AssertionError(
            "aws_credentials_available() reached botocore — that costs ~2s "
            "per call and freezes the Deliver panel"
        )

    monkeypatch.setattr(boto3.session, "Session", _explode)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "nope"))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "nope-either"))

    assert aws_credentials_available() is False  # must not raise


def test_aws_availability_detects_an_aws_cli_configured_machine(
    isolated_delivery_credentials: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
):
    """`aws configure` writes ~/.aws/credentials; boto3 will find it at ship
    time, so the pre-flight must not block Ship on such a machine."""
    shared = tmp_path / "credentials"
    shared.write_text("[default]\naws_access_key_id = AKIAX\n", encoding="utf-8")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(shared))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "absent"))

    assert aws_credentials_available() is True


def test_aws_region_may_be_absent(isolated_delivery_credentials: Path):
    _write(
        isolated_delivery_credentials,
        '[aws]\naccess_key_id = "AKIAX"\nsecret_access_key = "shh"\n',
    )

    creds = resolve_aws_credentials()
    assert creds is not None and creds.region == ""


# --- readiness -------------------------------------------------------------


def test_email_readiness_reports_what_is_missing(isolated_delivery_credentials: Path):
    readiness = delivery_readiness("email")

    assert readiness.ready is False
    assert readiness.missing
    assert "Password" in readiness.missing
    assert "needs" in readiness.summary


def test_email_readiness_ready_when_configured(isolated_delivery_credentials: Path):
    _write(isolated_delivery_credentials, _FULL_SMTP)

    readiness = delivery_readiness("email")
    assert readiness.ready is True
    assert readiness.missing == ()


def test_signed_link_readiness_follows_aws(
    isolated_delivery_credentials: Path, monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        "tnv.delivery.credentials.aws_credentials_available", lambda: False
    )
    assert delivery_readiness("signed_link").ready is False

    monkeypatch.setattr(
        "tnv.delivery.credentials.aws_credentials_available", lambda: True
    )
    assert delivery_readiness("signed_link").ready is True


def test_unknown_channel_is_ready_by_default(isolated_delivery_credentials: Path):
    """cmms_webhook carries its config in customer.toml — nothing
    machine-local to pre-flight, so it must not be blocked."""
    assert delivery_readiness("cmms_webhook").ready is True


def test_readiness_summary_is_safe_to_show_verbatim(
    isolated_delivery_credentials: Path,
):
    _write(isolated_delivery_credentials, _FULL_SMTP)

    for channel in ("email", "signed_link", "cmms_webhook"):
        summary = delivery_readiness(channel).summary
        assert summary and not summary.endswith(":")
        assert "s3cret" not in summary, "readiness text must never carry a secret"


# --- the writer ------------------------------------------------------------


def test_save_round_trips(isolated_delivery_credentials: Path):
    doc = {
        "cloud_publish": {"secret": "abc"},
        "smtp": {"host": "smtp.example", "port": 587, "user": "u",
                 "password": "p", "from": "f@example"},
        "aws": {"access_key_id": "AKIAX", "secret_access_key": "shh",
                "region": "us-east-2"},
    }
    path = save_delivery_credentials(doc)

    assert path == isolated_delivery_credentials
    with open(path, "rb") as f:
        assert tomllib.load(f) == doc

    creds = resolve_smtp_credentials()
    assert creds is not None and creds.host == "smtp.example"


def test_save_writes_utf8_without_a_bom(isolated_delivery_credentials: Path):
    """tomllib reads bytes; a BOM fails at line 1 column 1 on a file that
    looks perfect. Hit for real on 2026-07-28."""
    save_delivery_credentials({"smtp": {"host": "smtp.example"}})

    assert not isolated_delivery_credentials.read_bytes().startswith(b"\xef\xbb\xbf")


def test_save_creates_the_parent_directory(isolated_delivery_credentials: Path):
    assert not isolated_delivery_credentials.parent.exists()

    save_delivery_credentials({"smtp": {"host": "smtp.example"}})

    assert isolated_delivery_credentials.is_file()


def test_save_leaves_no_temp_file_behind(isolated_delivery_credentials: Path):
    save_delivery_credentials({"smtp": {"host": "smtp.example"}})

    leftovers = list(isolated_delivery_credentials.parent.glob("*.tmp"))
    assert leftovers == []


def test_save_replaces_rather_than_merges(isolated_delivery_credentials: Path):
    """The dialog owns the whole document; a partial save must not leave a
    stale credential behind that the operator believes they removed."""
    save_delivery_credentials({"smtp": {"host": "old"}, "aws": {"region": "us-west-1"}})
    save_delivery_credentials({"smtp": {"host": "new"}})

    with open(isolated_delivery_credentials, "rb") as f:
        doc = tomllib.load(f)
    assert doc == {"smtp": {"host": "new"}}
