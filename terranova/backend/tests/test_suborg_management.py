"""Sub-org management — create/list sub-orgs + move a site into one.

PR 4 of the customer-org-hierarchy arc. A parent-org admin (or Terranova
staff) builds the hierarchy under their own org and places sites in it.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

from uuid import uuid4


def _sub_body(slug: str, name: str | None = None) -> dict:
    return {"name": name or slug.title(), "slug": slug}


# ---- create sub-org -------------------------------------------------------


async def test_parent_admin_creates_sub_org(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    r = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs",
        headers=admin_headers,
        json=_sub_body("permian", "Permian"),
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "Permian"
    assert body["parent_org_id"] == str(org.id)


async def test_staff_creates_sub_org_under_any_org(client, seeded_org, staff_headers):
    org, _, _ = seeded_org
    r = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs",
        headers=staff_headers,
        json=_sub_body("sparta", "Sparta"),
    )
    assert r.status_code == 201, r.text


async def test_viewer_cannot_create_sub_org(client, seeded_org, viewer_headers):
    org, _, _ = seeded_org
    r = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs",
        headers=viewer_headers,
        json=_sub_body("nope"),
    )
    assert r.status_code == 403


async def test_admin_cannot_create_under_another_org(
    client, seeded_org, seeded_other_org, admin_headers
):
    other_org, _ = seeded_other_org
    # seeded_org's admin is not staff and not other_org's admin → 403.
    r = await client.post(
        f"/api/v1/organizations/{other_org.id}/sub-orgs",
        headers=admin_headers,
        json=_sub_body("intruder"),
    )
    assert r.status_code == 403


async def test_depth_three_rejected(client, seeded_org, staff_headers):
    org, _, _ = seeded_org
    sub = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs",
        headers=staff_headers,
        json=_sub_body("permian2"),
    )
    sub_id = sub.json()["id"]
    # Nesting under a sub-org would be depth 3 → 409.
    r = await client.post(
        f"/api/v1/organizations/{sub_id}/sub-orgs",
        headers=staff_headers,
        json=_sub_body("too-deep"),
    )
    assert r.status_code == 409


async def test_duplicate_slug_rejected(client, seeded_org, staff_headers):
    org, _, _ = seeded_org
    b = _sub_body("dupe")
    r1 = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs", headers=staff_headers, json=b
    )
    assert r1.status_code == 201
    r2 = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs", headers=staff_headers, json=b
    )
    assert r2.status_code == 409


# ---- list sub-orgs --------------------------------------------------------


async def test_list_sub_orgs(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    for slug in ("a-unit", "b-unit"):
        await client.post(
            f"/api/v1/organizations/{org.id}/sub-orgs",
            headers=admin_headers,
            json=_sub_body(slug),
        )
    r = await client.get(
        f"/api/v1/organizations/{org.id}/sub-orgs", headers=admin_headers
    )
    assert r.status_code == 200
    slugs = {o["slug"] for o in r.json()}
    assert {"a-unit", "b-unit"} <= slugs


async def test_cannot_list_sub_orgs_of_inaccessible_org(
    client, seeded_org, seeded_other_org, admin_headers
):
    other_org, _ = seeded_other_org
    r = await client.get(
        f"/api/v1/organizations/{other_org.id}/sub-orgs", headers=admin_headers
    )
    assert r.status_code == 404


# ---- move a site into a sub-org ------------------------------------------


async def test_admin_moves_site_into_sub_org(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    sub = await client.post(
        f"/api/v1/organizations/{org.id}/sub-orgs",
        headers=admin_headers,
        json=_sub_body("moving-unit"),
    )
    sub_id = sub.json()["id"]
    site = await client.post(
        "/api/v1/sites", headers=admin_headers,
        json={"name": "Movable", "vertical": "solar"},
    )
    site_id = site.json()["id"]

    r = await client.post(
        f"/api/v1/sites/{site_id}/move",
        headers=admin_headers,
        json={"organization_id": sub_id},
    )
    assert r.status_code == 200, r.text
    assert r.json()["organization_id"] == sub_id
    # Still visible to the parent admin (subtree read), now under the sub-org.
    got = await client.get(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert got.json()["organization_id"] == sub_id


async def test_move_to_inaccessible_org_rejected(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    site = await client.post(
        "/api/v1/sites", headers=admin_headers,
        json={"name": "Stuck", "vertical": "solar"},
    )
    site_id = site.json()["id"]
    r = await client.post(
        f"/api/v1/sites/{site_id}/move",
        headers=admin_headers,
        json={"organization_id": str(uuid4())},
    )
    assert r.status_code == 422


async def test_viewer_cannot_move_site(client, seeded_org, admin_headers, viewer_headers):
    org, _, _ = seeded_org
    site = await client.post(
        "/api/v1/sites", headers=admin_headers,
        json={"name": "Locked", "vertical": "solar"},
    )
    site_id = site.json()["id"]
    r = await client.post(
        f"/api/v1/sites/{site_id}/move",
        headers=viewer_headers,
        json={"organization_id": str(org.id)},
    )
    assert r.status_code == 403
