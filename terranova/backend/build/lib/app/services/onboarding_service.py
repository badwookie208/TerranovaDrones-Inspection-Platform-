"""In-app customer onboarding (customer-onboarding-2026-07-11.md PR 3).

One staff action provisions a new customer end-to-end:
  1. create the customer Organization,
  2. create its primary user as a *pending* row (role=admin, clerk_user_id
     NULL — linked on first verified sign-in by upsert_user_from_clerk),
  3. send a Clerk invitation so they can sign up under restricted mode,
  4. mark the originating lead 'converted' (if one was passed).

Steps 1-2 are the source of truth (tenancy lives in our DB). Step 3 is
best-effort: if Clerk rejects the invite, the org + pending user still exist and
the founder can resend — the response says `invited=False` with the reason.
"""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Lead, Organization, User, UserRole
from app.schemas.onboarding import OnboardCustomerRequest, OnboardCustomerResponse
from app.schemas.organization import OrganizationRead
from app.services.clerk_admin import ClerkInviteError, send_customer_invitation

log = get_logger(__name__)


def _org_to_read(org: Organization) -> OrganizationRead:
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


async def onboard_customer(
    session: AsyncSession,
    payload: OnboardCustomerRequest,
    *,
    settings: Settings,
) -> OnboardCustomerResponse:
    email = str(payload.primary_email).strip().lower()

    # Reject a duplicate slug or an email that already belongs to a user, before
    # writing anything — so a conflict never leaves a half-created customer.
    if (
        await session.execute(
            select(Organization.id).where(Organization.slug == payload.slug)
        )
    ).scalar_one_or_none() is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"slug '{payload.slug}' already in use"
        )
    if (
        await session.execute(select(User.id).where(User.email == email))
    ).scalar_one_or_none() is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"a user with email '{email}' already exists"
        )

    org = Organization(name=payload.org_name, slug=payload.slug)
    session.add(org)
    await session.flush()  # assign org.id without a second round-trip

    user = User(
        organization_id=org.id,
        clerk_user_id=None,  # pending — linked on first verified sign-in
        email=email,
        full_name=payload.primary_name,
        role=UserRole.ADMIN,
        is_platform_staff=False,
    )
    session.add(user)

    if payload.lead_id is not None:
        lead = await session.get(Lead, payload.lead_id)
        if lead is not None:
            lead.status = "converted"
            lead.reviewed_at = datetime.now(UTC)

    await session.commit()
    await session.refresh(org)
    await session.refresh(user)

    invited = False
    invite_error: str | None = None
    try:
        invited = await send_customer_invitation(email, settings)
    except ClerkInviteError as e:
        invite_error = str(e)
        log.warning("onboard_invite_failed", email=email, org_id=str(org.id))

    return OnboardCustomerResponse(
        organization=_org_to_read(org),
        primary_user_id=user.id,
        primary_user_email=user.email,
        invited=invited,
        invite_error=invite_error,
    )
