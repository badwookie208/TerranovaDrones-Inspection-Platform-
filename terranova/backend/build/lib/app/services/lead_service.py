"""Lead intake service — free-first-flight funnel (Move #2 PR β).

Staff triage + best-effort founder notification added in the customer-onboarding
arc (customer-onboarding-2026-07-11.md PR 1).
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Lead
from app.schemas.lead import LeadCreate, LeadList, LeadRead, LeadUpdate
from app.services.mailer import EmailPayload, make_mailer_from_settings

log = get_logger(__name__)


async def create_lead(session: AsyncSession, payload: LeadCreate) -> Lead:
    """Insert a new lead. Public surface; no auth + no org context.

    Fires a best-effort founder notification after commit — a mail failure is
    logged and swallowed so it never turns a successful submission into an error
    the prospect sees.
    """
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
    await _notify_new_lead(row)
    return row


async def _notify_new_lead(row: Lead) -> None:
    """Email the configured recipient about a new lead. No-op when
    LEAD_NOTIFICATION_EMAIL is blank (dev/CI). Never raises."""
    settings = get_settings()
    recipient = settings.lead_notification_email.strip()
    if not recipient:
        return
    cap = f"{row.capacity_mw} MW" if row.capacity_mw is not None else "—"
    html_body = (
        f"<h2>New inspection request</h2>"
        f"<p><strong>{row.name}</strong> &lt;{row.email}&gt;</p>"
        f"<ul>"
        f"<li>Vertical: {row.vertical}</li>"
        f"<li>Capacity: {cap}</li>"
        f"<li>Location: {row.location}</li>"
        f"<li>Source: {row.source}</li>"
        f"</ul>"
        f"<p>{row.description}</p>"
    )
    payload = EmailPayload(
        to=recipient,
        subject=f"New inspection request — {row.name} ({row.location})",
        html_body=html_body,
    )
    try:
        mailer = make_mailer_from_settings(settings)
        await run_in_threadpool(mailer.send, payload)
    except Exception:  # pragma: no cover — best-effort, never blocks submission
        log.warning("lead_notification_email_failed", lead_id=row.id, exc_info=True)


async def update_lead(
    session: AsyncSession,
    lead_id: int,
    payload: LeadUpdate,
    *,
    reviewer_id: UUID,
) -> LeadRead:
    """Staff triage: set status and/or reviewer note. Stamps who reviewed and
    when. 404 if the lead doesn't exist."""
    row = await session.get(Lead, lead_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lead not found")

    if payload.status is not None:
        row.status = payload.status
    if payload.reviewer_note is not None:
        row.reviewer_note = payload.reviewer_note
    row.reviewed_by = reviewer_id
    row.reviewed_at = datetime.now(timezone.utc)

    await session.commit()
    await session.refresh(row)
    return LeadRead.model_validate(row)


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
