"""Create + notify for managed-flight dispatch requests (Move #4 PR α.2).

Org-scoped: the caller must own the inspection (enforced by a Site-join, 404 on
cross-org per the info-theoretic isolation pattern). The targeted pilot must be
platform-active. On success the matched pilot is emailed; the email is
best-effort so a transient SMTP failure never fails the customer's request (the
dispatch row is the source of truth and the founder can follow up).
"""
from __future__ import annotations

import structlog
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.db.models import Inspection, ManagedFlightRequest, Pilot, Site
from app.schemas.managed_flight import (
    ManagedFlightRequestCreate,
    ManagedFlightRequestDetail,
    ManagedFlightRequestRead,
    PilotSummary,
)
from app.services.mailer import EmailPayload, make_mailer_from_settings

logger = structlog.get_logger(__name__)


async def _verify_inspection_in_org(
    session: AsyncSession, *, org_ids, inspection_id
) -> Inspection:
    """404 (not 403) when the inspection isn't in the caller's accessible orgs."""
    insp = (
        await session.execute(
            select(Inspection)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Inspection.id == inspection_id,
                Site.organization_id.in_(org_ids),
            )
        )
    ).scalar_one_or_none()
    if insp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return insp


async def _active_pilot(session: AsyncSession, pilot_id) -> Pilot:
    pilot = (
        await session.execute(
            select(Pilot).where(Pilot.id == pilot_id, Pilot.status == "active")
        )
    ).scalar_one_or_none()
    if pilot is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Pilot not found or not active"
        )
    return pilot


async def _notify_pilot(pilot: Pilot, request: ManagedFlightRequest) -> None:
    """Best-effort: email the matched pilot that they have a new request."""
    payload = EmailPayload(
        to=pilot.email,
        subject="New managed-flight request — TerranovaDrones",
        html_body=(
            f"<p>Hi {pilot.name},</p>"
            f"<p>You have a new inspection flight request "
            f"(reference {request.id}).</p>"
            f"<p>Log in to accept or decline.</p>"
        ),
    )
    try:
        mailer = make_mailer_from_settings()
        await run_in_threadpool(mailer.send, payload)
    except Exception:  # pragma: no cover — email is best-effort, never blocks dispatch
        logger.warning(
            "managed_flight_pilot_email_failed",
            pilot_id=str(pilot.id),
            request_id=str(request.id),
        )


async def request_flight(
    session: AsyncSession,
    org_id,
    user_id,
    inspection_id,
    payload: ManagedFlightRequestCreate,
) -> ManagedFlightRequestRead:
    # Write path — scoped to the caller's own org.
    await _verify_inspection_in_org(
        session, org_ids={org_id}, inspection_id=inspection_id
    )
    pilot = await _active_pilot(session, payload.pilot_id)

    request = ManagedFlightRequest(
        organization_id=org_id,
        inspection_id=inspection_id,
        pilot_id=pilot.id,
        requested_by_user_id=user_id,
        notes=payload.notes,
    )
    session.add(request)
    await session.commit()
    await session.refresh(request)

    await _notify_pilot(pilot, request)
    return ManagedFlightRequestRead.model_validate(request)


async def get_for_inspection(
    session: AsyncSession, org_ids, inspection_id
) -> ManagedFlightRequestDetail | None:
    """The latest managed-flight request on an inspection (with the pilot), or
    None if none exists. Org-subtree-scoped: 404 when the inspection isn't in
    the caller's accessible orgs. Readable by any org member — customer-facing."""
    await _verify_inspection_in_org(
        session, org_ids=org_ids, inspection_id=inspection_id
    )
    row = (
        await session.execute(
            select(ManagedFlightRequest, Pilot)
            .join(Pilot, ManagedFlightRequest.pilot_id == Pilot.id)
            .where(ManagedFlightRequest.inspection_id == inspection_id)
            .order_by(ManagedFlightRequest.created_at.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    request, pilot = row
    return ManagedFlightRequestDetail(
        id=request.id,
        inspection_id=request.inspection_id,
        status=request.status,
        notes=request.notes,
        created_at=request.created_at,
        pilot=PilotSummary(
            id=pilot.id,
            name=pilot.name,
            credential_level=pilot.credential_level,
            certifications=pilot.certifications or [],
            accepts_substation=pilot.accepts_substation,
        ),
    )
