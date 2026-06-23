"""Integration tests for AuditMiddleware end-to-end + multi-tenant isolation.

The unit tests in `test_audit_middleware.py` pin the routing decisions;
this file proves the middleware actually inserts rows into `audit_log`
when authenticated mutations land, and that org-A's audit entries don't
leak into org-B's session.
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.db.models import AuditLog


@pytest.mark.asyncio
async def test_post_site_writes_audit_row(client, seeded_org, admin_headers, db):
    org, _admin, _viewer = seeded_org

    pre = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    assert pre == 0

    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Test Site",
            "vertical": "solar",
            "owner": "Acme",
            "ac_capacity_mw": 10,
        },
    )
    assert r.status_code == 201, r.text

    rows = (await db.execute(select(AuditLog))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.organization_id == org.id
    assert row.actor_type == "user"
    assert row.actor_label == "admin@test.dev"
    assert row.method == "POST"
    assert row.path == "/api/v1/sites"
    assert row.resource_type == "site"
    assert row.resource_id is None  # collection POST — no specific id yet
    assert row.action == "create"
    assert row.status_code == 201
    assert row.request_id is not None


@pytest.mark.asyncio
async def test_get_endpoint_writes_no_audit_row(client, seeded_org, admin_headers, db):
    r = await client.get("/api/v1/sites", headers=admin_headers)
    assert r.status_code == 200
    count = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    assert count == 0


@pytest.mark.asyncio
async def test_patch_site_records_resource_id_and_update_action(
    client, seeded_org, admin_headers, db,
):
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "S", "vertical": "solar", "owner": "X", "ac_capacity_mw": 1},
    )
    site_id = create.json()["id"]

    r = await client.patch(
        f"/api/v1/sites/{site_id}",
        headers=admin_headers,
        json={"name": "Renamed"},
    )
    assert r.status_code == 200

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.method == "PATCH"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].action == "update"
    assert rows[0].resource_type == "site"
    assert str(rows[0].resource_id) == site_id


@pytest.mark.asyncio
async def test_failed_4xx_mutation_still_records_audit_row(
    client, seeded_org, admin_headers, db,
):
    # PATCH a site that doesn't exist — expect 404 + audit row.
    fake_id = "00000000-0000-0000-0000-000000000000"
    r = await client.patch(
        f"/api/v1/sites/{fake_id}",
        headers=admin_headers,
        json={"name": "X"},
    )
    assert r.status_code == 404
    rows = (await db.execute(select(AuditLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].status_code == 404
    assert rows[0].action == "update"


@pytest.mark.asyncio
async def test_unauthenticated_request_writes_no_audit_row(client, db):
    r = await client.post("/api/v1/sites", json={})
    assert r.status_code == 401
    count = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    # Failed-anonymous auth isn't recorded — access logs + Sentry cover it.
    assert count == 0


@pytest.mark.asyncio
async def test_audit_log_isolation_org_a_doesnt_see_org_b(
    client, seeded_org, seeded_other_org, admin_headers, other_headers, db,
):
    org_a, _, _ = seeded_org
    org_b, _ = seeded_other_org

    # org-A creates a site
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "A1", "vertical": "solar", "owner": "A", "ac_capacity_mw": 1},
    )
    # org-B creates a site
    await client.post(
        "/api/v1/sites",
        headers=other_headers,
        json={"name": "B1", "vertical": "solar", "owner": "B", "ac_capacity_mw": 1},
    )

    a_rows = (
        await db.execute(select(AuditLog).where(AuditLog.organization_id == org_a.id))
    ).scalars().all()
    b_rows = (
        await db.execute(select(AuditLog).where(AuditLog.organization_id == org_b.id))
    ).scalars().all()
    assert len(a_rows) == 1 and a_rows[0].actor_label == "admin@test.dev"
    assert len(b_rows) == 1 and b_rows[0].actor_label == "other@test.dev"
    # No cross-contamination — each org's audit_log row is tagged with its
    # own organization_id, not the other's.
    assert a_rows[0].organization_id != b_rows[0].organization_id
