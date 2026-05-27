async def test_get_my_organization_returns_caller_org(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    r = await client.get("/api/v1/organizations/me", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == str(org.id)
    assert body["slug"] == "test-org"


async def test_get_other_organization_returns_404(
    client, seeded_org, seeded_other_org, admin_headers
):
    other_org, _ = seeded_other_org
    r = await client.get(
        f"/api/v1/organizations/{other_org.id}", headers=admin_headers
    )
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


async def test_list_organizations_returns_only_caller_org(
    client, seeded_org, seeded_other_org, admin_headers
):
    r = await client.get("/api/v1/organizations", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["slug"] == "test-org"


async def test_patch_organization_updates_name(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    r = await client.patch(
        f"/api/v1/organizations/{org.id}",
        headers=admin_headers,
        json={"name": "Renamed"},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed"
