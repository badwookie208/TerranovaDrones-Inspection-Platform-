"""Terranova platform-staff role — cross-org read bypass + require_staff.

PR 3 of the customer-org-hierarchy arc. Staff (`users.is_platform_staff`)
read across ALL orgs and are the only role permitted on the cross-org
quotes/leads endpoints.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

import pytest_asyncio

from app.db.models import Organization, User, UserRole
from app.services.org_access import accessible_org_ids


def _hdr(email: str) -> dict:
    return {"Authorization": f"Bearer dev-{email}"}


async def _org(db, name, slug):
    o = Organization(name=name, slug=slug)
    db.add(o)
    await db.flush()
    return o


async def _user(db, org_id, email, *, staff=False, role=UserRole.ADMIN):
    u = User(
        organization_id=org_id,
        clerk_user_id=f"user_{email}",
        email=email,
        full_name=email,
        role=role,
        is_platform_staff=staff,
    )
    db.add(u)
    await db.flush()
    return u


# ---- accessible_org_ids staff bypass (unit) ------------------------------


async def test_staff_accessible_orgs_is_all_orgs(db):
    a = await _org(db, "Alpha", "alpha")
    b = await _org(db, "Bravo", "bravo")
    c = await _org(db, "Charlie", "charlie")
    staff = await _user(db, a.id, "staff@x.dev", staff=True)
    ids = await accessible_org_ids(db, staff)
    # Staff sees every org, including ones unrelated to their own.
    assert {a.id, b.id, c.id} <= ids


async def test_non_staff_accessible_orgs_is_own_only(db):
    a = await _org(db, "Alpha2", "alpha2")
    _b = await _org(db, "Bravo2", "bravo2")
    user = await _user(db, a.id, "plain@x.dev", staff=False)
    ids = await accessible_org_ids(db, user)
    assert ids == {a.id}


# ---- API-level: staff reads across unrelated tenants ---------------------


@pytest_asyncio.fixture
async def two_tenants(db, client):
    """Two UNRELATED orgs (no parent link), each with an admin + a site,
    plus a Terranova staff user. Returns the two site ids."""
    orsted = await _org(db, "Orsted", "orsted")
    nextera = await _org(db, "NextEra", "nextera")
    await _user(db, orsted.id, "orsted-admin@x.dev")
    await _user(db, nextera.id, "nextera-admin@x.dev")
    await _user(db, orsted.id, "tnv-staff@x.dev", staff=True)
    await db.commit()

    r1 = await client.post(
        "/api/v1/sites", headers=_hdr("orsted-admin@x.dev"),
        json={"name": "Orsted Site", "vertical": "solar"},
    )
    assert r1.status_code == 201, r1.text
    r2 = await client.post(
        "/api/v1/sites", headers=_hdr("nextera-admin@x.dev"),
        json={"name": "NextEra Site", "vertical": "solar"},
    )
    assert r2.status_code == 201, r2.text
    return {"orsted_site": r1.json()["id"], "nextera_site": r2.json()["id"]}


async def test_staff_lists_sites_across_unrelated_tenants(client, two_tenants):
    r = await client.get("/api/v1/sites", headers=_hdr("tnv-staff@x.dev"))
    assert r.status_code == 200
    ids = {s["id"] for s in r.json()["items"]}
    assert two_tenants["orsted_site"] in ids
    assert two_tenants["nextera_site"] in ids


async def test_non_staff_admin_cannot_see_other_tenant(client, two_tenants):
    # Orsted's own admin still cannot see NextEra's site (staff bypass does
    # NOT leak to customer admins).
    r = await client.get(
        f"/api/v1/sites/{two_tenants['nextera_site']}",
        headers=_hdr("orsted-admin@x.dev"),
    )
    assert r.status_code == 404


async def test_staff_can_get_either_tenant_site(client, two_tenants):
    for key in ("orsted_site", "nextera_site"):
        r = await client.get(
            f"/api/v1/sites/{two_tenants[key]}", headers=_hdr("tnv-staff@x.dev")
        )
        assert r.status_code == 200, f"{key}: {r.text}"
