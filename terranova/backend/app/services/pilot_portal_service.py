"""Reads + lifecycle actions for the pilot self-service portal (Move #4 PR δ.1/δ.2).

Isolation invariant: every query here is scoped to ``pilot_id`` — a pilot sees
and acts on ONLY the dispatch requests targeting them, never another pilot's.
This is the pilot-side analogue of org-scoping; treat it as a hard gate
(security review). Pilots are platform-scoped, so there is no org filter — the
scope IS the pilot.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AuditLog,
    Inspection,
    ManagedFlightRequest,
    Organization,
    Pilot,
    Site,
)
from app.middleware.auth import CurrentPilot
from app.schemas.pilot_portal import PilotMe, PilotRequestRead


# Pilot-driven lifecycle transitions: action -> (required current status, next).
# `cancelled` is a customer/admin-side status, not reachable by the pilot; a
# pilot who needs to back out after accepting is a future "cancel" action.
_TRANSITIONS: dict[str, tuple[str, str]] = {
    "accept": ("requested", "accepted"),
    "decline": ("requested", "declined"),
    "complete": ("accepted", "completed"),
}


def _request_read_query(pilot_id):
    """The joined select behind :class:`PilotRequestRead`, scoped to a pilot.
    Shared by the list + single-request reads so the projection stays in one
    place."""
    return (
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
    )


def _to_read(row) -> PilotRequestRead:
    req, inspection_date, site_name, site_location_text, customer_org_name = row
    return PilotRequestRead(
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
    query = _request_read_query(pilot_id).order_by(
        ManagedFlightRequest.created_at.desc()
    )
    if status is not None:
        query = query.where(ManagedFlightRequest.status == status)

    rows = (await session.execute(query)).all()
    return [_to_read(row) for row in rows]


async def apply_action(
    session: AsyncSession,
    pilot: CurrentPilot,
    request_id: UUID,
    action: str,
) -> PilotRequestRead:
    """Advance one of the pilot's dispatch requests through the lifecycle.

    Scoped to the pilot (404 when the request isn't theirs — never leak another
    pilot's request id). Guards the state machine: an ``action`` is only valid
    from its required current status, else 409. The status change + an audit
    row (actor_type='pilot', scoped to the request's org so the customer sees
    the pilot's response in their own audit log) commit atomically.
    """
    from_status, to_status = _TRANSITIONS[action]

    # Row-lock the request for the duration of the transaction so two
    # concurrent actions on the SAME request (a pilot double-clicking) can't
    # both pass the status guard: the second SELECT blocks until the first
    # commits, then reads the updated status and correctly 409s. Keeps the
    # 404-vs-409 distinction intact (unlike a bare conditional UPDATE).
    req = (
        await session.execute(
            select(ManagedFlightRequest)
            .where(
                ManagedFlightRequest.id == request_id,
                ManagedFlightRequest.pilot_id == pilot.id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")

    if req.status != from_status:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Cannot {action} a request in status '{req.status}' "
            f"(must be '{from_status}')",
        )

    req.status = to_status
    session.add(
        AuditLog(
            organization_id=req.organization_id,
            user_id=None,
            actor_type="pilot",
            actor_label=pilot.email,
            method="POST",
            path=f"/api/v1/pilot/requests/{request_id}/{action}",
            resource_type="managed-flight-request",
            resource_id=req.id,
            action=action,
            status_code=status.HTTP_200_OK,
            extra={"from": from_status, "to": to_status},
        )
    )
    await session.commit()

    row = (await session.execute(_request_read_query(pilot.id).where(
        ManagedFlightRequest.id == request_id
    ))).one()
    return _to_read(row)
