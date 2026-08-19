from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user, require_role
from app.schemas.common import Paginated
from app.schemas.contractor import (
    ContractorCreate, ContractorRead, ContractorUpdate,
)
from app.services import contractor_service, org_access

router = APIRouter(prefix="/contractors", tags=["contractors"])


@router.get("", response_model=Paginated[ContractorRead])
async def list_contractors(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[ContractorRead]:
    org_ids = await org_access.accessible_org_ids(session, user)
    items, total = await contractor_service.list_for_org(
        session, org_ids, page, page_size
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=ContractorRead, status_code=status.HTTP_201_CREATED)
async def create_contractor(
    payload: ContractorCreate,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> ContractorRead:
    return await contractor_service.create(session, user.organization_id, payload)


@router.get("/{contractor_id}", response_model=ContractorRead)
async def get_contractor(
    contractor_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ContractorRead:
    org_ids = await org_access.accessible_org_ids(session, user)
    return await contractor_service.get(session, org_ids, contractor_id)


@router.patch("/{contractor_id}", response_model=ContractorRead)
async def update_contractor(
    contractor_id: UUID,
    payload: ContractorUpdate,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> ContractorRead:
    return await contractor_service.update(
        session, user.organization_id, contractor_id, payload
    )


@router.delete("/{contractor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_contractor(
    contractor_id: UUID,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await contractor_service.delete(session, user.organization_id, contractor_id)
