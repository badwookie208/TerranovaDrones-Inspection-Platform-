"""Utility-scale caps in the report view model (readiness fix #1).

At tens of thousands of defects the view model must NOT inline an image for
every critical defect or emit a table row per defect — that OOMs the WeasyPrint
worker (the report job then fails after its retries and the customer's report
never arrives). The summary aggregates still reflect ALL defects; only the
imagery-inlined critical pages + the inventory table are bounded. The punch-list
CSV export remains the exhaustive per-defect artifact.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.db.models import (
    Defect,
    DefectStatus,
    DefectType,
    Inspection,
    InspectionStatus,
    Organization,
    Site,
    VerticalType,
)
from app.reporting import view_model
from app.reporting.view_model import build_report_view_model


async def _seed_inspection(db):
    org = Organization(name="Cap Org", slug="cap-org")
    db.add(org)
    await db.flush()
    site = Site(
        id=uuid4(),
        organization_id=org.id,
        name="Cap Site",
        vertical=VerticalType.SOLAR,
        capacity_mw=420,
    )
    db.add(site)
    insp = Inspection(
        id=uuid4(),
        site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    dt = DefectType(
        id=uuid4(),
        vertical=VerticalType.SOLAR,
        code="hotspot",
        display_name="Hotspot",
    )
    db.add(dt)
    await db.commit()
    return org, site, insp, dt


async def _add_defects(db, insp_id, dt_id, severities):
    for s in severities:
        db.add(
            Defect(
                id=uuid4(),
                inspection_id=insp_id,
                defect_type_id=dt_id,
                severity=s,
                status=DefectStatus.NEW,
                visible_to_customer=True,
            )
        )
    await db.commit()


async def test_view_model_caps_critical_and_inventory(db, monkeypatch):
    # Shrink the caps so the test doesn't have to seed thousands of rows; the
    # slicing logic is what matters.
    monkeypatch.setattr(view_model, "MAX_INLINE_CRITICAL_DEFECTS", 2)
    monkeypatch.setattr(view_model, "MAX_INVENTORY_ROWS", 3)

    org, _site, insp, dt = await _seed_inspection(db)
    # 4 critical (sev 5) + 3 non-critical (sev 2) = 7 total.
    await _add_defects(db, insp.id, dt.id, [5, 5, 5, 5, 2, 2, 2])

    vm = await build_report_view_model(db, org.id, insp.id, uuid4())

    # The rendered lists are bounded...
    assert len(vm["critical_defects"]) == 2  # MAX_INLINE_CRITICAL_DEFECTS
    assert len(vm["all_defects"]) == 3  # MAX_INVENTORY_ROWS
    # ...but the summary aggregates reflect the FULL defect set.
    assert vm["summary"]["critical_defects"] == 4
    assert vm["summary"]["total_defects"] == 7
    # Inventory rows are the highest-severity first (all four critical outrank
    # the sev-2 rows), so the truncated table is the critical ones.
    assert all(d["severity"] == 5 for d in vm["all_defects"])


async def test_view_model_no_cap_when_under_limit(db, monkeypatch):
    monkeypatch.setattr(view_model, "MAX_INLINE_CRITICAL_DEFECTS", 50)
    monkeypatch.setattr(view_model, "MAX_INVENTORY_ROWS", 1000)

    org, _site, insp, dt = await _seed_inspection(db)
    await _add_defects(db, insp.id, dt.id, [5, 4, 2])  # 2 critical, 3 total

    vm = await build_report_view_model(db, org.id, insp.id, uuid4())

    assert len(vm["critical_defects"]) == 2  # both critical shown, no cap
    assert len(vm["all_defects"]) == 3  # all shown
    assert vm["summary"]["critical_defects"] == 2
    assert vm["summary"]["total_defects"] == 3
