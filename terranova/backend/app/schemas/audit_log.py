"""Audit-log query response schemas.

See `docs/scoping/audit-logging-arc-2026-06-23.md` for the table shape
+ filter rationale. Read-only — there is no POST endpoint for audit
entries (they're emitted by AuditMiddleware, never by user requests).
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from app.core.object_urls import SignedJsonDict


class AuditLogRead(BaseModel):
    id: int
    timestamp: datetime
    organization_id: UUID
    user_id: UUID | None
    actor_type: str
    actor_label: str | None
    method: str
    path: str
    resource_type: str | None
    resource_id: UUID | None
    action: str
    status_code: int
    request_id: str | None
    extra: SignedJsonDict

    model_config = {"from_attributes": True}


class AuditLogList(BaseModel):
    items: list[AuditLogRead]
    total: int
    limit: int
    offset: int
