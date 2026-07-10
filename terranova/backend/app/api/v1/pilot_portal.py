"""Pilot self-service portal endpoints (Move #4 PR δ.1/δ.2).

Auth is `get_current_pilot` (Model A) — a platform-scoped pilot identity,
NOT `get_current_user`. Every route is implicitly scoped to the authenticated
pilot; there is no org context. δ.1 is read-only (profile + dispatch queue);
δ.2 adds the accept/decline/complete lifecycle actions.
"""
from __future__ import annotations

from uuid import UUID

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


@router.post("/requests/{request_id}/accept", response_model=PilotRequestRead)
async def accept_request(
    request_id: UUID,
    pilot: CurrentPilot = Depends(get_current_pilot),
    session: AsyncSession = Depends(get_db),
) -> PilotRequestRead:
    """Accept a dispatch request (requested → accepted). 404 if not this
    pilot's; 409 if it isn't in the 'requested' state."""
    return await pilot_portal_service.apply_action(
        session, pilot, request_id, "accept"
    )


@router.post("/requests/{request_id}/decline", response_model=PilotRequestRead)
async def decline_request(
    request_id: UUID,
    pilot: CurrentPilot = Depends(get_current_pilot),
    session: AsyncSession = Depends(get_db),
) -> PilotRequestRead:
    """Decline a dispatch request (requested → declined). 404 if not this
    pilot's; 409 if it isn't in the 'requested' state."""
    return await pilot_portal_service.apply_action(
        session, pilot, request_id, "decline"
    )


@router.post("/requests/{request_id}/complete", response_model=PilotRequestRead)
async def complete_request(
    request_id: UUID,
    pilot: CurrentPilot = Depends(get_current_pilot),
    session: AsyncSession = Depends(get_db),
) -> PilotRequestRead:
    """Mark an accepted flight complete (accepted → completed). 404 if not this
    pilot's; 409 if it isn't in the 'accepted' state."""
    return await pilot_portal_service.apply_action(
        session, pilot, request_id, "complete"
    )
