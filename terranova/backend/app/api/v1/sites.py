from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.common import Paginated
from app.schemas.site import SiteCreate, SiteRead, SiteUpdate
from app.services import site_service

router = APIRouter(prefix="/sites", tags=["sites"])


@router.get("", response_model=Paginated[SiteRead])
async def list_sites(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    vertical: str | None = Query(
        None,
        description="Filter by vertical (solar / substation / oil_gas / agriculture). "
                    "Omit to return all verticals.",
    ),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[SiteRead]:
    items, total = await site_service.list_for_org(
        session, user.organization_id, page, page_size, vertical=vertical,
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=SiteRead, status_code=status.HTTP_201_CREATED)
async def create_site(
    payload: SiteCreate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    return await site_service.create(session, user.organization_id, payload)


@router.get("/{site_id}", response_model=SiteRead)
async def get_site(
    site_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    return await site_service.get(session, user.organization_id, site_id)


@router.patch("/{site_id}", response_model=SiteRead)
async def update_site(
    site_id: UUID,
    payload: SiteUpdate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    return await site_service.update(session, user.organization_id, site_id, payload)


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_site(
    site_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    await site_service.delete(session, user.organization_id, site_id)
