"""Dashboard endpoint tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest_asyncio

from app.db.models import (
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    InspectionType,
    Report,
    Site,
    VerticalType,
)


@pytest_asyncio.fixture
async def dashboard_world(db, seeded_org, seeded_defect_types):
    """Build a small dashboard scenario:
    - 2 sites
    - 2 inspections (recent, processed)
    - 5 defects across severities + statuses
    - 1 report
    """
    org, _, _ = seeded_org
    now = datetime.now(timezone.utc)

    site_a = Site(
        organization_id=org.id,
        name="Site A (high loss)",
        vertical=VerticalType.SOLAR,
        capacity_mw=100,
    )
    site_b = Site(
        organization_id=org.id,
        name="Site B (clean)",
        vertical=VerticalType.SOLAR,
        capacity_mw=50,
    )
    db.add_all([site_a, site_b])
    await db.flush()

    insp_a = Inspection(
        site_id=site_a.id,
        inspection_date=now - timedelta(days=2),
        status=InspectionStatus.PROCESSED,
    )
    insp_b = Inspection(
        site_id=site_b.id,
        inspection_date=now - timedelta(days=5),
        status=InspectionStatus.PROCESSED,
    )
    db.add_all([insp_a, insp_b])
    await db.flush()

    dt_multi = seeded_defect_types["hotspot_multi"]
    dt_outage = seeded_defect_types["string_outage"]
    dt_soil = seeded_defect_types["soiling"]

    # Site A: 1 critical (sev 5), 1 high (sev 4), 1 medium (sev 3), 1 resolved (sev 4 — should not count as "open critical")
    # Site B: 1 low (sev 2)
    db.add_all([
        Defect(
            inspection_id=insp_a.id,
            defect_type_id=dt_outage.id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=10,
            estimated_annual_loss_usd=5000.0,
        ),
        Defect(
            inspection_id=insp_a.id,
            defect_type_id=dt_multi.id,
            severity=4,
            status=DefectStatus.ACKNOWLEDGED,
            affected_module_count=3,
            estimated_annual_loss_usd=1200.0,
        ),
        Defect(
            inspection_id=insp_a.id,
            defect_type_id=dt_multi.id,
            severity=3,
            status=DefectStatus.NEW,
            affected_module_count=2,
            estimated_annual_loss_usd=400.0,
        ),
        Defect(
            inspection_id=insp_a.id,
            defect_type_id=dt_multi.id,
            severity=4,
            status=DefectStatus.RESOLVED,
            affected_module_count=1,
            estimated_annual_loss_usd=999.0,
        ),
        Defect(
            inspection_id=insp_b.id,
            defect_type_id=dt_soil.id,
            severity=2,
            status=DefectStatus.NEW,
            affected_module_count=4,
            estimated_annual_loss_usd=80.0,
        ),
    ])

    db.add(
        Report(
            inspection_id=insp_a.id,
            version=1,
            pdf_url="s3://demo/report.pdf",
        )
    )
    await db.commit()
    return {"site_a": site_a, "site_b": site_b}


async def test_portfolio_kpis(client, admin_headers, dashboard_world):
    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()

    assert body["total_sites"] == 2
    # Open critical = 2 (sev 5 NEW + sev 4 ACKNOWLEDGED). Resolved sev 4 excluded.
    assert body["open_critical_defects"] == 2
    # Annual loss = 5000 + 1200 + 400 + 80 = 6680 (resolved 999 excluded).
    assert body["total_annual_loss_usd"] == 6680.0
    # Both inspections were processed within last 30 days.
    assert body["inspections_last_30_days"] == 2


async def test_portfolio_needs_attention_ranks_by_loss(
    client, admin_headers, dashboard_world
):
    """⚠️ RANKING CHANGED 2026-09-09: open criticals lead, then loss.

    The panel is called "Needs Attention", and a site with open critical
    defects and no cost estimate now qualifies for it (see
    `test_a_site_with_uncosted_criticals_is_not_hidden`). Ordering purely by
    dollars would sort every one of those newly-included sites BELOW every
    costed one, where `limit(50)` truncates them first — the same invisibility
    by a different route.

    The loss ordering is preserved within that, which is what this fixture
    exercises: both sites have criticals, and A has the larger loss.
    """
    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    body = r.json()
    items = body["needs_attention"]
    assert len(items) == 2
    # Site A has loss 6600 (open only), Site B has 80
    assert items[0]["site_name"].startswith("Site A")
    assert items[0]["estimated_annual_loss_usd"] > items[1]["estimated_annual_loss_usd"]
    assert items[0]["open_critical_count"] == 2


async def test_portfolio_recent_activity_includes_events(
    client, admin_headers, dashboard_world
):
    # Use a wide `since` so every event qualifies.
    long_ago = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    r = await client.get(
        "/api/v1/dashboard/portfolio",
        headers=admin_headers,
        params={"since": long_ago},
    )
    body = r.json()
    kinds = [a["kind"] for a in body["recent_activity"]]
    assert "inspection_completed" in kinds
    assert "critical_defect_detected" in kinds
    assert "report_generated" in kinds


async def test_portfolio_acceptance_rollup_zero_without_commissioning(
    client, admin_headers, dashboard_world
):
    """No commissioning flights → acceptance summary is all-zero (the frontend
    hides the KPI)."""
    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    acc = r.json()["acceptance"]
    assert acc == {"total": 0, "passed": 0, "conditional": 0, "failed": 0}


async def test_portfolio_acceptance_rollup_counts_commissioning(
    client, admin_headers, seeded_org, db
):
    """A clean post_commissioning inspection (no defects) grades PASS and shows
    in the acceptance rollup."""
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id,
        name="Commissioning Site",
        vertical=VerticalType.SOLAR,
        capacity_mw=100,
    )
    db.add(site)
    await db.flush()
    db.add(
        Inspection(
            site_id=site.id,
            inspection_date=datetime.now(timezone.utc),
            status=InspectionStatus.PROCESSED,
            inspection_type=InspectionType.POST_COMMISSIONING.value,
        )
    )
    await db.commit()

    acc = (
        await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    ).json()["acceptance"]
    assert acc["total"] == 1
    assert acc["passed"] == 1  # zero defects → PASS
    assert acc["conditional"] == 0
    assert acc["failed"] == 0


async def test_portfolio_acceptance_rollup_mixed_grades(
    client, admin_headers, seeded_org, seeded_defect_types, db
):
    """Two commissioning inspections graded independently in ONE grouped query:
    the clean one PASSes; the one with a critical defect grades CONDITIONAL.
    Exercises the GROUP BY + per-row grading that replaced the N+1."""
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id, name="Comm Site",
        vertical=VerticalType.SOLAR, capacity_mw=100,
    )
    db.add(site)
    await db.flush()
    clean = Inspection(
        site_id=site.id, inspection_date=datetime.now(timezone.utc),
        status=InspectionStatus.PROCESSED,
        inspection_type=InspectionType.POST_COMMISSIONING.value,
    )
    with_critical = Inspection(
        site_id=site.id, inspection_date=datetime.now(timezone.utc),
        status=InspectionStatus.PROCESSED,
        inspection_type=InspectionType.POST_COMMISSIONING.value,
    )
    db.add_all([clean, with_critical])
    await db.flush()
    db.add(Defect(
        inspection_id=with_critical.id,
        defect_type_id=seeded_defect_types["hotspot_multi"].id,
        severity=5, status=DefectStatus.NEW, visible_to_customer=True,
    ))
    await db.commit()

    acc = (
        await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    ).json()["acceptance"]
    assert acc["total"] == 2
    assert acc["passed"] == 1       # the clean inspection
    assert acc["conditional"] == 1  # critical defect, low density → CONDITIONAL
    assert acc["failed"] == 0


async def test_portfolio_isolated_per_org(
    client, admin_headers, dashboard_world, seeded_other_org, other_headers
):
    # The other org has 0 sites — dashboard should be empty.
    r = await client.get("/api/v1/dashboard/portfolio", headers=other_headers)
    body = r.json()
    assert body["total_sites"] == 0
    assert body["total_annual_loss_usd"] == 0
    assert body["open_critical_defects"] == 0
    assert body["needs_attention"] == []
    assert body["recent_activity"] == []
