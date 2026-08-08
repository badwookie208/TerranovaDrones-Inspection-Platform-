from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.field_sync import FieldSyncResponse
from app.services import field_sync_service, site_access

router = APIRouter(prefix="/field", tags=["field"])


@router.get("/sites/{site_id}/sync", response_model=FieldSyncResponse)
async def sync_site(
    site_id: UUID,
    since: datetime | None = Query(
        None, description="ISO-8601 cursor; omit for a full initial sync."
    ),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> FieldSyncResponse:
    """Offline sync for the mobile app: one site's delta since `since` (site +
    inspections + defects with updated_at >= since), plus a new cursor.
    Org-scoped; a field_tech must be assigned to the site (404 otherwise)."""
    visible = await site_access.visible_site_ids(session, user)
    return await field_sync_service.build_sync(
        session,
        org_id=user.organization_id,
        site_id=site_id,
        since=since,
        visible_sites=visible,
        user_role=user.role,
    )
