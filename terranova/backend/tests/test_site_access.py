"""Per-site access — technician assignment + field_tech read enforcement."""
from __future__ import annotations

import pytest_asyncio

from app.db.models import User, UserRole

FIELD_TECH_HEADERS = {"Authorization": "Bearer dev-fieldtech@test.dev"}


@pytest_asyncio.fixture
async def field_tech(db, seeded_org):
    org, _, _ = seeded_org
    u = User(
        organization_id=org.id,
        clerk_user_id="user_test_fieldtech",
        email="fieldtech@test.dev",
        full_name="Field Tech",
        role=UserRole.FIELD_TECH,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def _make_site(client, headers, name):
    r = await client.post(
        "/api/v1/sites", headers=headers, json={"name": name, "vertical": "solar"}
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_assign_list_unassign_technician(
    client, admin_headers, seeded_org, field_tech,
):
    site = await _make_site(client, admin_headers, "Site A")

    r = await client.post(
        f"/api/v1/sites/{site}/technicians",
        headers=admin_headers,
        json={"user_id": str(field_tech.id)},
    )
    assert r.status_code == 204

    r2 = await client.get(f"/api/v1/sites/{site}/technicians", headers=admin_headers)
    assert r2.status_code == 200
    assert any(t["id"] == str(field_tech.id) for t in r2.json())

    # Idempotent re-assign.
    r_again = await client.post(
        f"/api/v1/sites/{site}/technicians",
        headers=admin_headers,
        json={"user_id": str(field_tech.id)},
    )
    assert r_again.status_code == 204

    r3 = await client.delete(
        f"/api/v1/sites/{site}/technicians/{field_tech.id}", headers=admin_headers
    )
    assert r3.status_code == 204
    r4 = await client.get(f"/api/v1/sites/{site}/technicians", headers=admin_headers)
    assert r4.json() == []


async def test_assign_requires_admin(
    client, viewer_headers, admin_headers, seeded_org, field_tech,
):
    site = await _make_site(client, admin_headers, "Site A")
    r = await client.post(
        f"/api/v1/sites/{site}/technicians",
        headers=viewer_headers,
        json={"user_id": str(field_tech.id)},
    )
    assert r.status_code == 403


async def test_field_tech_sees_only_assigned_sites(
    client, admin_headers, seeded_org, field_tech,
):
    site_a = await _make_site(client, admin_headers, "Assigned")
    site_b = await _make_site(client, admin_headers, "Unassigned")
    await client.post(
        f"/api/v1/sites/{site_a}/technicians",
        headers=admin_headers,
        json={"user_id": str(field_tech.id)},
    )

    # field_tech list → only the assigned site.
    r = await client.get("/api/v1/sites", headers=FIELD_TECH_HEADERS)
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()["items"]]
    assert site_a in ids and site_b not in ids

    # get: assigned 200, unassigned 404.
    assert (
        await client.get(f"/api/v1/sites/{site_a}", headers=FIELD_TECH_HEADERS)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/sites/{site_b}", headers=FIELD_TECH_HEADERS)
    ).status_code == 404

    # admin is unaffected — sees both.
    admin_ids = [
        s["id"]
        for s in (await client.get("/api/v1/sites", headers=admin_headers)).json()["items"]
    ]
    assert site_a in admin_ids and site_b in admin_ids


async def test_field_tech_inspections_scoped_to_assigned_sites(
    client, admin_headers, seeded_org, field_tech,
):
    site_a = await _make_site(client, admin_headers, "A")
    site_b = await _make_site(client, admin_headers, "B")
    await client.post(
        f"/api/v1/sites/{site_a}/technicians",
        headers=admin_headers,
        json={"user_id": str(field_tech.id)},
    )
    for sid in (site_a, site_b):
        await client.post(
            "/api/v1/inspections",
            headers=admin_headers,
            json={"site_id": sid, "inspection_date": "2026-07-01T10:00:00Z"},
        )

    r = await client.get("/api/v1/inspections", headers=FIELD_TECH_HEADERS)
    assert r.status_code == 200
    site_ids = {i["site_id"] for i in r.json()["items"]}
    assert site_a in site_ids and site_b not in site_ids


async def test_field_tech_defects_scoped_to_assigned_sites(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    dt = str(seeded_defect_types["hotspot_multi"].id)
    site_a = await _make_site(client, admin_headers, "A")
    site_b = await _make_site(client, admin_headers, "B")
    await client.post(
        f"/api/v1/sites/{site_a}/technicians",
        headers=admin_headers,
        json={"user_id": str(field_tech.id)},
    )

    async def _defect(site):
        i = await client.post(
            "/api/v1/inspections",
            headers=admin_headers,
            json={"site_id": site, "inspection_date": "2026-07-01T10:00:00Z"},
        )
        d = await client.post(
            "/api/v1/defects",
            headers=admin_headers,
            json={
                "inspection_id": i.json()["id"],
                "defect_type_id": dt,
                "severity": 4,
                "affected_module_count": 1,
            },
        )
        assert d.status_code == 201, d.text
        return d.json()["id"]

    d_a = await _defect(site_a)
    d_b = await _defect(site_b)

    # field_tech list → only the assigned site's defect.
    r = await client.get("/api/v1/defects", headers=FIELD_TECH_HEADERS)
    ids = {x["id"] for x in r.json()["items"]}
    assert d_a in ids and d_b not in ids

    # get: assigned 200, unassigned 404.
    assert (
        await client.get(f"/api/v1/defects/{d_a}", headers=FIELD_TECH_HEADERS)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/defects/{d_b}", headers=FIELD_TECH_HEADERS)
    ).status_code == 404
