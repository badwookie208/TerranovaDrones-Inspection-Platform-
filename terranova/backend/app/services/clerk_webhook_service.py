"""Handle Clerk webhook events: user.created, user.updated, user.deleted.

Signature verification uses svix (Clerk's webhook delivery is svix under the
hood). When `CLERK_WEBHOOK_SIGNING_SECRET` is blank, signature checks are
skipped and a warning is logged — acceptable in dev, never in prod.

Org assignment is the tricky part. Clerk doesn't ship the customer's
business org with `user.created` by default — that's a separate
`organization.created` / `organizationMembership.created` event. For v1, new
users are attached to the *first* Organization row in the database, with a
loud warning when there's more than one. A real onboarding flow would either:
  - drive the User row from `organizationMembership.created` instead, or
  - parse the user's email domain and map to a known org, or
  - leave the user "unattached" and require an admin to assign them.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Organization, User, UserRole

log = get_logger(__name__)


class WebhookSignatureError(Exception):
    """Raised when svix signature verification fails."""


def verify_signature(headers: dict[str, str], body: bytes) -> None:
    """Verify a Clerk webhook signature via svix. Raises on mismatch.

    Skipped (with a warning log) when CLERK_WEBHOOK_SIGNING_SECRET is blank.
    """
    secret = get_settings().clerk_webhook_signing_secret
    if not secret:
        log.warning("clerk_webhook_signature_skipped_no_secret")
        return
    try:
        from svix.webhooks import Webhook, WebhookVerificationError
    except ImportError as e:
        log.error("svix_not_installed_cannot_verify_webhook")
        raise WebhookSignatureError("svix not installed") from e

    wh = Webhook(secret)
    try:
        # svix takes a dict-like of header names → values.
        wh.verify(body, headers)
    except WebhookVerificationError as e:
        raise WebhookSignatureError(str(e)) from e


def _extract_primary_email(user_data: dict[str, Any]) -> str | None:
    """Clerk user.* payloads have `email_addresses: [...]` + `primary_email_address_id`."""
    primary_id = user_data.get("primary_email_address_id")
    addrs = user_data.get("email_addresses") or []
    if primary_id:
        for a in addrs:
            if a.get("id") == primary_id:
                return a.get("email_address")
    if addrs:
        return addrs[0].get("email_address")
    return None


def _extract_full_name(user_data: dict[str, Any]) -> str | None:
    first = user_data.get("first_name") or ""
    last = user_data.get("last_name") or ""
    name = f"{first} {last}".strip()
    return name or None


async def _resolve_default_org(session: AsyncSession) -> UUID | None:
    """Pick the org to attach a new user to. Logs a warning if ambiguous."""
    result = await session.execute(
        select(Organization.id).order_by(Organization.created_at.asc())
    )
    rows = result.scalars().all()
    if not rows:
        log.warning("clerk_webhook_no_org_skipping_user_create")
        return None
    if len(rows) > 1:
        log.warning(
            "clerk_webhook_multi_org_using_first",
            org_count=len(rows),
            chosen=str(rows[0]),
        )
    return rows[0]


async def upsert_user_from_clerk(
    session: AsyncSession, user_data: dict[str, Any]
) -> User | None:
    """Apply a Clerk user.* payload to our DB. Idempotent."""
    clerk_user_id = user_data.get("id")
    if not clerk_user_id:
        log.warning("clerk_webhook_user_payload_missing_id")
        return None

    email = _extract_primary_email(user_data)
    if not email:
        log.warning(
            "clerk_webhook_user_payload_missing_email",
            clerk_user_id=clerk_user_id,
        )
        return None

    full_name = _extract_full_name(user_data)

    # Find existing by clerk_user_id
    result = await session.execute(
        select(User).where(User.clerk_user_id == clerk_user_id)
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.email = email
        if full_name is not None:
            existing.full_name = full_name
        await session.commit()
        await session.refresh(existing)
        log.info(
            "clerk_webhook_user_updated",
            clerk_user_id=clerk_user_id,
            user_id=str(existing.id),
        )
        return existing

    org_id = await _resolve_default_org(session)
    if org_id is None:
        return None

    user = User(
        organization_id=org_id,
        clerk_user_id=clerk_user_id,
        email=email,
        full_name=full_name,
        role=UserRole.VIEWER,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    log.info(
        "clerk_webhook_user_created",
        clerk_user_id=clerk_user_id,
        user_id=str(user.id),
        organization_id=str(org_id),
    )
    return user


async def delete_user_from_clerk(
    session: AsyncSession, user_data: dict[str, Any]
) -> bool:
    """Delete a User row by clerk_user_id. Returns True if a row was deleted."""
    clerk_user_id = user_data.get("id")
    if not clerk_user_id:
        return False
    result = await session.execute(
        select(User).where(User.clerk_user_id == clerk_user_id)
    )
    user = result.scalar_one_or_none()
    if not user:
        log.info("clerk_webhook_user_delete_noop", clerk_user_id=clerk_user_id)
        return False
    await session.delete(user)
    await session.commit()
    log.info("clerk_webhook_user_deleted", clerk_user_id=clerk_user_id)
    return True
