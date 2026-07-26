"""Tests for `POST /inspections/resolve` (ADR-0033 PR-4b): the edge->cloud
inspection handshake that lets `tnv.delivery.ship` auto-resolve the cloud
`Inspection` id instead of an operator hand-populating
`site.toml [cloud].inspection_id`.

Covers:
* Idempotent create-or-get keyed on `(site_id, external_ref)` — a second
  call with the same pair returns the SAME id, `created=False`.
* The DB-level race path: two concurrent inserts for the same key collide
  on the unique constraint; the loser's `IntegrityError` resolves to the
  winner's row rather than raising or duplicating.
* Org resolution: human caller's own org (site must belong to it, else
  404) vs. service-token caller (org resolved from the *site*, since
  there is no inspection_id yet).
* Cross-org isolation: a caller cannot resolve/create against another
  org's site.
* Distinct external_ref values under the same site create distinct rows;
  NULL rows (ordinary `POST /inspections`) never collide with anything.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings, get_settings
from app.db.models import Inspection, Site, VerticalType
from app.main import create_app
from app.schemas.inspection import InspectionResolveRequest
from app.services import inspection_service

_SECRET = "edge-shared-secret-for-resolve-tests"


def _sign(body: bytes, secret: str = _SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


@pytest_asyncio.fixture
async def service_client():
    """Same pattern as test_ingest_service_token.py's `service_client`."""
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
async def site(db, seeded_org):
    org, _admin, _viewer = seeded_org
    s = Site(
        id=uuid4(), organization_id=org.id, name="Resolve Test Site",
        vertical=VerticalType.SOLAR,
    )
    db.add(s)
    await db.commit()
    return s


@pytest_asyncio.fixture
async def other_org_site(db, seeded_other_org):
    org, _user = seeded_other_org
    s = Site(
        id=uuid4(), organization_id=org.id, name="Other Org Site",
        vertical=VerticalType.SOLAR,
    )
    db.add(s)
    await db.commit()
    return s


def _payload(site_id, external_ref="2w-permian-block001-half-2026-07-14", **overrides):
    body = {
        "site_id": str(site_id),
        "external_ref": external_ref,
        "pilot_name": "TerranovaDrones",
        "drone_model": "M3T",
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# Human path — idempotent create-or-get + org scoping
# ---------------------------------------------------------------------------


async def test_human_resolve_creates_inspection(client, admin_headers, site, db):
    r = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers, json=_payload(site.id),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] is True

    row = (await db.execute(
        select(Inspection).where(Inspection.id == body["id"])
    )).scalar_one()
    assert row.site_id == site.id
    assert row.external_ref == "2w-permian-block001-half-2026-07-14"
    assert row.pilot_name == "TerranovaDrones"
    assert row.drone_model == "M3T"


async def test_human_resolve_is_idempotent_second_call_returns_same_row(
    client, admin_headers, site,
):
    r1 = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers, json=_payload(site.id),
    )
    assert r1.json()["created"] is True
    first_id = r1.json()["id"]

    r2 = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers, json=_payload(site.id),
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["created"] is False
    assert r2.json()["id"] == first_id


async def test_human_resolve_second_call_does_not_overwrite_metadata(
    client, admin_headers, site,
):
    """A create-or-GET, not a create-or-UPDATE: the second call's metadata
    is discarded — the caller gets back the row the FIRST call created."""
    r1 = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers,
        json=_payload(site.id, pilot_name="Pilot A"),
    )
    insp_id = r1.json()["id"]

    r2 = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers,
        json=_payload(site.id, pilot_name="Pilot B"),
    )
    assert r2.json()["id"] == insp_id

    get_r = await client.get(f"/api/v1/inspections/{insp_id}", headers=admin_headers)
    assert get_r.json()["pilot_name"] == "Pilot A"


async def test_distinct_external_ref_creates_distinct_rows(client, admin_headers, site):
    r1 = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers,
        json=_payload(site.id, external_ref="mission-1"),
    )
    r2 = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers,
        json=_payload(site.id, external_ref="mission-2"),
    )
    assert r1.json()["created"] is True
    assert r2.json()["created"] is True
    assert r1.json()["id"] != r2.json()["id"]


async def test_human_resolve_viewer_forbidden(client, viewer_headers, site):
    r = await client.post(
        "/api/v1/inspections/resolve", headers=viewer_headers, json=_payload(site.id),
    )
    assert r.status_code == 403


async def test_human_resolve_cross_org_site_404s(
    client, admin_headers, seeded_org, other_org_site,
):
    """The caller's org admin cannot create/resolve an inspection against a
    site that belongs to a DIFFERENT org, even though the site_id is real.

    (Requests `seeded_org` explicitly — it's the fixture that provisions
    the `admin@test.dev` row `admin_headers` authenticates as;
    `other_org_site` only depends on `seeded_other_org`, so without this
    the admin user wouldn't exist and the call would 401, not 404.)"""
    r = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers,
        json=_payload(other_org_site.id),
    )
    assert r.status_code == 404


async def test_human_resolve_unknown_site_404s(client, admin_headers, seeded_org):
    r = await client.post(
        "/api/v1/inspections/resolve", headers=admin_headers,
        json=_payload(uuid4()),
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Service-token path — org resolved from the SITE, not the caller
# ---------------------------------------------------------------------------


async def test_service_token_resolves_org_from_site(service_client, site, db):
    payload = _payload(site.id)
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        "/api/v1/inspections/resolve",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["created"] is True

    row = (await db.execute(
        select(Inspection).where(Inspection.id == result["id"])
    )).scalar_one()
    assert row.site_id == site.id


async def test_service_token_idempotent_across_repeated_calls(service_client, site):
    payload = _payload(site.id)
    body = json.dumps(payload, sort_keys=True).encode("utf-8")

    r1 = await service_client.post(
        "/api/v1/inspections/resolve",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    r2 = await service_client.post(
        "/api/v1/inspections/resolve",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r1.json()["created"] is True
    assert r2.json()["created"] is False
    assert r1.json()["id"] == r2.json()["id"]


async def test_service_token_missing_signature_falls_through_and_401s(service_client, site):
    r = await service_client.post(
        "/api/v1/inspections/resolve", json=_payload(site.id),
    )
    assert r.status_code == 401


async def test_service_token_bad_signature_rejected(service_client, site):
    payload = _payload(site.id)
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        "/api/v1/inspections/resolve",
        headers={
            "X-Terranova-Signature": _sign(body, secret="wrong-secret"),
            "Content-Type": "application/json",
        },
        content=body,
    )
    assert r.status_code == 401


async def test_service_token_unknown_site_404s(service_client):
    payload = _payload(uuid4())
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        "/api/v1/inspections/resolve",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 404


async def test_service_token_can_resolve_across_any_org_via_its_own_site(
    service_client, other_org_site, db,
):
    """A valid service signature resolves org from the target site — it
    creates the inspection under whichever org that site belongs to, not a
    caller-asserted org. This is expected (mirrors PR-4a's
    resolve_org_for_inspection precedent): the service credential is
    platform-wide by design; tenant isolation means the WRITE lands under
    the SITE's real org, never a forged one."""
    payload = _payload(other_org_site.id)
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    r = await service_client.post(
        "/api/v1/inspections/resolve",
        headers={"X-Terranova-Signature": _sign(body), "Content-Type": "application/json"},
        content=body,
    )
    assert r.status_code == 200, r.text
    row = (await db.execute(
        select(Inspection).where(Inspection.id == r.json()["id"])
    )).scalar_one()
    assert row.site_id == other_org_site.id


# ---------------------------------------------------------------------------
# Race-safe insert path (service-layer, no HTTP) — the IntegrityError branch
# ---------------------------------------------------------------------------


async def test_resolve_or_create_handles_integrity_error_race(db, seeded_org, site, monkeypatch):
    """Simulates the TOCTOU race directly at the service layer: the first
    committer wins; a concurrent second attempt (here forced via a
    monkeypatched `session.commit` that raises `IntegrityError` once) must
    resolve to the WINNER's row via a plain SELECT, not raise and not
    create a second row."""
    org, _admin, _viewer = seeded_org
    site_id = site.id  # capture before any rollback expires the ORM instance
    payload = InspectionResolveRequest(
        site_id=site_id, external_ref="race-mission", pilot_name="Racer",
    )

    # Real winner: commits normally.
    winner, created = await inspection_service.resolve_or_create(db, org.id, payload)
    assert created is True

    # Second "concurrent" attempt: force the commit to look like it lost
    # the race (unique-violation) even though the row already exists —
    # exercises the exact except-IntegrityError branch.
    from sqlalchemy.ext.asyncio import AsyncSession

    real_commit = AsyncSession.commit
    calls = {"n": 0}

    async def _flaky_commit(self):
        calls["n"] += 1
        if calls["n"] == 1:
            await self.rollback()
            raise IntegrityError("duplicate key", {}, Exception("unique violation"))
        return await real_commit(self)

    monkeypatch.setattr(AsyncSession, "commit", _flaky_commit)
    try:
        loser_result, loser_created = await inspection_service.resolve_or_create(
            db, org.id, payload,
        )
    finally:
        monkeypatch.setattr(AsyncSession, "commit", real_commit)

    assert loser_created is False
    assert loser_result.id == winner.id

    # No duplicate row landed in the DB.
    rows = (await db.execute(
        select(Inspection).where(
            Inspection.site_id == site_id, Inspection.external_ref == "race-mission",
        )
    )).scalars().all()
    assert len(rows) == 1


async def test_resolve_or_create_reraises_integrity_error_when_no_row_found(
    db, seeded_org, site, monkeypatch,
):
    """Defensive branch: if the commit raises IntegrityError but a SELECT
    on (site_id, external_ref) finds nothing (a constraint violation from
    something OTHER than this key colliding), the function must not
    swallow it as a false-positive "resolved" result — it re-raises."""
    org, _admin, _viewer = seeded_org
    payload = InspectionResolveRequest(
        site_id=site.id, external_ref="phantom-mission",
    )

    from sqlalchemy.ext.asyncio import AsyncSession

    async def _always_fails(self):
        await self.rollback()
        raise IntegrityError("duplicate key", {}, Exception("unique violation"))

    monkeypatch.setattr(AsyncSession, "commit", _always_fails)
    with pytest.raises(IntegrityError):
        await inspection_service.resolve_or_create(db, org.id, payload)
