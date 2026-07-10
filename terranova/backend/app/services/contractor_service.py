"""Contractor (EPC) CRUD, scoped to Organization.

Org-owned reference data — the EPC/installer that built a site, addressee of the
post-commissioning punch-list. Mirrors site_service's org-scoped CRUD shape.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Contractor
from app.schemas.contractor import (
    ContractorCreate, ContractorRead, ContractorUpdate,
)


def _to_read(c: Contractor) -> ContractorRead:
    return ContractorRead.model_validate(c)


async def list_for_org(
    session: AsyncSession, org_ids: set[UUID], page: int, page_size: int,
) -> tuple[list[ContractorRead], int]:
    base = select(Contractor).where(Contractor.organization_id.in_(org_ids))
    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Contractor.name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(c) for c in result.scalars().all()], total


async def get(
    session: AsyncSession, org_ids: set[UUID], contractor_id: UUID
) -> ContractorRead:
    return _to_read(await _load(session, org_ids, contractor_id))


async def create(
    session: AsyncSession, org_id: UUID, payload: ContractorCreate
) -> ContractorRead:
    contractor = Contractor(
        organization_id=org_id, **payload.model_dump(),
    )
    session.add(contractor)
    await session.commit()
    await session.refresh(contractor)
    return _to_read(contractor)


async def update(
    session: AsyncSession,
    org_id: UUID,
    contractor_id: UUID,
    payload: ContractorUpdate,
) -> ContractorRead:
    contractor = await _load(session, {org_id}, contractor_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(contractor, k, v)
    await session.commit()
    await session.refresh(contractor)
    return _to_read(contractor)


async def delete(
    session: AsyncSession, org_id: UUID, contractor_id: UUID
) -> None:
    contractor = await _load(session, {org_id}, contractor_id)
    await session.delete(contractor)
    await session.commit()


async def _load(
    session: AsyncSession, org_ids: set[UUID], contractor_id: UUID
) -> Contractor:
    result = await session.execute(
        select(Contractor).where(
            Contractor.id == contractor_id,
            Contractor.organization_id.in_(org_ids),
        )
    )
    contractor = result.scalar_one_or_none()
    if contractor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contractor not found")
    return contractor
