"""Mobile sync delta endpoint — GET /field/sites/{id}/sync."""
from __future__ import annotations

import pytest_asyncio

from app.db.models import User, UserRole

FIELD_TECH_HEADERS = {"Authorization": "Bearer dev-synctech@test.dev"}


@pytest_asyncio.fixture
async def field_tech(db, seeded_org):
    org, _, _ = seeded_org
    u = User(
        organization_id=org.id,
        clerk_user_id="user_test_synctech",
        email="synctech@test.dev",
        full_name="Sync Tech",
        role=UserRole.FIELD_TECH,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def _seed(client, admin_headers, seeded_defect_types):
    dt = str(seeded_defect_types["hotspot_multi"].id)
    site = (
        await client.post(
            "/api/v1/sites", headers=admin_headers,
            json={"name": "Sync Site", "vertical": "solar"},
        )
    ).json()["id"]
    insp = (
        await client.post(
            "/api/v1/inspections", headers=admin_headers,
            json={"site_id": site, "inspection_date": "2026-07-01T10:00:00Z"},
        )
    ).json()["id"]
    d = (
        await client.post(
            "/api/v1/defects", headers=admin_headers,
            json={
                "inspection_id": insp, "defect_type_id": dt,
                "severity": 4, "affected_module_count": 1,
            },
        )
    ).json()["id"]
    return site, insp, d


async def test_initial_sync_returns_everything(
    client, admin_headers, seeded_org, seeded_defect_types,
):
    site, insp, d = await _seed(client, admin_headers, seeded_defect_types)
    r = await client.get(f"/api/v1/field/sites/{site}/sync", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["site"]["id"] == site
    assert any(i["id"] == insp for i in body["inspections"])
    assert any(x["id"] == d for x in body["defects"])
    assert body["cursor"]
    assert body["deleted_ids"] == []


async def test_delta_sync_includes_new_change(
    client, admin_headers, seeded_org, seeded_defect_types,
):
    site, insp, _ = await _seed(client, admin_headers, seeded_defect_types)
    cursor = (
        await client.get(f"/api/v1/field/sites/{site}/sync", headers=admin_headers)
    ).json()["cursor"]

    dt = str(seeded_defect_types["hotspot_multi"].id)
    d2 = (
        await client.post(
            "/api/v1/defects", headers=admin_headers,
            json={
                "inspection_id": insp, "defect_type_id": dt,
                "severity": 3, "affected_module_count": 1,
            },
        )
    ).json()["id"]

    r = await client.get(
        f"/api/v1/field/sites/{site}/sync",
        headers=admin_headers,
        params={"since": cursor},
    )
    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["defects"]}
    assert d2 in ids  # the new change is in the delta (>= may re-include boundary)


async def test_sync_cross_org_404(
    client, admin_headers, other_headers, seeded_org, seeded_other_org,
    seeded_defect_types,
):
    site, _, _ = await _seed(client, admin_headers, seeded_defect_types)
    r = await client.get(f"/api/v1/field/sites/{site}/sync", headers=other_headers)
    assert r.status_code == 404


async def test_sync_field_tech_requires_assignment(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    site, _, _ = await _seed(client, admin_headers, seeded_defect_types)
    # Unassigned field_tech → 404.
    r = await client.get(f"/api/v1/field/sites/{site}/sync", headers=FIELD_TECH_HEADERS)
    assert r.status_code == 404
    # Assign → now visible.
    await client.post(
        f"/api/v1/sites/{site}/technicians",
        headers=admin_headers,
        json={"user_id": str(field_tech.id)},
    )
    r2 = await client.get(f"/api/v1/field/sites/{site}/sync", headers=FIELD_TECH_HEADERS)
    assert r2.status_code == 200


async def test_sync_returns_tombstone_for_deleted_defect(
    client, admin_headers, seeded_org, seeded_defect_types,
):
    site, _insp, d = await _seed(client, admin_headers, seeded_defect_types)
    cursor = (
        await client.get(f"/api/v1/field/sites/{site}/sync", headers=admin_headers)
    ).json()["cursor"]

    # Delete the defect → tombstone recorded.
    r = await client.delete(f"/api/v1/defects/{d}", headers=admin_headers)
    assert r.status_code == 204, r.text

    body = (
        await client.get(
            f"/api/v1/field/sites/{site}/sync",
            headers=admin_headers,
            params={"since": cursor},
        )
    ).json()
    assert d in body["deleted_ids"]
    assert not any(x["id"] == d for x in body["defects"])
