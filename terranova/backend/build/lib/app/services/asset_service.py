"""Asset CRUD with hierarchy support, scoped via Site → Organization.

Substation hierarchy enforcement (G1.β, 2026-06-24)
---------------------------------------------------
The substation asset hierarchy is `SITE → BAY → equipment`. The
service layer validates new substation assets (create + update of
asset_type / parent_id) against the contract:

  - `BAY` assets MUST have `parent_id = None` (Site is the implicit
    parent; BAYs are top-level under their Site).
  - `SUBSTATION_EQUIPMENT` assets (bushing / ct_pt / breaker /
    disconnect_switch / transformer_radiator / transformer_tank /
    insulator / conductor / arrester) MUST have a `parent_id`
    pointing at a BAY-type asset in the same site.

Legacy `TRANSFORMER` and `SWITCHGEAR` are permissive — they pre-
date the BAY hierarchy and existing rows may not satisfy it.
Solar types (`INVERTER` / `COMBINER` / `STRING` / `MODULE` /
`TRACKER_ROW`) and `OTHER` are unchanged — no hierarchy contract
applies to them at the service layer.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, AssetType, Site
from app.schemas.asset import AssetCreate, AssetRead, AssetUpdate


#: Substation equipment types that must be parented by a BAY.
#: Legacy TRANSFORMER + SWITCHGEAR + the solar types are NOT in
#: this set (they're permissive). BUSHING is in this set even though
#: it predated G1.α, because the G1.α taxonomy explicitly places it
#: under BAY in the new hierarchy; existing rows are grandfathered
#: by virtue of validation only firing on writes.
SUBSTATION_EQUIPMENT_TYPES: frozenset[AssetType] = frozenset({
    AssetType.BUSHING,
    AssetType.CT_PT,
    AssetType.BREAKER,
    AssetType.DISCONNECT_SWITCH,
    AssetType.TRANSFORMER_RADIATOR,
    AssetType.TRANSFORMER_TANK,
    AssetType.INSULATOR,
    AssetType.CONDUCTOR,
    AssetType.ARRESTER,
})


def _asset_type_from_str(v: str) -> AssetType:
    try:
        return AssetType(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid asset_type: {v}",
        ) from e


async def _validate_substation_hierarchy(
    session: AsyncSession,
    site_id: UUID,
    asset_type: AssetType,
    parent_id: UUID | None,
) -> None:
    """Enforce the SITE → BAY → equipment contract.

    Raises 422 with a specific rule citation when the contract fails.
    No-op for solar / legacy / OTHER asset types.
    """
    if asset_type == AssetType.BAY:
        if parent_id is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "BAY assets must be top-level under their Site "
                "(parent_id must be null)",
            )
        return

    if asset_type in SUBSTATION_EQUIPMENT_TYPES:
        if parent_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"{asset_type.value} assets must be parented by a BAY "
                f"asset (parent_id must point at a BAY in the same site)",
            )
        parent = await session.execute(
            select(Asset.asset_type).where(
                Asset.id == parent_id, Asset.site_id == site_id
            )
        )
        parent_type = parent.scalar_one_or_none()
        if parent_type is None:
            # Lookup failed; the same-site parent check below will surface
            # this with a friendlier error. Don't double-report here.
            return
        if parent_type != AssetType.BAY:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"{asset_type.value} assets must be parented by a BAY "
                f"(parent asset_type is {parent_type.value})",
            )


def _to_read(a: Asset) -> AssetRead:
    return AssetRead(
        id=a.id,
        site_id=a.site_id,
        parent_id=a.parent_id,
        external_id=a.external_id,
        asset_type=a.asset_type.value if hasattr(a.asset_type, "value") else a.asset_type,
        name=a.name,
        metadata=a.metadata_json or {},
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


async def _verify_site_in_org(
    session: AsyncSession, org_id: UUID, site_id: UUID
) -> None:
    result = await session.execute(
        select(Site.id).where(Site.id == site_id, Site.organization_id == org_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")


async def list_for_org(
    session: AsyncSession,
    org_ids: set[UUID],
    site_id: UUID | None,
    parent_id: UUID | None,
    asset_type: str | None,
    page: int,
    page_size: int,
) -> tuple[list[AssetRead], int]:
    base = select(Asset).join(Site, Asset.site_id == Site.id).where(
        Site.organization_id.in_(org_ids)
    )
    if site_id is not None:
        base = base.where(Asset.site_id == site_id)
    if parent_id is not None:
        base = base.where(Asset.parent_id == parent_id)
    if asset_type is not None:
        base = base.where(Asset.asset_type == _asset_type_from_str(asset_type))

    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Asset.created_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(a) for a in result.scalars().all()], total


async def get(session: AsyncSession, org_ids: set[UUID], asset_id: UUID) -> AssetRead:
    asset = await _load(session, org_ids, asset_id)
    return _to_read(asset)


async def create(
    session: AsyncSession, org_id: UUID, payload: AssetCreate
) -> AssetRead:
    await _verify_site_in_org(session, org_id, payload.site_id)

    if payload.parent_id is not None:
        parent = await session.execute(
            select(Asset).where(
                Asset.id == payload.parent_id, Asset.site_id == payload.site_id
            )
        )
        if not parent.scalar_one_or_none():
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "parent_id does not belong to the same site",
            )

    asset_type = _asset_type_from_str(payload.asset_type)
    await _validate_substation_hierarchy(
        session, payload.site_id, asset_type, payload.parent_id,
    )

    asset = Asset(
        site_id=payload.site_id,
        parent_id=payload.parent_id,
        external_id=payload.external_id,
        asset_type=asset_type,
        name=payload.name,
        metadata_json=payload.metadata,
    )
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    return _to_read(asset)


async def update(
    session: AsyncSession,
    org_id: UUID,
    asset_id: UUID,
    payload: AssetUpdate,
) -> AssetRead:
    asset = await _load(session, {org_id}, asset_id)
    data = payload.model_dump(exclude_unset=True)
    if "asset_type" in data and data["asset_type"] is not None:
        asset.asset_type = _asset_type_from_str(data.pop("asset_type"))
    elif "asset_type" in data:
        data.pop("asset_type")
    if "metadata" in data:
        asset.metadata_json = data.pop("metadata") or {}
    if "parent_id" in data and data["parent_id"] is not None:
        parent = await session.execute(
            select(Asset).where(
                Asset.id == data["parent_id"], Asset.site_id == asset.site_id
            )
        )
        if not parent.scalar_one_or_none():
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "parent_id does not belong to the same site",
            )

    # Re-validate the substation hierarchy against the post-update
    # asset_type + parent_id. `data.get("parent_id", asset.parent_id)`
    # picks the new value if supplied, otherwise the existing one.
    new_parent_id = (
        data.get("parent_id") if "parent_id" in data else asset.parent_id
    )
    await _validate_substation_hierarchy(
        session, asset.site_id, asset.asset_type, new_parent_id,
    )

    for k, v in data.items():
        setattr(asset, k, v)
    await session.commit()
    await session.refresh(asset)
    return _to_read(asset)


async def delete(session: AsyncSession, org_id: UUID, asset_id: UUID) -> None:
    asset = await _load(session, {org_id}, asset_id)
    await session.delete(asset)
    await session.commit()


async def _load(session: AsyncSession, org_ids: set[UUID], asset_id: UUID) -> Asset:
    result = await session.execute(
        select(Asset)
        .join(Site, Asset.site_id == Site.id)
        .where(Asset.id == asset_id, Site.organization_id.in_(org_ids))
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Asset not found")
    return asset
