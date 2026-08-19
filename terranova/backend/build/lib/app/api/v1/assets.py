from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import (
    CurrentUser,
    get_current_user,
    require_staff_or_role,
)
from app.schemas.asset import AssetCreate, AssetRead, AssetUpdate
from app.schemas.common import Paginated
from app.services import asset_service, org_access

router = APIRouter(prefix="/assets", tags=["assets"])


@router.get("", response_model=Paginated[AssetRead])
async def list_assets(
    site_id: UUID | None = Query(None),
    parent_id: UUID | None = Query(None),
    asset_type: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[AssetRead]:
    org_ids = await org_access.accessible_org_ids(session, user)
    items, total = await asset_service.list_for_org(
        session, org_ids, site_id, parent_id, asset_type, page, page_size
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
async def create_asset(
    payload: AssetCreate,
    # Data write: admin/analyst or staff (viewers read-only).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> AssetRead:
    return await asset_service.create(session, user.organization_id, payload)


@router.get("/{asset_id}", response_model=AssetRead)
async def get_asset(
    asset_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AssetRead:
    org_ids = await org_access.accessible_org_ids(session, user)
    return await asset_service.get(session, org_ids, asset_id)


@router.patch("/{asset_id}", response_model=AssetRead)
async def update_asset(
    asset_id: UUID,
    payload: AssetUpdate,
    # Data write: admin/analyst or staff (viewers read-only).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> AssetRead:
    return await asset_service.update(session, user.organization_id, asset_id, payload)


@router.delete("/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_asset(
    asset_id: UUID,
    # Destructive: admin or staff only.
    user: CurrentUser = Depends(require_staff_or_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await asset_service.delete(session, user.organization_id, asset_id)
