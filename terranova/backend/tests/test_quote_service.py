"""Quote CRUD service tests — Quote arc PR β.1."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.schemas.quote import (
    QuoteCreate,
    QuoteLineItemCreate,
    QuoteUpdate,
    SolarQuoteInputs,
    SubstationQuoteInputs,
)
from app.services import quote_service
from app.services.pricing import compute_tier_base


def _solar_payload(**overrides) -> QuoteCreate:
    base = dict(
        customer_name="Acme Solar",
        customer_email="ops@acme-solar.com",
        customer_location="Midland, TX",
        inputs=SolarQuoteInputs(mw=50.0, inspections_per_year=1, travel_distance_miles=0),
        line_items=[],
        total_amount_usd=None,
        expires_in_days=None,
        notes=None,
        customer_company=None,
    )
    base.update(overrides)
    return QuoteCreate(**base)


#: The tier base the pricing service computes for ``_solar_payload()``.
#:
#: 🔴 DERIVED, NOT HARDCODED. These tests are about quote SERVICE behaviour —
#: the base is computed and stored, line items add to it, an explicit override
#: wins, and the base stays immutable across updates. None of that is a claim
#: about what solar costs. The literal $2,100 sitting here meant a pricing
#: change broke SEVEN tests in two files that do not test pricing.
#:
#: ``tests/test_pricing.py`` owns the price levels and pins the literals there.
_EXPECTED_BASE = compute_tier_base(_solar_payload().inputs)


async def test_create_quote_computes_tier_base_and_total_without_line_items(db, seeded_org):
    _, admin, _ = seeded_org
    quote = await quote_service.create_quote(db, _solar_payload(), created_by=admin.id)

    assert quote.tier_base_amount_usd == _EXPECTED_BASE
    assert quote.total_amount_usd == _EXPECTED_BASE
    assert quote.status == "draft"
    assert quote.created_by == admin.id
    assert quote.line_items == []


async def test_create_quote_adds_line_items_to_default_total(db, seeded_org):
    _, admin, _ = seeded_org
    payload = _solar_payload(
        line_items=[
            QuoteLineItemCreate(label="Travel surcharge", amount_usd=Decimal("400.00")),
            QuoteLineItemCreate(label="Multi-year discount", amount_usd=Decimal("-200.00")),
        ]
    )
    quote = await quote_service.create_quote(db, payload, created_by=admin.id)

    assert quote.tier_base_amount_usd == _EXPECTED_BASE
    # base + 400 - 200
    assert quote.total_amount_usd == _EXPECTED_BASE + Decimal("200.00")
    assert len(quote.line_items) == 2
    assert quote.line_items[0].position == 0
    assert quote.line_items[1].position == 1


async def test_create_quote_with_total_override_ignores_line_item_sum(db, seeded_org):
    _, admin, _ = seeded_org
    payload = _solar_payload(
        line_items=[QuoteLineItemCreate(label="X", amount_usd=Decimal("999.00"))],
        total_amount_usd=Decimal("1234.56"),
    )
    quote = await quote_service.create_quote(db, payload, created_by=admin.id)
    assert quote.tier_base_amount_usd == _EXPECTED_BASE
    assert quote.total_amount_usd == Decimal("1234.56")


async def test_create_quote_default_expiry_is_60_days(db, seeded_org):
    _, admin, _ = seeded_org
    before = datetime.now(timezone.utc)
    quote = await quote_service.create_quote(db, _solar_payload(), created_by=admin.id)
    after = datetime.now(timezone.utc)

    delta_lo = quote.expires_at - after
    delta_hi = quote.expires_at - before
    assert timedelta(days=60) - timedelta(seconds=1) <= delta_hi
    assert delta_lo <= timedelta(days=60) + timedelta(seconds=1)


async def test_create_quote_custom_expiry(db, seeded_org):
    _, admin, _ = seeded_org
    quote = await quote_service.create_quote(
        db, _solar_payload(expires_in_days=30), created_by=admin.id
    )
    delta = quote.expires_at - datetime.now(timezone.utc)
    assert timedelta(days=29) < delta < timedelta(days=31)


async def test_create_substation_quote_uses_substation_formula(db, seeded_org):
    _, admin, _ = seeded_org
    payload = QuoteCreate(
        customer_name="Acme Power",
        customer_email="ops@acme-power.com",
        customer_location="Houston, TX",
        inputs=SubstationQuoteInputs(
            substations=2, inspections_per_year=1, travel_distance_miles=0
        ),
    )
    quote = await quote_service.create_quote(db, payload, created_by=admin.id)
    # 2400 + (2 * 1 * 3500) = 9400
    assert quote.tier_base_amount_usd == Decimal("9400.00")
    assert quote.vertical == "substation"


async def test_update_quote_status_only(db, seeded_org):
    _, admin, _ = seeded_org
    quote = await quote_service.create_quote(db, _solar_payload(), created_by=admin.id)

    updated = await quote_service.update_quote(
        db, quote.id, QuoteUpdate(status="sent")
    )
    assert updated.status == "sent"
    # Other fields unchanged.
    assert updated.tier_base_amount_usd == _EXPECTED_BASE
    assert updated.notes is None


async def test_update_quote_replaces_line_items(db, seeded_org):
    _, admin, _ = seeded_org
    quote = await quote_service.create_quote(
        db,
        _solar_payload(
            line_items=[
                QuoteLineItemCreate(label="A", amount_usd=Decimal("100.00")),
                QuoteLineItemCreate(label="B", amount_usd=Decimal("200.00")),
            ]
        ),
        created_by=admin.id,
    )
    assert len(quote.line_items) == 2

    updated = await quote_service.update_quote(
        db,
        quote.id,
        QuoteUpdate(
            line_items=[
                QuoteLineItemCreate(label="X", amount_usd=Decimal("50.00")),
                QuoteLineItemCreate(label="Y", amount_usd=Decimal("75.00")),
                QuoteLineItemCreate(label="Z", amount_usd=Decimal("125.00")),
            ]
        ),
    )
    assert len(updated.line_items) == 3
    assert [li.label for li in updated.line_items] == ["X", "Y", "Z"]
    assert [li.position for li in updated.line_items] == [0, 1, 2]


async def test_update_quote_total_override(db, seeded_org):
    _, admin, _ = seeded_org
    quote = await quote_service.create_quote(db, _solar_payload(), created_by=admin.id)

    updated = await quote_service.update_quote(
        db, quote.id, QuoteUpdate(total_amount_usd=Decimal("9999.99"))
    )
    assert updated.total_amount_usd == Decimal("9999.99")
    # tier_base immutable.
    assert updated.tier_base_amount_usd == _EXPECTED_BASE


async def test_update_quote_missing_returns_none(db, seeded_org):
    result = await quote_service.update_quote(db, 999_999, QuoteUpdate(status="sent"))
    assert result is None


async def test_list_quotes_filters_by_status_and_paginates(db, seeded_org):
    _, admin, _ = seeded_org
    for i in range(5):
        q = await quote_service.create_quote(
            db,
            _solar_payload(customer_email=f"c{i}@example.com"),
            created_by=admin.id,
        )
        if i % 2 == 0:
            await quote_service.update_quote(db, q.id, QuoteUpdate(status="sent"))

    all_quotes = await quote_service.list_quotes(db, limit=10)
    assert all_quotes.total == 5

    sent_only = await quote_service.list_quotes(db, status="sent")
    assert sent_only.total == 3
    assert all(q.status == "sent" for q in sent_only.items)

    page_1 = await quote_service.list_quotes(db, limit=2, offset=0)
    page_2 = await quote_service.list_quotes(db, limit=2, offset=2)
    assert len(page_1.items) == 2
    assert len(page_2.items) == 2
    assert {q.id for q in page_1.items}.isdisjoint({q.id for q in page_2.items})
