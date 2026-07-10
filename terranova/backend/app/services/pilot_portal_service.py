"""Reads for the pilot self-service portal (Move #4 PR δ.1).

Isolation invariant: every query here is scoped to ``pilot_id`` — a pilot sees
ONLY the dispatch requests targeting them, never another pilot's queue. This is
the pilot-side analogue of org-scoping; treat it as a hard gate (security
review). Pilots are platform-scoped, so there is no org filter — the scope IS
the pilot.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Inspection,
    ManagedFlightRequest,
    Organization,
    Pilot,
    Site,
)
from app.middleware.auth import CurrentPilot
from app.schemas.pilot_portal import PilotMe, PilotRequestRead


async def get_me(session: AsyncSession, pilot: CurrentPilot) -> PilotMe:
    """The authenticated pilot's full directory row (re-read for the fields the
    lightweight :class:`CurrentPilot` token doesn't carry)."""
    row = (
        await session.execute(select(Pilot).where(Pilot.id == pilot.id))
    ).scalar_one()
    return PilotMe.model_validate(row)


async def list_requests(
    session: AsyncSession,
    pilot_id,
    *,
    status: str | None = None,
) -> list[PilotRequestRead]:
    """The pilot's dispatch queue, newest-first. Scoped to ``pilot_id``.

    Optional ``status`` narrows to one lifecycle state
    (requested | accepted | declined | completed | cancelled).
    """
    query = (
        select(
            ManagedFlightRequest,
            Inspection.inspection_date,
            Site.name.label("site_name"),
            Site.location_text.label("site_location_text"),
            Organization.name.label("customer_org_name"),
        )
        .join(Inspection, ManagedFlightRequest.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .join(Organization, ManagedFlightRequest.organization_id == Organization.id)
        .where(ManagedFlightRequest.pilot_id == pilot_id)
        .order_by(ManagedFlightRequest.created_at.desc())
    )
    if status is not None:
        query = query.where(ManagedFlightRequest.status == status)

    rows = (await session.execute(query)).all()
    return [
        PilotRequestRead(
            id=req.id,
            status=req.status,
            notes=req.notes,
            created_at=req.created_at,
            inspection_id=req.inspection_id,
            inspection_date=inspection_date,
            site_name=site_name,
            site_location_text=site_location_text,
            customer_org_name=customer_org_name,
        )
        for (
            req,
            inspection_date,
            site_name,
            site_location_text,
            customer_org_name,
        ) in rows
    ]
