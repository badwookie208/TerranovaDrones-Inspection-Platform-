"""Integration tests for GET /api/v1/users/me.

The endpoint exists so the customer-frontend can hide admin-only nav
(e.g. /audit) from viewers. These tests pin the response shape that
the frontend's `useCurrentUser` hook reads.
"""
from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_returns_admin_shape(client, seeded_org, admin_headers):
    """Admin caller gets their own row with role='admin'."""
    org, admin, _viewer = seeded_org

    r = await client.get("/api/v1/users/me", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == str(admin.id)
    assert body["organization_id"] == str(org.id)
    assert body["email"] == "admin@test.dev"
    assert body["role"] == "admin"
    assert body["full_name"] == "Admin"
    # created_at + updated_at are ISO strings (Pydantic serialization).
    assert "created_at" in body
    assert "updated_at" in body


@pytest.mark.asyncio
async def test_returns_viewer_shape(client, seeded_org, viewer_headers):
    """Viewer caller gets their own row with role='viewer' — not gated."""
    org, _admin, viewer = seeded_org

    r = await client.get("/api/v1/users/me", headers=viewer_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == str(viewer.id)
    assert body["organization_id"] == str(org.id)
    assert body["email"] == "viewer@test.dev"
    assert body["role"] == "viewer"


@pytest.mark.asyncio
async def test_unauthenticated_returns_401(client, seeded_org):
    """No bearer token → 401."""
    r = await client.get("/api/v1/users/me")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_returns_correct_user_when_two_orgs_exist(
    client, seeded_org, seeded_other_org, other_headers,
):
    """A bearer for org-B's admin returns org-B's user, not org-A's."""
    _org_a, _admin_a, _viewer_a = seeded_org
    org_b, admin_b = seeded_other_org

    r = await client.get("/api/v1/users/me", headers=other_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == str(admin_b.id)
    assert body["organization_id"] == str(org_b.id)
    assert body["email"] == "other@test.dev"
