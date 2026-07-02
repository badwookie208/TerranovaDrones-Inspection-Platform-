"""Integration tests for GET /api/v1/sites/{site_id}/yoy.

Covers: aggregation correctness (per-inspection counts, severity mix,
critical-count derivation, annual loss sum), chronological ordering,
PROCESSED-only filter, delta math (latest vs previous, percent
handling for zero-previous edge), the auth contract, and multi-tenant
isolation (cross-org 404 not 403).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import pytest_asyncio

from app.db.models import (
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    Site,
    VerticalType,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _seed_site(db, org_id, name="Acme Solar"):
    site = Site(
        organization_id=org_id,
        name=name,
        vertical=VerticalType.SOLAR,
        capacity_mw=50,
    )
    db.add(site)
    await db.flush()
    return site


async def _seed_inspection(
    db, site_id, *, days_ago: int, status=InspectionStatus.PROCESSED,
    inspection_type: str = "routine",
):
    insp = Inspection(
        site_id=site_id,
        inspection_date=_utcnow() - timedelta(days=days_ago),
        status=status,
        inspection_type=inspection_type,
    )
    db.add(insp)
    await db.flush()
    return insp


async def _seed_defect(
    db, inspection_id, defect_type_id, *,
    severity: int, loss_usd: float = 0.0,
):
    db.add(Defect(
        inspection_id=inspection_id,
        defect_type_id=defect_type_id,
        severity=severity,
        status=DefectStatus.NEW,
        affected_module_count=1,
        estimated_annual_loss_usd=loss_usd,
    ))


@pytest_asyncio.fixture
async def site_with_three_inspections(db, seeded_org, seeded_defect_types):
    """One site with 3 PROCESSED inspections (chronological):
        run1 (450 days ago): 2 defects (sev 2 + sev 4), loss = 300
        run2 (180 days ago): 5 defects (sev 2 + sev 3 + sev 4×2 + sev 5), loss = 4200
        run3 ( 10 days ago): 3 defects (sev 3 + sev 4 + sev 5), loss = 3000
    The trend shows worsening then partially recovering.
    """
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id, "Trend Site")

    dt_multi = seeded_defect_types["hotspot_multi"]
    dt_outage = seeded_defect_types["string_outage"]
    dt_soil = seeded_defect_types["soiling"]

    run1 = await _seed_inspection(db, site.id, days_ago=450)
    await _seed_defect(db, run1.id, dt_soil.id, severity=2, loss_usd=100)
    await _seed_defect(db, run1.id, dt_multi.id, severity=4, loss_usd=200)

    run2 = await _seed_inspection(db, site.id, days_ago=180)
    await _seed_defect(db, run2.id, dt_soil.id, severity=2, loss_usd=100)
    await _seed_defect(db, run2.id, dt_multi.id, severity=3, loss_usd=400)
    await _seed_defect(db, run2.id, dt_multi.id, severity=4, loss_usd=800)
    await _seed_defect(db, run2.id, dt_multi.id, severity=4, loss_usd=900)
    await _seed_defect(db, run2.id, dt_outage.id, severity=5, loss_usd=2000)

    run3 = await _seed_inspection(db, site.id, days_ago=10)
    await _seed_defect(db, run3.id, dt_multi.id, severity=3, loss_usd=300)
    await _seed_defect(db, run3.id, dt_multi.id, severity=4, loss_usd=700)
    await _seed_defect(db, run3.id, dt_outage.id, severity=5, loss_usd=2000)

    await db.commit()
    return site, [run1, run2, run3]


@pytest.mark.asyncio
async def test_returns_chronological_inspection_points(
    client, admin_headers, site_with_three_inspections,
):
    site, runs = site_with_three_inspections
    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    assert r.status_code == 200, r.text

    body = r.json()
    assert body["site_id"] == str(site.id)
    assert body["site_name"] == "Trend Site"
    insps = body["inspections"]
    assert len(insps) == 3

    dates = [p["inspection_date"] for p in insps]
    assert dates == sorted(dates), "inspections must be oldest-first"

    assert insps[0]["defect_count"] == 2
    assert insps[1]["defect_count"] == 5
    assert insps[2]["defect_count"] == 3


@pytest.mark.asyncio
async def test_severity_mix_per_inspection(
    client, admin_headers, site_with_three_inspections,
):
    site, _ = site_with_three_inspections
    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    insps = r.json()["inspections"]

    # run2: sev 2×1 + sev 3×1 + sev 4×2 + sev 5×1
    mix2 = insps[1]["severity_mix"]
    assert mix2 == {"1": 0, "2": 1, "3": 1, "4": 2, "5": 1}

    # run3: sev 3×1 + sev 4×1 + sev 5×1
    mix3 = insps[2]["severity_mix"]
    assert mix3 == {"1": 0, "2": 0, "3": 1, "4": 1, "5": 1}


@pytest.mark.asyncio
async def test_critical_count_is_sev4_plus_sev5(
    client, admin_headers, site_with_three_inspections,
):
    site, _ = site_with_three_inspections
    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    insps = r.json()["inspections"]
    assert insps[0]["critical_count"] == 1  # one sev-4
    assert insps[1]["critical_count"] == 3  # two sev-4 + one sev-5
    assert insps[2]["critical_count"] == 2  # one sev-4 + one sev-5


@pytest.mark.asyncio
async def test_annual_loss_summed_per_inspection(
    client, admin_headers, site_with_three_inspections,
):
    site, _ = site_with_three_inspections
    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    insps = r.json()["inspections"]
    assert insps[0]["estimated_annual_loss_usd"] == 300.0
    assert insps[1]["estimated_annual_loss_usd"] == 4200.0
    assert insps[2]["estimated_annual_loss_usd"] == 3000.0


@pytest.mark.asyncio
async def test_delta_latest_minus_previous(
    client, admin_headers, site_with_three_inspections,
):
    site, _ = site_with_three_inspections
    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    delta = r.json()["delta"]
    assert delta is not None
    # run3 vs run2: count 3-5 = -2; loss 3000-4200 = -1200; crit 2-3 = -1
    assert delta["defect_count_change"] == -2
    assert delta["estimated_annual_loss_change_usd"] == pytest.approx(-1200.0)
    assert delta["critical_count_change"] == -1
    assert delta["defect_count_pct_change"] == pytest.approx(-40.0)
    assert delta["estimated_annual_loss_pct_change"] == pytest.approx(
        (-1200.0 / 4200.0) * 100.0
    )


@pytest.mark.asyncio
async def test_single_inspection_yields_null_delta(
    client, admin_headers, db, seeded_org, seeded_defect_types,
):
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id, "First-time Site")
    run = await _seed_inspection(db, site.id, days_ago=5)
    await _seed_defect(
        db, run.id, seeded_defect_types["soiling"].id,
        severity=2, loss_usd=100,
    )
    await db.commit()

    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    body = r.json()
    assert len(body["inspections"]) == 1
    assert body["delta"] is None


@pytest.mark.asyncio
async def test_site_with_no_inspections_returns_empty(
    client, admin_headers, db, seeded_org,
):
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id, "No-Inspection Site")
    await db.commit()

    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    body = r.json()
    assert body["inspections"] == []
    assert body["delta"] is None


@pytest.mark.asyncio
async def test_draft_inspections_excluded(
    client, admin_headers, db, seeded_org, seeded_defect_types,
):
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id, "Drafts Site")
    # One processed, one draft — only processed should appear.
    proc = await _seed_inspection(db, site.id, days_ago=30)
    draft = await _seed_inspection(
        db, site.id, days_ago=5, status=InspectionStatus.DRAFT,
    )
    dt = seeded_defect_types["soiling"]
    await _seed_defect(db, proc.id, dt.id, severity=2, loss_usd=100)
    await _seed_defect(db, draft.id, dt.id, severity=5, loss_usd=9999)
    await db.commit()

    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    insps = r.json()["inspections"]
    assert len(insps) == 1
    assert insps[0]["estimated_annual_loss_usd"] == 100.0


@pytest.mark.asyncio
async def test_pct_change_null_when_previous_count_is_zero(
    client, admin_headers, db, seeded_org, seeded_defect_types,
):
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id, "Was-Clean Site")
    # First inspection: zero defects (clean site).
    await _seed_inspection(db, site.id, days_ago=200)
    # Second inspection: 3 defects appear. Previous count was 0 →
    # pct_change must be None (no division by zero).
    run2 = await _seed_inspection(db, site.id, days_ago=5)
    dt = seeded_defect_types["soiling"]
    for _ in range(3):
        await _seed_defect(db, run2.id, dt.id, severity=2, loss_usd=50)
    await db.commit()

    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    delta = r.json()["delta"]
    assert delta["defect_count_change"] == 3
    assert delta["defect_count_pct_change"] is None
    assert delta["estimated_annual_loss_change_usd"] == pytest.approx(150.0)
    assert delta["estimated_annual_loss_pct_change"] is None


@pytest.mark.asyncio
async def test_missing_site_returns_404(client, admin_headers, seeded_org):
    fake_id = uuid4()
    r = await client.get(f"/api/v1/sites/{fake_id}/yoy", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_cross_org_returns_404(
    client, admin_headers, other_headers, db,
    seeded_org, seeded_other_org,
):
    other_org, _ = seeded_other_org
    # other-org owns the site.
    site = await _seed_site(db, other_org.id, "Other Org Site")
    await db.commit()

    # admin (org A) hits other org's site → must 404 (not 403).
    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_requires_auth(client, db, seeded_org):
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id)
    await db.commit()
    r = await client.get(f"/api/v1/sites/{site.id}/yoy")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_post_commissioning_inspection_flagged_as_baseline(
    client, admin_headers, db, seeded_org,
):
    """The post-commissioning inspection is flagged is_baseline; routine
    follow-ups are not. (The series is chronological, so the baseline is
    naturally the first point.)"""
    org, _, _ = seeded_org
    site = await _seed_site(db, org.id)
    await _seed_inspection(
        db, site.id, days_ago=400, inspection_type="post_commissioning",
    )
    await _seed_inspection(db, site.id, days_ago=30, inspection_type="routine")
    await db.commit()

    r = await client.get(f"/api/v1/sites/{site.id}/yoy", headers=admin_headers)
    assert r.status_code == 200, r.text
    insps = r.json()["inspections"]
    assert len(insps) == 2
    assert insps[0]["is_baseline"] is True   # oldest = commissioning baseline
    assert insps[1]["is_baseline"] is False  # routine follow-up
