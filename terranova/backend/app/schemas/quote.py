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


Vertical = Literal["solar", "substation"]
QuoteStatus = Literal["draft", "sent", "accepted", "declined", "expired"]


class SolarQuoteInputs(BaseModel):
    """D6 + D9: 8 fields total, 3 drive the formula."""
    vertical: Literal["solar"] = "solar"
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
    inputs: dict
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
