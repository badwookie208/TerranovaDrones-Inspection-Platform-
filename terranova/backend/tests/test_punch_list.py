"""EPC punch-list CSV export endpoint."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest_asyncio

from app.db.models import (
    Defect, DefectStatus, Inspection, InspectionStatus, Site, VerticalType,
)


@pytest_asyncio.fixture
async def inspection_with_defect(db, seeded_org, seeded_defect_types):
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id, name="Punch Site",
        vertical=VerticalType.SOLAR, capacity_mw=10,
    )
    db.add(site)
    await db.flush()
    insp = Inspection(
        site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    await db.flush()
    dt = seeded_defect_types["hotspot_multi"]
    db.add(Defect(
        inspection_id=insp.id, defect_type_id=dt.id, severity=4,
        status=DefectStatus.NEW, recommended_action="Replace module",
        estimated_annual_loss_usd=320.0, affected_module_count=2,
    ))
    await db.commit()
    return org, site, insp


async def test_punch_list_csv_download(client, admin_headers, inspection_with_defect):
    _, _, insp = inspection_with_defect
    r = await client.get(
        f"/api/v1/inspections/{insp.id}/punch-list.csv", headers=admin_headers
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=" in r.headers["content-disposition"]
    body = r.text
    assert "defect_id,defect_class,severity" in body  # clean column header
    assert "Multi-cell hotspot" in body               # defect class
    assert "Replace module" in body                   # recommended action


async def test_punch_list_cross_org_404(
    client, other_headers, seeded_org, seeded_other_org, inspection_with_defect,
):
    # Inspection is owned by org A; org B must get 404.
    _, _, insp = inspection_with_defect
    r = await client.get(
        f"/api/v1/inspections/{insp.id}/punch-list.csv", headers=other_headers
    )
    assert r.status_code == 404
