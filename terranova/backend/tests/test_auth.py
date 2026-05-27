async def test_protected_route_without_token_returns_401(client):
    r = await client.get("/api/v1/sites")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHORIZED"


async def test_malformed_authorization_header_returns_401(client):
    r = await client.get(
        "/api/v1/sites", headers={"Authorization": "NotBearer something"}
    )
    assert r.status_code == 401


async def test_dev_bypass_unknown_email_returns_401(client, seeded_org):
    r = await client.get(
        "/api/v1/sites",
        headers={"Authorization": "Bearer dev-ghost@test.dev"},
    )
    assert r.status_code == 401
    assert r.json()["error"]["message"] in ("User not provisioned", "Dev user not found")


async def test_dev_bypass_known_email_authenticates(client, seeded_org, admin_headers):
    r = await client.get("/api/v1/sites", headers=admin_headers)
    assert r.status_code == 200
