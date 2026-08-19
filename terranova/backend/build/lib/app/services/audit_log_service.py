"""Audit-log query helpers.

Every query is scoped by `organization_id` — the caller is responsible
for passing the authenticated user's `organization_id` (the middleware
dependency does this in the route layer). No function here will return
cross-org rows even if the caller forgets to filter — but the type
hints enforce it as a required arg.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog
from app.schemas.audit_log import AuditLogList, AuditLogRead


async def query_audit_log(
    session: AsyncSession,
    org_ids: set[UUID],
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    resource_type: str | None = None,
    action: str | None = None,
    user_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditLogList:
    """Page through the org-scoped audit log. Most-recent first."""
    filters = [AuditLog.organization_id.in_(org_ids)]
    if since is not None:
        filters.append(AuditLog.timestamp >= since)
    if until is not None:
        filters.append(AuditLog.timestamp <= until)
    if resource_type is not None:
        filters.append(AuditLog.resource_type == resource_type)
    if action is not None:
        filters.append(AuditLog.action == action)
    if user_id is not None:
        filters.append(AuditLog.user_id == user_id)

    count_stmt = select(func.count(AuditLog.id)).where(*filters)
    total = (await session.execute(count_stmt)).scalar_one()

    page_stmt = (
        select(AuditLog)
        .where(*filters)
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(page_stmt)).scalars().all()

    return AuditLogList(
        items=[AuditLogRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_audit_log_entry(
    session: AsyncSession,
    org_ids: set[UUID],
    entry_id: int,
) -> AuditLogRead | None:
    """Single-entry drill-down. Returns None if missing or outside the
    caller's accessible orgs — the route layer turns that into a 404 (per
    the multi-tenant isolation pattern: 404 not 403 to avoid leaking
    existence)."""
    stmt = select(AuditLog).where(
        AuditLog.id == entry_id,
        AuditLog.organization_id.in_(org_ids),
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    return AuditLogRead.model_validate(row)
