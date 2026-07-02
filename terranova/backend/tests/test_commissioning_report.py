"""Post-commissioning report — acceptance banner + template selection (arc β.3).

Uses a capturing PDF writer (no WeasyPrint) so we can assert on the rendered
HTML. The renderer still goes through Jinja, so the conditional template wiring
is exercised.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.db.models import (
    Defect, DefectStatus, DefectType, Inspection, InspectionStatus, Report,
    Site, VerticalType,
)
from app.db.session import AsyncSessionLocal
from app.ingestion.storage import LocalStore
from app.services import report_service


def _capturing_writer(sink: dict):
    def _w(html_str: str, base_url: str | None) -> bytes:
        sink["html"] = html_str
        return b"%PDF-1.4\n%%EOF\n"
    return _w


async def _seed(db, seeded_org, *, inspection_type: str, severities, capacity_mw=10):
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id, name="Comm Site", vertical=VerticalType.SOLAR,
        capacity_mw=capacity_mw, location_text="Test Location",
    )
    db.add(site)
    await db.flush()
    insp = Inspection(
        site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
        inspection_type=inspection_type,
        drone_model="DJI M30T", pilot_name="Pilot Pete",
    )
    db.add(insp)
    await db.flush()
    dt = DefectType(id=uuid4(), vertical=VerticalType.SOLAR, code="c", display_name="C")
    db.add(dt)
    await db.flush()
    for s in severities:
        db.add(Defect(
            inspection_id=insp.id, defect_type_id=dt.id, severity=s,
            status=DefectStatus.NEW, affected_module_count=1,
        ))
    await db.commit()
    return org, site, insp


async def test_commissioning_report_renders_acceptance_fail(db, seeded_org, tmp_path):
    # 40 actionable (sev 3) defects on a 10 MW site = 4.0/MW → FAIL on density.
    org, site, insp = await _seed(
        db, seeded_org, inspection_type="post_commissioning",
        severities=[3] * 40, capacity_mw=10,
    )
    sink: dict = {}
    async with AsyncSessionLocal() as s:
        r = await report_service.generate_report(
            s, org_id=org.id, inspection_id=insp.id, generated_by=None,
            store=LocalStore(tmp_path), pdf_writer=_capturing_writer(sink),
        )
        row = await s.get(Report, r.id)
        assert row.template_version == "commissioning-v1"

    html = sink["html"]
    assert "Post-Commissioning Acceptance Inspection" in html
    assert "IEC 62446-1" in html
    assert "acceptance-banner" in html
    assert "FAIL" in html


async def test_routine_report_has_no_acceptance(db, seeded_org, tmp_path):
    org, site, insp = await _seed(
        db, seeded_org, inspection_type="routine", severities=[2], capacity_mw=10,
    )
    sink: dict = {}
    async with AsyncSessionLocal() as s:
        r = await report_service.generate_report(
            s, org_id=org.id, inspection_id=insp.id, generated_by=None,
            store=LocalStore(tmp_path), pdf_writer=_capturing_writer(sink),
        )
        row = await s.get(Report, r.id)
        assert row.template_version == "v1"

    html = sink["html"]
    assert "Aerial Thermal Inspection Report" in html
    assert "IEC 62446-3" in html
    assert "acceptance-banner" not in html
