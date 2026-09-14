"""Quote CRUD service — sales-team-on-site workflow (Quote arc PR β.1).

Admin-cross-org by design (no `organization_id` column on quotes):
quotes pre-date customer Organization rows, and the founder reviewing
quotes sees everyone's. Mirrors the leads / users-me pattern; entries
in `KNOWN_ISOLATION_COVERED` document this as multi-tenant N/A.

Status transitions are unrestricted in v1 — any → any. Admin
discretion. If we accumulate evidence reps need guardrails (e.g.
'accepted' shouldn't revert to 'draft'), add transition validation
in a follow-up.

Auto-expiry (status → 'expired' once past `expires_at`) is NOT
implemented here; PR δ adds a backfill job once the list view is
live.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import status as http_status

from app.middleware.errors import AppError
from app.db.models import Quote, QuoteLineItem
from app.schemas.quote import (
    QuoteCreate,
    QuoteLineItemCreate,
    QuoteList,
    QuoteRead,
    QuoteUpdate,
)
from app.services.pricing import compute_tier_base


_DEFAULT_EXPIRY_DAYS = 60  # memo D8


def _sum_line_items(items: list[QuoteLineItemCreate]) -> Decimal:
    return sum((it.amount_usd for it in items), Decimal("0.00"))


async def create_quote(
    session: AsyncSession,
    payload: QuoteCreate,
    *,
    created_by: UUID | None,
) -> Quote:
    tier_base = compute_tier_base(payload.inputs)
    if payload.total_amount_usd is not None:
        total = payload.total_amount_usd
    else:
        total = tier_base + _sum_line_items(payload.line_items)

    expires_in = payload.expires_in_days or _DEFAULT_EXPIRY_DAYS
    expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in)

    quote = Quote(
        created_by=created_by,
        customer_name=payload.customer_name.strip(),
        customer_email=str(payload.customer_email).strip().lower(),
        customer_company=payload.customer_company.strip() if payload.customer_company else None,
        customer_location=payload.customer_location.strip(),
        vertical=payload.inputs.vertical,
        inputs=payload.inputs.model_dump(),
        tier_base_amount_usd=tier_base,
        total_amount_usd=total,
        expires_at=expires_at,
        notes=payload.notes.strip() if payload.notes else None,
        organization_id=payload.organization_id,
    )
    quote.line_items = [
        QuoteLineItem(position=i, label=it.label.strip(), amount_usd=it.amount_usd)
        for i, it in enumerate(payload.line_items)
    ]
    session.add(quote)
    await session.commit()
    await session.refresh(quote, ["line_items"])
    return quote


async def get_quote(session: AsyncSession, quote_id: int) -> Quote | None:
    return (
        await session.execute(select(Quote).where(Quote.id == quote_id))
    ).scalar_one_or_none()


async def list_quotes(
    session: AsyncSession,
    *,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> QuoteList:
    stmt = select(Quote)
    count_stmt = select(func.count()).select_from(Quote)
    if status:
        stmt = stmt.where(Quote.status == status)
        count_stmt = count_stmt.where(Quote.status == status)
    stmt = stmt.order_by(desc(Quote.created_at)).limit(limit).offset(offset)

    rows = (await session.execute(stmt)).scalars().unique().all()
    total = (await session.execute(count_stmt)).scalar_one()
    return QuoteList(items=[QuoteRead.model_validate(r) for r in rows], total=total)


async def list_for_org(
    session: AsyncSession, org_ids: set[UUID]
) -> QuoteList:
    """Customer-facing: quotes attached to the caller's accessible org(s),
    newest first. Unattached quotes (organization_id NULL) are never returned."""
    stmt = (
        select(Quote)
        .where(Quote.organization_id.in_(org_ids))
        .order_by(desc(Quote.created_at))
    )
    rows = (await session.execute(stmt)).scalars().unique().all()
    return QuoteList(
        items=[QuoteRead.model_validate(r) for r in rows], total=len(rows)
    )


async def get_for_org(
    session: AsyncSession, org_ids: set[UUID], quote_id: int
) -> Quote | None:
    """Customer-facing single quote — only if attached to an accessible org."""
    return (
        await session.execute(
            select(Quote).where(
                Quote.id == quote_id, Quote.organization_id.in_(org_ids)
            )
        )
    ).scalar_one_or_none()


async def accept_quote(
    session: AsyncSession,
    org_ids: set[UUID],
    quote_id: int,
    *,
    accepted_by: UUID,
    signature_name: str,
) -> Quote:
    """Customer typed-signature acceptance. The quote must be attached to an
    accessible org (404 otherwise), in `sent` status (409 — a draft isn't
    offered yet; an already-accepted/declined quote is terminal), and not past
    its expiry (409). Records accepted_at/by + signature_name, status→accepted."""
    from fastapi import HTTPException, status

    quote = await get_for_org(session, org_ids, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    if quote.status != "sent":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Quote cannot be accepted from status '{quote.status}' (must be 'sent')",
        )
    if quote.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_409_CONFLICT, "Quote has expired")

    quote.status = "accepted"
    quote.accepted_at = datetime.now(timezone.utc)
    quote.accepted_by = accepted_by
    quote.signature_name = signature_name.strip()
    await session.commit()
    await session.refresh(quote, ["line_items"])
    return quote


async def update_quote(
    session: AsyncSession,
    quote_id: int,
    payload: QuoteUpdate,
) -> Quote | None:
    quote = await get_quote(session, quote_id)
    if quote is None:
        return None

    # ⛔ AN ACCEPTED QUOTE'S PRICE IS WHAT THE CUSTOMER SIGNED.
    #
    # `accept_quote` stamps `accepted_at`, `accepted_by` and `signature_name` —
    # and nothing stopped a later PATCH rewriting `total_amount_usd` and the
    # whole line-item set afterwards. `invoice_service.create_from_quote`
    # copies that total verbatim, so an invoice could bill an amount no
    # signature ever covered, with nothing on either document recording that
    # the figure had changed.
    #
    # Reissuing is deliberately not blocked, just not silent: void the invoice
    # and raise a new quote, which leaves both documents in the record.
    if quote.status == "accepted":
        changing = [
            name
            for name in ("total_amount_usd", "line_items")
            if getattr(payload, name, None) is not None
        ]
        if changing:
            raise AppError(
                http_status.HTTP_409_CONFLICT,
                "QUOTE_ACCEPTED_IMMUTABLE",
                "This quote was accepted and its price cannot be changed. "
                "Raise a new quote instead.",
                {
                    "quote_id": quote.id,
                    "accepted_at": quote.accepted_at.isoformat()
                    if quote.accepted_at
                    else None,
                    "fields": changing,
                },
            )

    if payload.status is not None:
        quote.status = payload.status
    if payload.notes is not None:
        quote.notes = payload.notes.strip() or None
    if payload.total_amount_usd is not None:
        quote.total_amount_usd = payload.total_amount_usd
    if payload.organization_id is not None:
        quote.organization_id = payload.organization_id
    if payload.line_items is not None:
        # Replace the full set (per docstring contract).
        quote.line_items = [
            QuoteLineItem(position=i, label=it.label.strip(), amount_usd=it.amount_usd)
            for i, it in enumerate(payload.line_items)
        ]

    await session.commit()
    await session.refresh(quote, ["line_items"])
    return quote
