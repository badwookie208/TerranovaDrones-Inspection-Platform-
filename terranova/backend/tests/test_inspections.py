import pytest_asyncio


@pytest_asyncio.fixture
async def site_id(client, seeded_org, admin_headers):
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Insp Site", "vertical": "solar"},
    )
    return r.json()["id"]


async def test_create_inspection(client, admin_headers, site_id):
    r = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "inspection_date": "2026-05-25T10:00:00Z",
            "status": "draft",
            "pilot_name": "Pilot Pete",
            "drone_model": "M30T",
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["pilot_name"] == "Pilot Pete"
    assert body["status"] == "draft"
    # Defaults to routine when not specified — existing flows unchanged.
    assert body["inspection_type"] == "routine"


async def test_create_post_commissioning_inspection(client, admin_headers, site_id):
    r = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "inspection_date": "2026-05-25T10:00:00Z",
            "inspection_type": "post_commissioning",
        },
    )
    assert r.status_code == 201
    assert r.json()["inspection_type"] == "post_commissioning"


async def test_create_inspection_rejects_bad_type(client, admin_headers, site_id):
    r = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "inspection_date": "2026-05-25T10:00:00Z",
            "inspection_type": "not_a_real_type",
        },
    )
    assert r.status_code == 422


async def test_get_inspection_acceptance(client, admin_headers, site_id):
    r = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "inspection_date": "2026-05-25T10:00:00Z",
            "inspection_type": "post_commissioning",
        },
    )
    insp_id = r.json()["id"]
    a = await client.get(
        f"/api/v1/inspections/{insp_id}/acceptance", headers=admin_headers
    )
    assert a.status_code == 200
    body = a.json()
    assert body["grade"] in ("pass", "conditional", "fail")
    assert body["total_defects"] == 0
    assert isinstance(body["reasons"], list) and body["reasons"]


async def test_update_inspection_type(client, admin_headers, site_id):
    r = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-05-25T10:00:00Z"},
    )
    insp_id = r.json()["id"]
    assert r.json()["inspection_type"] == "routine"

    r2 = await client.patch(
        f"/api/v1/inspections/{insp_id}",
        headers=admin_headers,
        json={"inspection_type": "post_commissioning"},
    )
    assert r2.status_code == 200
    assert r2.json()["inspection_type"] == "post_commissioning"


async def test_list_inspections_filtered_by_status(client, admin_headers, site_id):
    await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "inspection_date": "2026-05-25T10:00:00Z",
            "status": "draft",
        },
    )
    await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "inspection_date": "2026-05-26T10:00:00Z",
            "status": "processed",
        },
    )
    r = await client.get(
        "/api/v1/inspections",
        headers=admin_headers,
        params={"status": "draft"},
    )
    assert r.status_code == 200
    assert r.json()["total"] == 1


async def test_get_inspection(client, admin_headers, site_id):
    create = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-05-25T10:00:00Z"},
    )
    insp_id = create.json()["id"]
    r = await client.get(f"/api/v1/inspections/{insp_id}", headers=admin_headers)
    assert r.status_code == 200


async def test_patch_inspection_status(client, admin_headers, site_id):
    create = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-05-25T10:00:00Z"},
    )
    insp_id = create.json()["id"]
    r = await client.patch(
        f"/api/v1/inspections/{insp_id}",
        headers=admin_headers,
        json={"status": "processed"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "processed"


async def test_delete_inspection(client, admin_headers, site_id):
    create = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-05-25T10:00:00Z"},
    )
    insp_id = create.json()["id"]
    r = await client.delete(f"/api/v1/inspections/{insp_id}", headers=admin_headers)
    assert r.status_code == 204
