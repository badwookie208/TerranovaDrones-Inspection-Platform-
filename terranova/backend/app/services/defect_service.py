"""Defect CRUD, scoped via Inspection → Site → Organization."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import Defect, DefectStatus, Inspection, Site
from app.ingestion.storage import ObjectStore
from app.schemas.defect import AssetCrumb, AssetPath, DefectCreate, DefectRead, DefectUpdate
from app.services._geo import geopoint_to_ewkt, wkb_to_geopoint


def _status_from_str(v: str) -> DefectStatus:
    try:
        return DefectStatus(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid defect status: {v}",
        ) from e


def _to_read(d: Defect) -> DefectRead:
    return DefectRead(
        id=d.id,
        inspection_id=d.inspection_id,
        asset_id=d.asset_id,
        defect_type_id=d.defect_type_id,
        severity=d.severity,
        status=d.status.value if hasattr(d.status, "value") else d.status,
        location=wkb_to_geopoint(d.location),
        delta_temp_c=d.delta_temp_c,
        affected_module_count=d.affected_module_count,
        thermal_image_url=d.thermal_image_url,
        rgb_image_url=d.rgb_image_url,
        estimated_power_loss_kw=d.estimated_power_loss_kw,
        estimated_annual_loss_usd=d.estimated_annual_loss_usd,
        confidence=d.confidence,
        recommended_action=d.recommended_action,
        notes=d.notes,
        correlation_notes=d.correlation_notes or [],
        acknowledged_at=d.acknowledged_at,
        acknowledged_by=d.acknowledged_by,
        resolved_at=d.resolved_at,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


async def _verify_inspection_in_org(
    session: AsyncSession, org_id: UUID, inspection_id: UUID
) -> None:
    result = await session.execute(
        select(Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id == org_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")


async def list_for_org(
    session: AsyncSession,
    org_id: UUID,
    site_id: UUID | None,
    inspection_id: UUID | None,
    severity_min: int | None,
    status_filter: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    page: int,
    page_size: int,
) -> tuple[list[DefectRead], int]:
    base = (
        select(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Site.organization_id == org_id)
    )
    if site_id is not None:
        base = base.where(Inspection.site_id == site_id)
    if inspection_id is not None:
        base = base.where(Defect.inspection_id == inspection_id)
    if severity_min is not None:
        base = base.where(Defect.severity >= severity_min)
    if status_filter is not None:
        base = base.where(Defect.status == _status_from_str(status_filter))
    if date_from is not None:
        base = base.where(Defect.created_at >= date_from)
    if date_to is not None:
        base = base.where(Defect.created_at <= date_to)

    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Defect.severity.desc(), Defect.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(d) for d in result.scalars().all()], total


async def get(session: AsyncSession, org_id: UUID, defect_id: UUID) -> DefectRead:
    d = await _load(session, org_id, defect_id)
    return _to_read(d)


async def create(
    session: AsyncSession, org_id: UUID, payload: DefectCreate
) -> DefectRead:
    await _verify_inspection_in_org(session, org_id, payload.inspection_id)

    data = payload.model_dump(exclude_unset=True)
    inspection_id = data.pop("inspection_id")
    status_val = _status_from_str(data.pop("status", "new"))
    location = data.pop("location", None)
    location_ewkt = (
        f"SRID=4326;POINT({location['lng']} {location['lat']})"
        if location is not None
        else None
    )

    defect = Defect(
        inspection_id=inspection_id,
        status=status_val,
        location=location_ewkt,
        **data,
    )
    session.add(defect)
    await session.commit()
    await session.refresh(defect)
    return _to_read(defect)


async def update(
    session: AsyncSession,
    org_id: UUID,
    defect_id: UUID,
    payload: DefectUpdate,
    actor_user_id: UUID,
) -> DefectRead:
    d = await _load(session, org_id, defect_id)
    data = payload.model_dump(exclude_unset=True)

    if "status" in data and data["status"] is not None:
        new_status = _status_from_str(data.pop("status"))
        if (
            new_status == DefectStatus.ACKNOWLEDGED
            and d.status != DefectStatus.ACKNOWLEDGED
        ):
            d.acknowledged_at = datetime.now(timezone.utc)
            d.acknowledged_by = actor_user_id
        if (
            new_status == DefectStatus.RESOLVED
            and d.status != DefectStatus.RESOLVED
        ):
            d.resolved_at = datetime.now(timezone.utc)
        d.status = new_status
    elif "status" in data:
        data.pop("status")

    for k, v in data.items():
        setattr(d, k, v)
    await session.commit()
    await session.refresh(d)
    return _to_read(d)


async def delete(session: AsyncSession, org_id: UUID, defect_id: UUID) -> None:
    d = await _load(session, org_id, defect_id)
    await session.delete(d)
    await session.commit()


_ASSET_PATH_SQL = text(
    """
    WITH RECURSIVE chain AS (
        SELECT a.id, a.parent_id, a.asset_type, a.name, a.external_id, 0 AS depth
        FROM assets a
        WHERE a.id = :leaf_id
        UNION ALL
        SELECT a.id, a.parent_id, a.asset_type, a.name, a.external_id, c.depth + 1
        FROM assets a
        JOIN chain c ON a.id = c.parent_id
    )
    SELECT id, asset_type, name, external_id
    FROM chain
    ORDER BY depth DESC
    """
)


async def get_asset_path(
    session: AsyncSession, org_id: UUID, defect_id: UUID
) -> AssetPath:
    """Walk the parent_id chain from the defect's asset up to the site root."""
    defect = await _load(session, org_id, defect_id)
    if defect.asset_id is None:
        return AssetPath(defect_id=defect.id, crumbs=[])

    rows = (await session.execute(_ASSET_PATH_SQL, {"leaf_id": str(defect.asset_id)})).all()
    crumbs = [
        AssetCrumb(
            id=r.id,
            asset_type=r.asset_type if isinstance(r.asset_type, str) else r.asset_type.value,
            name=r.name,
            external_id=r.external_id,
        )
        for r in rows
    ]
    return AssetPath(defect_id=defect.id, crumbs=crumbs)


async def attach_photo(
    session: AsyncSession,
    *,
    org_id: UUID,
    defect_id: UUID,
    local_path: Path,
    suffix: str,
    uploader_id: UUID,
    store: ObjectStore,
) -> DefectRead:
    """Upload a field-tech photo and append an entry to `correlation_notes`.

    Storage key: sites/{site_id}/inspections/{inspection_id}/defects/{defect_id}/photos/{n}{suffix}
    where {n} is the count of existing field_photo notes + 1.
    """
    defect = await _load(session, org_id, defect_id)

    # Resolve site_id for the path
    site_id = (
        await session.execute(
            select(Site.id)
            .join(Inspection, Inspection.site_id == Site.id)
            .where(Inspection.id == defect.inspection_id)
        )
    ).scalar_one()

    existing_photos = sum(
        1
        for note in (defect.correlation_notes or [])
        if isinstance(note, dict) and note.get("kind") == "field_photo"
    )
    index = existing_photos + 1
    key = (
        f"sites/{site_id}/inspections/{defect.inspection_id}/defects/"
        f"{defect.id}/photos/{index}{suffix}"
    )
    photo_url = store.upload(local_path, key)

    notes = list(defect.correlation_notes or [])
    notes.append(
        {
            "kind": "field_photo",
            "url": photo_url,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "uploaded_by": str(uploader_id),
        }
    )
    defect.correlation_notes = notes
    flag_modified(defect, "correlation_notes")
    await session.commit()
    await session.refresh(defect)
    return _to_read(defect)


async def _load(session: AsyncSession, org_id: UUID, defect_id: UUID) -> Defect:
    result = await session.execute(
        select(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Defect.id == defect_id, Site.organization_id == org_id)
    )
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Defect not found")
    return d
