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


async def test_create_organization_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers, db
):
    """Creating a top-level customer org is a Terranova onboarding action —
    platform staff only. Regression guard: it used to be gated on
    get_current_user, so ANY authenticated user (even a customer VIEWER) could
    create a top-level org."""
    from sqlalchemy import func, select

    from app.db.models import Organization

    payload = {"name": "New Customer", "slug": "new-customer"}

    # Anonymous → 401
    assert (
        await client.post("/api/v1/organizations", json=payload)
    ).status_code == 401
    # A customer VIEWER → 403 (this is the closed hole).
    assert (
        await client.post(
            "/api/v1/organizations", json=payload, headers=viewer_headers
        )
    ).status_code == 403
    # A customer-org admin → 403 (they manage their own org, not new tenants).
    assert (
        await client.post(
            "/api/v1/organizations", json=payload, headers=admin_headers
        )
    ).status_code == 403

    before = (await db.execute(select(func.count()).select_from(Organization))).scalar_one()

    # Terranova staff → 201
    r_staff = await client.post(
        "/api/v1/organizations", json=payload, headers=staff_headers
    )
    assert r_staff.status_code == 201, r_staff.text
    assert r_staff.json()["slug"] == "new-customer"

    after = (await db.execute(select(func.count()).select_from(Organization))).scalar_one()
    assert after == before + 1  # exactly one org created, only by staff
