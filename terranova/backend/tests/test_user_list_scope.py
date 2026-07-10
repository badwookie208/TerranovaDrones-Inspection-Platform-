"""GET /users scope param — own-org (default) vs subtree (PR: subtree-aware
move pickers).

The default preserves the site-technicians picker (own org only). The move
picker passes ``scope=subtree`` so a user already IN a sub-org stays
selectable. The subtree is always bounded by ``accessible_org_ids`` — an
admin never sees another tenant's users.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations


async def _make_sub_org(client, headers, parent_id, slug):
    r = await client.post(
        f"/api/v1/organizations/{parent_id}/sub-orgs",
        headers=headers,
        json={"name": slug.title(), "slug": slug},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _move_user(client, headers, user_id, org_id):
    r = await client.post(
        f"/api/v1/users/{user_id}/move",
        headers=headers,
        json={"organization_id": org_id},
    )
    assert r.status_code == 200, r.text


async def test_default_scope_is_own_org_only(client, seeded_org, admin_headers):
    org, _admin, viewer = seeded_org
    sub_id = await _make_sub_org(client, admin_headers, org.id, "permian")
    await _move_user(client, admin_headers, viewer.id, sub_id)

    # Default (own) scope: the viewer moved into the sub-org drops out.
    r = await client.get("/api/v1/users", headers=admin_headers)
    assert r.status_code == 200, r.text
    ids = {u["id"] for u in r.json()}
    assert str(viewer.id) not in ids
    assert all(u["organization_id"] == str(org.id) for u in r.json())


async def test_subtree_scope_includes_sub_org_users(
    client, seeded_org, admin_headers
):
    org, admin, viewer = seeded_org
    sub_id = await _make_sub_org(client, admin_headers, org.id, "sparta")
    await _move_user(client, admin_headers, viewer.id, sub_id)

    r = await client.get(
        "/api/v1/users", headers=admin_headers, params={"scope": "subtree"}
    )
    assert r.status_code == 200, r.text
    by_id = {u["id"]: u for u in r.json()}
    # Parent-org admin + the relocated viewer are both selectable now.
    assert str(admin.id) in by_id
    assert by_id[str(viewer.id)]["organization_id"] == sub_id


async def test_subtree_scope_does_not_leak_other_tenant(
    client, seeded_org, seeded_other_org, admin_headers
):
    _org, _admin, _viewer = seeded_org
    _other_org, other_user = seeded_other_org
    r = await client.get(
        "/api/v1/users", headers=admin_headers, params={"scope": "subtree"}
    )
    assert r.status_code == 200, r.text
    ids = {u["id"] for u in r.json()}
    assert str(other_user.id) not in ids


async def test_invalid_scope_rejected(client, seeded_org, admin_headers):
    r = await client.get(
        "/api/v1/users", headers=admin_headers, params={"scope": "everything"}
    )
    assert r.status_code == 422
