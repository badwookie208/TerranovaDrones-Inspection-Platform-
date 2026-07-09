"""Assign a user to a sub-org node — POST /users/{user_id}/move (PR 4b).

A parent-org admin (or Terranova staff) reassigns a user to another org in
the accessible tree. Both the user's current org and the target must be
accessible; writes are gated to staff/admin.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

from uuid import uuid4


async def _make_sub_org(client, headers, parent_id, slug):
    r = await client.post(
        f"/api/v1/organizations/{parent_id}/sub-orgs",
        headers=headers,
        json={"name": slug.title(), "slug": slug},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_admin_moves_user_into_sub_org(client, seeded_org, admin_headers):
    org, _, viewer = seeded_org
    sub_id = await _make_sub_org(client, admin_headers, org.id, "permian")
    r = await client.post(
        f"/api/v1/users/{viewer.id}/move",
        headers=admin_headers,
        json={"organization_id": sub_id},
    )
    assert r.status_code == 200, r.text
    assert r.json()["organization_id"] == sub_id


async def test_viewer_cannot_move_user(client, seeded_org, admin_headers, viewer_headers):
    org, admin, viewer = seeded_org
    sub_id = await _make_sub_org(client, admin_headers, org.id, "sparta")
    r = await client.post(
        f"/api/v1/users/{admin.id}/move",
        headers=viewer_headers,
        json={"organization_id": sub_id},
    )
    assert r.status_code == 403


async def test_move_to_inaccessible_org_rejected(client, seeded_org, admin_headers):
    _org, _, viewer = seeded_org
    r = await client.post(
        f"/api/v1/users/{viewer.id}/move",
        headers=admin_headers,
        json={"organization_id": str(uuid4())},
    )
    assert r.status_code == 422


async def test_cannot_move_other_tenant_user(
    client, seeded_org, seeded_other_org, admin_headers
):
    org, _, _ = seeded_org
    _other_org, other_user = seeded_other_org
    sub_id = await _make_sub_org(client, admin_headers, org.id, "mockingbird")
    # seeded_org's admin cannot move a user belonging to another tenant.
    r = await client.post(
        f"/api/v1/users/{other_user.id}/move",
        headers=admin_headers,
        json={"organization_id": sub_id},
    )
    assert r.status_code == 404


async def test_staff_moves_user_across_tenants(
    client, seeded_org, seeded_other_org, staff_headers
):
    _org, _, viewer = seeded_org
    other_org, _ = seeded_other_org
    # Staff read/manage all orgs, so a cross-tenant reassignment is allowed.
    r = await client.post(
        f"/api/v1/users/{viewer.id}/move",
        headers=staff_headers,
        json={"organization_id": str(other_org.id)},
    )
    assert r.status_code == 200, r.text
    assert r.json()["organization_id"] == str(other_org.id)
