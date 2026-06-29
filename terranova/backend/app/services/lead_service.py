"""Lead intake service — free-first-flight funnel (Move #2 PR β)."""
from __future__ import annotations

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Lead
from app.schemas.lead import LeadCreate, LeadList, LeadRead


async def create_lead(session: AsyncSession, payload: LeadCreate) -> Lead:
    """Insert a new lead. Public surface; no auth + no org context."""
    row = Lead(
        name=payload.name.strip(),
        email=str(payload.email).strip().lower(),
        vertical=payload.vertical,
        capacity_mw=payload.capacity_mw,
        location=payload.location.strip(),
        description=payload.description.strip(),
        source=payload.source or "pricing_page",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def list_leads(
    session: AsyncSession,
    *,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> LeadList:
    """Admin-only list of all leads, newest first."""
    stmt = select(Lead)
    count_stmt = select(func.count()).select_from(Lead)
    if status:
        stmt = stmt.where(Lead.status == status)
        count_stmt = count_stmt.where(Lead.status == status)
    stmt = stmt.order_by(desc(Lead.created_at)).limit(limit).offset(offset)

    rows = (await session.execute(stmt)).scalars().all()
    total = (await session.execute(count_stmt)).scalar_one()
    return LeadList(items=[LeadRead.model_validate(r) for r in rows], total=total)
