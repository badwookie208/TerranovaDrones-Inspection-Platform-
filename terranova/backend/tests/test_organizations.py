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


async def test_patch_organization_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers
):
    """Renaming an org is a tenant-provisioning action — staff only. Regression
    guard: it used to be get_current_user, so any authed user (incl. a viewer)
    could rename their org."""
    org, _, _ = seeded_org
    body = {"name": "Renamed"}

    # Customer viewer + customer admin → 403 (the closed hole).
    assert (
        await client.patch(
            f"/api/v1/organizations/{org.id}", headers=viewer_headers, json=body
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/organizations/{org.id}", headers=admin_headers, json=body
        )
    ).status_code == 403

    # Terranova staff → 200.
    r = await client.patch(
        f"/api/v1/organizations/{org.id}", headers=staff_headers, json=body
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Renamed"


async def test_delete_organization_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers, db
):
    """Deleting an org cascades to all its data — staff only. Regression guard
    for the highest-severity hole: any authed user (incl. a viewer) could
    permanently wipe their own tenant via a direct API call."""
    from sqlalchemy import func, select

    from app.db.models import Organization

    org, _, _ = seeded_org

    # Customer viewer + customer admin → 403; org still present.
    assert (
        await client.delete(
            f"/api/v1/organizations/{org.id}", headers=viewer_headers
        )
    ).status_code == 403
    assert (
        await client.delete(
            f"/api/v1/organizations/{org.id}", headers=admin_headers
        )
    ).status_code == 403
    still_there = (
        await db.execute(
            select(func.count()).select_from(Organization).where(
                Organization.id == org.id
            )
        )
    ).scalar_one()
    assert still_there == 1

    # Terranova staff (whose own org IS this one) → past the gate.
    #
    # 409, not 204, and deterministically so: the two rejected attempts above
    # are themselves audited (403 sits inside the audited status range), so this
    # org now holds exactly 2 audit entries — and since migration 0031 an org
    # carrying audit history or invoices is refused, with them named. The
    # retention rule has its own file, `test_org_delete_retains_records.py`;
    # what this test still proves is that staff get a DIFFERENT answer from the
    # 403 above, i.e. that the authz gate opened for them.
    r = await client.delete(
        f"/api/v1/organizations/{org.id}", headers=staff_headers
    )
    assert r.status_code == 409, r.text
    assert "audit entries must be retained" in r.json()["error"]["message"]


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
