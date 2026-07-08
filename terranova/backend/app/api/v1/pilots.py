from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.common import Paginated
from app.schemas.pilot import AvailablePilot, PilotRead
from app.services import pilot_service

router = APIRouter(prefix="/pilots", tags=["pilots"])


@router.get("", response_model=Paginated[PilotRead])
async def list_pilots(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[PilotRead]:
    """The active pilot directory. Platform-scoped — any authenticated user
    sees the same list (pilots aren't owned by an org)."""
    items, total = await pilot_service.list_active(session, page, page_size)
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.get("/available", response_model=list[AvailablePilot])
async def available_pilots(
    site_lat: float = Query(..., ge=-90, le=90),
    site_lng: float = Query(..., ge=-180, le=180),
    accepts_substation: bool = Query(
        False,
        description="Only return pilots cleared for substation flights (Q3 track).",
    ),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[AvailablePilot]:
    """Pilots whose service radius reaches the given site point, nearest-first.

    This is the endpoint the operator GUI's pilot-picker (PR β) calls once the
    operator chooses "Request platform pilot" for a site."""
    return await pilot_service.available_near(
        session, site_lat, site_lng, accepts_substation
    )
