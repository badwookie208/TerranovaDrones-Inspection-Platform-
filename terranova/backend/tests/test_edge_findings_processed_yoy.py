"""ADR-0033 PR-7 tests: an edge-ingested findings batch must flip its parent
`Inspection` to `PROCESSED` so the results actually surface in the site's
YoY trend / customer-facing processed-inspection views.

The gap this closes: `inspection_service.resolve_or_create` (PR-4b)
deliberately leaves a resolved inspection at its `InspectionStatus.DRAFT`
default; `site_yoy_service.get_site_yoy` (and the customer trend) filter on
`InspectionStatus.PROCESSED` by design. Without this flip, an edge-published
inspection's findings land in the DB but never appear in the trend.

Covers:
* An accepted findings batch (>=1 finding) flips DRAFT -> PROCESSED.
* An accepted 0-findings batch ALSO flips DRAFT -> PROCESSED — a
  publishable run that found nothing is still a processed inspection.
* A publishability-refused (422) batch leaves the inspection DRAFT.
* End-to-end: resolve -> ingest -> GET /sites/{id}/yoy surfaces the point
  with correct defect_count / estimated_annual_loss_usd / severity_mix; a
  second resolve+ingest (different external_ref, later date, different
  findings) yields 2 YoY points + a computed delta.
* Tenant isolation + the publishability hard-gate still hold (existing
  behavior untouched by this change).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db.models import (
    Asset, AssetType, Inspection, InspectionStatus, Site, VerticalType,
)

PROD_MV = "hotspot_unet-0.4.0-prod"

_MODULE_LAT = 31.90
_MODULE_LNG = -102.10


@pytest_asyncio.fixture
async def edge_site(db, seeded_org, seeded_defect_types):
    """A solar site + a geo-located module asset, for edge-ingest tests that
    exercise the real `resolve -> ingest -> yoy` path end to end."""
    org, _admin, _viewer = seeded_org
    site = Site(
        id=uuid4(), organization_id=org.id, name="Edge YoY Solar Farm",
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
    await db.commit()

    return {"org": org, "site": site, "module": module}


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


def _finding(code="hotspot_multi", severity=4, loss_usd=120.0, **overrides):
    body = {
        "source_detection_id": str(uuid4()),
        "defect_type_code": code,
        "severity": severity,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        "delta_temp_c": 18.4,
        "affected_module_count": 1,
        "estimated_power_loss_kw": 0.3,
        "estimated_annual_loss_usd": loss_usd,
        "confidence": 0.91,
    }
    body.update(overrides)
    return body


async def _resolve(client, admin_headers, site_id, external_ref, inspection_date=None):
    payload = {
        "site_id": str(site_id),
        "external_ref": external_ref,
        "pilot_name": "TerranovaDrones",
        "drone_model": "M3T",
    }
    if inspection_date is not None:
        payload["inspection_date"] = inspection_date.isoformat()
    r = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers, json=payload,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------------------------------------------------------------------------
# Status-flip unit-level coverage (via the real HTTP path)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_accepted_batch_flips_draft_to_processed(
    client, edge_site, admin_headers, db,
):
    s = edge_site
    insp_id = await _resolve(client, admin_headers, s["site"].id, "mission-flip-1")

    # Sanity: resolve_or_create leaves it DRAFT.
    pre = (await db.execute(
        select(Inspection).where(Inspection.id == insp_id)
    )).scalar_one()
    assert pre.status == InspectionStatus.DRAFT

    payload = _envelope([_finding()])
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text

    # `pre` was loaded into this session's identity map before the API call
    # committed via a DIFFERENT session; refresh to see the update rather
    # than the stale cached row.
    await db.refresh(pre)
    assert pre.status == InspectionStatus.PROCESSED


@pytest.mark.asyncio
async def test_all_errored_batch_stays_draft_not_a_clean_yoy_point(
    client, edge_site, admin_headers, db,
):
    """A batch where EVERY finding errors per-row (e.g. an unknown
    defect_type_code → inserted==0, errors!=[]) was NOT actually processed:
    leave it DRAFT so it doesn't surface as a misleading clean zero-defect
    inspection. (Distinct from a genuine 0-findings publishable run, which flips.)"""
    s = edge_site
    insp_id = await _resolve(client, admin_headers, s["site"].id, "mission-all-errored")
    pre = (await db.execute(
        select(Inspection).where(Inspection.id == insp_id)
    )).scalar_one()
    assert pre.status == InspectionStatus.DRAFT

    payload = _envelope([_finding(code="not_a_real_defect_type_xyz")])
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inserted"] == 0 and body["errors"], body
    await db.refresh(pre)
    assert pre.status == InspectionStatus.DRAFT  # NOT flipped — all rows rejected


@pytest.mark.asyncio
async def test_zero_findings_accepted_batch_also_flips_to_processed(
    client, edge_site, admin_headers, db,
):
    """A publishable run that found nothing is still a processed
    inspection — a legitimate zero-defect YoY point."""
    s = edge_site
    insp_id = await _resolve(client, admin_headers, s["site"].id, "mission-flip-zero")

    payload = _envelope([])
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inserted"] == 0

    post = (await db.execute(
        select(Inspection).where(Inspection.id == insp_id)
    )).scalar_one()
    assert post.status == InspectionStatus.PROCESSED


@pytest.mark.asyncio
async def test_unpublishable_refusal_leaves_inspection_draft(
    client, edge_site, admin_headers, db,
):
    s = edge_site
    insp_id = await _resolve(client, admin_headers, s["site"].id, "mission-flip-refused")

    payload = _envelope(
        [_finding(model_version="hotspot_unet-0.4.0-candidate")],
        unpublishable=True,
        reasons=["non-prod model_version present: hotspot_unet-0.4.0-candidate"],
    )
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 422, r.text

    post = (await db.execute(
        select(Inspection).where(Inspection.id == insp_id)
    )).scalar_one()
    assert post.status == InspectionStatus.DRAFT


# ---------------------------------------------------------------------------
# End-to-end: resolve -> ingest -> YoY surfacing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingested_inspection_surfaces_in_site_yoy(
    client, edge_site, admin_headers,
):
    s = edge_site
    now = datetime.now(timezone.utc)
    insp1_date = now - timedelta(days=30)
    insp1_id = await _resolve(
        client, admin_headers, s["site"].id, "mission-yoy-1", insp1_date,
    )

    findings1 = [
        _finding(code="hotspot_multi", severity=4, loss_usd=200.0),
        _finding(code="soiling", severity=2, loss_usd=50.0),
    ]
    r1 = await client.post(
        f"/api/v1/inspections/{insp1_id}/detection-findings",
        headers=admin_headers, json=_envelope(findings1),
    )
    assert r1.status_code == 201, r1.text
    assert r1.json()["inserted"] == 2

    yoy1 = await client.get(f"/api/v1/sites/{s['site'].id}/yoy", headers=admin_headers)
    assert yoy1.status_code == 200, yoy1.text
    body1 = yoy1.json()
    assert len(body1["inspections"]) == 1
    point1 = body1["inspections"][0]
    assert point1["inspection_id"] == str(insp1_id)
    assert point1["defect_count"] == 2
    assert point1["estimated_annual_loss_usd"] == pytest.approx(250.0)
    assert point1["severity_mix"] == {"1": 0, "2": 1, "3": 0, "4": 1, "5": 0}
    assert body1["delta"] is None  # single point, no delta yet

    # Second inspection: different external_ref, LATER date, different
    # findings (severity mix + loss shift). Must be a distinct row.
    insp2_date = now - timedelta(days=5)
    insp2_id = await _resolve(
        client, admin_headers, s["site"].id, "mission-yoy-2", insp2_date,
    )
    assert insp2_id != insp1_id

    findings2 = [
        _finding(code="hotspot_multi", severity=5, loss_usd=900.0),
        _finding(code="hotspot_multi", severity=4, loss_usd=300.0),
        _finding(code="soiling", severity=2, loss_usd=60.0),
    ]
    r2 = await client.post(
        f"/api/v1/inspections/{insp2_id}/detection-findings",
        headers=admin_headers, json=_envelope(findings2),
    )
    assert r2.status_code == 201, r2.text
    assert r2.json()["inserted"] == 3

    yoy2 = await client.get(f"/api/v1/sites/{s['site'].id}/yoy", headers=admin_headers)
    body2 = yoy2.json()
    insps = body2["inspections"]
    assert len(insps) == 2
    # Chronological: insp1 (30 days ago) first, insp2 (5 days ago) second.
    assert insps[0]["inspection_id"] == str(insp1_id)
    assert insps[1]["inspection_id"] == str(insp2_id)
    assert insps[1]["defect_count"] == 3
    assert insps[1]["estimated_annual_loss_usd"] == pytest.approx(1260.0)
    assert insps[1]["severity_mix"] == {"1": 0, "2": 1, "3": 0, "4": 1, "5": 1}

    delta = body2["delta"]
    assert delta is not None
    assert delta["defect_count_change"] == 1  # 3 - 2
    assert delta["estimated_annual_loss_change_usd"] == pytest.approx(1260.0 - 250.0)
    assert delta["critical_count_change"] == 1  # (1 sev4+sev5=2) - (1 sev4=1)


@pytest.mark.asyncio
async def test_refused_batch_does_not_surface_in_yoy(
    client, edge_site, admin_headers,
):
    """A publishability-refused batch never inserts defects AND the
    inspection stays DRAFT — it must not appear in the trend at all."""
    s = edge_site
    insp_id = await _resolve(client, admin_headers, s["site"].id, "mission-yoy-refused")

    payload = _envelope(
        [_finding(model_version="hotspot_unet-0.4.0-candidate")],
        unpublishable=True,
    )
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 422

    yoy = await client.get(f"/api/v1/sites/{s['site'].id}/yoy", headers=admin_headers)
    assert yoy.json()["inspections"] == []


@pytest.mark.asyncio
async def test_cross_org_inspection_still_404s_after_fix(
    client, edge_site, admin_headers, seeded_other_org, other_headers,
):
    """Tenant isolation on the ingest endpoint is unaffected by the status
    flip: org B still can't touch org A's inspection."""
    s = edge_site
    insp_id = await _resolve(client, admin_headers, s["site"].id, "mission-cross-org")

    r = await client.post(
        f"/api/v1/inspections/{insp_id}/detection-findings",
        headers=other_headers, json=_envelope([_finding()]),
    )
    assert r.status_code == 404
