"""Report-job endpoint tests: enqueue + poll + multi-tenant isolation."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.db.models import (
    Inspection, InspectionStatus, Site, VerticalType,
)


async def _seed_inspection_in_org(db, org, name: str = "Test Site") -> Inspection:
    site = Site(
        id=uuid4(), organization_id=org.id, name=name,
        vertical=VerticalType.SOLAR, capacity_mw=50.0,
    )
    db.add(site)
    inspection = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(inspection)
    await db.commit()
    return inspection


async def test_enqueue_report_job_admin_returns_202_and_job_id(
    client, db, seeded_org, admin_headers
):
    org, admin, _ = seeded_org
    inspection = await _seed_inspection_in_org(db, org)

    r = await client.post(
        f"/api/v1/inspections/{inspection.id}/reports/jobs",
        headers=admin_headers,
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert "job_id" in body
    assert body["status"] == "pending"


async def test_enqueue_report_job_cross_org_404(
    client, db, seeded_org, seeded_other_org, admin_headers
):
    _, _, _ = seeded_org
    other_org, _ = seeded_other_org
    inspection = await _seed_inspection_in_org(db, other_org, "Other Org Site")

    # Caller is admin@test.dev (seeded_org's admin); trying to enqueue
    # for other_org's inspection should return 404 not 403.
    r = await client.post(
        f"/api/v1/inspections/{inspection.id}/reports/jobs",
        headers=admin_headers,
    )
    assert r.status_code == 404


async def test_enqueue_report_job_anonymous_401(client, seeded_org, db):
    org, _, _ = seeded_org
    inspection = await _seed_inspection_in_org(db, org)
    r = await client.post(f"/api/v1/inspections/{inspection.id}/reports/jobs")
    assert r.status_code == 401


async def test_poll_job_returns_current_status(
    client, db, seeded_org, admin_headers
):
    org, admin, _ = seeded_org
    inspection = await _seed_inspection_in_org(db, org)

    # Enqueue via endpoint so the API path is exercised.
    enq = await client.post(
        f"/api/v1/inspections/{inspection.id}/reports/jobs",
        headers=admin_headers,
    )
    job_id = enq.json()["job_id"]

    poll = await client.get(f"/api/v1/reports/jobs/{job_id}", headers=admin_headers)
    assert poll.status_code == 200, poll.text
    body = poll.json()
    assert body["id"] == job_id
    assert body["status"] == "pending"
    assert body["report_id"] is None
    assert body["error_message"] is None
    assert body["attempt_count"] == 0


async def test_poll_missing_job_returns_404(client, seeded_org, admin_headers):
    r = await client.get("/api/v1/reports/jobs/999999", headers=admin_headers)
    assert r.status_code == 404


async def test_poll_cross_org_returns_404(
    client, db, seeded_org, seeded_other_org, admin_headers, other_headers
):
    org, _, _ = seeded_org
    inspection = await _seed_inspection_in_org(db, org)

    # Enqueue as seeded_org admin.
    enq = await client.post(
        f"/api/v1/inspections/{inspection.id}/reports/jobs",
        headers=admin_headers,
    )
    job_id = enq.json()["job_id"]

    # Poll as other_org user — 404, NOT 403 (info-theoretic isolation).
    other_org, _ = seeded_other_org
    poll = await client.get(f"/api/v1/reports/jobs/{job_id}", headers=other_headers)
    assert poll.status_code == 404


async def test_poll_job_anonymous_401(client, seeded_org, admin_headers, db):
    org, _, _ = seeded_org
    inspection = await _seed_inspection_in_org(db, org)
    enq = await client.post(
        f"/api/v1/inspections/{inspection.id}/reports/jobs",
        headers=admin_headers,
    )
    job_id = enq.json()["job_id"]
    r = await client.get(f"/api/v1/reports/jobs/{job_id}")
    assert r.status_code == 401
