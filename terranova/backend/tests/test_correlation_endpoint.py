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


async def _build_inverter_subtree(
    db, site, inverter, n_strings: int, modules_per_string: int
):
    """Build COMBINER → STRINGs → MODULEs under an inverter. Returns the list
    of strings (with .modules attached as a list attribute) for test use."""
    from app.db.models import Asset

    combiner = Asset(
        id=uuid4(),
        site_id=site.id,
        parent_id=inverter.id,
        asset_type=AssetType.COMBINER,
        name=f"{inverter.name}-CB1",
        external_id=f"{inverter.name}-CB1",
    )
    db.add(combiner)
    strings = []
    for s_i in range(n_strings):
        s = Asset(
            id=uuid4(),
            site_id=site.id,
            parent_id=combiner.id,
            asset_type=AssetType.STRING,
            name=f"{inverter.name}-S{s_i + 1}",
            external_id=f"{inverter.name}-S{s_i + 1}",
        )
        s._test_modules = []  # type: ignore[attr-defined]
        db.add(s)
        for m_i in range(modules_per_string):
            m = Asset(
                id=uuid4(),
                site_id=site.id,
                parent_id=s.id,
                asset_type=AssetType.MODULE,
                name=f"{s.name}-M{m_i + 1}",
                external_id=f"{s.name}-M{m_i + 1}",
            )
            s._test_modules.append(m)  # type: ignore[attr-defined]
            db.add(m)
        strings.append(s)
    return strings


async def test_correlation_widespread_when_many_strings_touched(
    client, admin_headers, db, site_with_inverters, seeded_defect_types
):
    """3 strings touched out of 10 (30% > 20% strings-coverage threshold)
    flips the adjacent_strings_normal heuristic to False, so Rule 1's note
    advises checking adjacent strings instead of marking them normal."""
    from app.db.models import Inspection, InspectionStatus, InverterReading

    site, inverters = site_with_inverters
    inv = inverters["INV1"]
    strings = await _build_inverter_subtree(db, site, inv, n_strings=10, modules_per_string=24)

    inspection = Inspection(
        site_id=site.id,
        inspection_date=datetime.now(timezone.utc) - timedelta(days=5),
        status=InspectionStatus.PROCESSED,
    )
    db.add(inspection)
    await db.flush()

    # Attach a string_outage defect to the first module of 3 different strings.
    # 3/10 strings touched = 30% > 20% → widespread via contiguity.
    for s in strings[:3]:
        db.add(
            Defect(
                inspection_id=inspection.id,
                asset_id=s._test_modules[0].id,
                defect_type_id=seeded_defect_types["string_outage"].id,
                severity=5,
                status=DefectStatus.NEW,
                affected_module_count=24,
            )
        )

    # SCADA: INV1 running at <10% of expected → Rule 1 fires.
    db.add(
        InverterReading(
            asset_id=inv.id,
            timestamp=datetime.now(timezone.utc) - timedelta(days=1),
            kw_output=80,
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
    notes_blob = " ".join(inv1["notes"])
    assert "Check adjacent strings" in notes_blob, (
        f"Expected widespread note, got: {inv1['notes']!r}"
    )


async def test_correlation_localized_when_single_string_touched(
    client, admin_headers, db, site_with_inverters, seeded_defect_types
):
    """1 string out of 20 (5% strings, <5% modules) keeps the localized
    classification — Rule 1's note should read 'Adjacent strings normal'."""
    from app.db.models import Inspection, InspectionStatus, InverterReading

    site, inverters = site_with_inverters
    inv = inverters["INV2"]
    # 20 strings × 24 modules = 480. Affecting 1 string = 5% strings,
    # affecting 23 of its modules = 23/480 = 4.8% module coverage.
    # Both fall under the 20% strings / 5% module thresholds → localized.
    strings = await _build_inverter_subtree(db, site, inv, n_strings=20, modules_per_string=24)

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
            asset_id=strings[0]._test_modules[0].id,
            defect_type_id=seeded_defect_types["string_outage"].id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=23,
        )
    )
    db.add(
        InverterReading(
            asset_id=inv.id,
            timestamp=datetime.now(timezone.utc) - timedelta(days=1),
            kw_output=80,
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
    inv2 = by_label["INV2"]
    notes_blob = " ".join(inv2["notes"])
    assert "Adjacent strings normal" in notes_blob, (
        f"Expected localized note, got: {inv2['notes']!r}"
    )
