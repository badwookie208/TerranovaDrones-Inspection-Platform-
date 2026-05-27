"""End-to-end report generation through the API.

Uses a stub PDF writer + LocalStore so we don't need WeasyPrint or S3 to run.
The renderer still goes through Jinja, so the view-model wiring is exercised.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest_asyncio
from sqlalchemy import select

from app.db.models import (
    Asset,
    AssetType,
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    Site,
    VerticalType,
)
from app.ingestion.storage import LocalStore
from app.services import report_service


def _fake_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    """Returns a minimal valid PDF header + the rendered HTML embedded as a
    comment, so tests can assert on what got rendered without WeasyPrint."""
    payload = html_str.encode("utf-8", errors="replace")
    return b"%PDF-1.4\n%PDF\xe2\xe3\xcf\xd3\n%RENDERED:" + payload[:2048] + b"\n%%EOF\n"


@pytest_asyncio.fixture
async def inspection_with_defects(db, seeded_org, seeded_defect_types):
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id,
        name="Report Site",
        vertical=VerticalType.SOLAR,
        capacity_mw=10,
        location_text="Test Location",
    )
    db.add(site)
    await db.flush()

    inv = Asset(
        id=uuid4(),
        site_id=site.id,
        asset_type=AssetType.INVERTER,
        name="INV1",
        external_id="INV1",
    )
    db.add(inv)
    await db.flush()

    insp = Inspection(
        site_id=site.id,
        inspection_date=datetime.now(timezone.utc) - timedelta(days=2),
        status=InspectionStatus.PROCESSED,
        drone_model="DJI M30T",
        pilot_name="Pilot Pete",
        thermal_sensor="Zenmuse M30T",
        rgb_sensor="Zenmuse M30T",
        flight_altitude_m=50,
        gsd_cm=2.0,
        ambient_temp_c=25,
        irradiance_w_m2=850,
        wind_speed_ms=3.5,
        sky_conditions="Clear",
    )
    db.add(insp)
    await db.flush()

    dt_multi = seeded_defect_types["hotspot_multi"]
    dt_soil = seeded_defect_types["soiling"]
    db.add_all([
        Defect(
            inspection_id=insp.id,
            asset_id=inv.id,
            defect_type_id=dt_multi.id,
            severity=4,
            status=DefectStatus.NEW,
            affected_module_count=3,
            estimated_annual_loss_usd=4200.0,
            estimated_power_loss_kw=1.05,
            recommended_action="Schedule module replacement.",
        ),
        Defect(
            inspection_id=insp.id,
            defect_type_id=dt_soil.id,
            severity=2,
            status=DefectStatus.NEW,
            affected_module_count=5,
            estimated_annual_loss_usd=180.0,
            estimated_power_loss_kw=0.4,
        ),
    ])
    await db.commit()
    await db.refresh(insp)
    return site, insp


async def test_generate_report_persists_versioned_row(
    db, seeded_org, inspection_with_defects, tmp_path
):
    site, insp = inspection_with_defects
    org, _, _ = seeded_org
    store = LocalStore(tmp_path / "uploads")

    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as s:
        r1 = await report_service.generate_report(
            s,
            org_id=org.id,
            inspection_id=insp.id,
            generated_by=None,
            store=store,
            pdf_writer=_fake_pdf_writer,
        )
        r2 = await report_service.generate_report(
            s,
            org_id=org.id,
            inspection_id=insp.id,
            generated_by=None,
            store=store,
            pdf_writer=_fake_pdf_writer,
        )

    # Versions increment
    assert r2.version == r1.version + 1

    # PDF was uploaded
    expected_prefix = (
        f"file://{(tmp_path / 'uploads').as_posix()}"
        f"/sites/{site.id}/inspections/{insp.id}/reports/"
    )
    assert r1.pdf_url.startswith(expected_prefix)
    assert r1.pdf_url.endswith(".pdf")


async def test_post_report_endpoint_creates_report(
    client, admin_headers, db, seeded_org, inspection_with_defects, monkeypatch, tmp_path
):
    site, insp = inspection_with_defects

    # Patch the service so the route uses LocalStore + the fake writer.
    from app.services import report_service as svc

    real_generate = svc.generate_report
    store = LocalStore(tmp_path / "uploads")

    async def patched(session, org_id, inspection_id, generated_by, **kw):
        return await real_generate(
            session,
            org_id=org_id,
            inspection_id=inspection_id,
            generated_by=generated_by,
            store=store,
            pdf_writer=_fake_pdf_writer,
        )

    monkeypatch.setattr(svc, "generate_report", patched)

    r = await client.post(
        f"/api/v1/inspections/{insp.id}/reports",
        headers=admin_headers,
    )
    assert r.status_code == 201
    body = r.json()
    assert body["inspection_id"] == str(insp.id)
    assert body["version"] == 1
    assert body["pdf_url"].endswith(".pdf")

    listing = await client.get(
        f"/api/v1/inspections/{insp.id}/reports", headers=admin_headers
    )
    assert listing.status_code == 200
    items = listing.json()
    assert len(items) == 1
    assert items[0]["id"] == body["id"]


async def test_report_isolated_by_org(
    client, admin_headers, other_headers, db, seeded_org, seeded_other_org,
    inspection_with_defects,
):
    _site, insp = inspection_with_defects
    # Other org should not see/list this org's reports.
    r = await client.get(
        f"/api/v1/inspections/{insp.id}/reports", headers=other_headers
    )
    assert r.status_code == 404
