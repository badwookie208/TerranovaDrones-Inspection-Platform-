"""Customer team-management tests (team-management-2026-07-12.md).

Covers the admin self-service surface: invite a teammate into your own org,
change a teammate's role, soft-deactivate/reactivate them (and that an inactive
user is rejected by auth), the last-admin org-lockout guard, and org/role
scoping.
"""
from __future__ import annotations

from sqlalchemy import select

from app.db.models import User


async def _user_by_email(db, email: str) -> User:
    return (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one()


async def test_invite_creates_pending_member_in_own_org(
    client, admin_headers, seeded_org, db
):
    org, _admin, _viewer = seeded_org
    r = await client.post(
        "/api/v1/users/invite",
        headers=admin_headers,
        json={"email": "New.Hire@Customer.dev", "full_name": "New Hire",
              "role": "analyst"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["email"] == "new.hire@customer.dev"  # normalized
    assert body["user"]["role"] == "analyst"
    assert body["user"]["is_active"] is True
    assert body["user"]["organization_id"] == str(org.id)
    # invited is False in tests (no Clerk secret) but not an error.
    assert body["invited"] is False
    assert body["invite_error"] is None

    # Pending: created with a NULL clerk id, in the admin's org.
    created = await _user_by_email(db, "new.hire@customer.dev")
    assert created.clerk_user_id is None
    assert created.organization_id == org.id


async def test_invite_duplicate_email_conflicts(client, admin_headers, seeded_org):
    payload = {"email": "dupe@customer.dev", "role": "viewer"}
    assert (
        await client.post("/api/v1/users/invite", headers=admin_headers, json=payload)
    ).status_code == 201
    assert (
        await client.post("/api/v1/users/invite", headers=admin_headers, json=payload)
    ).status_code == 409


async def test_invite_requires_admin(client, viewer_headers, seeded_org):
    r = await client.post(
        "/api/v1/users/invite",
        headers=viewer_headers,
        json={"email": "x@customer.dev", "role": "viewer"},
    )
    assert r.status_code == 403


async def test_change_role(client, admin_headers, seeded_org, db):
    _org, _admin, viewer = seeded_org
    r = await client.patch(
        f"/api/v1/users/{viewer.id}",
        headers=admin_headers,
        json={"role": "analyst"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "analyst"


async def test_deactivate_blocks_the_user_and_reactivate_restores(
    client, admin_headers, viewer_headers, seeded_org
):
    _org, _admin, viewer = seeded_org
    # Viewer works before.
    assert (
        await client.get("/api/v1/users/me", headers=viewer_headers)
    ).status_code == 200

    deact = await client.patch(
        f"/api/v1/users/{viewer.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Now the viewer's own requests are rejected by auth (403).
    assert (
        await client.get("/api/v1/users/me", headers=viewer_headers)
    ).status_code == 403

    # Reactivate → the viewer works again.
    react = await client.patch(
        f"/api/v1/users/{viewer.id}",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True
    assert (
        await client.get("/api/v1/users/me", headers=viewer_headers)
    ).status_code == 200


async def test_cannot_demote_last_admin(client, admin_headers, seeded_org):
    _org, admin, _viewer = seeded_org
    r = await client.patch(
        f"/api/v1/users/{admin.id}",
        headers=admin_headers,
        json={"role": "viewer"},
    )
    assert r.status_code == 409


async def test_cannot_deactivate_last_admin(client, admin_headers, seeded_org):
    _org, admin, _viewer = seeded_org
    r = await client.patch(
        f"/api/v1/users/{admin.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert r.status_code == 409


async def test_can_demote_admin_when_another_admin_exists(
    client, admin_headers, seeded_org, db
):
    """With a second admin present, demoting one is allowed."""
    _org, admin, _viewer = seeded_org
    # Invite + promote a second admin.
    await client.post(
        "/api/v1/users/invite",
        headers=admin_headers,
        json={"email": "admin2@customer.dev", "role": "admin"},
    )
    r = await client.patch(
        f"/api/v1/users/{admin.id}",
        headers=admin_headers,
        json={"role": "viewer"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "viewer"


async def test_cannot_manage_platform_staff(client, admin_headers, seeded_org, db):
    staff = await _user_by_email(db, "staff@test.dev")
    r = await client.patch(
        f"/api/v1/users/{staff.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert r.status_code == 403


async def test_cannot_manage_another_orgs_user(
    client, admin_headers, seeded_org, seeded_other_org
):
    _other_org, other_admin = seeded_other_org
    r = await client.patch(
        f"/api/v1/users/{other_admin.id}",
        headers=admin_headers,
        json={"role": "viewer"},
    )
    assert r.status_code == 404


async def test_manage_requires_admin(client, viewer_headers, seeded_org):
    _org, _admin, viewer = seeded_org
    r = await client.patch(
        f"/api/v1/users/{viewer.id}",
        headers=viewer_headers,
        json={"role": "analyst"},
    )
    assert r.status_code == 403
