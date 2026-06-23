"""Integration tests for GET /api/v1/audit-log + /audit-log/{id}.

Multi-tenant isolation of the query surface itself is also covered
(via cross-org GET assertions) in addition to the entry-level
isolation that `test_audit_log_isolation.py` proves for the
middleware-writer path.
"""
from __future__ import annotations

import pytest


async def _seed_a_few_audit_rows(client, admin_headers):
    """Drive the middleware to create some real audit_log rows."""
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "A", "vertical": "solar", "owner": "X", "ac_capacity_mw": 1},
    )
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "B", "vertical": "solar", "owner": "X", "ac_capacity_mw": 2},
    )
    # A 4xx — this should also land in the audit log.
    await client.patch(
        "/api/v1/sites/00000000-0000-0000-0000-000000000000",
        headers=admin_headers,
        json={"name": "ghost"},
    )


@pytest.mark.asyncio
async def test_list_returns_org_scoped_entries_most_recent_first(
    client, seeded_org, admin_headers,
):
    await _seed_a_few_audit_rows(client, admin_headers)

    r = await client.get("/api/v1/audit-log", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 3
    assert body["limit"] == 50
    assert body["offset"] == 0
    items = body["items"]
    assert len(items) == 3
    # Most-recent first.
    timestamps = [i["timestamp"] for i in items]
    assert timestamps == sorted(timestamps, reverse=True)


@pytest.mark.asyncio
async def test_list_respects_limit_and_offset(client, seeded_org, admin_headers):
    await _seed_a_few_audit_rows(client, admin_headers)

    r1 = await client.get("/api/v1/audit-log?limit=2", headers=admin_headers)
    assert r1.json()["total"] == 3
    assert len(r1.json()["items"]) == 2

    r2 = await client.get("/api/v1/audit-log?limit=2&offset=2", headers=admin_headers)
    assert len(r2.json()["items"]) == 1


@pytest.mark.asyncio
async def test_list_filters_by_action(client, seeded_org, admin_headers):
    await _seed_a_few_audit_rows(client, admin_headers)

    r = await client.get(
        "/api/v1/audit-log?action=update", headers=admin_headers
    )
    items = r.json()["items"]
    assert all(i["action"] == "update" for i in items)
    assert len(items) == 1  # one PATCH 4xx above


@pytest.mark.asyncio
async def test_list_filters_by_resource_type(client, seeded_org, admin_headers):
    await _seed_a_few_audit_rows(client, admin_headers)

    r = await client.get(
        "/api/v1/audit-log?resource_type=site", headers=admin_headers
    )
    items = r.json()["items"]
    assert all(i["resource_type"] == "site" for i in items)
    assert len(items) == 3


@pytest.mark.asyncio
async def test_get_entry_by_id(client, seeded_org, admin_headers):
    await _seed_a_few_audit_rows(client, admin_headers)
    listed = await client.get("/api/v1/audit-log", headers=admin_headers)
    entry_id = listed.json()["items"][0]["id"]

    r = await client.get(f"/api/v1/audit-log/{entry_id}", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["id"] == entry_id


@pytest.mark.asyncio
async def test_get_missing_entry_returns_404(client, seeded_org, admin_headers):
    r = await client.get("/api/v1/audit-log/999999999", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_viewer_role_denied(client, seeded_org, viewer_headers, admin_headers):
    # Admin creates an audit row first so there's something to deny.
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "A", "vertical": "solar", "owner": "X", "ac_capacity_mw": 1},
    )
    r = await client.get("/api/v1/audit-log", headers=viewer_headers)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_list_isolation_org_a_doesnt_see_org_b(
    client, seeded_org, seeded_other_org, admin_headers, other_headers,
):
    # org-A creates a site (writes one audit row for org-A)
    await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "A1", "vertical": "solar", "owner": "A", "ac_capacity_mw": 1},
    )
    # org-B creates a site (writes one audit row for org-B)
    await client.post(
        "/api/v1/sites",
        headers=other_headers,
        json={"name": "B1", "vertical": "solar", "owner": "B", "ac_capacity_mw": 1},
    )
    # org-A's audit-log listing shows only their own row.
    r = await client.get("/api/v1/audit-log", headers=admin_headers)
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["actor_label"] == "admin@test.dev"


@pytest.mark.asyncio
async def test_get_entry_cross_org_returns_404(
    client, seeded_org, seeded_other_org, other_headers, admin_headers,
):
    # org-B creates a row.
    await client.post(
        "/api/v1/sites",
        headers=other_headers,
        json={"name": "B1", "vertical": "solar", "owner": "B", "ac_capacity_mw": 1},
    )
    b_listed = await client.get("/api/v1/audit-log", headers=other_headers)
    b_entry_id = b_listed.json()["items"][0]["id"]

    # org-A tries to fetch by id — must 404, not 403.
    r = await client.get(f"/api/v1/audit-log/{b_entry_id}", headers=admin_headers)
    assert r.status_code == 404
