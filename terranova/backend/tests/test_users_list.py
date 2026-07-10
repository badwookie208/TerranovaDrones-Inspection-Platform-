"""Org user list endpoint (for the site-technicians assignment UI)."""
from __future__ import annotations

from app.db.models import User, UserRole


async def test_list_users_admin(client, admin_headers, seeded_org):
    r = await client.get("/api/v1/users", headers=admin_headers)
    assert r.status_code == 200
    emails = {u["email"] for u in r.json()}
    assert "admin@test.dev" in emails


async def test_list_users_role_filter(client, admin_headers, seeded_org, db):
    org, _, _ = seeded_org
    db.add(User(
        organization_id=org.id, clerk_user_id="uft",
        email="ft@test.dev", full_name="FT", role=UserRole.FIELD_TECH,
    ))
    await db.commit()

    r = await client.get(
        "/api/v1/users", headers=admin_headers, params={"role": "field_tech"}
    )
    assert r.status_code == 200
    body = r.json()
    assert {u["role"] for u in body} == {"field_tech"}
    emails = {u["email"] for u in body}
    assert "ft@test.dev" in emails and "admin@test.dev" not in emails


async def test_list_users_requires_admin(client, viewer_headers, seeded_org):
    r = await client.get("/api/v1/users", headers=viewer_headers)
    assert r.status_code == 403


async def test_list_users_bad_role_422(client, admin_headers, seeded_org):
    r = await client.get(
        "/api/v1/users", headers=admin_headers, params={"role": "nope"}
    )
    assert r.status_code == 422


async def test_users_me_exposes_platform_staff_flag(
    client, seeded_org, admin_headers, staff_headers
):
    """GET /users/me carries is_platform_staff so the frontend can hide
    staff-only surfaces (e.g. the cross-org /admin/quotes nav). PR 9."""
    me_admin = await client.get("/api/v1/users/me", headers=admin_headers)
    assert me_admin.status_code == 200
    assert me_admin.json()["is_platform_staff"] is False

    me_staff = await client.get("/api/v1/users/me", headers=staff_headers)
    assert me_staff.status_code == 200
    assert me_staff.json()["is_platform_staff"] is True
