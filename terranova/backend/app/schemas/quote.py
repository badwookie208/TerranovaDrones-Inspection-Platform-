"""Quote schemas — sales-team-on-site quote workflow (Quote arc PR β.1).

POST shape (`QuoteCreate`) is admin-only + carries vertical-specific
inputs (discriminated union). PATCH (`QuoteUpdate`) is partial; line
items are REPLACE-not-merge — simpler than per-item CRUD and matches
the on-site editing flow where the rep re-orders everything before
clicking Save.

`total_amount_usd` is independently editable on both create and
update. The system does NOT enforce `total = tier_base + sum(line_items)`
— per memo D5, the rep needs room to negotiate without fighting
the formula. PDF (PR β.2) shows the breakdown so the customer sees
what they're paying for.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field
from app.core.object_urls import SignedJsonDict


Vertical = Literal["solar", "substation"]
QuoteStatus = Literal["draft", "sent", "accepted", "declined", "expired"]


class SolarQuoteInputs(BaseModel):
    """D6 + D9: 8 fields total, 3 drive the formula — plus `service` (2026-10-19).

    `service` selects the tier: ``census`` is the full inspection the price
    book was built around (platform fee + two-part per-inspection tariff);
    ``screening`` is the human-confirmed findings list that has actually
    shipped — $60 per MWdc per scan on the MWdc FLOWN, floored at $2,800, no
    platform fee. Defaults to ``census`` so every existing quote, preview and
    client keeps its meaning. For screening, ``mw`` is the DC nameplate of the
    blocks actually flown and delivered (modules × module watts), not site
    AC capacity; the quote should name the blocks and the source.
    """
    vertical: Literal["solar"] = "solar"
    service: Literal["census", "screening"] = "census"
    # Formula drivers
    mw: float = Field(gt=0, le=10_000)
    inspections_per_year: int = Field(ge=1, le=12)
    travel_distance_miles: int = Field(ge=0, le=5_000)
    # Descriptive metadata (not formula drivers per D9)
    years: int = Field(default=1, ge=1, le=10)
    acreage: float | None = Field(default=None, ge=0)
    panel_count: int | None = Field(default=None, ge=0)
    array_type: Literal["tracker", "fixed"] | None = None
    vendor_mix: Literal["single", "multi"] | None = None


class SubstationQuoteInputs(BaseModel):
    """D7 + D10: 6 fields total, 3 drive the formula."""
    vertical: Literal["substation"] = "substation"
    # Formula drivers
    substations: int = Field(gt=0, le=1_000)
    inspections_per_year: int = Field(ge=1, le=12)
    travel_distance_miles: int = Field(ge=0, le=5_000)
    # Descriptive metadata (not formula drivers per D10 — surcharges become line items)
    years: int = Field(default=1, ge=1, le=10)
    bay_count: int | None = Field(default=None, ge=0)
    voltage_class: Literal["mv", "hv", "ehv"] | None = None
    nerc_cip_scope: Literal["none", "ceii", "bcsi"] | None = None


QuoteInputs = Annotated[
    SolarQuoteInputs | SubstationQuoteInputs,
    Field(discriminator="vertical"),
]


class QuotePricingPreviewRequest(BaseModel):
    """Inputs to price without persisting anything."""
    inputs: QuoteInputs


class QuotePricingPreview(BaseModel):
    """What the quote form displays before the rep commits.

    🔴 WHY THIS EXISTS. The quote form used to compute the tier base in
    TypeScript, from its own copy of the pricing formulas. When #603 repriced
    utility-scale solar to marginal per-MW brackets, the engine and the public
    pricing page were both updated and this copy was not — so a rep building a
    250 MW quote saw **$1,200** where the backend bills **$17,050**, and the
    form still carried the NON-MONOTONIC curve #603 removed (9.9 MW quoted
    $2,800 while 10.1 MW quoted $2,200).

    The form's own comment claimed it was "pinned against the backend by a
    Playwright assertion". No such assertion existed; the test asserted the
    frontend's own output back to itself.

    ⭐ So the fix is NOT to re-copy the formula in TypeScript — that just
    rebuilds the same drift with today's numbers. There is one pricing
    implementation, `pricing.compute_tier_base`, and this endpoint is how the
    form reads it. It deliberately shares the code path with
    `quote_service.create_quote`, so a preview and the quote that follows it
    cannot disagree.
    """
    tier_base_amount_usd: Decimal


class QuoteLineItemCreate(BaseModel):
    label: str = Field(min_length=1, max_length=256)
    amount_usd: Decimal = Field(max_digits=12, decimal_places=2)


class QuoteLineItemRead(BaseModel):
    id: int
    position: int
    label: str
    amount_usd: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}


class QuoteCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=256)
    customer_email: EmailStr
    customer_company: str | None = Field(default=None, max_length=256)
    customer_location: str = Field(min_length=1, max_length=256)
    inputs: QuoteInputs
    line_items: list[QuoteLineItemCreate] = Field(default_factory=list, max_length=50)
    total_amount_usd: Decimal | None = Field(
        default=None,
        max_digits=12,
        decimal_places=2,
        description="Override total. If null, defaults to tier_base + sum(line_items).",
    )
    expires_in_days: int | None = Field(
        default=None,
        ge=1,
        le=365,
        description="Override default expiry (60d) per memo D8.",
    )
    notes: str | None = Field(default=None, max_length=4096)
    organization_id: UUID | None = Field(
        default=None,
        description="Attach the quote to a customer org so they can view/accept "
                    "it in the portal (staff sets this; org-hierarchy PR 6).",
    )


class QuoteUpdate(BaseModel):
    """Partial update. line_items, if provided, REPLACES the entire set."""
    status: QuoteStatus | None = None
    line_items: list[QuoteLineItemCreate] | None = Field(default=None, max_length=50)
    total_amount_usd: Decimal | None = Field(
        default=None, max_digits=12, decimal_places=2
    )
    notes: str | None = Field(default=None, max_length=4096)
    organization_id: UUID | None = Field(
        default=None, description="Staff attaches/re-attaches the quote to a customer org."
    )


class QuoteAccept(BaseModel):
    """Customer typed-signature acceptance of a quote (org-hierarchy PR 6)."""
    signature_name: str = Field(min_length=1, max_length=256)


class QuoteRead(BaseModel):
    id: int
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    customer_name: str
    customer_email: str
    customer_company: str | None
    customer_location: str
    vertical: str
    inputs: SignedJsonDict
    tier_base_amount_usd: Decimal
    total_amount_usd: Decimal
    status: str
    expires_at: datetime
    pdf_s3_key: str | None
    notes: str | None
    organization_id: UUID | None = None
    accepted_at: datetime | None = None
    accepted_by: UUID | None = None
    signature_name: str | None = None
    line_items: list[QuoteLineItemRead]

    model_config = {"from_attributes": True}


class QuoteList(BaseModel):
    items: list[QuoteRead]
    total: int
