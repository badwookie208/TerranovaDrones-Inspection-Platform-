from __future__ import annotations

"""Tests for the high-level ship() orchestrator.

Mocks out the s3_link and email lower layers so we exercise:
* customer.toml + site.toml reading
* artifact discovery under <site>/deliverable/
* channel dispatch (signed_link / email / email-with-S3 / email-attachment)
* audit log emission shape
* error paths (missing deliverable, missing customer email, bad channel)
"""

import json
import textwrap
from pathlib import Path

import pytest

from tnv.delivery.email import EmailResult
from tnv.delivery.s3_link import UploadResult
from tnv.delivery.ship import ship


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


@pytest.fixture
def site_with_deliverables(tmp_path: Path) -> Path:
    site = tmp_path / "sites" / "acme-2026-06-15"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "acme-2026-06-15-customer-portal.html").write_text("<html>x</html>", encoding="utf-8")
    (deliv / "acme-2026-06-15-inspection-report.pdf").write_bytes(b"%PDF fake")
    _write(
        site / "site.toml",
        """
        [identity]
        vertical = "solar"

        [site]
        short_id = "acme-2026-06-15"

        [customer]
        slug = "acme"

        [flight]
        date = "2026-06-15"
        """,
    )
    return site


@pytest.fixture
def customer_with_s3(tmp_path: Path) -> Path:
    cust = tmp_path / "customers" / "acme"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "acme"

        [contacts.primary]
        email = "ops@acme.example"

        [delivery]
        method = "secure-link"
        secure_link_ttl_days = 5
        customer_s3_bucket = "acme-deliverables"
        customer_s3_path = "2026-06-15"
        """,
    )
    return cust


@pytest.fixture
def customer_no_s3(tmp_path: Path) -> Path:
    cust = tmp_path / "customers" / "acme-attach"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "acme-attach"

        [contacts.primary]
        email = "ops@acme.example"

        [delivery]
        method = "email"
        """,
    )
    return cust


@pytest.fixture
def fake_upload(monkeypatch):
    """Replace s3_link.upload_and_sign + ship's reference to it."""
    import tnv.delivery.ship as ship_module

    captured: dict = {}

    def _fake_upload(artifacts, *, bucket, key_prefix, ttl_days):
        captured["artifacts"] = list(artifacts)
        captured["bucket"] = bucket
        captured["key_prefix"] = key_prefix
        captured["ttl_days"] = ttl_days
        return UploadResult(
            bucket=bucket,
            keys=tuple(f"{key_prefix}/{p.name}" for p in artifacts),
            signed_url="https://signed.example/abc",
            expires_at_utc="2026-06-20T00:00:00Z",
            region="us-east-1",
        )

    monkeypatch.setattr(ship_module, "upload_and_sign", _fake_upload)
    return captured


@pytest.fixture
def fake_email(monkeypatch):
    """Replace email.send_email + ship's reference to it."""
    import tnv.delivery.ship as ship_module

    captured: dict = {}

    def _fake_send(*, recipient, subject, body, attachments=None, **kwargs):
        captured["recipient"] = recipient
        captured["subject"] = subject
        captured["body"] = body
        captured["attachments"] = list(attachments) if attachments else []
        return EmailResult(
            recipient=recipient,
            subject=subject,
            mode="attachment" if attachments else "link",
            attachments=tuple(p.name for p in (attachments or [])),
        )

    monkeypatch.setattr(ship_module, "send_email", _fake_send)
    return captured


# ---------------------------------------------------------------------------
# signed_link channel
# ---------------------------------------------------------------------------


def test_signed_link_uploads_and_emits_audit(
    site_with_deliverables, customer_with_s3, fake_upload, fake_email
):
    result = ship(
        site_with_deliverables,
        customer_with_s3,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    assert result.channel == "signed_link"
    assert result.upload is not None
    assert result.email is None
    assert fake_upload["bucket"] == "acme-deliverables"
    assert fake_upload["key_prefix"] == "2026-06-15"
    assert fake_upload["ttl_days"] == 5
    # Both artifacts went up: HTML primary, PDF secondary.
    assert len(fake_upload["artifacts"]) == 2

    audit_path = (
        site_with_deliverables / "analysis" / "audit_log.jsonl"
    )
    assert audit_path.is_file()
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines()]
    assert len(events) == 1
    event = events[0]
    assert event["event_type"] == "deliverable.egressed"
    assert event["tenant_id"] == "acme"
    assert event["site_id"] == "acme-2026-06-15"
    assert event["details"]["channel"] == "customer_portal"
    assert event["details"]["pre_flight_checklist_completed"] is True
    assert event["details"]["signed_url_expires_at_utc"] == "2026-06-20T00:00:00Z"
    assert event["details"]["s3_bucket"] == "acme-deliverables"


def test_signed_link_requires_bucket(
    site_with_deliverables, customer_no_s3, fake_upload, fake_email
):
    with pytest.raises(ValueError, match="customer_s3_bucket"):
        ship(
            site_with_deliverables,
            customer_no_s3,
            channel="signed_link",
            pre_flight_checklist_completed=True,
        )


# ---------------------------------------------------------------------------
# email channel
# ---------------------------------------------------------------------------


def test_email_with_bucket_uses_link_mode(
    site_with_deliverables, customer_with_s3, fake_upload, fake_email
):
    result = ship(
        site_with_deliverables,
        customer_with_s3,
        channel="email",
        pre_flight_checklist_completed=True,
    )
    assert result.channel == "email"
    assert result.upload is not None  # S3 uploaded first
    assert result.email is not None
    assert fake_email["recipient"] == "ops@acme.example"
    assert "https://signed.example/abc" in fake_email["body"]
    assert "2026-06-20T00:00:00Z" in fake_email["body"]


def test_email_without_bucket_attaches_artifacts(
    site_with_deliverables, customer_no_s3, fake_upload, fake_email
):
    result = ship(
        site_with_deliverables,
        customer_no_s3,
        channel="email",
        pre_flight_checklist_completed=True,
    )
    assert result.channel == "email"
    assert result.upload is None  # no S3 — straight attach
    assert result.email is not None
    assert len(fake_email["attachments"]) == 2  # html + pdf


def test_email_requires_primary_contact(
    site_with_deliverables, tmp_path: Path, fake_upload, fake_email
):
    cust = tmp_path / "customers" / "no-email"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "no-email"

        [delivery]
        method = "email"
        """,
    )
    with pytest.raises(ValueError, match="contacts.primary"):
        ship(
            site_with_deliverables,
            cust,
            channel="email",
            pre_flight_checklist_completed=True,
        )


# ---------------------------------------------------------------------------
# Error paths
# ---------------------------------------------------------------------------


def test_unknown_channel_raises(site_with_deliverables, customer_with_s3, fake_upload, fake_email):
    with pytest.raises(ValueError, match="unknown channel"):
        ship(
            site_with_deliverables,
            customer_with_s3,
            channel="sftp",
            pre_flight_checklist_completed=True,
        )


def test_missing_deliverable_dir_raises(tmp_path: Path, customer_with_s3, fake_upload, fake_email):
    bare_site = tmp_path / "sites" / "no-deliverable"
    bare_site.mkdir(parents=True)
    with pytest.raises(ValueError, match="deliverable"):
        ship(
            bare_site,
            customer_with_s3,
            channel="signed_link",
            pre_flight_checklist_completed=True,
        )


def test_missing_html_artifact_raises(
    site_with_deliverables, customer_with_s3, fake_upload, fake_email
):
    # Remove the HTML — PDF alone isn't enough.
    (site_with_deliverables / "deliverable" / "acme-2026-06-15-customer-portal.html").unlink()
    with pytest.raises(ValueError, match="customer-portal.html"):
        ship(
            site_with_deliverables,
            customer_with_s3,
            channel="signed_link",
            pre_flight_checklist_completed=True,
        )


def test_missing_customer_toml_raises(
    site_with_deliverables, tmp_path: Path, fake_upload, fake_email
):
    empty_cust = tmp_path / "customers" / "ghost"
    empty_cust.mkdir(parents=True)
    with pytest.raises(ValueError, match="customer.toml"):
        ship(
            site_with_deliverables,
            empty_cust,
            channel="signed_link",
            pre_flight_checklist_completed=True,
        )


def test_unchecklisted_egress_still_records_audit(
    site_with_deliverables, customer_with_s3, fake_upload, fake_email
):
    """Operator who forgets the flag still gets an audit log entry —
    with pre_flight_checklist_completed=False, which is the evidence
    of the gap. Better than no record at all."""
    ship(
        site_with_deliverables,
        customer_with_s3,
        channel="signed_link",
        pre_flight_checklist_completed=False,
    )
    audit_path = site_with_deliverables / "analysis" / "audit_log.jsonl"
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines()]
    assert events[0]["details"]["pre_flight_checklist_completed"] is False


# ---------------------------------------------------------------------------
# Sensitivity class override
# ---------------------------------------------------------------------------


def test_sensitivity_class_propagates_to_audit(
    site_with_deliverables, customer_with_s3, fake_upload, fake_email
):
    ship(
        site_with_deliverables,
        customer_with_s3,
        channel="signed_link",
        pre_flight_checklist_completed=True,
        sensitivity_class="BCSI",
    )
    audit_path = site_with_deliverables / "analysis" / "audit_log.jsonl"
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines()]
    assert events[0]["details"]["sensitivity_class"] == "BCSI"
