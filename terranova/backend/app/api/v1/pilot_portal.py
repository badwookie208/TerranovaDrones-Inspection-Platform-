"""Pilot self-service portal endpoints (Move #4 PR δ.1).

Auth is `get_current_pilot` (Model A) — a platform-scoped pilot identity,
NOT `get_current_user`. Every route is implicitly scoped to the authenticated
pilot; there is no org context. δ.1 is read-only (profile + dispatch queue);
the accept/decline/complete actions land in δ.2.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentPilot, get_current_pilot
from app.schemas.pilot_portal import PilotMe, PilotRequestRead
from app.services import pilot_portal_service

router = APIRouter(prefix="/pilot", tags=["pilot-portal"])


@router.get("/me", response_model=PilotMe)
async def get_me(
    pilot: CurrentPilot = Depends(get_current_pilot),
    session: AsyncSession = Depends(get_db),
) -> PilotMe:
    """The authenticated pilot's own profile."""
    return await pilot_portal_service.get_me(session, pilot)


@router.get("/requests", response_model=list[PilotRequestRead])
async def list_requests(
    status: str | None = Query(
        None,
        description="Narrow to one lifecycle state "
        "(requested | accepted | declined | completed | cancelled).",
    ),
    pilot: CurrentPilot = Depends(get_current_pilot),
    session: AsyncSession = Depends(get_db),
) -> list[PilotRequestRead]:
    """The pilot's own dispatch queue, newest-first. Scoped to this pilot only."""
    return await pilot_portal_service.list_requests(
        session, pilot.id, status=status
    )
