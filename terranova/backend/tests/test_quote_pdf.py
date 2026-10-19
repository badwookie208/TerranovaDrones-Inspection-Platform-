"""Quote PDF render tests — Quote arc PR β.2.

Unit tests for the view-model builder + HTML render. WeasyPrint is
not installed on CI (per #161 invariant), so PDF-byte assertions use
a stubbed writer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from uuid import uuid4

from app.db.models import Quote, QuoteLineItem, User, UserRole
from app.services.quote_pdf import (
    COMPANY_FALLBACK_EMAIL,
    build_quote_view_model,
    render_quote_html,
    render_quote_pdf,
)


def _make_quote(**overrides) -> Quote:
    """Construct an in-memory Quote without persisting (no session round-trip)."""
    now = datetime(2026, 6, 30, 12, 0, tzinfo=timezone.utc)
    base = dict(
        id=7,
        customer_name="Acme Solar",
        customer_email="ops@acme-solar.com",
        customer_company="Acme LLC",
        customer_location="Midland, TX",
        vertical="solar",
        inputs={
            "vertical": "solar",
            "mw": 50.0,
            "inspections_per_year": 1,
            "travel_distance_miles": 0,
            "years": 1,
            "acreage": None,
            "panel_count": 12_000,
            "array_type": "tracker",
            "vendor_mix": None,
        },
        tier_base_amount_usd=Decimal("1700.00"),
        total_amount_usd=Decimal("1900.00"),
        status="draft",
        expires_at=datetime(2026, 8, 29, 12, 0, tzinfo=timezone.utc),
        created_at=now,
        updated_at=now,
        notes=None,
        pdf_s3_key=None,
        created_by=None,
    )
    base.update(overrides)
    q = Quote(**base)
    # Attach line items without DB session
    q.line_items = [
        QuoteLineItem(
            id=1, position=0, label="Travel surcharge",
            amount_usd=Decimal("400.00"), created_at=now,
        ),
        QuoteLineItem(
            id=2, position=1, label="Multi-year discount",
            amount_usd=Decimal("-200.00"), created_at=now,
        ),
    ]
    return q


def test_view_model_quote_number_format():
    vm = build_quote_view_model(_make_quote(id=42))
    assert vm["quote"]["number"] == "Q-2026-0042"


def test_view_model_formats_usd_with_commas_and_decimals():
    vm = build_quote_view_model(_make_quote(total_amount_usd=Decimal("12345.67")))
    assert vm["quote"]["total_display"] == "$12,345.67"


def test_view_model_omits_none_and_empty_inputs():
    vm = build_quote_view_model(_make_quote())
    labels = [r["label"] for r in vm["input_rows"]]
    # acreage is None + vendor_mix is None → both omitted
    assert "Acreage" not in labels
    assert "Vendor mix" not in labels
    # panel_count + array_type → present
    assert "Panel count" in labels
    assert "Array type" in labels


def test_screening_quote_reads_as_screening_everywhere_on_the_pdf():
    """A screening quote must not look like a full inspection: header,
    base line, the MW row (flown, not nameplate) and no contract-length row."""
    q = _make_quote(inputs={
        "vertical": "solar", "service": "screening", "mw": 3.11,
        "inspections_per_year": 1, "travel_distance_miles": 0, "years": 1,
    })
    vm = build_quote_view_model(q)
    assert vm["service_label"] == "Solar PV — thermal screening"
    assert vm["tier_base_secondary"].startswith("Thermal screening")
    rows = {r["label"]: r["value"] for r in vm["input_rows"]}
    assert rows["Service"].startswith("Thermal screening")
    assert rows["MW flown (panel rated capacity; source named in notes)"] == "3.11 MW"
    assert "System size" not in rows
    assert "Contract length" not in rows
    html = render_quote_html(q)
    assert "Thermal screening — base" in html
    assert "inspection package" not in html


def test_census_quote_pdf_is_unchanged_by_the_service_field():
    vm = build_quote_view_model(_make_quote())   # inputs carry no `service` key
    assert vm["service_label"] == "Solar PV"
    assert vm["tier_base_secondary"] == "Solar PV inspection package"
    rows = {r["label"]: r["value"] for r in vm["input_rows"]}
    assert rows["System size"] == "50.0 MW"
    assert "Service" not in rows


def test_view_model_skips_vertical_key():
    """The vertical already appears in the PDF header; no point repeating it
    as a row in the site-details table."""
    vm = build_quote_view_model(_make_quote())
    labels = [r["label"] for r in vm["input_rows"]]
    assert "Vertical" not in labels


def test_view_model_marks_negative_line_items_as_credit():
    vm = build_quote_view_model(_make_quote())
    [travel, discount] = vm["line_items"]
    assert travel["label"] == "Travel surcharge"
    assert travel["is_credit"] is False
    assert discount["label"] == "Multi-year discount"
    assert discount["is_credit"] is True


def test_render_quote_html_contains_key_strings():
    html = render_quote_html(_make_quote())
    assert "Acme Solar" in html
    assert "Acme LLC" in html
    assert "Midland, TX" in html
    assert "Q-2026-0007" in html
    assert "$1,900.00" in html        # total
    assert "$1,700.00" in html        # tier base
    assert "Travel surcharge" in html
    assert "Multi-year discount" in html
    # Vertical-in-header sanity (capitalize filter applied)
    assert "Solar" in html


def test_render_quote_pdf_uses_injected_writer():
    """Stub writer pattern — matches app.reporting.renderer's contract."""
    captured: dict[str, str | None] = {"html": None, "base_url": None}

    def fake_writer(html: str, base_url: str | None) -> bytes:
        captured["html"] = html
        captured["base_url"] = base_url
        return b"PDF-BYTES-STUB"

    result = render_quote_pdf(_make_quote(), writer=fake_writer)
    assert result == b"PDF-BYTES-STUB"
    assert captured["html"] is not None
    assert "Q-2026-0007" in captured["html"]
    # base_url points at the templates dir so quote.css resolves
    assert captured["base_url"] is not None
    assert captured["base_url"].endswith("templates") or "templates" in captured["base_url"]


def test_render_quote_html_handles_no_line_items():
    """Quote with zero line items still renders cleanly (the for-loop is empty)."""
    q = _make_quote()
    q.line_items = []
    html = render_quote_html(q)
    assert "Travel surcharge" not in html
    assert "$1,700.00" in html  # tier base still appears


# ---- Rep block (PDF template visual pass 2026-06-30) ----

def _make_rep(full_name="Cody Reyes", email="cody@terranovadrones.com", role=UserRole.ADMIN):
    return User(
        id=uuid4(), organization_id=uuid4(), clerk_user_id="rep",
        email=email, full_name=full_name, role=role,
    )


def test_rep_block_uses_attached_user():
    """When Quote.created_by_user is populated, the From block surfaces
    the rep's name + email, not the org-wide fallback."""
    q = _make_quote()
    q.created_by_user = _make_rep()
    vm = build_quote_view_model(q)
    assert vm["rep"]["contact_label"] == "Prepared by"
    assert vm["rep"]["rep_name"] == "Cody Reyes"
    assert vm["rep"]["rep_email"] == "cody@terranovadrones.com"
    assert vm["rep"]["rep_title"] == "Pilot in Command"


def test_rep_block_falls_back_to_company_when_no_user():
    """A quote with no rep (created_by_user=None) shows the catch-all
    info@ inbox so the customer still has somewhere to reply."""
    q = _make_quote()
    q.created_by_user = None
    vm = build_quote_view_model(q)
    assert vm["rep"]["contact_label"] == "General inquiries"
    assert vm["rep"]["rep_email"] == COMPANY_FALLBACK_EMAIL


def test_rep_block_role_mapping():
    """Each UserRole maps to a customer-friendly title."""
    q = _make_quote()
    q.created_by_user = _make_rep(role=UserRole.ANALYST)
    assert build_quote_view_model(q)["rep"]["rep_title"] == "Inspection Analyst"
    q.created_by_user = _make_rep(role=UserRole.FIELD_TECH)
    assert build_quote_view_model(q)["rep"]["rep_title"] == "Field Technician"


# ---- Smart input-value formatting ----

def test_input_formatting_humanizes_descriptive_values():
    """Descriptive inputs render with units + friendly enum labels so the
    PDF reads like a quote, not a JSON dump."""
    q = _make_quote(
        inputs={
            "vertical": "solar",
            "mw": 75.0,
            "inspections_per_year": 2,
            "travel_distance_miles": 180,
            "panel_count": 12000,
            "array_type": "tracker",
        },
    )
    rows_by_label = {r["label"]: r["value"] for r in build_quote_view_model(q)["input_rows"]}
    assert rows_by_label["System size"] == "75.0 MW"
    assert rows_by_label["Inspection cadence"] == "2 per year"
    assert rows_by_label["Distance to site"] == "180 mi"
    assert rows_by_label["Panel count"] == "12,000 panels"
    assert rows_by_label["Array type"] == "Single-axis tracker"


def test_input_formatting_handles_substation_enums():
    q = _make_quote(
        vertical="substation",
        inputs={
            "vertical": "substation",
            "substations": 4,
            "inspections_per_year": 1,
            "travel_distance_miles": 60,
            "voltage_class": "hv",
            "nerc_cip_scope": "bcsi",
        },
    )
    rows_by_label = {r["label"]: r["value"] for r in build_quote_view_model(q)["input_rows"]}
    assert rows_by_label["Substations"] == "4 substations"
    assert "High voltage" in rows_by_label["Voltage class"]
    assert "BCSI" in rows_by_label["NERC CIP scope"]
