"""Inspection CRUD, scoped via Site → Organization."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Defect, Inspection, InspectionStatus, InspectionType, Report, Site,
)
from app.schemas.inspection import (
    InspectionCreate, InspectionRead, InspectionResolveRequest, InspectionUpdate,
)


def _status_from_str(v: str) -> InspectionStatus:
    try:
        return InspectionStatus(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid inspection status: {v}",
        ) from e


def _inspection_type_from_str(v: str) -> str:
    """Validate the inspection type and return its canonical string value
    (the column is VARCHAR). Mirrors _status_from_str."""
    try:
        return InspectionType(v).value
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid inspection type: {v}",
        ) from e


def _to_read(insp: Inspection) -> InspectionRead:
    return InspectionRead(
        id=insp.id,
        site_id=insp.site_id,
        inspection_date=insp.inspection_date,
        status=insp.status.value if hasattr(insp.status, "value") else insp.status,
        inspection_type=insp.inspection_type,
        pilot_name=insp.pilot_name,
        drone_model=insp.drone_model,
        thermal_sensor=insp.thermal_sensor,
        rgb_sensor=insp.rgb_sensor,
        flight_altitude_m=insp.flight_altitude_m,
        gsd_cm=insp.gsd_cm,
        ambient_temp_c=insp.ambient_temp_c,
        irradiance_w_m2=insp.irradiance_w_m2,
        wind_speed_ms=insp.wind_speed_ms,
        sky_conditions=insp.sky_conditions,
        capture_start=insp.capture_start,
        capture_end=insp.capture_end,
        orthomosaic_thermal_url=insp.orthomosaic_thermal_url,
        orthomosaic_rgb_url=insp.orthomosaic_rgb_url,
        raw_imagery_url=insp.raw_imagery_url,
        processing_log=insp.processing_log or {},
        created_at=insp.created_at,
        updated_at=insp.updated_at,
    )


async def _verify_site_in_org(
    session: AsyncSession, org_id: UUID, site_id: UUID
) -> None:
    result = await session.execute(
        select(Site.id).where(Site.id == site_id, Site.organization_id == org_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")


async def resolve_org_for_site(session: AsyncSession, site_id: UUID) -> UUID:
    """The `organization_id` that owns `site_id`.

    Parallel to `defect_service.resolve_org_for_inspection` (ADR-0033
    PR-4a): `POST /inspections/resolve` is called by the edge either as a
    role-gated human (org comes from the caller's own token, verified
    against the site via `_verify_site_in_org`) OR as a service-token
    caller with no user row (`app.middleware.auth.require_role_or_service`
    returns `None`). In the latter case there is no `inspection_id` yet —
    that's the whole point of this endpoint — so unlike the PR-4a routes
    the org can't be derived from an inspection; it's derived from the
    *target site* instead. 404s exactly like `_verify_site_in_org` when
    the id doesn't resolve, so a service caller pointed at a bad site_id
    gets the same "not found" a human would.
    """
    result = await session.execute(
        select(Site.organization_id).where(Site.id == site_id)
    )
    org_id = result.scalar_one_or_none()
    if org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")
    return org_id


async def list_for_org(
    session: AsyncSession,
    org_ids: set[UUID],
    site_id: UUID | None,
    status_filter: str | None,
    page: int,
    page_size: int,
    visible_sites: set[UUID] | None = None,
) -> tuple[list[InspectionRead], int]:
    base = select(Inspection).join(Site, Inspection.site_id == Site.id).where(
        Site.organization_id.in_(org_ids)
    )
    if visible_sites is not None:
        base = base.where(Inspection.site_id.in_(visible_sites))
    if site_id is not None:
        base = base.where(Inspection.site_id == site_id)
    if status_filter is not None:
        base = base.where(Inspection.status == _status_from_str(status_filter))

    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            base.order_by(Inspection.inspection_date.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    # Per-inspection defect + report counts (one round-trip each, batched
    # via IN). Cheap compared to N+1 per row.
    ids = [r.id for r in rows]
    defect_counts: dict[UUID, int] = {}
    critical_counts: dict[UUID, int] = {}
    report_counts: dict[UUID, int] = {}
    if ids:
        for row in (
            await session.execute(
                select(Defect.inspection_id, func.count(Defect.id))
                .where(
                    Defect.inspection_id.in_(ids),
                    # Customer-visibility gate (PR 5): per-inspection defect
                    # counts exclude staff-hidden defects.
                    Defect.visible_to_customer.is_(True),
                )
                .group_by(Defect.inspection_id)
            )
        ).all():
            defect_counts[row[0]] = int(row[1])
        for row in (
            await session.execute(
                select(Defect.inspection_id, func.count(Defect.id))
                .where(
                    Defect.inspection_id.in_(ids),
                    Defect.severity >= 4,
                    Defect.visible_to_customer.is_(True),
                )
                .group_by(Defect.inspection_id)
            )
        ).all():
            critical_counts[row[0]] = int(row[1])
        for row in (
            await session.execute(
                select(Report.inspection_id, func.count(Report.id))
                .where(Report.inspection_id.in_(ids))
                .group_by(Report.inspection_id)
            )
        ).all():
            report_counts[row[0]] = int(row[1])

    items: list[InspectionRead] = []
    for r in rows:
        out = _to_read(r)
        out.defect_count = defect_counts.get(r.id, 0)
        out.critical_defect_count = critical_counts.get(r.id, 0)
        out.report_count = report_counts.get(r.id, 0)
        items.append(out)
    return items, total


async def get(
    session: AsyncSession, org_ids: set[UUID], inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
) -> InspectionRead:
    insp = await _load(session, org_ids, inspection_id)
    if visible_sites is not None and insp.site_id not in visible_sites:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return _to_read(insp)


async def create(
    session: AsyncSession, org_id: UUID, payload: InspectionCreate
) -> InspectionRead:
    await _verify_site_in_org(session, org_id, payload.site_id)
    data = payload.model_dump(exclude_unset=True)
    site_id = data.pop("site_id")
    status_val = _status_from_str(data.pop("status", "draft"))
    type_val = _inspection_type_from_str(data.pop("inspection_type", "routine"))
    insp = Inspection(
        site_id=site_id, status=status_val, inspection_type=type_val, **data
    )
    session.add(insp)
    await session.commit()
    await session.refresh(insp)
    return _to_read(insp)


async def resolve_or_create(
    session: AsyncSession, org_id: UUID, payload: InspectionResolveRequest
) -> tuple[InspectionRead, bool]:
    """Idempotent create-or-get keyed on `(site_id, external_ref)`
    (ADR-0033 PR-4b) — the edge->cloud handshake that lets `tnv run`
    auto-resolve the cloud `Inspection` id instead of an operator hand-
    populating `site.toml [cloud].inspection_id`.

    Tenant isolation: `org_id` is either the human caller's own org (the
    router verifies the target site belongs to it via `_verify_site_in_org`
    below) or, for a service-token caller, the org the *site itself*
    resolves to (`resolve_org_for_site`) — never a caller-asserted value.
    Either way the created row always lands under the site's real org.

    Race-safe by construction, not by a check-then-insert: this always
    attempts the INSERT first. Two concurrent callers resolving the same
    (site_id, external_ref) will have exactly one INSERT succeed; the
    loser's `IntegrityError` is caught and turned into a plain SELECT of
    the row the winner just created — no TOCTOU window, no duplicate
    inspection, regardless of which caller "wins" the race.

    Returns `(InspectionRead, created)` — `created=True` only for the
    caller whose INSERT actually landed; every other caller (this call or
    a prior one) gets `created=False` with the same row.
    """
    await _verify_site_in_org(session, org_id, payload.site_id)

    insp = Inspection(
        site_id=payload.site_id,
        external_ref=payload.external_ref,
        inspection_date=payload.inspection_date or datetime.now(timezone.utc),
        inspection_type=_inspection_type_from_str(payload.inspection_type),
        pilot_name=payload.pilot_name,
        drone_model=payload.drone_model,
        thermal_sensor=payload.thermal_sensor,
    )
    session.add(insp)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await _load_by_site_and_ref(
            session, payload.site_id, payload.external_ref
        )
        if existing is None:
            # The unique-constraint violation must have come from this
            # exact (site_id, external_ref) — if the row genuinely isn't
            # there, something else is wrong; don't swallow it as a
            # false "resolved" result.
            raise
        return _to_read(existing), False
    await session.refresh(insp)
    return _to_read(insp), True


async def _load_by_site_and_ref(
    session: AsyncSession, site_id: UUID, external_ref: str
) -> Inspection | None:
    result = await session.execute(
        select(Inspection).where(
            Inspection.site_id == site_id, Inspection.external_ref == external_ref
        )
    )
    return result.scalar_one_or_none()


async def update(
    session: AsyncSession,
    org_id: UUID,
    inspection_id: UUID,
    payload: InspectionUpdate,
) -> InspectionRead:
    # Writes stay scoped to the caller's own org (PR 2 policy).
    insp = await _load(session, {org_id}, inspection_id)
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is not None:
        insp.status = _status_from_str(data.pop("status"))
    elif "status" in data:
        data.pop("status")
    if "inspection_type" in data and data["inspection_type"] is not None:
        insp.inspection_type = _inspection_type_from_str(data.pop("inspection_type"))
    elif "inspection_type" in data:
        data.pop("inspection_type")
    for k, v in data.items():
        setattr(insp, k, v)
    await session.commit()
    await session.refresh(insp)
    return _to_read(insp)


async def delete(session: AsyncSession, org_id: UUID, inspection_id: UUID) -> None:
    insp = await _load(session, {org_id}, inspection_id)
    await session.delete(insp)
    await session.commit()


async def _load(
    session: AsyncSession, org_ids: set[UUID], inspection_id: UUID
) -> Inspection:
    result = await session.execute(
        select(Inspection)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id.in_(org_ids))
    )
    insp = result.scalar_one_or_none()
    if not insp:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return insp
