async def test_create_site(client, seeded_org, admin_headers):
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Test Solar Site",
            "vertical": "solar",
            "capacity_mw": 50,
            "module_count": 1000,
            "module_wp": 400,
            "centroid": {"lat": 36.0, "lng": -115.0},
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "Test Solar Site"
    assert body["centroid"] == {"lat": 36.0, "lng": -115.0}


async def test_list_sites(client, seeded_org, admin_headers):
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Site A", "vertical": "solar", "capacity_mw": 10},
    )
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Site B", "vertical": "solar", "capacity_mw": 20},
    )
    r = await client.get("/api/v1/sites", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2


async def test_get_site_by_id(client, seeded_org, admin_headers):
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Get Site", "vertical": "solar"},
    )
    site_id = create.json()["id"]
    r = await client.get(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["name"] == "Get Site"


async def test_patch_site_updates_capacity(client, seeded_org, admin_headers):
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Old", "vertical": "solar", "capacity_mw": 10},
    )
    site_id = create.json()["id"]
    r = await client.patch(
        f"/api/v1/sites/{site_id}",
        headers=admin_headers,
        json={"capacity_mw": 99.5},
    )
    assert r.status_code == 200
    assert r.json()["capacity_mw"] == 99.5


async def test_delete_site(client, seeded_org, admin_headers):
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Goner", "vertical": "solar"},
    )
    site_id = create.json()["id"]
    r = await client.delete(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert r.status_code == 204
    r2 = await client.get(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert r2.status_code == 404


async def test_delete_site_forbidden_for_non_admin(
    client, seeded_org, admin_headers, viewer_headers
):
    # Deleting a site is admin-only (Terranova team). A customer-role user
    # (viewer) is rejected before anything is removed.
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Keep Me", "vertical": "solar"},
    )
    site_id = create.json()["id"]
    r = await client.delete(f"/api/v1/sites/{site_id}", headers=viewer_headers)
    assert r.status_code == 403
    # The site still exists.
    r2 = await client.get(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert r2.status_code == 200


async def test_cross_org_site_returns_404(
    client, seeded_org, seeded_other_org, admin_headers, other_headers
):
    # other org creates a site
    create = await client.post(
        "/api/v1/sites",
        headers=other_headers,
        json={"name": "Other's Site", "vertical": "solar"},
    )
    other_site_id = create.json()["id"]
    # primary admin tries to read it
    r = await client.get(f"/api/v1/sites/{other_site_id}", headers=admin_headers)
    assert r.status_code == 404


async def test_invalid_vertical_returns_422(client, seeded_org, admin_headers):
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Bad", "vertical": "not-a-vertical"},
    )
    assert r.status_code in (422, 400)
