"""Handle Clerk webhook events: user / organization / membership.

Signature verification uses svix (Clerk's webhook delivery is svix under the
hood). When `CLERK_WEBHOOK_SIGNING_SECRET` is blank, signature checks are
skipped and a warning is logged — acceptable in dev, never in prod.

Provisioning model (Terranova is a proprietary managed service — access is
granted explicitly, never by the mere existence of a Clerk account):
  - `user.created` / `user.updated` only LINK or UPDATE a pre-existing `User`
    row (`upsert_user_from_clerk`). An unrecognized identity is a logged no-op.
    They never create org access — that would let anyone who self-registers in
    Clerk land inside an existing customer's org (the old, removed behavior:
    "attach the new user to the first Organization row").
  - The legitimate way a `User` row is born is `organizationMembership.created`
    (`upsert_membership_from_clerk`), which carries the real org from Clerk, or
    an admin/seed action.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Organization, User, UserRole


# Map Clerk membership role strings → our UserRole. Conservative default
# (VIEWER) for anything unexpected so the principle of least privilege holds.
_CLERK_ROLE_TO_LOCAL: dict[str, UserRole] = {
    "admin": UserRole.ADMIN,
    "org:admin": UserRole.ADMIN,
    "basic_member": UserRole.ANALYST,
    "org:member": UserRole.ANALYST,
    "member": UserRole.ANALYST,
}


def _clerk_role_to_local(role: str | None) -> UserRole:
    if role and role in _CLERK_ROLE_TO_LOCAL:
        return _CLERK_ROLE_TO_LOCAL[role]
    return UserRole.VIEWER

log = get_logger(__name__)


class WebhookSignatureError(Exception):
    """Raised when svix signature verification fails."""


def verify_signature(headers: dict[str, str], body: bytes) -> None:
    """Verify a Clerk webhook signature via svix. Raises on mismatch.

    A blank ``CLERK_WEBHOOK_SIGNING_SECRET`` is handled BY ENVIRONMENT:
      - **prod / staging: hard-raise** ``WebhookSignatureError`` (→ 401). Processing
        a webhook unverified in a real deployment is an unauthenticated org /
        membership write path. The Settings boot guard (#439) should already stop a
        blank secret from booting prod/staging at all; this is **defense in depth**
        so the function is safe regardless of *how* it is reached, not only because
        boot was gated.
      - **local / dev / test: skip with a warning** — the convenience the test suite
        and docker-compose rely on (they run with a blank secret by design).
    """
    settings = get_settings()
    secret = settings.clerk_webhook_signing_secret
    if not secret:
        if settings.env in ("prod", "staging"):
            log.error("clerk_webhook_signature_no_secret_in_prod", env=settings.env)
            raise WebhookSignatureError(
                "CLERK_WEBHOOK_SIGNING_SECRET is not set; refusing to process a "
                "Clerk webhook unverified in a production environment"
            )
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


def _primary_email_address(user_data: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary `email_addresses[]` entry (the full object), or None.

    Clerk user.* payloads carry `email_addresses: [{id, email_address,
    verification: {status}}, ...]` + `primary_email_address_id`.
    """
    primary_id = user_data.get("primary_email_address_id")
    addrs = user_data.get("email_addresses") or []
    if primary_id:
        for a in addrs:
            if a.get("id") == primary_id:
                return a
    if addrs:
        return addrs[0]
    return None


def _extract_primary_email(user_data: dict[str, Any]) -> str | None:
    addr = _primary_email_address(user_data)
    return addr.get("email_address") if addr else None


def _primary_email_is_verified(user_data: dict[str, Any]) -> bool:
    """True only if Clerk reports the primary email as `verification.status ==
    "verified"`.

    Gates the email-fallback adoption below: rebinding a pre-provisioned row
    (which may be ADMIN / platform-staff) to an incoming Clerk account on an
    email match is safe only because the attacker can't complete Clerk sign-up
    for an address they don't control. Don't take that on faith — if a flow
    ever surfaces an unverified primary email (Backend-API-created users, admin
    invites, a future social/username sign-up), an unverified match must NOT
    adopt an existing row, or it becomes account takeover.
    """
    addr = _primary_email_address(user_data)
    if not addr:
        return False
    return (addr.get("verification") or {}).get("status") == "verified"


def _extract_full_name(user_data: dict[str, Any]) -> str | None:
    first = user_data.get("first_name") or ""
    last = user_data.get("last_name") or ""
    name = f"{first} {last}".strip()
    return name or None


async def upsert_user_from_clerk(
    session: AsyncSession, user_data: dict[str, Any]
) -> User | None:
    """Apply a Clerk ``user.created`` / ``user.updated`` payload to our DB.

    **Only ever links or updates a pre-existing ``User`` row — never creates
    one.** Terranova is a proprietary managed service: a customer's access is
    provisioned explicitly (an ``organizationMembership.created`` event, which
    carries the real org from Clerk — see :func:`upsert_membership_from_clerk` —
    or an admin/seed action), never by the mere existence of a Clerk account.

    This is what closes the self-provisioning hole: previously a fresh
    ``user.created`` was attached to the *oldest* Organization as VIEWER, so
    anyone who self-registered via Clerk landed inside an existing customer's
    org with read access. Now an unrecognized identity is a logged no-op, and
    ``get_current_user`` 401s ("User not provisioned") until Terranova grants
    access. Idempotent.
    """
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

    # Find by clerk_user_id first (canonical) — falls back to email match so a
    # cross-Clerk-environment re-signup (e.g. a seeded row already exists with
    # the same email but a different clerk_user_id) adopts the existing row
    # instead of failing the users.email unique constraint.
    result = await session.execute(
        select(User).where(User.clerk_user_id == clerk_user_id)
    )
    existing = result.scalar_one_or_none()
    if existing is None:
        # Email fallback: adopt a pre-provisioned row (rebinding its
        # clerk_user_id). Only when Clerk reports the primary email verified —
        # otherwise an unverified match could hijack a seeded ADMIN/staff row.
        if not _primary_email_is_verified(user_data):
            log.info(
                "clerk_webhook_user_unverified_email_no_adopt",
                clerk_user_id=clerk_user_id,
            )
        else:
            result = await session.execute(
                select(User).where(User.email == email)
            )
            existing = result.scalar_one_or_none()
            if existing is not None:
                existing.clerk_user_id = clerk_user_id

    if existing is None:
        # No provisioned row for this identity — do NOT create one. A Clerk
        # account with no Terranova-granted access stays access-less.
        log.info(
            "clerk_webhook_user_unprovisioned_noop",
            clerk_user_id=clerk_user_id,
        )
        return None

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


# ---------- Organization events ----------


async def upsert_organization_from_clerk(
    session: AsyncSession, org_data: dict[str, Any]
) -> Organization | None:
    """Apply a Clerk `organization.created` / `organization.updated` payload.

    Matches our Organization by `slug` (Clerk gives us a slug; the customer
    is expected to keep them in sync at onboarding time). Creates if missing,
    updates name/logo if present.
    """
    slug = org_data.get("slug")
    name = org_data.get("name") or slug
    if not slug:
        log.warning("clerk_webhook_org_payload_missing_slug")
        return None

    result = await session.execute(
        select(Organization).where(Organization.slug == slug)
    )
    existing = result.scalar_one_or_none()

    if existing:
        if name:
            existing.name = name
        logo = org_data.get("logo_url") or org_data.get("image_url")
        if logo:
            existing.logo_url = logo
        await session.commit()
        await session.refresh(existing)
        log.info(
            "clerk_webhook_org_updated",
            slug=slug,
            org_id=str(existing.id),
        )
        return existing

    org = Organization(
        slug=slug,
        name=name or slug,
        logo_url=org_data.get("logo_url") or org_data.get("image_url"),
    )
    session.add(org)
    await session.commit()
    await session.refresh(org)
    log.info("clerk_webhook_org_created", slug=slug, org_id=str(org.id))
    return org


async def delete_organization_from_clerk(
    session: AsyncSession, org_data: dict[str, Any]
) -> bool:
    """Delete our Organization row by slug. Cascades to users + sites + …
    via the FK relationships."""
    slug = org_data.get("slug")
    if not slug:
        return False
    result = await session.execute(
        select(Organization).where(Organization.slug == slug)
    )
    org = result.scalar_one_or_none()
    if not org:
        return False
    await session.delete(org)
    await session.commit()
    log.info("clerk_webhook_org_deleted", slug=slug)
    return True


# ---------- Membership events ----------


async def upsert_membership_from_clerk(
    session: AsyncSession, membership_data: dict[str, Any]
) -> User | None:
    """Apply `organizationMembership.created` / `organizationMembership.updated`.

    Payload shape (Clerk):
      data.organization.slug, data.organization.id
      data.public_user_data.user_id (the clerk_user_id)
      data.public_user_data.identifier (typically the email)
      data.public_user_data.first_name / last_name
      data.role
    """
    org_data = (membership_data or {}).get("organization") or {}
    pud = (membership_data or {}).get("public_user_data") or {}
    role = (membership_data or {}).get("role")

    clerk_user_id = pud.get("user_id")
    if not clerk_user_id:
        log.warning("clerk_webhook_membership_missing_user_id")
        return None

    org = None
    slug = org_data.get("slug")
    if slug:
        org = (
            await session.execute(
                select(Organization).where(Organization.slug == slug)
            )
        ).scalar_one_or_none()
    if org is None:
        # The membership event fired before the corresponding organization.created
        # — or the slug was renamed. Create-on-the-fly with the slug Clerk gave us.
        if slug:
            log.warning(
                "clerk_webhook_membership_org_missing_creating",
                slug=slug,
            )
            org = await upsert_organization_from_clerk(session, org_data)
        if org is None:
            log.warning("clerk_webhook_membership_cannot_resolve_org")
            return None

    email = pud.get("identifier")
    full_name_parts = [pud.get("first_name") or "", pud.get("last_name") or ""]
    full_name = " ".join(p for p in full_name_parts if p).strip() or None

    local_role = _clerk_role_to_local(role)

    # Find by clerk_user_id first (canonical) — falls back to email match for
    # accounts that existed before the webhook was wired up.
    result = await session.execute(
        select(User).where(User.clerk_user_id == clerk_user_id)
    )
    user = result.scalar_one_or_none()
    if user is None and email:
        result = await session.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user is not None:
            user.clerk_user_id = clerk_user_id

    if user:
        user.organization_id = org.id
        user.role = local_role
        if email:
            user.email = email
        if full_name:
            user.full_name = full_name
        await session.commit()
        await session.refresh(user)
        log.info(
            "clerk_webhook_membership_updated",
            user_id=str(user.id),
            org_id=str(org.id),
            role=local_role.value,
        )
        return user

    if not email:
        log.warning(
            "clerk_webhook_membership_no_email_cannot_create",
            clerk_user_id=clerk_user_id,
        )
        return None

    user = User(
        organization_id=org.id,
        clerk_user_id=clerk_user_id,
        email=email,
        full_name=full_name,
        role=local_role,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    log.info(
        "clerk_webhook_membership_user_created",
        user_id=str(user.id),
        org_id=str(org.id),
        role=local_role.value,
    )
    return user


async def remove_membership_from_clerk(
    session: AsyncSession, membership_data: dict[str, Any]
) -> bool:
    """Apply `organizationMembership.deleted`.

    Conservatively deletes the User row — they no longer belong to this org
    in Clerk, and our schema doesn't allow a user without an org. If you
    eventually support users spanning multiple orgs, change this to remove
    just the membership.
    """
    pud = (membership_data or {}).get("public_user_data") or {}
    clerk_user_id = pud.get("user_id")
    if not clerk_user_id:
        return False
    return await delete_user_from_clerk(session, {"id": clerk_user_id})
