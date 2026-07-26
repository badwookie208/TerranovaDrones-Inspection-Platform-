"""ADR-0033 PR-3 tests: the cloud receiver for the edge->cloud detection
ingest contract, `POST /inspections/{id}/detection-findings`.

Mirrors `test_substation_defect_endpoints.py`'s batch-ingestion tests, plus
the two publishability hard-gate surfaces ADR-0033 decision 3 requires:

1. envelope-level `publishability.unpublishable=True` -> 422, nothing inserted
2. belt-and-suspenders: a spoofed `unpublishable=False` riding a non-`-prod`
   `model_version` -> 422 too (the server never trusts the client's own flag
   alone)

Plus a focused unit test for the ported `_is_publishable_model_version`
helper (mirrors `tnv/detect.py::_is_publishable_model_version` byte-for-byte;
`tnv` cannot be imported from `terranova.backend`).
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db.models import (
    Asset, AssetType, Defect, DefectType, Inspection, Site, VerticalType,
)
from app.services.defect_service import _is_publishable_model_version

PROD_MV = "hotspot_unet-0.4.0-prod"

# Coordinates the module asset sits at in `solar_setup`; findings that reuse
# them exercise the ST_Contains exact-match branch of the spatial matcher.
_MODULE_LAT = 31.90
_MODULE_LNG = -102.10


@pytest_asyncio.fixture
async def solar_setup(db, seeded_org):
    """Seed an org with a solar site + a geo-located module asset + solar
    defect_types + an inspection. Returns the IDs ingestion tests need."""
    org, _admin, _viewer = seeded_org

    type_rows = [
        DefectType(
            id=uuid4(), vertical=VerticalType.SOLAR,
            code="hotspot_multi", display_name="Multi-cell hotspot",
            default_severity=4,
        ),
        DefectType(
            id=uuid4(), vertical=VerticalType.SOLAR,
            code="soiling", display_name="Soiling",
            default_severity=2,
        ),
    ]
    db.add_all(type_rows)
    await db.flush()

    site = Site(
        id=uuid4(), organization_id=org.id, name="Sunny Solar Farm",
        vertical=VerticalType.SOLAR,
    )
    db.add(site)
    await db.flush()

    module = Asset(
        id=uuid4(), site_id=site.id, asset_type=AssetType.MODULE,
        external_id="INV1-CB1-S1-M1", name="M1",
        geometry=f"SRID=4326;POINT({_MODULE_LNG} {_MODULE_LAT})",
    )
    db.add(module)
    await db.flush()

    inspection = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime.now(timezone.utc),
    )
    db.add(inspection)
    await db.commit()

    return {
        "org": org,
        "site": site,
        "module": module,
        "inspection": inspection,
        "type_id_by_code": {t.code: t.id for t in type_rows},
    }


def _envelope(findings, *, unpublishable=False, reasons=None):
    return {
        "schema_version": 1,
        "idempotency_key": "test-idempotency-key",
        "generated_at_utc": "2026-07-25T00:00:00Z",
        "publishability": {
            "unpublishable": unpublishable,
            "unpublishable_reasons": reasons or [],
            "model_versions": sorted({f["model_version"] for f in findings}),
        },
        "findings": findings,
    }


# ---------------------------------------------------------------------------
# _is_publishable_model_version — ported-helper unit test
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mv, expected",
    [
        ("hotspot_unet-0.1.0-prod", True),
        ("hotspot_unet-0.1.0-scaffold", False),
        ("hotspot_unet-0.1.0-candidate", False),
        (
            "hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-prod",
            True,
        ),
        (
            "hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-scaffold",
            False,
        ),
        (
            "hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-prod",
            False,
        ),
        (
            "hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-scaffold",
            False,
        ),
        (
            "hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-prod",
            True,
        ),
    ],
)
def test_is_publishable_model_version_matrix(mv: str, expected: bool) -> None:
    assert _is_publishable_model_version(mv) is expected


# ---------------------------------------------------------------------------
# Batch ingestion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_happy_path_spatial_asset_match(
    client, solar_setup, admin_headers, db,
):
    s = solar_setup
    payload = _envelope([{
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hotspot_multi",
        "severity": 4,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        "delta_temp_c": 18.4,
        "affected_module_count": 1,
        "estimated_power_loss_kw": 0.3,
        "estimated_annual_loss_usd": 120.0,
        "confidence": 0.91,
        "thermal_image_url": "s3://bucket/thermal/1.jpg",
        "rgb_image_url": "s3://bucket/rgb/1.jpg",
    }])
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inserted"] == 1
    assert body["skipped_duplicate"] == 0
    assert body["errors"] == []

    row = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().one()
    assert row.asset_id == s["module"].id
    assert row.thermal_image_url == "s3://bucket/thermal/1.jpg"
    assert row.rgb_image_url == "s3://bucket/rgb/1.jpg"
    assert row.estimated_annual_loss_usd == 120.0
    assert row.estimated_power_loss_kw == 0.3


@pytest.mark.asyncio
async def test_idempotent_skip_on_replay(client, solar_setup, admin_headers):
    s = solar_setup
    sdid = str(uuid4())
    payload = _envelope([{
        "source_detection_id": sdid,
        "defect_type_code": "hotspot_multi",
        "severity": 4,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
    }])
    r1 = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r1.json()["inserted"] == 1

    r2 = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    body2 = r2.json()
    assert body2["inserted"] == 0
    assert body2["skipped_duplicate"] == 1


@pytest.mark.asyncio
async def test_unpublishable_batch_refused_nothing_inserted(
    client, solar_setup, admin_headers, db,
):
    s = solar_setup
    payload = _envelope(
        [{
            "source_detection_id": str(uuid4()),
            "defect_type_code": "hotspot_multi",
            "severity": 4,
            "model_version": "hotspot_unet-0.4.0-candidate",
            "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        }],
        unpublishable=True,
        reasons=["non-prod model_version present: hotspot_unet-0.4.0-candidate"],
    )
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "UNPUBLISHABLE_BATCH"
    assert "non-prod model_version present: hotspot_unet-0.4.0-candidate" in (
        error["details"]["unpublishable_reasons"]
    )

    rows = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_spoofed_unpublishable_false_with_candidate_model_refused(
    client, solar_setup, admin_headers, db,
):
    """The envelope lies (`unpublishable=False`) while shipping a
    `-candidate` model_version; the server's independent re-check still
    refuses the batch with 422 — it never trusts the client's flag alone."""
    s = solar_setup
    payload = _envelope(
        [{
            "source_detection_id": str(uuid4()),
            "defect_type_code": "hotspot_multi",
            "severity": 4,
            "model_version": "hotspot_unet-0.4.0-candidate",
            "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        }],
        unpublishable=False,
    )
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "UNPUBLISHABLE_BATCH"
    assert any("hotspot_unet-0.4.0-candidate" in reason for reason in error["details"]["unpublishable_reasons"])

    rows = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_unknown_defect_type_code_reports_error_batch_still_commits(
    client, solar_setup, admin_headers, db,
):
    s = solar_setup
    payload = _envelope([
        {
            "source_detection_id": str(uuid4()),
            "defect_type_code": "made_up_defect",
            "severity": 4,
            "model_version": PROD_MV,
            "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        },
        {
            "source_detection_id": str(uuid4()),
            "defect_type_code": "soiling",
            "severity": 2,
            "model_version": PROD_MV,
            "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        },
    ])
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inserted"] == 1
    assert len(body["errors"]) == 1
    assert "made_up_defect" in body["errors"][0]["error"]


@pytest.mark.asyncio
async def test_finding_with_no_matching_asset_inserted_unmapped(
    client, solar_setup, admin_headers, db,
):
    """A location far from any asset -> inserted with asset_id=None (not an
    error row — mirrors an unmapped Terra defect)."""
    s = solar_setup
    payload = _envelope([{
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hotspot_multi",
        "severity": 3,
        "model_version": PROD_MV,
        "location": {"lat": 40.0, "lng": -70.0},  # nowhere near the module
    }])
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inserted"] == 1

    row = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().one()
    assert row.asset_id is None


@pytest.mark.asyncio
async def test_viewer_denied(client, solar_setup, viewer_headers):
    """Viewers (read-only role) get 403 on the ingest endpoint."""
    s = solar_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=viewer_headers,
        json=_envelope([]),
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_cross_org_inspection_returns_404(
    client, solar_setup, seeded_other_org, other_headers,
):
    """Cross-org inspection_id (admin of org B hitting org A's inspection)
    -> 404 per the multi-tenant pattern."""
    s = solar_setup
    payload = _envelope([{
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hotspot_multi",
        "severity": 4,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
    }])
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=other_headers,
        json=payload,
    )
    assert r.status_code == 404
