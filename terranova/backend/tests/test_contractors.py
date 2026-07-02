"""Contractor (EPC) CRUD + multi-tenant isolation + site assignment."""
from __future__ import annotations

import pytest_asyncio


@pytest_asyncio.fixture
async def contractor_id(client, seeded_org, admin_headers):
    r = await client.post(
        "/api/v1/contractors",
        headers=admin_headers,
        json={"name": "Acme EPC", "contact_email": "epc@acme.dev"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_create_and_get_contractor(client, admin_headers, contractor_id):
    r = await client.get(
        f"/api/v1/contractors/{contractor_id}", headers=admin_headers
    )
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Acme EPC"
    assert body["contact_email"] == "epc@acme.dev"


async def test_list_contractors(client, admin_headers, contractor_id):
    r = await client.get("/api/v1/contractors", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["total"] == 1


async def test_update_contractor(client, admin_headers, contractor_id):
    r = await client.patch(
        f"/api/v1/contractors/{contractor_id}",
        headers=admin_headers,
        json={"phone": "555-0100"},
    )
    assert r.status_code == 200
    assert r.json()["phone"] == "555-0100"


async def test_delete_contractor(client, admin_headers, contractor_id):
    r = await client.delete(
        f"/api/v1/contractors/{contractor_id}", headers=admin_headers
    )
    assert r.status_code == 204
    r2 = await client.get(
        f"/api/v1/contractors/{contractor_id}", headers=admin_headers
    )
    assert r2.status_code == 404


async def test_assign_contractor_to_site(client, admin_headers, contractor_id):
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Commissioned Site", "vertical": "solar", "contractor_id": contractor_id},
    )
    assert r.status_code == 201, r.text
    assert r.json()["contractor_id"] == contractor_id


async def test_site_rejects_cross_org_contractor(
    client, admin_headers, other_headers, seeded_org, seeded_other_org,
):
    # Contractor owned by org B…
    rb = await client.post(
        "/api/v1/contractors",
        headers=other_headers,
        json={"name": "Org B EPC"},
    )
    assert rb.status_code == 201, rb.text
    b_contractor = rb.json()["id"]

    # …cannot be assigned to an org-A site.
    ra = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Org A Site", "vertical": "solar", "contractor_id": b_contractor},
    )
    assert ra.status_code == 422, ra.text


async def test_get_contractor_cross_org_returns_404(
    client, admin_headers, other_headers, seeded_org, seeded_other_org,
):
    rb = await client.post(
        "/api/v1/contractors",
        headers=other_headers,
        json={"name": "Org B EPC"},
    )
    b_contractor = rb.json()["id"]
    r = await client.get(
        f"/api/v1/contractors/{b_contractor}", headers=admin_headers
    )
    assert r.status_code == 404
