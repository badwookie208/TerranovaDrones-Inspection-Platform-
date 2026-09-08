"""ADR-0033 PR-4a tests: service-token (HMAC) auth on the edge->cloud ingest
receivers, in addition to the existing role-gated human Bearer path.

Covers both routes `require_role_or_service` now guards:
`POST /inspections/{id}/detection-findings` and
`POST /inspections/{id}/substation-defects`.

Fixtures build their own `client` (rather than reusing conftest's) because
the service-token path only activates when `settings.edge_ingest_shared_secret`
is non-blank -- overridden here via `app.dependency_overrides[get_settings]`,
never a real env var (keeps every other test's default-blank behavior
untouched).
"""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.models import (
    Asset, AssetType, Defect, DefectType, Inspection, Site, VerticalType,
)
from app.main import create_app

_SECRET = "edge-shared-secret-for-tests"
PROD_MV = "hotspot_unet-0.4.0-prod"

_MODULE_LAT = 31.90
_MODULE_LNG = -102.10


def _sign(body: bytes, secret: str = _SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


@pytest_asyncio.fixture
async def service_client():
    """Same ASGI test client as conftest's `client`, but with
    `edge_ingest_shared_secret` set so the service-token branch of
    `require_role_or_service` is reachable."""
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        env="test",
        auth_dev_bypass=True,
        edge_ingest_shared_secret=_SECRET,
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver",
    ) as c:
        yield c


@pytest_asyncio.fixture
async def solar_setup(db, seeded_org):
    """Mirrors test_detection_findings_ingest.py's fixture of the same name."""
    org, _admin, _viewer = seeded_org

    type_rows = [
        DefectType(
            id=uuid4(), vertical=VerticalType.SOLAR,
            code="hotspot_multi", display_name="Multi-cell hotspot",
            default_severity=4,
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

    return {"org": org, "site": site, "module": module, "inspection": inspection}


@pytest_asyncio.fixture
async def other_org_inspection(db, seeded_other_org):
    """A second org's site + inspection — the cross-tenant target for the
    "service token can't forge into the wrong org" test."""
    org, _user = seeded_other_org
    site = Site(
        id=uuid4(), organization_id=org.id, name="Other Org Solar Farm",
        vertical=VerticalType.SOLAR,
    )
    db.add(site)
    await db.flush()
    inspection = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime.now(timezone.utc),
    )
    db.add(inspection)
    await db.commit()
    return {"org": org, "site": site, "inspection": inspection}


def _envelope(findings, *, unpublishable=False, reasons=None):
    return {
        "schema_version": 1,
        "idempotency_key": "test-idempotency-key",
        "generated_at_utc": "2026-07-26T00:00:00Z",
        "publishability": {
            "unpublishable": unpublishable,
            "unpublishable_reasons": reasons or [],
            "model_versions": sorted({f["model_version"] for f in findings}),
        },
        "findings": findings,
    }


def _finding(**overrides):
    base = {
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hotspot_multi",
        "severity": 4,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# detection-findings — service token accepted
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_service_token_accepted_and_org_resolved_from_inspection(
    service_client, solar_setup, db,
):
    s = solar_setup
    payload = _envelope([_finding()])
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 201, r.text
    result = r.json()
    assert result["inserted"] == 1
    assert result["errors"] == []

    row = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().one()
    assert row.asset_id == s["module"].id


@pytest.mark.asyncio
async def test_service_token_missing_signature_falls_through_and_401s(
    service_client, solar_setup,
):
    """No Authorization header + no X-Terranova-Signature -> the request
    falls through to the human path and gets the standard 401 (missing
    bearer token), not a silent pass."""
    s = solar_setup
    payload = _envelope([_finding()])
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        json=payload,
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_service_token_bad_signature_rejected(
    service_client, solar_setup,
):
    s = solar_setup
    payload = _envelope([_finding()])
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers={
            "X-Terranova-Signature": _sign(body, secret="wrong-secret"),
            "Content-Type": "application/json",
        },
        content=body,
    )
    # Falls through to the human path with no Authorization header -> 401.
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_verify_service_signature_non_ascii_header_returns_false_not_raises():
    """A non-ASCII signature header must FAIL CLOSED (return False), not raise.
    Starlette decodes headers as latin-1, so bytes 0x80-0xFF reach the verifier;
    `compare_digest` raises TypeError on a non-ASCII str, so we compare as bytes.
    (Tested at the function, not through httpx — the test client refuses to send
    a non-ASCII header value, so the end-to-end path can't be exercised there.)"""
    from types import SimpleNamespace

    from app.middleware.auth import _verify_service_signature

    class _Req:
        def __init__(self, sig: str, body: bytes) -> None:
            self.headers = {"x-terranova-signature": sig}
            self._body = body

        async def body(self) -> bytes:
            return self._body

    req = _Req("sha256=deadbeefÿþ", b"{}")
    settings = SimpleNamespace(edge_ingest_shared_secret="s3cr3t")
    result = await _verify_service_signature(req, settings)  # must not raise
    assert result is False


@pytest.mark.asyncio
async def test_service_token_disabled_by_default_falls_through(
    client, solar_setup,
):
    """The ordinary `client` fixture has a blank `edge_ingest_shared_secret`
    (the default) -- a signature header is simply ignored (not verified
    against anything) and the request still needs a real Bearer token."""
    s = solar_setup
    payload = _envelope([_finding()])
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers={
            "X-Terranova-Signature": _sign(body),
            "Content-Type": "application/json",
        },
        content=body,
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_service_token_cannot_forge_into_wrong_org(
    service_client, solar_setup, other_org_inspection, db,
):
    """A valid service signature still only ever writes into the org that
    OWNS the target `inspection_id` -- pointing it at another org's
    inspection just ingests into that (different, but still correctly
    resolved) org; it never lets the caller assert an arbitrary org_id.
    This tests the resolution is join-derived, not caller-supplied, by
    checking the defect lands under the *other* org's own inspection, and
    that org A's inspection is untouched."""
    other = other_org_inspection
    payload = _envelope([_finding()])
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        f"/api/v1/inspections/{other['inspection'].id}/detection-findings",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 201, r.text
    rows = (await db.execute(
        select(Defect).where(Defect.inspection_id == other["inspection"].id)
    )).scalars().all()
    assert len(rows) == 1

    s = solar_setup
    untouched = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().all()
    assert untouched == []


@pytest.mark.asyncio
async def test_service_token_unknown_inspection_id_404s(service_client):
    body = json.dumps(_envelope([]), sort_keys=True).encode("utf-8")
    r = await service_client.post(
        f"/api/v1/inspections/{uuid4()}/detection-findings",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Existing human Bearer-token path still works, even with the secret set
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_human_bearer_path_still_works_when_secret_configured(
    service_client, solar_setup, db,
):
    s = solar_setup
    payload = _envelope([_finding()])
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers={"Authorization": "Bearer dev-admin@test.dev"},
        json=payload,
    )
    assert r.status_code == 201, r.text
    row = (await db.execute(
        select(Defect).where(Defect.inspection_id == s["inspection"].id)
    )).scalars().one()
    assert row.asset_id == s["module"].id


@pytest.mark.asyncio
async def test_human_viewer_still_denied_when_secret_configured(
    service_client, solar_setup,
):
    s = solar_setup
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers={"Authorization": "Bearer dev-viewer@test.dev"},
        json=_envelope([]),
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_human_cross_org_still_404s_when_secret_configured(
    service_client, solar_setup, other_org_inspection,
):
    """A human caller can't use their own Bearer token to reach across orgs
    even once the service-token feature is enabled."""
    other = other_org_inspection
    r = await service_client.post(
        f"/api/v1/inspections/{other['inspection'].id}/detection-findings",
        headers={"Authorization": "Bearer dev-admin@test.dev"},
        json=_envelope([_finding()]),
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# substation-defects route — same guard, lighter coverage (auth-path only)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def substation_setup(db, seeded_org):
    org, _admin, _viewer = seeded_org
    type_rows = [
        DefectType(
            id=uuid4(), vertical=VerticalType.SUBSTATION,
            code="thermal_anomaly", display_name="Thermal anomaly",
            default_severity=3,
        ),
    ]
    db.add_all(type_rows)
    await db.flush()

    site = Site(
        id=uuid4(), organization_id=org.id, name="North Substation",
        vertical=VerticalType.SUBSTATION,
    )
    db.add(site)
    await db.flush()

    bay = Asset(
        id=uuid4(), site_id=site.id, asset_type=AssetType.BAY,
        external_id="BAY-1", name="Bay 1",
    )
    db.add(bay)
    await db.flush()

    inspection = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime.now(timezone.utc),
    )
    db.add(inspection)
    await db.commit()
    return {"org": org, "site": site, "bay": bay, "inspection": inspection}


def _substation_payload():
    # Added 2026-09-08: the substation receiver gained ADR-0033's double
    # publishability gate, which it had never had. Both fields are required —
    # see `test_substation_ingest_publishability.py` for why not optional.
    return {
        "publishability": {
            "unpublishable": False,
            "unpublishable_reasons": [],
            "model_versions": ["substation_thermal-0.3.0-prod"],
        },
        "defects": [{
            "source_detection_id": str(uuid4()),
            "defect_type_code": "thermal_anomaly",
            "bay_id_text": "BAY-1",
            "severity": 3,
            "nerc_cip_classification": "public",
            "model_version": "substation_thermal-0.3.0-prod",
        }],
    }


@pytest.mark.asyncio
async def test_substation_service_token_accepted(
    service_client, substation_setup, db,
):
    s = substation_setup
    payload = _substation_payload()
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 201, r.text
    assert r.json()["inserted"] == 1


@pytest.mark.asyncio
async def test_substation_missing_signature_401s(service_client, substation_setup):
    s = substation_setup
    r = await service_client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        json=_substation_payload(),
    )
    assert r.status_code == 401
