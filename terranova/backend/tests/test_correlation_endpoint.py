"""Integration tests for the inverter-data upload + correlation endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest_asyncio

from app.db.models import Asset, AssetType, Defect, DefectStatus, Site, VerticalType


FIXTURE_CSV = (
    Path(__file__).parent / "fixtures" / "scada" / "alsoenergy_sample.csv"
)


@pytest_asyncio.fixture
async def site_with_inverters(db, seeded_org):
    """Create a site with 4 named inverters (INV1..INV4) so the SCADA CSV
    references match by external_id."""
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id,
        name="Corr Test Site",
        vertical=VerticalType.SOLAR,
        capacity_mw=10,
        settings={"kwh_price_usd": 0.05, "sun_hours_per_day": 5.0},
    )
    db.add(site)
    await db.flush()

    inverters = {}
    for label in ("INV1", "INV2", "INV3", "INV4"):
        a = Asset(
            id=uuid4(),
            site_id=site.id,
            asset_type=AssetType.INVERTER,
            name=label,
            external_id=label,
            metadata_json={"capacity_kw": 1250},
        )
        db.add(a)
        inverters[label] = a

    await db.commit()
    return site, inverters


async def test_upload_inverter_data_ingests_csv(
    client, admin_headers, site_with_inverters
):
    site, _ = site_with_inverters
    with open(FIXTURE_CSV, "rb") as f:
        r = await client.post(
            f"/api/v1/sites/{site.id}/inverter-data",
            headers=admin_headers,
            files={"file": ("alsoenergy_sample.csv", f, "text/csv")},
        )
    assert r.status_code == 201
    body = r.json()
    assert body["rows_parsed"] == 28
    assert body["rows_inserted"] == 28
    assert body["rows_skipped_unknown_asset"] == 0
    assert body["unique_assets"] == 4


async def test_upload_skips_unknown_asset_refs(
    client, admin_headers, site_with_inverters
):
    site, _ = site_with_inverters
    csv = (
        "timestamp,inverter_id,kw_output\n"
        "2026-04-27T10:00:00Z,INV1,1100\n"
        "2026-04-27T10:00:00Z,GHOST,999\n"
    )
    r = await client.post(
        f"/api/v1/sites/{site.id}/inverter-data",
        headers=admin_headers,
        files={"file": ("x.csv", csv.encode(), "text/csv")},
    )
    body = r.json()
    assert body["rows_inserted"] == 1
    assert body["rows_skipped_unknown_asset"] == 1
    assert "GHOST" in body["skipped_asset_ids"]


async def test_correlation_returns_inverters_with_findings(
    client, admin_headers, db, site_with_inverters
):
    """Upload SCADA CSV, then GET correlation. INV3 should be flagged as the
    underperformer with the highest dollar impact."""
    site, inverters = site_with_inverters

    # Ingest the fixture
    with open(FIXTURE_CSV, "rb") as f:
        await client.post(
            f"/api/v1/sites/{site.id}/inverter-data",
            headers=admin_headers,
            files={"file": ("alsoenergy_sample.csv", f, "text/csv")},
        )

    # Backdate timestamps to "now-2d" so they fall inside the 30-day window
    from sqlalchemy import update

    from app.db.models import InverterReading

    now = datetime.now(timezone.utc)
    await db.execute(
        update(InverterReading).values(timestamp=now - timedelta(days=2))
    )
    await db.commit()

    r = await client.get(
        f"/api/v1/sites/{site.id}/correlation",
        headers=admin_headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["has_scada_data"] is True
    assert len(body["assets"]) == 4

    by_label = {a["asset_external_id"]: a for a in body["assets"]}
    assert "INV3" in by_label

    inv3 = by_label["INV3"]
    # INV3 averages ~819 vs expected ~1205 → ~32% underperformance
    assert inv3["underperformance_pct"] > 25.0
    # INV1, INV2, INV4 should be near-zero underperformance
    for label in ("INV1", "INV2", "INV4"):
        assert by_label[label]["underperformance_pct"] < 5.0

    # Sort guarantees: top result has the highest dollar impact
    assert body["assets"][0]["estimated_annual_loss_usd"] >= body["assets"][-1][
        "estimated_annual_loss_usd"
    ]


async def test_correlation_links_defects_via_descendant_walk(
    client, admin_headers, db, site_with_inverters, seeded_defect_types
):
    """When a defect is on a module that's a descendant of INV1, the
    correlation row for INV1 should list that defect under linked_defects."""
    site, inverters = site_with_inverters

    # Build a string + module under INV1 and attach a defect to the module
    from app.db.models import Inspection, InspectionStatus

    string = Asset(
        id=uuid4(),
        site_id=site.id,
        parent_id=inverters["INV1"].id,
        asset_type=AssetType.STRING,
        name="INV1-S1",
        external_id="INV1-S1",
    )
    module = Asset(
        id=uuid4(),
        site_id=site.id,
        parent_id=string.id,
        asset_type=AssetType.MODULE,
        name="INV1-S1-M1",
        external_id="INV1-S1-M1",
    )
    db.add_all([string, module])
    inspection = Inspection(
        site_id=site.id,
        inspection_date=datetime.now(timezone.utc) - timedelta(days=5),
        status=InspectionStatus.PROCESSED,
    )
    db.add(inspection)
    await db.flush()

    db.add(
        Defect(
            inspection_id=inspection.id,
            asset_id=module.id,
            defect_type_id=seeded_defect_types["hotspot_multi"].id,
            severity=4,
            status=DefectStatus.NEW,
            affected_module_count=3,
            estimated_annual_loss_usd=1200.0,
        )
    )

    # Add one reading so INV1 appears in the response
    from app.db.models import InverterReading

    db.add(
        InverterReading(
            asset_id=inverters["INV1"].id,
            timestamp=datetime.now(timezone.utc) - timedelta(days=1),
            kw_output=1150,
            expected_kw=1200,
        )
    )
    await db.commit()

    r = await client.get(
        f"/api/v1/sites/{site.id}/correlation",
        headers=admin_headers,
    )
    body = r.json()
    by_label = {a["asset_external_id"]: a for a in body["assets"]}
    inv1 = by_label["INV1"]
    assert len(inv1["linked_defects"]) == 1
    assert inv1["linked_defects"][0]["defect_code"] == "hotspot_multi"
    assert inv1["linked_defects"][0]["severity"] == 4
