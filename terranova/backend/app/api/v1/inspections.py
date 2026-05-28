from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.common import Paginated
from app.schemas.inspection import InspectionCreate, InspectionRead, InspectionUpdate
from app.services import inspection_service

router = APIRouter(prefix="/inspections", tags=["inspections"])


@router.get("", response_model=Paginated[InspectionRead])
async def list_inspections(
    site_id: UUID | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[InspectionRead]:
    items, total = await inspection_service.list_for_org(
        session, user.organization_id, site_id, status_, page, page_size
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=InspectionRead, status_code=status.HTTP_201_CREATED)
async def create_inspection(
    payload: InspectionCreate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> InspectionRead:
    return await inspection_service.create(session, user.organization_id, payload)


@router.get("/{inspection_id}", response_model=InspectionRead)
async def get_inspection(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> InspectionRead:
    return await inspection_service.get(session, user.organization_id, inspection_id)


@router.patch("/{inspection_id}", response_model=InspectionRead)
async def update_inspection(
    inspection_id: UUID,
    payload: InspectionUpdate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> InspectionRead:
    return await inspection_service.update(
        session, user.organization_id, inspection_id, payload
    )


@router.delete("/{inspection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_inspection(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    await inspection_service.delete(session, user.organization_id, inspection_id)
