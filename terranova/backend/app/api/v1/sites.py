from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import (
    CurrentUser,
    get_current_user,
    require_role,
    require_staff_or_role,
)
from app.schemas.common import Paginated
from app.schemas.site import SiteCreate, SiteMove, SiteRead, SiteUpdate
from app.schemas.technician import TechnicianAssign, TechnicianRead
from app.services import org_access, site_access, site_service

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
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    items, total = await site_service.list_for_org(
        session, org_ids, page, page_size, vertical=vertical,
        visible_sites=visible,
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=SiteRead, status_code=status.HTTP_201_CREATED)
async def create_site(
    payload: SiteCreate,
    # Data write: customer admin/analyst or Terranova staff. Viewers/field
    # techs are read-only (delete stays admin-only below).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    return await site_service.create(session, user.organization_id, payload)


@router.get("/{site_id}", response_model=SiteRead)
async def get_site(
    site_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    return await site_service.get(
        session, org_ids, site_id, visible_sites=visible
    )


@router.get("/{site_id}/technicians", response_model=list[TechnicianRead])
async def list_site_technicians(
    site_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[TechnicianRead]:
    techs = await site_access.list_technicians(session, user.organization_id, site_id)
    return [TechnicianRead.model_validate(t) for t in techs]


@router.post("/{site_id}/technicians", status_code=status.HTTP_204_NO_CONTENT)
async def assign_technician(
    site_id: UUID,
    payload: TechnicianAssign,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await site_access.assign(session, user.organization_id, site_id, payload.user_id)


@router.delete(
    "/{site_id}/technicians/{user_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def unassign_technician(
    site_id: UUID,
    user_id: UUID,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await site_access.unassign(session, user.organization_id, site_id, user_id)


@router.patch("/{site_id}", response_model=SiteRead)
async def update_site(
    site_id: UUID,
    payload: SiteUpdate,
    # Data write: customer admin/analyst or Terranova staff (viewers read-only).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    return await site_service.update(session, user.organization_id, site_id, payload)


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_site(
    site_id: UUID,
    # Admin-only (Terranova team): removing a site is destructive and used for
    # sites added in error or customers who didn't purchase service. Customers
    # (analyst / viewer) and field techs cannot delete.
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await site_service.delete(session, user.organization_id, site_id)


@router.post("/{site_id}/move", response_model=SiteRead)
async def move_site(
    site_id: UUID,
    payload: SiteMove,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteRead:
    """Move a site to another org within the caller's accessible tree — e.g.
    an Orsted admin reassigning a site to its Permian sub-org. Terranova staff
    (any org) or an admin (their own subtree). 404 if the site isn't
    accessible; 422 if the target org isn't."""
    if not (user.is_platform_staff or user.role == "admin"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Requires platform staff or an org admin",
        )
    accessible = await org_access.accessible_org_ids(session, user)
    return await site_service.move_to_org(
        session, site_id, payload.organization_id, accessible
    )
