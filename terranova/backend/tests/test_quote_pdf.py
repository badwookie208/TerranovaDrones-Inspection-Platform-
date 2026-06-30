"""Quote PDF render tests — Quote arc PR β.2.

Unit tests for the view-model builder + HTML render. WeasyPrint is
not installed on CI (per #161 invariant), so PDF-byte assertions use
a stubbed writer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.db.models import Quote, QuoteLineItem
from app.services.quote_pdf import (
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
