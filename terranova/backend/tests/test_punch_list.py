"""EPC punch-list CSV export endpoint."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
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


async def test_punch_list_pdf_html_renders(db, inspection_with_defect):
    from app.services import punch_list_pdf, punch_list_service

    org, _, insp = inspection_with_defect
    data = await punch_list_service.gather_punch_list(
        db, org_ids={org.id}, inspection_id=insp.id
    )
    vm = punch_list_pdf.build_punch_list_view_model(data)
    html = punch_list_pdf.render_punch_list_html(vm)
    assert "EPC Punch List" in html
    assert "Multi-cell hotspot" in html      # defect class in the table
    assert "Replace module" in html          # recommended action
    assert vm["defect_count"] == 1
    assert vm["critical_count"] == 1          # severity 4


async def test_punch_list_pdf_download(
    client, admin_headers, inspection_with_defect, monkeypatch,
):
    # Stub WeasyPrint so the endpoint works without Cairo/Pango.
    from app.services import punch_list_pdf

    monkeypatch.setattr(
        punch_list_pdf, "_default_pdf_writer",
        lambda html, base: b"%PDF-1.4\nstub\n%%EOF\n",
    )
    _, _, insp = inspection_with_defect
    r = await client.get(
        f"/api/v1/inspections/{insp.id}/punch-list.pdf", headers=admin_headers
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert "attachment; filename=" in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF")


async def test_build_and_render_pdf_raises_when_too_large(
    db, inspection_with_defect, monkeypatch,
):
    # Force the cap below the seeded defect count so the sync-render guard fires
    # before WeasyPrint is ever invoked (no OOM/timeout at utility scale).
    from app.services import punch_list_pdf

    monkeypatch.setattr(punch_list_pdf, "PUNCH_LIST_PDF_MAX_ROWS", 0)
    org, _, insp = inspection_with_defect
    with pytest.raises(punch_list_pdf.PunchListTooLargeForPdf):
        await punch_list_pdf.build_and_render_pdf(
            db, org_ids={org.id}, inspection_id=insp.id
        )


async def test_punch_list_pdf_returns_413_when_too_large(
    client, admin_headers, inspection_with_defect, monkeypatch,
):
    from app.services import punch_list_pdf

    monkeypatch.setattr(punch_list_pdf, "PUNCH_LIST_PDF_MAX_ROWS", 0)
    _, _, insp = inspection_with_defect
    r = await client.get(
        f"/api/v1/inspections/{insp.id}/punch-list.pdf", headers=admin_headers
    )
    assert r.status_code == 413
    # Points the caller at the scale-safe CSV export (app error envelope).
    assert "punch-list.csv" in r.json()["error"]["message"]
