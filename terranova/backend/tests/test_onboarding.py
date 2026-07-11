"""In-app customer onboarding — staff creates org + pending user + invite.

customer-onboarding-2026-07-11.md PR 3.
"""
from __future__ import annotations

from sqlalchemy import select

from app.db.models import Lead, Organization, User, UserRole
from app.services import onboarding_service

_PAYLOAD = {
    "org_name": "Permian Solar Co",
    "slug": "permian-solar",
    "primary_email": "asset.mgr@permian-solar.com",
    "primary_name": "Dana Ops",
}


async def test_onboard_creates_org_and_pending_user(client, seeded_org, staff_headers, db):
    r = await client.post(
        "/api/v1/onboarding/customer", json=_PAYLOAD, headers=staff_headers
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["organization"]["slug"] == "permian-solar"
    assert body["primary_user_email"] == "asset.mgr@permian-solar.com"
    # No Clerk secret in the test env → invitation skipped, not failed.
    assert body["invited"] is False
    assert body["invite_error"] is None

    org = (
        await db.execute(select(Organization).where(Organization.slug == "permian-solar"))
    ).scalar_one()
    user = (
        await db.execute(select(User).where(User.email == "asset.mgr@permian-solar.com"))
    ).scalar_one()
    assert user.organization_id == org.id
    assert user.role == UserRole.ADMIN
    assert user.is_platform_staff is False
    # Pending: no Clerk identity yet — linked on first verified sign-in.
    assert user.clerk_user_id is None
    assert user.full_name == "Dana Ops"


async def test_onboard_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers
):
    assert (
        await client.post("/api/v1/onboarding/customer", json=_PAYLOAD)
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/onboarding/customer", json=_PAYLOAD, headers=viewer_headers
        )
    ).status_code == 403
    # A customer-org admin must not mint new tenants.
    assert (
        await client.post(
            "/api/v1/onboarding/customer", json=_PAYLOAD, headers=admin_headers
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/onboarding/customer", json=_PAYLOAD, headers=staff_headers
        )
    ).status_code == 201


async def test_onboard_duplicate_slug_409(client, seeded_org, staff_headers, db):
    db.add(Organization(name="Existing", slug="permian-solar"))
    await db.commit()
    r = await client.post(
        "/api/v1/onboarding/customer", json=_PAYLOAD, headers=staff_headers
    )
    assert r.status_code == 409
    # No orphan user created for the rejected onboard.
    assert (
        await db.execute(select(User).where(User.email == _PAYLOAD["primary_email"]))
    ).scalar_one_or_none() is None


async def test_onboard_duplicate_email_409(client, staff_headers, seeded_org, db):
    # seeded_org already has users; reuse one of their emails.
    existing = (await db.execute(select(User))).scalars().first()
    payload = {**_PAYLOAD, "primary_email": existing.email}
    r = await client.post(
        "/api/v1/onboarding/customer", json=payload, headers=staff_headers
    )
    assert r.status_code == 409
    # The org must NOT have been created (conflict checked before any write).
    assert (
        await db.execute(select(Organization).where(Organization.slug == "permian-solar"))
    ).scalar_one_or_none() is None


async def test_onboard_marks_lead_converted(client, seeded_org, staff_headers, db):
    lead = Lead(
        name="Dana",
        email="dana@permian-solar.com",
        vertical="solar",
        location="Midland, TX",
        description="4 sites",
        status="qualified",
    )
    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    payload = {**_PAYLOAD, "lead_id": lead.id}
    r = await client.post(
        "/api/v1/onboarding/customer", json=payload, headers=staff_headers
    )
    assert r.status_code == 201
    await db.refresh(lead)
    assert lead.status == "converted"


async def test_onboard_invited_true_when_clerk_configured(
    client, seeded_org, staff_headers, monkeypatch
):
    async def _ok(email, settings, *, redirect_url=None):
        return True

    monkeypatch.setattr(onboarding_service, "send_customer_invitation", _ok)
    r = await client.post(
        "/api/v1/onboarding/customer", json=_PAYLOAD, headers=staff_headers
    )
    assert r.status_code == 201
    assert r.json()["invited"] is True


async def test_onboard_invite_failure_still_creates_but_flags(
    client, seeded_org, staff_headers, db, monkeypatch
):
    from app.services.clerk_admin import ClerkInviteError

    async def _boom(email, settings, *, redirect_url=None):
        raise ClerkInviteError("duplicate_record")

    monkeypatch.setattr(onboarding_service, "send_customer_invitation", _boom)
    r = await client.post(
        "/api/v1/onboarding/customer", json=_PAYLOAD, headers=staff_headers
    )
    assert r.status_code == 201
    body = r.json()
    assert body["invited"] is False
    assert body["invite_error"] == "duplicate_record"
    # Org + pending user still exist — the founder can resend the invite.
    assert (
        await db.execute(select(User).where(User.email == _PAYLOAD["primary_email"]))
    ).scalar_one() is not None


async def test_pending_user_links_on_verified_signin(client, seeded_org, staff_headers, db):
    """End-to-end: onboard seeds a pending user (clerk_user_id NULL); when they
    accept the invite and sign in, the user.created webhook links their Clerk id
    by verified-email match (the #343 behavior)."""
    await client.post(
        "/api/v1/onboarding/customer", json=_PAYLOAD, headers=staff_headers
    )
    # Simulate Clerk firing user.created for the invited email (verified).
    import json

    r = await client.post(
        "/api/v1/clerk/webhook",
        content=json.dumps(
            {
                "type": "user.created",
                "data": {
                    "id": "user_clerk_permian_admin",
                    "primary_email_address_id": "idn_1",
                    "email_addresses": [
                        {
                            "id": "idn_1",
                            "email_address": _PAYLOAD["primary_email"],
                            "verification": {"status": "verified"},
                        }
                    ],
                    "first_name": "Dana",
                    "last_name": "Ops",
                },
            }
        ),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 200
    user = (
        await db.execute(select(User).where(User.email == _PAYLOAD["primary_email"]))
    ).scalar_one()
    assert user.clerk_user_id == "user_clerk_permian_admin"
