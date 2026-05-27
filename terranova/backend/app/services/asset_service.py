"""Asset CRUD with hierarchy support, scoped via Site → Organization."""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, AssetType, Site
from app.schemas.asset import AssetCreate, AssetRead, AssetUpdate


def _asset_type_from_str(v: str) -> AssetType:
    try:
        return AssetType(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid asset_type: {v}",
        ) from e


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
    org_id: UUID,
    site_id: UUID | None,
    parent_id: UUID | None,
    asset_type: str | None,
    page: int,
    page_size: int,
) -> tuple[list[AssetRead], int]:
    base = select(Asset).join(Site, Asset.site_id == Site.id).where(
        Site.organization_id == org_id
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


async def get(session: AsyncSession, org_id: UUID, asset_id: UUID) -> AssetRead:
    asset = await _load(session, org_id, asset_id)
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

    asset = Asset(
        site_id=payload.site_id,
        parent_id=payload.parent_id,
        external_id=payload.external_id,
        asset_type=_asset_type_from_str(payload.asset_type),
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
    asset = await _load(session, org_id, asset_id)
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
    for k, v in data.items():
        setattr(asset, k, v)
    await session.commit()
    await session.refresh(asset)
    return _to_read(asset)


async def delete(session: AsyncSession, org_id: UUID, asset_id: UUID) -> None:
    asset = await _load(session, org_id, asset_id)
    await session.delete(asset)
    await session.commit()


async def _load(session: AsyncSession, org_id: UUID, asset_id: UUID) -> Asset:
    result = await session.execute(
        select(Asset)
        .join(Site, Asset.site_id == Site.id)
        .where(Asset.id == asset_id, Site.organization_id == org_id)
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Asset not found")
    return asset
