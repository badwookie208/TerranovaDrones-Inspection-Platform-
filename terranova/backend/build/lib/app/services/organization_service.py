"""Organization CRUD.

Organizations are the multi-tenant root. A user can only see their own org
(read/update/delete). Creating a top-level org is a Terranova onboarding action
and is gated to platform staff at the route (`require_staff` on
`POST /organizations`); customer-facing sub-org creation has its own
staff-or-parent-admin gate on `/sub-orgs`.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, Invoice, Organization
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationRead,
    OrganizationUpdate,
    SubOrgCreate,
)
from app.services.org_access import ensure_valid_parent


def _to_read(org: Organization) -> OrganizationRead:
    return OrganizationRead(
        id=org.id,
        slug=org.slug,
        name=org.name,
        logo_url=org.logo_url,
        parent_org_id=org.parent_org_id,
        settings=org.settings or {},
        created_at=org.created_at,
        updated_at=org.updated_at,
    )


async def create_sub_org(
    session: AsyncSession, parent_org_id: UUID, payload: SubOrgCreate
) -> OrganizationRead:
    """Create a sub-org under `parent_org_id`. Enforces depth <= 2 / no
    cycles (ensure_valid_parent: the parent must exist and be top-level)
    and a unique slug. The route layer authorizes the caller."""
    await ensure_valid_parent(session, parent_org_id=parent_org_id, org_id=None)
    dup = (
        await session.execute(
            select(Organization.id).where(Organization.slug == payload.slug)
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"slug '{payload.slug}' already in use"
        )
    org = Organization(
        name=payload.name,
        slug=payload.slug,
        logo_url=payload.logo_url,
        settings=payload.settings,
        parent_org_id=parent_org_id,
    )
    session.add(org)
    await session.commit()
    await session.refresh(org)
    return _to_read(org)


async def list_sub_orgs(
    session: AsyncSession, parent_org_id: UUID
) -> list[OrganizationRead]:
    """Direct sub-orgs of `parent_org_id` (empty for a leaf/standalone org)."""
    rows = await session.execute(
        select(Organization)
        .where(Organization.parent_org_id == parent_org_id)
        .order_by(Organization.name)
    )
    return [_to_read(o) for o in rows.scalars().all()]


async def list_for_user(
    session: AsyncSession, org_id: UUID, page: int, page_size: int
) -> tuple[list[OrganizationRead], int]:
    # Multi-tenant: a user lists exactly one org (their own).
    base = select(Organization).where(Organization.id == org_id)
    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.offset((page - 1) * page_size).limit(page_size)
    )
    return [_to_read(o) for o in result.scalars().all()], total


async def get(session: AsyncSession, org_id: UUID, target_id: UUID) -> OrganizationRead:
    if target_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    result = await session.execute(select(Organization).where(Organization.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return _to_read(org)


async def create(
    session: AsyncSession, payload: OrganizationCreate
) -> OrganizationRead:
    org = Organization(
        name=payload.name,
        slug=payload.slug,
        logo_url=payload.logo_url,
        settings=payload.settings,
    )
    session.add(org)
    await session.commit()
    await session.refresh(org)
    return _to_read(org)


async def update(
    session: AsyncSession,
    org_id: UUID,
    target_id: UUID,
    payload: OrganizationUpdate,
) -> OrganizationRead:
    if target_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    result = await session.execute(select(Organization).where(Organization.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(org, k, v)
    await session.commit()
    await session.refresh(org)
    return _to_read(org)


#: Records that must outlive the tenant they belong to, and the noun to use when
#: refusing. Migration 0031 backs each with ON DELETE RESTRICT — this list only
#: decides how the refusal READS; the database is what makes it true.
_RETAINED: tuple[tuple[type, str, str], ...] = (
    (Invoice, "invoice", "invoices"),
    (AuditLog, "audit entry", "audit entries"),
)


def _count_phrase(n: int, singular: str, plural: str) -> str:
    return f"{n:,} {singular if n == 1 else plural}"


async def delete(session: AsyncSession, org_id: UUID, target_id: UUID) -> None:
    if target_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    result = await session.execute(select(Organization).where(Organization.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")

    # 🔴 THIS DELETE USED TO CASCADE THROUGH THE INVOICES AND THE AUDIT LOG.
    # Seven tables cascade off an organization; five hold operational data that
    # can be re-derived, and two hold the records you specifically need after a
    # tenant is gone — the money and the trail of what happened. Worse, the
    # audit entry for THIS request is written after the response with the
    # now-deleted org id, so it violated the FK and was swallowed by the
    # middleware's `except Exception` — the most destructive call in the API
    # left no trace of itself.
    #
    # Migration 0031 makes both RESTRICT. This check exists so the refusal says
    # what is being retained instead of surfacing an IntegrityError.
    blocking: list[str] = []
    for model, singular, plural in _RETAINED:
        n = (
            await session.execute(
                select(func.count())
                .select_from(model)
                .where(model.organization_id == org_id)
            )
        ).scalar_one()
        if n:
            blocking.append(_count_phrase(n, singular, plural))
    if blocking:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Cannot delete {org.name}: "
            + " and ".join(blocking)
            + " must be retained. Financial records and the audit trail outlive "
            "the organization.",
        )

    try:
        await session.delete(org)
        await session.commit()
    except IntegrityError as exc:
        # Anything else still referencing the org — today `feedback_submissions`
        # is NO ACTION, and a sub-org parent is RESTRICT. Without this the
        # caller gets a 500 for what is a refusal, not a fault.
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Cannot delete this organization: other records still reference it.",
        ) from exc
