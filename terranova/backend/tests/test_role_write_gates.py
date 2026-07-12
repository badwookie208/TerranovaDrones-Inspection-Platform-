"""Role enforcement on customer-portal write endpoints (role-hardening arc).

Regression guards for the authz holes closed in this arc: org-scoped DATA
writes require own-org admin/analyst OR Terranova platform staff; viewers and
field techs are read-only. Destructive org actions (PATCH/DELETE
/organizations) are staff-only and covered in test_organizations.py.

Before this arc every one of these was `get_current_user` — any authenticated
user, including a customer VIEWER, could create/edit sites, change defect
status, and upload SCADA/logos via a direct API call (and, for defects/sites,
through the normal UI). See docs/scoping/role-hardening-2026-07-12.md.
"""
from __future__ import annotations

import pytest_asyncio

from app.db.models import User, UserRole


@pytest_asyncio.fixture
async def analyst_headers(db, seeded_org):
    """Seed an analyst in the seeded org and return their dev-bypass header."""
    org, _, _ = seeded_org
    db.add(
        User(
            organization_id=org.id,
            clerk_user_id="user_test_analyst",
            email="analyst@test.dev",
            full_name="Analyst",
            role=UserRole.ANALYST,
        )
    )
    await db.commit()
    return {"Authorization": "Bearer dev-analyst@test.dev"}


@pytest_asyncio.fixture
async def world(client, seeded_org, admin_headers):
    """A site + inspection created by an admin (who is allowed to write).

    Depends on seeded_org so the admin/viewer/staff USER rows exist (the
    *_headers fixtures only carry the dev-bypass token, not the user)."""
    site = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Gate Site", "vertical": "solar"},
    )
    site_id = site.json()["id"]
    insp = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-05-25T10:00:00Z"},
    )
    return {"site_id": site_id, "inspection_id": insp.json()["id"]}


async def _make_defect(client, admin_headers, inspection_id, seeded_defect_types):
    dt = seeded_defect_types["hotspot_multi"]
    r = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 4,
        },
    )
    return r.json()["id"]


async def test_viewer_cannot_create_or_edit_site(client, viewer_headers, world):
    assert (
        await client.post(
            "/api/v1/sites",
            headers=viewer_headers,
            json={"name": "Nope", "vertical": "solar"},
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/sites/{world['site_id']}",
            headers=viewer_headers,
            json={"capacity_mw": 5},
        )
    ).status_code == 403


async def test_viewer_cannot_change_defect_status(
    client, viewer_headers, admin_headers, world, seeded_defect_types
):
    """The concrete UI hole: the defect status dropdown + bulk resolve were
    shown to viewers and the backend accepted the write."""
    defect_id = await _make_defect(
        client, admin_headers, world["inspection_id"], seeded_defect_types
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=viewer_headers,
        json={"status": "acknowledged"},
    )
    assert r.status_code == 403


async def test_viewer_cannot_upload_scada_or_logo(client, viewer_headers, world):
    assert (
        await client.post(
            f"/api/v1/sites/{world['site_id']}/inverter-data",
            headers=viewer_headers,
            files={"file": ("scada.csv", b"ts,kw\n", "text/csv")},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/organizations/me/logo",
            headers=viewer_headers,
            files={"file": ("logo.png", b"\x89PNG\r\n", "image/png")},
        )
    ).status_code == 403


async def test_analyst_can_write_data(
    client, analyst_headers, admin_headers, world, seeded_defect_types
):
    """analyst is a data-editor role (D-write model): create sites + edit
    defect status."""
    assert (
        await client.post(
            "/api/v1/sites",
            headers=analyst_headers,
            json={"name": "Analyst Site", "vertical": "solar"},
        )
    ).status_code == 201
    defect_id = await _make_defect(
        client, admin_headers, world["inspection_id"], seeded_defect_types
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=analyst_headers,
        json={"status": "acknowledged"},
    )
    assert r.status_code == 200, r.text


async def test_staff_can_write_data(client, seeded_org, staff_headers):
    """Terranova staff manage every tenant's data on the customer's behalf, so
    they pass require_staff_or_role even though their own-org role is viewer."""
    r = await client.post(
        "/api/v1/sites",
        headers=staff_headers,
        json={"name": "Staff Site", "vertical": "solar"},
    )
    assert r.status_code == 201, r.text
