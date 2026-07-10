"""Org-hierarchy read isolation — parent rolls up sub-orgs; siblings stay blind.

PR 2 of the customer-org-hierarchy arc. Exercises the subtree read scoping
end-to-end through the API (the security-critical guarantee):

    Orsted (parent)
      ├── Permian (sub-org)  — 1 site + inspection + defect + report
      └── Sparta  (sub-org)  — 1 site

- A parent-org user sees BOTH sub-orgs' data (roll-up).
- A sub-org user sees ONLY their own org — never a sibling's (the
  isolation guarantee), never the parent's other children.
- An unrelated tenant still gets 404 (pre-existing guarantee preserved).
- Writes stay own-org: a parent admin cannot PATCH/DELETE a child's site.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

import pytest_asyncio

from app.db.models import Organization, User, UserRole


def _hdr(email: str) -> dict:
    return {"Authorization": f"Bearer dev-{email}"}


async def _admin(db, org_id, email):
    u = User(
        organization_id=org_id,
        clerk_user_id=f"user_{email}",
        email=email,
        full_name=email,
        role=UserRole.ADMIN,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def hierarchy(db, client):
    """Orsted parent + Permian/Sparta sub-orgs, each with an admin. Permian
    gets a site + inspection + defect + report; Sparta gets a site. Returns
    a dict of emails + created resource ids."""
    orsted = Organization(name="Orsted", slug="orsted")
    db.add(orsted)
    await db.flush()
    permian = Organization(name="Permian", slug="permian", parent_org_id=orsted.id)
    sparta = Organization(name="Sparta", slug="sparta", parent_org_id=orsted.id)
    other = Organization(name="Unrelated", slug="unrelated")
    db.add_all([permian, sparta, other])
    await db.flush()
    await _admin(db, orsted.id, "orsted-admin@t.dev")
    await _admin(db, permian.id, "permian-admin@t.dev")
    await _admin(db, sparta.id, "sparta-admin@t.dev")
    await _admin(db, other.id, "other-admin@t.dev")
    await db.commit()

    # Permian admin creates a site + inspection + defect (own-org writes).
    ps = await client.post(
        "/api/v1/sites", headers=_hdr("permian-admin@t.dev"),
        json={"name": "Permian Block A", "vertical": "solar"},
    )
    assert ps.status_code == 201, ps.text
    permian_site = ps.json()["id"]
    pi = await client.post(
        "/api/v1/inspections", headers=_hdr("permian-admin@t.dev"),
        json={"site_id": permian_site, "inspection_date": "2026-07-01T10:00:00Z"},
    )
    assert pi.status_code == 201, pi.text
    permian_insp = pi.json()["id"]

    # Sparta admin creates its own site.
    ss = await client.post(
        "/api/v1/sites", headers=_hdr("sparta-admin@t.dev"),
        json={"name": "Sparta Block B", "vertical": "solar"},
    )
    assert ss.status_code == 201, ss.text
    sparta_site = ss.json()["id"]

    return {
        "permian_site": permian_site,
        "permian_insp": permian_insp,
        "sparta_site": sparta_site,
    }


# ---- Parent rolls up its sub-orgs ----------------------------------------


async def test_parent_lists_all_sub_org_sites(client, hierarchy):
    r = await client.get("/api/v1/sites", headers=_hdr("orsted-admin@t.dev"))
    assert r.status_code == 200
    ids = {s["id"] for s in r.json()["items"]}
    assert hierarchy["permian_site"] in ids
    assert hierarchy["sparta_site"] in ids


async def test_parent_can_get_each_sub_org_site(client, hierarchy):
    for key in ("permian_site", "sparta_site"):
        r = await client.get(
            f"/api/v1/sites/{hierarchy[key]}", headers=_hdr("orsted-admin@t.dev")
        )
        assert r.status_code == 200, f"{key}: {r.text}"


async def test_parent_dashboard_rolls_up_children(client, hierarchy):
    r = await client.get(
        "/api/v1/dashboard/portfolio", headers=_hdr("orsted-admin@t.dev")
    )
    assert r.status_code == 200
    assert r.json()["total_sites"] == 2  # Permian + Sparta


async def test_parent_sees_child_inspection(client, hierarchy):
    r = await client.get(
        f"/api/v1/inspections/{hierarchy['permian_insp']}",
        headers=_hdr("orsted-admin@t.dev"),
    )
    assert r.status_code == 200


# ---- Siblings stay blind to each other (the isolation guarantee) ---------


async def test_sub_org_lists_only_own_sites(client, hierarchy):
    r = await client.get("/api/v1/sites", headers=_hdr("permian-admin@t.dev"))
    assert r.status_code == 200
    ids = {s["id"] for s in r.json()["items"]}
    assert hierarchy["permian_site"] in ids
    assert hierarchy["sparta_site"] not in ids  # sibling excluded


async def test_sub_org_cannot_get_sibling_site(client, hierarchy):
    r = await client.get(
        f"/api/v1/sites/{hierarchy['sparta_site']}",
        headers=_hdr("permian-admin@t.dev"),
    )
    assert r.status_code == 404


async def test_sub_org_dashboard_is_own_only(client, hierarchy):
    r = await client.get(
        "/api/v1/dashboard/portfolio", headers=_hdr("permian-admin@t.dev")
    )
    assert r.status_code == 200
    assert r.json()["total_sites"] == 1  # Permian only


async def test_sub_org_cannot_get_sibling_inspection(client, hierarchy):
    # Sparta admin cannot see Permian's inspection.
    r = await client.get(
        f"/api/v1/inspections/{hierarchy['permian_insp']}",
        headers=_hdr("sparta-admin@t.dev"),
    )
    assert r.status_code == 404


# ---- Unrelated tenant + write scoping ------------------------------------


async def test_unrelated_tenant_still_blocked(client, hierarchy):
    r = await client.get(
        f"/api/v1/sites/{hierarchy['permian_site']}",
        headers=_hdr("other-admin@t.dev"),
    )
    assert r.status_code == 404


async def test_parent_cannot_mutate_child_site(client, hierarchy):
    # Reads roll up, but writes stay own-org: the Orsted parent admin can
    # SEE the Permian site but not PATCH or DELETE it (PR 2 policy).
    patch = await client.patch(
        f"/api/v1/sites/{hierarchy['permian_site']}",
        headers=_hdr("orsted-admin@t.dev"),
        json={"capacity_mw": 12.0},
    )
    assert patch.status_code == 404
    delete = await client.delete(
        f"/api/v1/sites/{hierarchy['permian_site']}",
        headers=_hdr("orsted-admin@t.dev"),
    )
    assert delete.status_code == 404


# ---- Peripheral endpoints also roll up (PR 2b) ---------------------------


async def test_parent_rolls_up_child_contractor(client, hierarchy):
    """A peripheral read (contractors) rolls up to the parent post-PR-2b: a
    contractor created in the Permian sub-org is visible to the Orsted parent
    but NOT to the Sparta sibling or an unrelated tenant."""
    made = await client.post(
        "/api/v1/contractors",
        headers=_hdr("permian-admin@t.dev"),
        json={"name": "Permian EPC"},
    )
    assert made.status_code == 201, made.text
    cid = made.json()["id"]

    # Parent sees it (roll-up).
    parent = await client.get(
        "/api/v1/contractors", headers=_hdr("orsted-admin@t.dev")
    )
    assert cid in {c["id"] for c in parent.json()["items"]}
    assert (
        await client.get(f"/api/v1/contractors/{cid}", headers=_hdr("orsted-admin@t.dev"))
    ).status_code == 200

    # Sibling + unrelated tenant do NOT.
    sibling = await client.get(
        "/api/v1/contractors", headers=_hdr("sparta-admin@t.dev")
    )
    assert cid not in {c["id"] for c in sibling.json()["items"]}
    assert (
        await client.get(f"/api/v1/contractors/{cid}", headers=_hdr("sparta-admin@t.dev"))
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/contractors/{cid}", headers=_hdr("other-admin@t.dev"))
    ).status_code == 404
