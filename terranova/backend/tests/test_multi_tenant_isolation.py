"""Multi-tenant isolation integration test — comprehensive sweep across
every authenticated v1 endpoint.

`terranova/CLAUDE.md` calls multi-tenancy "sacred":

    Every DB query touching customer data scopes by `organization_id`.
    The middleware injects this. If you write a query that doesn't
    filter by org, you've created a security bug. No exceptions.

Existing isolation coverage as of 2026-06-16: a handful of single-
endpoint tests in `test_sites.py`, `test_dashboard.py`, and
`test_organizations.py`. This file closes the gap with a sweep
covering every router that handles customer data: assets, defects,
inspections, reports, sites, correlation.

Seeds a complete two-org data graph (org-A and org-B each own
distinct sites + inspections + defects + reports + assets), then
authenticates as org-A user and exercises every read / write
endpoint against org-B IDs. Expected behavior: 404 (not 403, not
silent success) on every cross-org access attempt. List endpoints
return only the caller's org's rows.

Added 2026-06-16 as the first pilot-readiness step after the
two-day newcomer-assessment session (#140-#158). Closes the
"multi-tenant claimed but unproven" gap surfaced in the platform
completeness evaluation.
"""
from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio


# ---------------------------------------------------------------------------
# Fixtures — build a complete two-org data graph
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def two_org_world(
    client, seeded_org, seeded_other_org, seeded_defect_types,
    admin_headers, other_headers,
) -> dict[str, dict[str, Any]]:
    """Build a two-org world with site + inspection + defect + report
    + asset under each org. Returns a dict keyed by org with all the
    created resource IDs:

        {
            "a": {"site_id": ..., "inspection_id": ..., "defect_id": ...,
                  "asset_id": ..., "report_id": ...},
            "b": {... same shape ...},
        }

    Both orgs use the shared defect taxonomy seeded via
    `seeded_defect_types`. Org-A is the "primary" tenant authenticated
    by `admin_headers`; org-B is the "other" tenant authenticated by
    `other_headers`.
    """
    defect_type_id = str(seeded_defect_types["hotspot_multi"].id)

    async def _build(headers, site_name):
        site = await client.post(
            "/api/v1/sites",
            headers=headers,
            json={"name": site_name, "vertical": "solar", "capacity_mw": 10},
        )
        assert site.status_code == 201, site.text
        site_id = site.json()["id"]

        inspection = await client.post(
            "/api/v1/inspections",
            headers=headers,
            json={
                "site_id": site_id,
                "inspection_date": "2026-05-25T10:00:00Z",
                "status": "draft",
            },
        )
        assert inspection.status_code == 201, inspection.text
        inspection_id = inspection.json()["id"]

        defect = await client.post(
            "/api/v1/defects",
            headers=headers,
            json={
                "inspection_id": inspection_id,
                "defect_type_id": defect_type_id,
                "severity": 4,
                "affected_module_count": 3,
                "delta_temp_c": 12.5,
                "estimated_annual_loss_usd": 240.0,
                "location": {"lat": 36.0, "lng": -115.5},
            },
        )
        assert defect.status_code == 201, defect.text
        defect_id = defect.json()["id"]

        asset = await client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "site_id": site_id,
                "asset_type": "inverter",
                "name": "INV1",
                "external_id": "INV1",
            },
        )
        assert asset.status_code == 201, asset.text
        asset_id = asset.json()["id"]

        return {
            "site_id": site_id,
            "inspection_id": inspection_id,
            "defect_id": defect_id,
            "asset_id": asset_id,
        }

    a_ids = await _build(admin_headers, "Org A Site")
    b_ids = await _build(other_headers, "Org B Site")
    return {"a": a_ids, "b": b_ids}


# ---------------------------------------------------------------------------
# Read-path isolation — GET endpoints
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint_template",
    [
        "/api/v1/sites/{site_id}",
        "/api/v1/inspections/{inspection_id}",
        "/api/v1/defects/{defect_id}",
        "/api/v1/defects/{defect_id}/asset-path",
        "/api/v1/assets/{asset_id}",
        "/api/v1/sites/{site_id}/correlation",
    ],
)
async def test_get_by_id_returns_404_cross_org(
    client, two_org_world, admin_headers, endpoint_template,
):
    """Every authenticated GET-by-ID endpoint must return 404 (not 403,
    not 200) when the caller's org doesn't own the resource. 403 would
    leak the existence of the cross-org ID; 200 would leak the data.
    404 is the canonical multi-tenant safe response.
    """
    endpoint = endpoint_template.format(**two_org_world["b"])
    r = await client.get(endpoint, headers=admin_headers)
    assert r.status_code == 404, (
        f"GET {endpoint} as org-A leaked org-B resource: "
        f"status={r.status_code} body={r.text[:300]}"
    )


def _stub_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    """A PDF writer that does not need WeasyPrint.

    🔴 THIS TEST USED TO SKIP IN CI, AND ONLY IN CI. It called
    `generate_report` with no `pdf_writer`, which reaches
    `reporting/renderer.py` → `from weasyprint import HTML`. CI deliberately
    does not install WeasyPrint (`ci.yml` says so), the resulting ImportError
    was caught by a bare `except Exception`, and the cross-org assertion below
    was converted into a skip. It passed locally — where WeasyPrint IS
    installed — so the gap was invisible from a developer machine.

    ⚠️ And the route is listed in `KNOWN_ISOLATION_COVERED`, so the drift guard
    was actively certifying this path as isolation-reviewed on the strength of a
    test that never ran there.

    Mutation that used to survive CI: delete the `Site.organization_id.in_(...)`
    filter from `report_service.get_report`. Org A could then fetch org B's
    report — including its S3 PDF URL — by id, with nothing going red.

    ⚠️ The bare `except Exception` was the second half of the problem: it would
    equally have swallowed a genuine 200-instead-of-404 regression inside
    `generate_report`. A security test must fail, not skip.
    """
    return b"%PDF-1.4\n%stub\n%%EOF\n"


@pytest.mark.asyncio
async def test_get_report_returns_404_cross_org(
    client, two_org_world, seeded_other_org, admin_headers, tmp_path,
):
    """Reports are nested under inspections. Generate a report on
    org-B's inspection via the service layer (the async enqueue
    endpoint returns a job_id, not a report_id; the worker isn't
    running in tests), then attempt to fetch it as org-A by report ID.

    The writer and store are stubbed so this exercises the ISOLATION boundary
    on every machine — the same pattern `test_report_endpoint` and
    `test_invoice_pdf` already use. No try/except: if report generation breaks,
    this test must go red rather than quietly stop checking.
    """
    from app.db.session import AsyncSessionLocal
    from app.ingestion.storage import LocalStore
    from app.services import report_service

    other_org = seeded_other_org[0]
    async with AsyncSessionLocal() as s:
        report = await report_service.generate_report(
            s,
            org_id=other_org.id,
            inspection_id=two_org_world["b"]["inspection_id"],
            generated_by=None,
            store=LocalStore(tmp_path),
            pdf_writer=_stub_pdf_writer,
        )
    r = await client.get(f"/api/v1/reports/{report.id}", headers=admin_headers)
    assert r.status_code == 404, (
        f"GET /api/v1/reports/{report.id} as org-A leaked org-B report: "
        f"status={r.status_code}"
    )


# ---------------------------------------------------------------------------
# List-path isolation — no cross-org rows in list responses
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "list_endpoint, id_field",
    [
        ("/api/v1/sites", "site_id"),
        ("/api/v1/inspections", "inspection_id"),
        ("/api/v1/defects", "defect_id"),
        ("/api/v1/assets", "asset_id"),
    ],
)
async def test_list_endpoint_excludes_cross_org_rows(
    client, two_org_world, admin_headers, list_endpoint, id_field,
):
    """List endpoints (`GET /api/v1/<resource>`) must return only the
    caller's org's rows. Verifies by listing as org-A and asserting
    org-B's resource ID does not appear in the response items."""
    r = await client.get(list_endpoint, headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    items = body.get("items", body) if isinstance(body, dict) else body
    item_ids = {item.get("id") for item in items}
    other_id = two_org_world["b"][id_field]
    assert other_id not in item_ids, (
        f"{list_endpoint} as org-A leaked org-B {id_field}={other_id}; "
        f"items={item_ids}"
    )


# ---------------------------------------------------------------------------
# Write-path isolation — POST/PATCH/DELETE on cross-org resources
# ---------------------------------------------------------------------------


async def test_patch_site_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    """Org-A admin attempts to PATCH org-B's site. Must not silently
    succeed; must return 404 to avoid leaking the cross-org ID's
    existence."""
    site_id = two_org_world["b"]["site_id"]
    r = await client.patch(
        f"/api/v1/sites/{site_id}",
        headers=admin_headers,
        json={"name": "Hijacked"},
    )
    assert r.status_code == 404, (
        f"PATCH /api/v1/sites/{site_id} as org-A returned "
        f"{r.status_code}; cross-org modify must be 404"
    )


async def test_delete_site_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    """Org-A admin attempts to DELETE org-B's site. Must not succeed;
    must return 404."""
    site_id = two_org_world["b"]["site_id"]
    r = await client.delete(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert r.status_code == 404


async def test_patch_inspection_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    inspection_id = two_org_world["b"]["inspection_id"]
    r = await client.patch(
        f"/api/v1/inspections/{inspection_id}",
        headers=admin_headers,
        json={"status": "delivered"},
    )
    assert r.status_code == 404


async def test_delete_inspection_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    inspection_id = two_org_world["b"]["inspection_id"]
    r = await client.delete(
        f"/api/v1/inspections/{inspection_id}", headers=admin_headers,
    )
    assert r.status_code == 404


async def test_patch_defect_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    defect_id = two_org_world["b"]["defect_id"]
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"status": "acknowledged"},
    )
    assert r.status_code == 404


async def test_delete_defect_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    defect_id = two_org_world["b"]["defect_id"]
    r = await client.delete(
        f"/api/v1/defects/{defect_id}", headers=admin_headers,
    )
    assert r.status_code == 404


async def test_patch_asset_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    asset_id = two_org_world["b"]["asset_id"]
    r = await client.patch(
        f"/api/v1/assets/{asset_id}",
        headers=admin_headers,
        json={"name": "Hijacked"},
    )
    assert r.status_code == 404


async def test_delete_asset_cross_org_returns_404(
    client, two_org_world, admin_headers,
):
    asset_id = two_org_world["b"]["asset_id"]
    r = await client.delete(
        f"/api/v1/assets/{asset_id}", headers=admin_headers,
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Write-path nested-FK isolation — POST with cross-org parent ID
# ---------------------------------------------------------------------------


async def test_post_inspection_with_cross_org_site_id_returns_404(
    client, two_org_world, admin_headers,
):
    """Org-A admin attempts to POST a new inspection that references
    org-B's site_id as the parent. Must not create the inspection;
    must return 404 (the site_id is "not found" from org-A's
    perspective)."""
    cross_org_site_id = two_org_world["b"]["site_id"]
    r = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": cross_org_site_id,
            "inspection_date": "2026-05-25T10:00:00Z",
            "status": "draft",
        },
    )
    assert r.status_code in (404, 422), (
        f"POST /api/v1/inspections with cross-org site_id "
        f"returned {r.status_code}; expected 404 or 422, never 201. "
        f"body={r.text[:300]}"
    )


async def test_post_defect_with_cross_org_inspection_id_returns_404(
    client, two_org_world, admin_headers, seeded_defect_types,
):
    cross_org_inspection_id = two_org_world["b"]["inspection_id"]
    defect_type_id = str(seeded_defect_types["hotspot_multi"].id)
    r = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": cross_org_inspection_id,
            "defect_type_id": defect_type_id,
            "severity": 4,
            "affected_module_count": 1,
            "delta_temp_c": 8.0,
            "estimated_annual_loss_usd": 100.0,
        },
    )
    assert r.status_code in (404, 422), (
        f"POST /api/v1/defects with cross-org inspection_id returned "
        f"{r.status_code}; expected 404 or 422. body={r.text[:300]}"
    )


async def test_post_asset_with_cross_org_site_id_returns_404(
    client, two_org_world, admin_headers,
):
    cross_org_site_id = two_org_world["b"]["site_id"]
    r = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": cross_org_site_id,
            "asset_type": "inverter",
            "name": "Hijack-INV",
        },
    )
    assert r.status_code in (404, 422), (
        f"POST /api/v1/assets with cross-org site_id returned "
        f"{r.status_code}; expected 404 or 422. body={r.text[:300]}"
    )


# ---------------------------------------------------------------------------
# Organization-by-id isolation — highest-risk endpoints (an org is the
# multi-tenant boundary itself; leaking another org's row is the
# canonical "everyone sees everyone" failure mode).
# ---------------------------------------------------------------------------


async def test_get_organization_by_id_cross_org_returns_404(
    client, seeded_org, seeded_other_org, admin_headers,
):
    """Org-A admin attempts to GET org-B's org record by its UUID.
    Must return 404. A 200 here means every authenticated user can
    discover every other org's name + slug + settings by walking
    organization IDs."""
    other_org, _ = seeded_other_org
    r = await client.get(
        f"/api/v1/organizations/{other_org.id}", headers=admin_headers,
    )
    assert r.status_code == 404, (
        f"GET /api/v1/organizations/{other_org.id} as org-A returned "
        f"{r.status_code}; cross-org GET on the org boundary itself "
        f"must be 404. body={r.text[:300]}"
    )


async def test_patch_organization_by_id_cross_org_blocked(
    client, seeded_org, seeded_other_org, admin_headers, staff_headers,
):
    """Cross-org org PATCH must never succeed. Since the role-hardening arc,
    PATCH /organizations is staff-only, so a customer admin is blocked by role
    (403) before the org boundary; a staff caller (whose scope is their own
    org) still gets 404 on another tenant's org — the boundary itself holds."""
    other_org, _ = seeded_other_org
    body = {"name": "Hijacked"}
    admin_r = await client.patch(
        f"/api/v1/organizations/{other_org.id}", headers=admin_headers, json=body
    )
    assert admin_r.status_code == 403, admin_r.text
    staff_r = await client.patch(
        f"/api/v1/organizations/{other_org.id}", headers=staff_headers, json=body
    )
    assert staff_r.status_code == 404, (
        f"staff cross-org PATCH returned {staff_r.status_code}; the org "
        f"boundary itself must be 404. body={staff_r.text[:300]}"
    )


async def test_delete_organization_by_id_cross_org_blocked(
    client, seeded_org, seeded_other_org, admin_headers, staff_headers,
):
    """Cross-org org DELETE must never succeed (the catastrophic failure mode is
    silently deleting the wrong tenant). Customer admin → 403 (staff-only gate);
    staff → 404 (scoped to their own org)."""
    other_org, _ = seeded_other_org
    admin_r = await client.delete(
        f"/api/v1/organizations/{other_org.id}", headers=admin_headers,
    )
    assert admin_r.status_code == 403, admin_r.text
    staff_r = await client.delete(
        f"/api/v1/organizations/{other_org.id}", headers=staff_headers,
    )
    assert staff_r.status_code == 404, (
        f"staff cross-org DELETE returned {staff_r.status_code}; the org "
        f"boundary itself must be 404. body={staff_r.text[:300]}"
    )


# ---------------------------------------------------------------------------
# Drift-guard — every authenticated v1 route is covered by an isolation
# test (parametrized or explicit). When a new route lands, this test
# fails until the developer either adds it to KNOWN_ISOLATION_COVERED or
# writes an explicit cross-org assertion for it.
# ---------------------------------------------------------------------------


# Routes whose multi-tenant isolation is verified somewhere in
# `tests/test_multi_tenant_isolation.py` OR in the per-router test
# files that already had cross-org coverage before this sweep
# (test_sites.py, test_dashboard.py, test_organizations.py).
#
# Format: (HTTP method, path-with-placeholders). The path placeholders
# match the FastAPI route declarations (`{site_id}`, `{defect_id}`,
# etc.). Wildcards in path-only routes (e.g. clerk webhooks) appear as
# the raw string.
KNOWN_ISOLATION_COVERED: set[tuple[str, str]] = {
    # Sites
    ("GET", "/api/v1/sites"),
    ("POST", "/api/v1/sites"),
    ("GET", "/api/v1/sites/{site_id}"),
    ("PATCH", "/api/v1/sites/{site_id}"),
    ("DELETE", "/api/v1/sites/{site_id}"),
    # Site move to a sub-org (org-hierarchy PR 4) — both the site and the
    # target org must be in the caller's accessible tree (staff → any;
    # admin → own subtree): 404 non-accessible site, 422 non-accessible
    # target, 403 for non-admin. Tested in test_suborg_management.py.
    ("POST", "/api/v1/sites/{site_id}/move"),
    # Mobile sync (Phase 0 P0.2) — org-scoped + field_tech-assigned; cross-org
    # 404 tested in test_field_sync.py.
    ("GET", "/api/v1/field/sites/{site_id}/sync"),
    # Technician↔site assignments (mobile Phase 0) — org-scoped via
    # _verify_site_in_org; assignment + field_tech read enforcement tested in
    # test_site_access.py.
    ("GET", "/api/v1/sites/{site_id}/technicians"),
    ("POST", "/api/v1/sites/{site_id}/technicians"),
    ("DELETE", "/api/v1/sites/{site_id}/technicians/{user_id}"),
    # Contractors (EPC) — org-scoped CRUD; cross-org GET-by-id 404 + cross-org
    # site-assignment rejection tested in test_contractors.py.
    ("GET", "/api/v1/contractors"),
    ("POST", "/api/v1/contractors"),
    ("GET", "/api/v1/contractors/{contractor_id}"),
    ("PATCH", "/api/v1/contractors/{contractor_id}"),
    ("DELETE", "/api/v1/contractors/{contractor_id}"),
    # Inspections
    ("GET", "/api/v1/inspections"),
    ("POST", "/api/v1/inspections"),
    ("GET", "/api/v1/inspections/{inspection_id}"),
    ("PATCH", "/api/v1/inspections/{inspection_id}"),
    ("DELETE", "/api/v1/inspections/{inspection_id}"),
    # Defects
    ("GET", "/api/v1/defects"),
    ("POST", "/api/v1/defects"),
    ("GET", "/api/v1/defects/{defect_id}"),
    ("GET", "/api/v1/defects/{defect_id}/asset-path"),
    ("PATCH", "/api/v1/defects/{defect_id}"),
    ("DELETE", "/api/v1/defects/{defect_id}"),
    # POST /api/v1/defects/{defect_id}/photos handled by an existing
    # cross-tenant test in test_defect_photo_endpoint.py.
    ("POST", "/api/v1/defects/{defect_id}/photos"),
    # Customer-visibility toggle (org-hierarchy PR 5) — require_staff (staff
    # span all orgs by design); a non-staff caller is 403. Publish/unpublish
    # a defect from the customer's view. Tested in test_defect_visibility.py.
    ("POST", "/api/v1/defects/{defect_id}/visibility"),
    # Assets
    ("GET", "/api/v1/assets"),
    ("POST", "/api/v1/assets"),
    ("GET", "/api/v1/assets/{asset_id}"),
    ("PATCH", "/api/v1/assets/{asset_id}"),
    ("DELETE", "/api/v1/assets/{asset_id}"),
    # Reports (nested under inspections). Sync POST /reports removed
    # 2026-07-01 in the async-render cleanup PR; enqueue is on the
    # jobs endpoint below.
    ("GET", "/api/v1/inspections/{inspection_id}/reports"),
    ("GET", "/api/v1/reports/{report_id}"),
    # Acceptance grade (nested under inspections). Org scoping enforced at the
    # service layer (compute_inspection_acceptance's Site.organization_id join
    # → 404 cross-org); tested in
    # test_acceptance_service.py::test_compute_acceptance_cross_org_404.
    ("GET", "/api/v1/inspections/{inspection_id}/acceptance"),
    # EPC punch-list CSV (nested under inspections). Org scoping enforced in
    # punch_list_service (Site.organization_id join → 404 cross-org); tested in
    # test_punch_list.py::test_punch_list_cross_org_404.
    ("GET", "/api/v1/inspections/{inspection_id}/punch-list.csv"),
    # EPC punch-list PDF — same service/scoping as the CSV; cross-org 404
    # tested in test_punch_list.py.
    ("GET", "/api/v1/inspections/{inspection_id}/punch-list.pdf"),
    # Correlation (nested under sites)
    ("POST", "/api/v1/sites/{site_id}/inverter-data"),
    ("GET", "/api/v1/sites/{site_id}/correlation"),
    # YoY trend (nested under sites) — cross-org isolation exercised in
    # tests/test_site_yoy.py::test_cross_org_returns_404. Org scoping
    # enforced at the service layer (`Site.organization_id` check
    # before any defect aggregation runs).
    ("GET", "/api/v1/sites/{site_id}/yoy"),
    # Dashboard (single endpoint — covered by test_dashboard.py)
    ("GET", "/api/v1/dashboard/portfolio"),
    # Notifications feed — derived, org-scoped via accessible_org_ids
    # (covered by test_notifications.py). /unread-count and /mark-read
    # resolve to the caller's own org/user by definition.
    ("GET", "/api/v1/notifications"),
    ("GET", "/api/v1/notifications/unread-count"),
    ("POST", "/api/v1/notifications/mark-read"),
    # Documents hub — derived aggregation, org+site-scoped via
    # accessible_org_ids + visible_site_ids (covered by test_documents.py).
    ("GET", "/api/v1/documents"),
    # Organizations
    ("GET", "/api/v1/organizations"),
    ("POST", "/api/v1/organizations"),
    ("GET", "/api/v1/organizations/me"),
    ("POST", "/api/v1/organizations/me/logo"),
    # /me endpoint resolves to the caller's org by definition → no
    # cross-tenant surface. PATCH/DELETE missing from /me but the
    # by-id routes below are the high-risk ones.
    ("GET", "/api/v1/organizations/{organization_id}"),
    ("PATCH", "/api/v1/organizations/{organization_id}"),
    ("DELETE", "/api/v1/organizations/{organization_id}"),
    # Sub-org management (org-hierarchy PR 4) — list is gated by
    # accessible_org_ids (404 for an inaccessible parent); create is gated
    # by _authorize_manage_hierarchy (staff or the parent-org's own admin,
    # 403 otherwise) + depth<=2 / unique-slug (409). Cross-org 403/404/409
    # tested in test_suborg_management.py.
    ("GET", "/api/v1/organizations/{organization_id}/sub-orgs"),
    ("POST", "/api/v1/organizations/{parent_organization_id}/sub-orgs"),
    # Feedback — POST-only; multi-tenant N/A (operator-facing feedback
    # is scoped at write time by the authenticated user's org).
    ("POST", "/api/v1/feedback"),
    # Audit log — admin-only read surface. Cross-org isolation is
    # exercised in test_audit_log_endpoint.py
    # (test_list_isolation_org_a_doesnt_see_org_b +
    # test_get_entry_cross_org_returns_404).
    ("GET", "/api/v1/audit-log"),
    ("GET", "/api/v1/audit-log/{entry_id}"),
    # Users — current-user endpoint. Multi-tenant N/A: returns only the
    # caller's own user row (loaded from the bearer token by
    # `get_current_user`); there is no path parameter to attack across
    # orgs. Org-membership is exposed in the response so the frontend
    # can role-gate UI, but the row identity itself comes from the
    # authenticated session, not from user input.
    ("GET", "/api/v1/users/me"),
    # Self-service notification preferences — loads/mutates only the caller's
    # own row (resolved from the token), no cross-tenant surface. Tested in
    # test_users_endpoint.py.
    ("PATCH", "/api/v1/users/me"),
    # Org user list (admin-gated; org-scoped by user.organization_id) — used by
    # the site-technicians assignment UI. Tested in test_users_list.py.
    ("GET", "/api/v1/users"),
    # Team management (admin, caller's own org only). Invite creates a pending
    # user in user.organization_id; manage loads the target scoped to
    # user.organization_id (404 cross-org). Tested in test_team_management.py.
    ("POST", "/api/v1/users/invite"),
    ("PATCH", "/api/v1/users/{user_id}"),
    # Assign a user to a sub-org node (org-hierarchy PR 4b) — both the user's
    # current org and the target must be in the caller's accessible tree
    # (staff → any; admin → own subtree): 404 non-accessible user, 422
    # non-accessible target, 403 non-admin. Tested in test_user_assignment.py.
    ("POST", "/api/v1/users/{user_id}/move"),
    # Substation-defect batch ingestion. Multi-tenant isolation
    # enforced inside `defect_service.batch_ingest_substation_defects`
    # via the `Inspection JOIN Site WHERE Site.organization_id = :org`
    # check at the top — same pattern as the other inspection-scoped
    # endpoints. Role-gated to admin/analyst at the dependency layer.
    ("POST", "/api/v1/inspections/{inspection_id}/substation-defects"),
    # Edge->cloud detection-findings batch ingestion (ADR-0033 PR-3).
    # Same isolation pattern as substation-defects immediately above
    # (`Inspection JOIN Site WHERE Site.organization_id = :org`, checked
    # before any row insert — including before the publishability hard
    # gate's own 404 path is reachable). Role-gated to admin/analyst.
    # Cross-org 404 covered by
    # tests/test_detection_findings_ingest.py::test_cross_org_inspection_returns_404.
    ("POST", "/api/v1/inspections/{inspection_id}/detection-findings"),
    # Edge->cloud inspection handshake (ADR-0033 PR-4b). Unlike every
    # other inspection-scoped route there is no `inspection_id` in the URL
    # to resolve the org from — creating that row is the point — so the
    # org comes from the *target site*, never from a caller-asserted
    # value: a human's org is their own token's, verified against the site
    # by `inspection_service._verify_site_in_org` (404 on a site outside
    # it); a service-token caller has no user row, so the org is derived
    # from the site via `inspection_service.resolve_org_for_site` (404 on
    # an unknown site). Role-gated admin/analyst via
    # `require_role_or_service`. Cross-org 404 covered by
    # tests\test_inspection_resolve.py::test_human_resolve_cross_org_site_404s
    # (+ ::test_human_resolve_unknown_site_404s,
    # ::test_service_token_unknown_site_404s).
    ("POST", "/api/v1/inspections/resolve"),
    # Clerk webhooks — webhook endpoint authenticated by Clerk
    # signature; multi-tenant N/A (creates orgs / users, doesn't read
    # cross-tenant data). Path is `/clerk/webhook` (singular) per
    # `app/api/v1/clerk_webhooks.py:router`.
    ("POST", "/api/v1/clerk/webhook"),
    # Leads (Move #2 PR β) — free-first-flight intake.
    # POST is public + pre-customer (no auth, no org context); the lead
    # exists before any Organization row. Multi-tenant N/A: nothing to
    # isolate; the row is owned by the platform until a founder review
    # converts it to a customer.
    # GET + PATCH (triage) are staff-only (require_staff) + intentionally
    # cross-org: the Terranova team reviewing leads sees + triages everyone's
    # submission. Gated on is_platform_staff, NOT require_role('admin') (a
    # customer-org admin must not see/triage other tenants' leads). Multi-tenant
    # N/A by design.
    ("POST", "/api/v1/leads/free-flight-request"),
    ("GET", "/api/v1/leads"),
    ("PATCH", "/api/v1/leads/{lead_id}"),
    # Rate-limit probe (#906) — staff-only (require_staff), reads NOTHING
    # from the database: it echoes the request's own X-Forwarded-For header,
        # header model can be measured. No org data in or out. Multi-tenant N/A;
    # tests/test_rate_limit.py asserts 401 anonymous / 403 customer roles.
    ("GET", "/api/v1/ops/client-ip"),
    # In-app customer onboarding (customer-onboarding-2026-07-11.md PR 3) —
    # staff-only (require_staff) + inherently cross-org: it CREATES a new
    # customer org + its first (pending) user. There is no caller org to
    # isolate against; the whole point is to mint a new tenant. Multi-tenant
    # N/A by design, mirroring the leads/quotes staff-cross-org precedent.
    ("POST", "/api/v1/onboarding/customer"),
    # Report-jobs (async PDF render, 2026-06-30 late) — enqueue is
    # org-scoped via _verify_inspection_in_org; poll is org-scoped via
    # get_job. Cross-org returns 404 per the info-theoretic pattern.
    ("POST", "/api/v1/inspections/{inspection_id}/reports/jobs"),
    ("GET", "/api/v1/reports/jobs/{job_id}"),
    # Quotes (Quote arc PR β.1) — sales-team-on-site quote workflow.
    # All routes staff-only (require_staff) + intentionally cross-org:
    # quotes pre-date Organization rows (the customer typically doesn't
    # have an account when the quote is generated) and the Terranova team
    # reviewing quotes sees everyone's submission. Gated on
    # is_platform_staff, NOT require_role('admin') (PR 3 migration — a
    # customer-org admin must not see other tenants' quotes). Multi-tenant
    # N/A by design — mirrors the leads staff-cross-org precedent.
    ("POST", "/api/v1/quotes"),
    ("GET", "/api/v1/quotes"),
    ("GET", "/api/v1/quotes/{quote_id}"),
    ("PATCH", "/api/v1/quotes/{quote_id}"),
    ("GET", "/api/v1/quotes/{quote_id}/pdf"),
    # Pricing preview. The STRONGEST N/A on this list: it is a pure function of
    # the numbers in the request body — capacity, inspection count, mileage —
    # and reads no table, so there is no tenant data for it to leak. It takes no
    # session at all, which is the structural reason rather than a promise.
    # Staff-gated like its siblings so the pricing model cannot be probed by
    # sweeping capacities against it.
    ("POST", "/api/v1/quotes/preview"),
    # Customer-facing quote view + e-sign (org-hierarchy PR 6) — these ARE
    # org-scoped (unlike the staff cross-org endpoints above): a quote is only
    # visible/acceptable once staff attach it to an org, and reads/accept
    # filter by the caller's accessible_org_ids (404 for a quote outside the
    # tree, 409 if not 'sent'/expired, accept is admin-only). Tested in
    # test_quote_esign.py.
    ("GET", "/api/v1/quotes/mine"),
    ("GET", "/api/v1/quotes/mine/{quote_id}"),
    ("GET", "/api/v1/quotes/mine/{quote_id}/pdf"),
    ("POST", "/api/v1/quotes/mine/{quote_id}/accept"),
    # Invoices (org-hierarchy PR 7). Staff cross-org management (create,
    # from-quote, list, status PATCH) is require_staff — multi-tenant N/A by
    # design, like quotes/leads. The customer /mine reads ARE org-scoped
    # (filter by accessible_org_ids → 404 outside the tree). Tested in
    # test_invoices.py.
    ("POST", "/api/v1/invoices"),
    ("POST", "/api/v1/invoices/from-quote/{quote_id}"),
    ("GET", "/api/v1/invoices"),
    ("PATCH", "/api/v1/invoices/{invoice_id}"),
    ("GET", "/api/v1/invoices/mine"),
    ("GET", "/api/v1/invoices/mine/{invoice_id}"),
    # Invoice PDF (org-hierarchy PR 10) — org-scoped via get_for_org
    # (accessible_org_ids), 404 outside the caller's tree. Tested in
    # test_invoice_pdf.py.
    ("GET", "/api/v1/invoices/mine/{invoice_id}/pdf"),
    # Pilots (managed-flight marketplace, Move #4 PR α.1) — the pilot
    # directory is PLATFORM-scoped, not org-scoped: pilots are shared
    # across every customer org and matched to a site by service radius.
    # Multi-tenant N/A by design — there is no per-org pilot data to
    # isolate; org A and org B see the identical directory (asserted by
    # test_pilots.py::test_pilots_are_platform_shared_across_orgs). Both
    # routes are read-only. When the org-scoped dispatch/request-flow
    # ships (PR α.2), those endpoints WILL carry org-scoping + a cross-org
    # 404 test.
    ("GET", "/api/v1/pilots"),
    ("GET", "/api/v1/pilots/available"),
    # Managed-flight request (Move #4 PR α.2 + γ) — org-scoped: the inspection
    # must belong to the caller's org (Site-join → 404 cross-org). Asserted by
    # test_managed_flight.py::test_request_cross_org_inspection_returns_404 and
    # ::test_get_cross_org_returns_404.
    ("POST", "/api/v1/inspections/{inspection_id}/managed-flight-request"),
    ("GET", "/api/v1/inspections/{inspection_id}/managed-flight-request"),
    # Pilot self-service portal (Move #4 PR δ.1) — authenticated by
    # `get_current_pilot` (a PLATFORM-scoped pilot identity, NOT
    # `get_current_user`), so the org-based cross-tenant model doesn't apply.
    # The isolation axis here is PILOT-scoping: every read is filtered to the
    # authenticated pilot's own `pilot_id`, so a pilot sees only their own
    # dispatch queue and never another pilot's. Asserted by
    # test_pilot_portal.py::test_requests_scoped_to_pilot_not_leaking_other_pilot
    # (+ auth-rejection tests for user tokens / unknown / inactive pilots).
    # Pilots deliberately see their dispatches across ALL customer orgs
    # (platform-scoped), verified by ::test_requests_visible_across_customer_orgs.
    ("GET", "/api/v1/pilot/me"),
    ("GET", "/api/v1/pilot/requests"),
    # Pilot lifecycle actions (Move #4 PR δ.2) — same pilot-scoping axis: each
    # action loads the request WHERE pilot_id == the authenticated pilot (404
    # otherwise, so a pilot can't act on — or even confirm the existence of —
    # another pilot's request), then guards the state machine (409 on an
    # illegal transition). Asserted by test_pilot_actions.py
    # (::test_action_on_other_pilots_request_404 + the transition-guard tests).
    ("POST", "/api/v1/pilot/requests/{request_id}/accept"),
    ("POST", "/api/v1/pilot/requests/{request_id}/decline"),
    ("POST", "/api/v1/pilot/requests/{request_id}/complete"),
}


# HTTP methods that carry a request we care about isolating. HEAD/OPTIONS
# are excluded (no tenant data flows through them), matching what the
# previous `route.methods - {"HEAD", "OPTIONS"}` collector did.
_ISOLATED_HTTP_METHODS = frozenset({"get", "put", "post", "delete", "patch", "trace"})

# A few routes that have existed for many releases. If the collector stops
# seeing THESE, it has stopped seeing the app — not the routes.
_COLLECTOR_SENTINELS = frozenset({
    ("GET", "/api/v1/sites"),
    ("POST", "/api/v1/sites"),
    ("GET", "/api/v1/inspections"),
})


def _collect_v1_routes() -> set[tuple[str, str]]:
    """Every ``(METHOD, path)`` the app exposes under ``/api/v1/``.

    Reads the **OpenAPI schema** rather than walking ``app.routes``.
    That is not a stylistic choice — it is the fix for a silent failure:

    FastAPI 0.140 changed ``include_router`` to insert a single opaque
    ``_IncludedRouter`` object into ``app.routes`` instead of flattening
    the child routes into the parent. ``_IncludedRouter`` exposes no
    ``.path``, no ``.methods`` and no ``.routes``, so the previous flat
    iteration collected **zero** ``/api/v1/`` routes. ``missing = found -
    KNOWN`` over an empty ``found`` is always empty, so this drift-guard
    passed vacuously — which is exactly how ``POST
    /api/v1/inspections/resolve`` (ADR-0033 PR-4b) reached main with no
    entry in `KNOWN_ISOLATION_COVERED`. The backend pins only
    ``fastapi>=0.115.0``, so CI floats to the newest release and picked
    the change up silently.

    ``app.openapi()`` is public, supported API and reports the same 99
    pairs the old flat walk produced on FastAPI 0.136. The one thing it
    would miss is a route declared ``include_in_schema=False``; no v1
    route does that today, and such a route would be caught by
    :func:`test_route_collector_actually_sees_the_app` losing sentinels
    only if it removed them, so pair this with a code-review habit:
    hiding a v1 route from the schema also hides it from this guard.
    """
    from app.main import create_app

    schema = create_app().openapi()
    return {
        (method.upper(), path)
        for path, operations in schema.get("paths", {}).items()
        if path.startswith("/api/v1/")
        for method in operations
        if method.lower() in _ISOLATED_HTTP_METHODS
    }


def test_route_collector_actually_sees_the_app():
    """Anti-vacuity guard for the two drift-guards below.

    Both of them compare the live route set against
    `KNOWN_ISOLATION_COVERED`. If the collector silently stops seeing
    routes — a framework change to how routers are mounted, an import
    error swallowed into an empty schema — the "new route lacks
    coverage" assertion below can no longer fail, and multi-tenant
    review quietly stops happening. That is not hypothetical: it is
    exactly what FastAPI 0.140 did to the previous collector (see
    :func:`_collect_v1_routes`).

    So assert the collector still sees the app at all, before trusting
    anything it says.
    """
    found = _collect_v1_routes()

    assert found, (
        "The v1 route collector found NOTHING. The multi-tenant isolation "
        "drift-guard is therefore vacuous — it cannot fail, and every new "
        "route is silently escaping multi-tenant review. This usually means "
        "the web framework changed how routes are exposed (FastAPI 0.140 did "
        "exactly this). Fix `_collect_v1_routes`, do NOT skip this test."
    )
    missing_sentinels = _COLLECTOR_SENTINELS - found
    assert not missing_sentinels, (
        "The v1 route collector no longer sees long-standing routes:\n  "
        + "\n  ".join(f"{m} {p}" for m, p in sorted(missing_sentinels))
        + "\n\nEither those routes were deliberately removed (update "
        "`_COLLECTOR_SENTINELS`) or the collector is under-reporting, which "
        "would make the isolation drift-guard partially vacuous."
    )


def test_every_authenticated_route_has_isolation_coverage():
    """Drift-guard: every authenticated route on the v1 router must
    appear in `KNOWN_ISOLATION_COVERED`. Adding a new route requires
    either an explicit cross-org assertion in this file or a documented
    "multi-tenant N/A" entry in the set with a code comment explaining
    why.

    Fails loudly with the exact route the developer forgot, so a
    schema-extension PR can't silently bypass multi-tenant review.
    """
    missing = _collect_v1_routes() - KNOWN_ISOLATION_COVERED
    assert not missing, (
        "New authenticated v1 routes lack documented multi-tenant "
        "isolation coverage:\n  "
        + "\n  ".join(f"{m} {p}" for m, p in sorted(missing))
        + "\n\nAdd them to `KNOWN_ISOLATION_COVERED` after either "
        "writing a cross-org test in tests/test_multi_tenant_isolation.py "
        "OR documenting a 'multi-tenant N/A' rationale (e.g. webhook "
        "endpoint, public health check)."
    )


def test_isolation_coverage_set_has_no_stale_entries():
    """The reverse direction: every entry in `KNOWN_ISOLATION_COVERED`
    must correspond to a route that actually exists.

    Keeps the set honest as routes are renamed or removed — a stale
    entry is a claim of multi-tenant review over something that isn't
    there, and it would silently pre-authorise a future route that
    happens to reuse the path.

    It is also a second line of defence against a vacuous collector: if
    `_collect_v1_routes` ever returns an empty (or badly truncated) set,
    every entry here becomes "stale" and this fails loudly, even if
    :func:`test_route_collector_actually_sees_the_app` were removed.
    """
    stale = KNOWN_ISOLATION_COVERED - _collect_v1_routes()
    assert not stale, (
        "`KNOWN_ISOLATION_COVERED` lists routes the app no longer exposes:\n  "
        + "\n  ".join(f"{m} {p}" for m, p in sorted(stale))
        + "\n\nIf these routes were removed or renamed, drop/update the "
        "entries. If they still exist, the route collector is "
        "under-reporting — see `_collect_v1_routes`."
    )
