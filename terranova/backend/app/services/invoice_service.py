"""Invoice service — customer invoicing (org-hierarchy PR 7).

Org-scoped: customers see invoices for their accessible orgs; staff manage
across all orgs. Optionally generated from an accepted quote. Manual
paid/unpaid status (no payment processor in v1).
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status as http_status
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Invoice, InvoiceLineItem, Organization, Quote
from app.schemas.invoice import (
    InvoiceCreate,
    InvoiceLineItemCreate,
    InvoiceList,
    InvoiceRead,
)


#: The partial unique index added by migration 0030. Named here so the
#: IntegrityError handler below can tell "this quote is already invoiced" apart
#: from any other constraint violation, which must keep propagating.
INVOICE_QUOTE_UNIQUE_INDEX = "uq_invoices_quote_id_live"


def _number(invoice_id: int) -> str:
    return f"INV-{invoice_id:05d}"


def _to_read(inv: Invoice) -> InvoiceRead:
    return InvoiceRead(
        id=inv.id,
        number=_number(inv.id),
        organization_id=inv.organization_id,
        quote_id=inv.quote_id,
        status=inv.status,
        amount_total_usd=inv.amount_total_usd,
        issued_at=inv.issued_at,
        due_at=inv.due_at,
        paid_at=inv.paid_at,
        notes=inv.notes,
        created_by=inv.created_by,
        created_at=inv.created_at,
        updated_at=inv.updated_at,
        line_items=inv.line_items,
    )


def _sum(items: list[InvoiceLineItemCreate]) -> Decimal:
    return sum((it.amount_usd for it in items), Decimal("0.00"))


async def create_invoice(
    session: AsyncSession, payload: InvoiceCreate, *, created_by: UUID | None
) -> Invoice:
    total = (
        payload.amount_total_usd
        if payload.amount_total_usd is not None
        else _sum(payload.line_items)
    )
    inv = Invoice(
        organization_id=payload.organization_id,
        amount_total_usd=total,
        due_at=payload.due_at,
        notes=payload.notes.strip() if payload.notes else None,
        created_by=created_by,
    )
    inv.line_items = [
        InvoiceLineItem(position=i, label=it.label.strip(), amount_usd=it.amount_usd)
        for i, it in enumerate(payload.line_items)
    ]
    session.add(inv)
    await session.commit()
    await session.refresh(inv, ["line_items"])
    return inv


async def create_from_quote(
    session: AsyncSession, quote_id: int, *, created_by: UUID | None
) -> Invoice:
    """Generate an invoice from an accepted, org-attached quote — copies the
    org, total, and line items. 404 if no such quote; 409 if not accepted or
    not attached to an org."""
    quote = (
        await session.execute(select(Quote).where(Quote.id == quote_id))
    ).scalar_one_or_none()
    if quote is None:
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Quote not found")
    if quote.organization_id is None:
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            "Quote is not attached to a customer org",
        )
    if quote.status != "accepted":
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            f"Quote must be accepted to invoice (status '{quote.status}')",
        )
    # 🔴 DOUBLE-BILLING. Nothing stopped this endpoint running twice, and a
    # second call raised a second payable invoice for the same quote with
    # nothing on either one referencing the other. Migration 0030 adds the
    # partial unique index that makes it impossible; this check exists so the
    # ordinary case gets an answer naming WHICH invoice already exists, rather
    # than an IntegrityError.
    #
    # Voided invoices are deliberately not counted — see the index comment in
    # models.py. Voiding is how a mistaken invoice is cancelled, and the quote
    # has to stay re-invoiceable afterwards.
    existing = (
        (
            await session.execute(
                select(Invoice)
                .where(Invoice.quote_id == quote.id, Invoice.status != "void")
                .order_by(Invoice.id)
            )
        )
        .scalars()
        .first()
    )
    if existing is not None:
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            f"Quote {quote.id} is already invoiced as {_number(existing.id)} "
            f"(status '{existing.status}'). Void that invoice to reissue.",
        )
    inv = Invoice(
        organization_id=quote.organization_id,
        quote_id=quote.id,
        amount_total_usd=quote.total_amount_usd,
        created_by=created_by,
    )
    # 🔴 THE LINE ITEMS USED TO BE COPIED ALONE, AND THEY DO NOT SUM TO THE
    # TOTAL. A quote's total is `tier_base_amount_usd + sum(line_items)`, and the
    # QUOTE pdf renders an explicit "Inspection program — base" row so it
    # balances. The invoice template renders only line items — its synthetic
    # "Inspection services" row appears ONLY when there are none. So any quote
    # with even one line item produced a customer invoice like:
    #
    #     Expedited turnaround        $500.00
    #     Total due                 $5,020.00
    #
    # a $4,520 gap on a document sent to a paying customer. The suite missed it
    # because its fixture quote has NO line items, which lands on exactly the
    # fallback branch that balances.
    #
    # 🔑 The residual is computed rather than copied from
    # `tier_base_amount_usd`. `create_quote` lets the caller OVERRIDE
    # `total_amount_usd`, in which case `tier_base + sum(items)` does not equal
    # the total either — copying the tier base would balance the ordinary case
    # and stay wrong for the overridden one. Deriving it from the total makes
    # "line items sum to the total" true by construction, whichever path built
    # the quote.
    items = [
        InvoiceLineItem(position=li.position + 1, label=li.label,
                        amount_usd=li.amount_usd)
        for li in sorted(quote.line_items, key=lambda li: li.position)
    ]
    residual = Decimal(quote.total_amount_usd) - sum(
        (Decimal(li.amount_usd) for li in quote.line_items), Decimal("0.00")
    )
    if residual != 0:
        items.insert(0, InvoiceLineItem(
            position=0,
            # Matches the wording the customer already saw on the quote — a
            # screening quote's base row is "Thermal screening — base" (2026-10-19).
            label=(
                ("Thermal screening — base"
                 if (quote.inputs or {}).get("service") == "screening"
                 else "Inspection program — base")
                if residual > 0 else "Adjustment"),
            amount_usd=residual,
        ))
    inv.line_items = items
    session.add(inv)
    # The check above loses to a race: two staff clicking at once both see no
    # existing invoice and both insert. The index is what actually prevents the
    # double bill.
    #
    # The global IntegrityError handler in app/middleware/errors.py already
    # turns that into a 409, so this is not the difference between 409 and 500 —
    # it is the difference between "Database integrity constraint violated" and
    # a message naming the quote and the remedy. Anything that is NOT this index
    # keeps propagating to that handler untouched.
    #
    # ⚠️ `quote.id` is read into a local BEFORE the rollback. Rolling back
    # expires every ORM object on the session, so reading an attribute off
    # `quote` afterwards triggers a lazy reload — synchronous IO inside async
    # code, i.e. MissingGreenlet, and the handler would crash on the one path it
    # exists to handle.
    quote_ref = quote.id
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if INVOICE_QUOTE_UNIQUE_INDEX not in str(exc.orig):
            raise
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            f"Quote {quote_ref} was invoiced by another request. "
            "Void that invoice to reissue.",
        ) from exc
    await session.refresh(inv, ["line_items"])
    return inv


async def list_all(
    session: AsyncSession, *, status: str | None = None, limit: int = 100, offset: int = 0
) -> InvoiceList:
    """Staff cross-org list."""
    stmt = select(Invoice)
    count_stmt = select(func.count()).select_from(Invoice)
    if status:
        stmt = stmt.where(Invoice.status == status)
        count_stmt = count_stmt.where(Invoice.status == status)
    stmt = stmt.order_by(desc(Invoice.created_at)).limit(limit).offset(offset)
    rows = (await session.execute(stmt)).scalars().unique().all()
    total = (await session.execute(count_stmt)).scalar_one()
    items = [_to_read(r) for r in rows]
    # Enrich the staff cross-org list with org names so invoices are
    # identifiable (bulk lookup — avoids an N+1 / lazy-load per row).
    org_ids = {r.organization_id for r in rows}
    if org_ids:
        names = dict(
            (
                await session.execute(
                    select(Organization.id, Organization.name).where(
                        Organization.id.in_(org_ids)
                    )
                )
            ).all()
        )
        for it in items:
            it.organization_name = names.get(it.organization_id)
    return InvoiceList(items=items, total=total)


#: A draft is an internal working state, not a bill. It has no issue date, no
#: due date and possibly no line items, and staff routinely leave one part-built
#: — yet the customer list and detail endpoints returned it, the portal rendered
#: it with a "draft" badge, and offered the PDF button. A half-built bill in
#: front of a customer is a support call at best.
_CUSTOMER_HIDDEN_STATUSES = ("draft",)


async def list_for_org(session: AsyncSession, org_ids: set[UUID]) -> InvoiceList:
    """Customer-facing list — ISSUED invoices for the caller's accessible
    org(s). Drafts are staff-only; see `_CUSTOMER_HIDDEN_STATUSES`."""
    stmt = (
        select(Invoice)
        .where(
            Invoice.organization_id.in_(org_ids),
            Invoice.status.notin_(_CUSTOMER_HIDDEN_STATUSES),
        )
        .order_by(desc(Invoice.created_at))
    )
    rows = (await session.execute(stmt)).scalars().unique().all()
    return InvoiceList(items=[_to_read(r) for r in rows], total=len(rows))


async def get_for_org(
    session: AsyncSession, org_ids: set[UUID], invoice_id: int
) -> Invoice | None:
    """One ISSUED invoice for the caller's org(s), or None.

    Mirrors `list_for_org`: a draft is not found rather than forbidden, the
    same information-theoretic posture the defect and site boundaries use —
    a customer should not be able to tell "not yours" from "not yet issued".
    """
    return (
        await session.execute(
            select(Invoice).where(
                Invoice.id == invoice_id,
                Invoice.organization_id.in_(org_ids),
                Invoice.status.notin_(_CUSTOMER_HIDDEN_STATUSES),
            )
        )
    ).scalar_one_or_none()


async def set_status(
    session: AsyncSession, invoice_id: int, new_status: str
) -> Invoice | None:
    """Staff status transition. Stamps issued_at on first 'sent', paid_at on
    'paid'; clears paid_at when moved off 'paid'."""
    inv = (
        await session.execute(select(Invoice).where(Invoice.id == invoice_id))
    ).scalar_one_or_none()
    if inv is None:
        return None
    now = datetime.now(timezone.utc)
    if new_status == "sent" and inv.issued_at is None:
        inv.issued_at = now
    if new_status == "paid":
        inv.paid_at = now
    elif inv.status == "paid" and new_status != "paid":
        inv.paid_at = None
    inv.status = new_status
    await session.commit()
    await session.refresh(inv, ["line_items"])
    return inv
