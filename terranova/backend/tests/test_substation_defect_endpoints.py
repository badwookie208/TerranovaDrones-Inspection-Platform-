"""G1.γ.1 endpoint tests for substation defects.

Three surfaces:

1. **NERC CIP role gating on defect reads** — viewers + field_techs
   see only `public` or NULL defects; admins + analysts see all.
   Gate applies to both list (paginated count must match what's
   visible) and single-fetch (404 for forbidden defects, not 403 —
   information-theoretic isolation matches multi-tenant pattern).

2. **Batch ingestion endpoint** — `POST /inspections/{id}/substation-
   defects` ingests operator-side `SubstationDetection` records.
   Idempotent via `(inspection_id, source_detection_id)`. Per-row
   errors don't abort the batch. Role-gated to admin/analyst.

3. **bay_id round-trip** — operator-side bay_id string is looked up
   via `Asset.external_id` for `(site_id, asset_type=BAY)` per the
   G1.β contract.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db.models import (
    Asset, AssetType, Defect, DefectType, Inspection, NercCipClassification,
    Site, VerticalType,
)


# Local seed fixture; the substation defect taxonomy isn't in the
# session-scoped conftest seed (which is solar-only), so re-seed
# per-test the codes this file exercises.
@pytest_asyncio.fixture
async def substation_setup(db, seeded_org):
    """Seed an org with: substation site + bay asset + substation
    defect_types. Returns the IDs needed by ingestion tests."""
    org, _admin, _viewer = seeded_org

    # Seed the substation defect taxonomy this file uses.
    type_rows = [
        DefectType(
            id=uuid4(), vertical=VerticalType.SUBSTATION,
            code="hot_bushing", display_name="Hot bushing",
            default_severity=4,
        ),
        DefectType(
            id=uuid4(), vertical=VerticalType.SUBSTATION,
            code="corona_discharge", display_name="Corona discharge",
            default_severity=3,
        ),
        DefectType(
            id=uuid4(), vertical=VerticalType.SUBSTATION,
            code="arcing", display_name="Arcing",
            default_severity=5,
        ),
    ]
    db.add_all(type_rows)
    await db.flush()

    # Site + BAY asset + Inspection
    site = Site(
        id=uuid4(), organization_id=org.id, name="Acme Substation",
        vertical=VerticalType.SUBSTATION,
        nerc_cip_classification=NercCipClassification.PUBLIC,
    )
    db.add(site)
    await db.flush()

    bay = Asset(
        id=uuid4(), site_id=site.id, asset_type=AssetType.BAY,
        external_id="Bay 4 / 138kV / Breaker 4-3", name="Bay 4",
    )
    db.add(bay)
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
        "bay": bay,
        "inspection": inspection,
        "type_id_by_code": {t.code: t.id for t in type_rows},
    }


# ---------------------------------------------------------------------------
# NERC CIP role gating
# ---------------------------------------------------------------------------


#: Added 2026-09-08: this receiver gained ADR-0033's double publishability gate,
#: which it had never had. Every ingest item now needs a `-prod` model_version
#: and every envelope a publishability block — see
#: `test_substation_ingest_publishability.py` for why the fields are required
#: rather than optional.
PROD_MV = "substation_thermal-0.3.0-prod"
_PUBLISHABLE = {
    "unpublishable": False,
    "unpublishable_reasons": [],
    "model_versions": [PROD_MV],
}


@pytest_asyncio.fixture
async def defects_with_mixed_classifications(db, substation_setup):
    """Seed 4 defects on the same substation inspection, one per
    NERC CIP classification (BCSI, CEII, public, NULL). Returns the
    inspection_id + defect_ids by classification."""
    s = substation_setup
    type_id = s["type_id_by_code"]["hot_bushing"]
    defects = []
    for cip in (
        NercCipClassification.BCSI,
        NercCipClassification.CEII,
        NercCipClassification.PUBLIC,
        None,
    ):
        d = Defect(
            id=uuid4(),
            inspection_id=s["inspection"].id,
            asset_id=s["bay"].id,
            defect_type_id=type_id,
            severity=3,
            nerc_cip_classification=cip,
        )
        defects.append(d)
    db.add_all(defects)
    await db.commit()
    return {
        "inspection_id": s["inspection"].id,
        "by_cip": {
            (d.nerc_cip_classification.value if d.nerc_cip_classification else None): d.id
            for d in defects
        },
    }


@pytest.mark.asyncio
async def test_viewer_sees_only_public_and_null_defects(
    client, defects_with_mixed_classifications, viewer_headers,
):
    """Viewer hits GET /defects on a SUBSTATION site → only `public` returned.

    🔴 THIS TEST USED TO EXPECT `{"public", None}` — i.e. it asserted that an
    UNCLASSIFIED defect on a substation site was visible to a viewer. That was
    the fail-open default, written down as intended behaviour.

    `nerc_cip_classification` is optional on the ingest path
    (`inspection_findings.py`: `str | None = None`), so a substation batch that
    simply omits it produced defects that no gate touched. On a substation site
    NULL means "not cleared yet", not "public" — the platform's own rule is that
    substation imagery is BCSI until cleared. The code now agrees.
    """
    r = await client.get(
        f"/api/v1/defects?inspection_id={defects_with_mixed_classifications['inspection_id']}",
        headers=viewer_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1
    cips = {d["nerc_cip_classification"] for d in body["items"]}
    assert cips == {"public"}


@pytest.mark.asyncio
async def test_admin_sees_all_defects(
    client, defects_with_mixed_classifications, admin_headers,
):
    """Admin sees all 4 classifications (BCSI + CEII + public + NULL)."""
    r = await client.get(
        f"/api/v1/defects?inspection_id={defects_with_mixed_classifications['inspection_id']}",
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 4
    cips = {d["nerc_cip_classification"] for d in body["items"]}
    assert cips == {"BCSI", "CEII", "public", None}


@pytest.mark.asyncio
async def test_viewer_get_bcsi_defect_returns_404(
    client, defects_with_mixed_classifications, viewer_headers,
):
    """Viewer hitting a BCSI defect by id gets 404 (not 403) per the
    information-theoretic isolation pattern."""
    bcsi_id = defects_with_mixed_classifications["by_cip"]["BCSI"]
    r = await client.get(f"/api/v1/defects/{bcsi_id}", headers=viewer_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_viewer_get_public_defect_succeeds(
    client, defects_with_mixed_classifications, viewer_headers,
):
    """Viewer CAN get a `public`-classified defect by id."""
    pub_id = defects_with_mixed_classifications["by_cip"]["public"]
    r = await client.get(f"/api/v1/defects/{pub_id}", headers=viewer_headers)
    assert r.status_code == 200
    assert r.json()["nerc_cip_classification"] == "public"


@pytest.mark.asyncio
async def test_viewer_get_uncleared_substation_defect_is_denied(
    client, defects_with_mixed_classifications, viewer_headers,
):
    """🔴 RENAMED AND INVERTED. This asserted 200 and was titled "solar defects
    are always visible to viewers" — but the fixture seeds on a SUBSTATION site.
    The stated intent (solar NULL is fine) and what it actually pinned
    (substation NULL is fine) had drifted apart, and the gap is what let the
    fail-open ship. Solar is now covered by
    `test_viewer_sees_null_defect_on_a_SOLAR_site`, which tests what this
    docstring always claimed to.
    """
    null_id = defects_with_mixed_classifications["by_cip"][None]
    r = await client.get(f"/api/v1/defects/{null_id}", headers=viewer_headers)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Batch ingestion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_batch_ingest_happy_path(
    client, substation_setup, admin_headers, db,
):
    """Valid batch → defects inserted, counts returned."""
    s = substation_setup
    payload = {
        "publishability": _PUBLISHABLE,
        "defects": [
            {
                "source_detection_id": str(uuid4()),
                "defect_type_code": "hot_bushing",
                "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",
                "severity": 4,
                "nerc_cip_classification": "public",
                "model_version": PROD_MV,
                "delta_temp_c": 32.1,
                "confidence": 0.85,
            },
            {
                "source_detection_id": str(uuid4()),
                "defect_type_code": "corona_discharge",
                "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",
                "severity": 3,
                "nerc_cip_classification": "public",
                "model_version": PROD_MV,
                "confidence": 0.72,
            },
        ],
    }
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers,
        json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inserted"] == 2
    assert body["skipped_duplicate"] == 0
    assert body["errors"] == []


@pytest.mark.asyncio
async def test_batch_ingest_is_idempotent_on_source_detection_id(
    client, substation_setup, admin_headers,
):
    """Re-ingesting the same source_detection_id → skipped, not duplicated."""
    s = substation_setup
    sdid = str(uuid4())
    payload = {
        "publishability": _PUBLISHABLE,
        "defects": [{
            "source_detection_id": sdid,
            "defect_type_code": "hot_bushing",
            "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",
            "severity": 4,
            "nerc_cip_classification": "public",
            "model_version": PROD_MV,
        }],
    }
    r1 = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=payload,
    )
    assert r1.json()["inserted"] == 1

    r2 = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=payload,
    )
    body2 = r2.json()
    assert body2["inserted"] == 0
    assert body2["skipped_duplicate"] == 1


@pytest.mark.asyncio
async def test_batch_ingest_missing_bay_reports_error_not_abort(
    client, substation_setup, admin_headers,
):
    """Bay external_id that doesn't exist → row in errors; other rows commit."""
    s = substation_setup
    payload = {
        "publishability": _PUBLISHABLE,
        "defects": [
            {
                "source_detection_id": str(uuid4()),
                "defect_type_code": "hot_bushing",
                "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",  # exists
                "severity": 4,
                "nerc_cip_classification": "public",
                "model_version": PROD_MV,
            },
            {
                "source_detection_id": str(uuid4()),
                "defect_type_code": "hot_bushing",
                "bay_id_text": "Bay 999 / nonexistent",  # doesn't exist
                "severity": 4,
                "nerc_cip_classification": "public",
                "model_version": PROD_MV,
            },
        ],
    }
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=payload,
    )
    body = r.json()
    assert body["inserted"] == 1
    assert len(body["errors"]) == 1
    assert "bay_id_text" in body["errors"][0]["error"]
    assert "Bay 999" in body["errors"][0]["error"]


@pytest.mark.asyncio
async def test_batch_ingest_unknown_defect_type_code_reports_error(
    client, substation_setup, admin_headers,
):
    """Unknown defect_type_code → row in errors."""
    s = substation_setup
    payload = {
        "publishability": _PUBLISHABLE,
        "defects": [{
            "source_detection_id": str(uuid4()),
            "defect_type_code": "made_up_defect",
            "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",
            "severity": 4,
            "nerc_cip_classification": "public",
            "model_version": PROD_MV,
        }],
    }
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=payload,
    )
    body = r.json()
    assert body["inserted"] == 0
    assert len(body["errors"]) == 1
    assert "made_up_defect" in body["errors"][0]["error"]


@pytest.mark.asyncio
async def test_batch_ingest_viewer_denied(
    client, substation_setup, viewer_headers,
):
    """Viewers (read-only role) get 403 on the ingest endpoint."""
    s = substation_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=viewer_headers,
        json={"publishability": _PUBLISHABLE, "defects": []},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_batch_ingest_cross_org_inspection_returns_404(
    client, substation_setup, seeded_other_org, other_headers,
):
    """Cross-org inspection_id (admin of org B hitting org A's
    inspection) → 404 per the multi-tenant pattern."""
    s = substation_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=other_headers,
        json={"publishability": _PUBLISHABLE, "defects": [{
            "source_detection_id": str(uuid4()),
            "defect_type_code": "hot_bushing",
            "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",
            "severity": 4,
            "nerc_cip_classification": "public",
            "model_version": PROD_MV,
        }]},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_batch_ingest_bcsi_defect_persisted(
    client, substation_setup, admin_headers, db,
):
    """BCSI-classified detection ingests fine; the role gate fires
    only on read."""
    s = substation_setup
    payload = {
        "publishability": _PUBLISHABLE,
        "defects": [{
            "source_detection_id": str(uuid4()),
            "defect_type_code": "arcing",
            "bay_id_text": "Bay 4 / 138kV / Breaker 4-3",
            "severity": 5,
            "nerc_cip_classification": "BCSI",
            "model_version": PROD_MV,
        }],
    }
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=payload,
    )
    assert r.json()["inserted"] == 1

    # Verify the row landed with the right classification.
    row = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().one()
    assert row.nerc_cip_classification == NercCipClassification.BCSI
    assert row.asset_id == s["bay"].id  # bay lookup worked
