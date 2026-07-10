"""Audit-log query endpoints — admin-only, org-scoped.

Read surface for the audit trail emitted by `app/middleware/audit.py`.
Admin-only because audit data answers "who did what" — exposing it
to viewers would leak co-worker activity.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, require_role
from app.schemas.audit_log import AuditLogList, AuditLogRead
from app.services import audit_log_service, org_access

router = APIRouter(prefix="/audit-log", tags=["audit-log"])


@router.get("", response_model=AuditLogList)
async def list_audit_log(
    since: datetime | None = Query(None, description="ISO datetime lower bound (inclusive)."),
    until: datetime | None = Query(None, description="ISO datetime upper bound (inclusive)."),
    resource_type: str | None = Query(None, description="Filter by resource_type (e.g. 'site', 'defect')."),
    action: str | None = Query(None, description="Filter by action (e.g. 'create', 'update', 'delete')."),
    user_id: UUID | None = Query(None, description="Filter by acting user."),
    limit: int = Query(50, ge=1, le=500, description="Page size."),
    offset: int = Query(0, ge=0, description="Page offset."),
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> AuditLogList:
    org_ids = await org_access.accessible_org_ids(session, user)
    return await audit_log_service.query_audit_log(
        session,
        org_ids,
        since=since,
        until=until,
        resource_type=resource_type,
        action=action,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{entry_id}", response_model=AuditLogRead)
async def get_audit_log_entry(
    entry_id: int,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> AuditLogRead:
    org_ids = await org_access.accessible_org_ids(session, user)
    entry = await audit_log_service.get_audit_log_entry(
        session, org_ids, entry_id
    )
    if entry is None:
        # 404 (not 403) per the multi-tenant pattern — discriminating 403/404
        # leaks resource existence.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit-log entry not found")
    return entry
