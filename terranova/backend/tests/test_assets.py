import pytest_asyncio


@pytest_asyncio.fixture
async def site_id(client, seeded_org, admin_headers):
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Asset Site", "vertical": "solar"},
    )
    return r.json()["id"]


async def test_create_asset_hierarchy(client, admin_headers, site_id):
    inv = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "inverter",
            "name": "INV1",
            "external_id": "INV1",
        },
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]

    combiner = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "parent_id": inv_id,
            "asset_type": "combiner",
            "name": "INV1-CB1",
        },
    )
    assert combiner.status_code == 201
    assert combiner.json()["parent_id"] == inv_id


async def test_list_assets_filtered_by_site(client, admin_headers, site_id):
    await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "inverter", "name": "A"},
    )
    r = await client.get(
        "/api/v1/assets", headers=admin_headers, params={"site_id": site_id}
    )
    assert r.status_code == 200
    assert r.json()["total"] == 1


async def test_list_assets_filtered_by_type(client, admin_headers, site_id):
    await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "inverter", "name": "INV"},
    )
    await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "combiner", "name": "CB"},
    )
    r = await client.get(
        "/api/v1/assets",
        headers=admin_headers,
        params={"site_id": site_id, "asset_type": "inverter"},
    )
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["asset_type"] == "inverter"


async def test_patch_asset_renames(client, admin_headers, site_id):
    create = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "inverter", "name": "old"},
    )
    asset_id = create.json()["id"]
    r = await client.patch(
        f"/api/v1/assets/{asset_id}",
        headers=admin_headers,
        json={"name": "new"},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "new"


async def test_delete_asset(client, admin_headers, site_id):
    create = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "inverter", "name": "die"},
    )
    asset_id = create.json()["id"]
    r = await client.delete(f"/api/v1/assets/{asset_id}", headers=admin_headers)
    assert r.status_code == 204


async def test_parent_id_in_different_site_rejected(client, admin_headers, site_id):
    # Create a parent in site_id
    parent = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "inverter", "name": "P"},
    )
    parent_id = parent.json()["id"]

    # Create another site
    other_site = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Other", "vertical": "solar"},
    )
    other_site_id = other_site.json()["id"]

    # Try to create a child in other_site referencing parent in site_id
    bad = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": other_site_id,
            "parent_id": parent_id,
            "asset_type": "combiner",
            "name": "x",
        },
    )
    assert bad.status_code == 422
