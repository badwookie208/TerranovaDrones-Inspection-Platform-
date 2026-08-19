"""Invoice schemas — customer invoicing (org-hierarchy PR 7).

Org-scoped invoices, optionally generated from an accepted quote. `number`
is derived from `id` (INV-000NN) at this layer; manual paid/unpaid status.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


InvoiceStatus = Literal["draft", "sent", "paid", "void"]


class InvoiceLineItemCreate(BaseModel):
    label: str = Field(min_length=1, max_length=256)
    amount_usd: Decimal = Field(max_digits=12, decimal_places=2)


class InvoiceLineItemRead(BaseModel):
    id: int
    position: int
    label: str
    amount_usd: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}


class InvoiceCreate(BaseModel):
    """Staff raises an invoice directly against a customer org."""
    organization_id: UUID
    line_items: list[InvoiceLineItemCreate] = Field(default_factory=list, max_length=50)
    amount_total_usd: Decimal | None = Field(
        default=None,
        max_digits=12,
        decimal_places=2,
        description="Override total; defaults to sum(line_items).",
    )
    due_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=4096)


class InvoiceStatusUpdate(BaseModel):
    """Staff status transition (sent → issued_at, paid → paid_at)."""
    status: InvoiceStatus


class InvoiceRead(BaseModel):
    id: int
    number: str
    organization_id: UUID
    # Populated on the staff cross-org list so invoices are identifiable;
    # None on the customer's own-org views (they know their org).
    organization_name: str | None = None
    quote_id: int | None
    status: str
    amount_total_usd: Decimal
    issued_at: datetime | None
    due_at: datetime | None
    paid_at: datetime | None
    notes: str | None
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime
    line_items: list[InvoiceLineItemRead]


class InvoiceList(BaseModel):
    items: list[InvoiceRead]
    total: int
