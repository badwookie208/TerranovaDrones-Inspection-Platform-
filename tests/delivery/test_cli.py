from __future__ import annotations

"""Tests for the tnv.delivery CLI wrapper."""

import textwrap
from pathlib import Path

import pytest

from tnv.delivery.cli import main
from tnv.delivery.email import EmailResult
from tnv.delivery.s3_link import UploadResult


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


@pytest.fixture
def site_and_customer(tmp_path: Path) -> tuple[Path, Path]:
    site = tmp_path / "sites" / "acme-2026-06-15"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "acme-2026-06-15-customer-portal.html").write_text("<html>x</html>", encoding="utf-8")
    _write(
        site / "site.toml",
        """
        [identity]
        vertical = "solar"
        [site]
        short_id = "acme-2026-06-15"
        [customer]
        slug = "acme"
        """,
    )
    cust = tmp_path / "customers" / "acme"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "acme"
        [contacts.primary]
        email = "ops@acme.example"
        [delivery]
        secure_link_ttl_days = 3
        customer_s3_bucket = "acme-deliverables"
        customer_s3_path = "y"
        """,
    )
    return site, cust


@pytest.fixture
def mock_layers(monkeypatch):
    import tnv.delivery.ship as ship_module

    def _fake_upload(artifacts, *, bucket, key_prefix, ttl_days):
        return UploadResult(
            bucket=bucket,
            keys=tuple(f"{key_prefix}/{p.name}" for p in artifacts),
            signed_url="https://signed.example/key",
            expires_at_utc="2026-06-20T00:00:00Z",
            region="us-east-1",
        )

    def _fake_send(*, recipient, subject, body, attachments=None, **kwargs):
        return EmailResult(
            recipient=recipient,
            subject=subject,
            mode="attachment" if attachments else "link",
            attachments=tuple(p.name for p in (attachments or [])),
        )

    monkeypatch.setattr(ship_module, "upload_and_sign", _fake_upload)
    monkeypatch.setattr(ship_module, "send_email", _fake_send)


def test_cli_ship_signed_link(site_and_customer, mock_layers, capsys):
    site, cust = site_and_customer
    rc = main([
        "ship",
        "--site", str(site),
        "--customer", str(cust),
        "--channel", "signed_link",
        "--pre-flight-checklist-completed",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "shipped" in out
    assert "https://signed.example/key" in out
    assert "expires (UTC):" in out


def test_cli_ship_email(site_and_customer, mock_layers, capsys):
    site, cust = site_and_customer
    rc = main([
        "ship",
        "--site", str(site),
        "--customer", str(cust),
        "--channel", "email",
        "--pre-flight-checklist-completed",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "recipient:" in out
    assert "ops@acme.example" in out


def test_cli_ship_returns_nonzero_on_failure(
    tmp_path: Path, mock_layers, capsys
):
    """No deliverable/ dir → ship raises → CLI returns 1."""
    bare_site = tmp_path / "sites" / "bare"
    bare_site.mkdir(parents=True)
    cust = tmp_path / "customers" / "x"
    _write(cust / "customer.toml", "[identity]\nslug='x'\n")
    rc = main([
        "ship",
        "--site", str(bare_site),
        "--customer", str(cust),
        "--channel", "signed_link",
        "--pre-flight-checklist-completed",
    ])
    assert rc == 1
    err = capsys.readouterr().err
    assert "ship failed" in err
