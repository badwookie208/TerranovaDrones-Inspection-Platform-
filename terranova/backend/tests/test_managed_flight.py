"""Tests for the managed-flight dispatch request (Move #4 PR α.2).

Covers the write-flow: happy-path create + pilot email, org isolation (404 on a
cross-org inspection), invalid/inactive pilot, and the admin-only role gate.
"""
from __future__ import annotations

import uuid

import pytest

from app.db.models import Pilot


@pytest.fixture(autouse=True)
def _disable_rate_limit():
    """The endpoint is rate-limited (strict cost-tier, sends email); the
    slowapi storage is a module-level singleton that persists across tests, so
    disable it here for deterministic assertions."""
    from app.middleware.rate_limit import limiter

    prev = limiter.enabled
    limiter.enabled = False
    yield
    limiter.enabled = prev


@pytest.fixture
def capture_emails(monkeypatch):
    """Record EmailPayloads instead of sending, so we can assert the pilot was
    notified without an SMTP server."""
    sent: list = []

    class _Recorder:
        def send(self, payload) -> None:
            sent.append(payload)

    monkeypatch.setattr(
        "app.services.managed_flight_service.make_mailer_from_settings",
        lambda *a, **k: _Recorder(),
    )
    return sent


async def _make_pilot(db, *, email: str = "pilot@p.dev", status: str = "active") -> str:
    p = Pilot(
        name="Test Pilot",
        email=email,
        home_location="SRID=4326;POINT(-102.1 31.9)",
        service_radius_km=500,
        status=status,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return str(p.id)


async def _make_inspection(client, headers) -> str:
    rs = await client.post("/api/v1/sites", headers=headers, json={"name": "MF Site"})
    assert rs.status_code == 201, rs.text
    site_id = rs.json()["id"]
    ri = await client.post(
        "/api/v1/inspections",
        headers=headers,
        json={"site_id": site_id, "inspection_date": "2026-07-01T00:00:00Z"},
    )
    assert ri.status_code == 201, ri.text
    return ri.json()["id"]


async def test_request_creates_dispatch_and_emails_pilot(
    client, admin_headers, seeded_org, db, capture_emails
):
    insp_id = await _make_inspection(client, admin_headers)
    pilot_id = await _make_pilot(db)

    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=admin_headers,
        json={"pilot_id": pilot_id, "notes": "please fly soon"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["inspection_id"] == insp_id
    assert body["pilot_id"] == pilot_id
    assert body["status"] == "requested"
    assert body["notes"] == "please fly soon"
    assert body["requested_by_user_id"] is not None

    assert len(capture_emails) == 1
    assert capture_emails[0].to == "pilot@p.dev"


async def test_request_cross_org_inspection_returns_404(
    client, admin_headers, other_headers, seeded_org, seeded_other_org, db, capture_emails
):
    # Org B owns the inspection; org A must not be able to dispatch on it.
    insp_id = await _make_inspection(client, other_headers)
    pilot_id = await _make_pilot(db)

    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=admin_headers,
        json={"pilot_id": pilot_id},
    )
    assert r.status_code == 404, r.text
    assert capture_emails == []  # nothing dispatched, no email


async def test_request_unknown_pilot_returns_404(
    client, admin_headers, seeded_org, capture_emails
):
    insp_id = await _make_inspection(client, admin_headers)
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=admin_headers,
        json={"pilot_id": str(uuid.uuid4())},
    )
    assert r.status_code == 404, r.text


async def test_request_inactive_pilot_returns_404(
    client, admin_headers, seeded_org, db, capture_emails
):
    insp_id = await _make_inspection(client, admin_headers)
    pilot_id = await _make_pilot(db, email="inactive@p.dev", status="inactive")
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=admin_headers,
        json={"pilot_id": pilot_id},
    )
    assert r.status_code == 404, r.text


async def test_request_viewer_forbidden(
    client, admin_headers, viewer_headers, seeded_org, db, capture_emails
):
    insp_id = await _make_inspection(client, admin_headers)  # admin sets it up
    pilot_id = await _make_pilot(db)
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=viewer_headers,
        json={"pilot_id": pilot_id},
    )
    assert r.status_code == 403, r.text
