"""Tests for the pilot lifecycle actions (Move #4 PR δ.2).

The accept/decline/complete state machine on a pilot's own dispatch requests.
Covers: valid transitions, the illegal-transition guard (409), pilot-scoping
(404 on another pilot's request — never leak its existence), auth rejection,
and the explicit pilot audit-log row (scoped to the request's customer org).
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.db.models import AuditLog, Pilot


@pytest.fixture(autouse=True)
def _disable_rate_limit():
    from app.middleware.rate_limit import limiter

    prev = limiter.enabled
    limiter.enabled = False
    yield
    limiter.enabled = prev


@pytest.fixture
def capture_emails(monkeypatch):
    """Swallow the best-effort pilot-notification email (no SMTP in tests)."""
    class _Recorder:
        def send(self, payload) -> None:  # pragma: no cover - trivial
            pass

    monkeypatch.setattr(
        "app.services.managed_flight_service.make_mailer_from_settings",
        lambda *a, **k: _Recorder(),
    )


async def _make_pilot(db, *, name, email, status="active") -> Pilot:
    p = Pilot(
        name=name,
        email=email,
        home_location="SRID=4326;POINT(-102.1 31.9)",
        service_radius_km=500,
        status=status,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


async def _make_inspection(client, headers) -> str:
    rs = await client.post("/api/v1/sites", headers=headers, json={"name": "Action Site"})
    assert rs.status_code == 201, rs.text
    ri = await client.post(
        "/api/v1/inspections",
        headers=headers,
        json={"site_id": rs.json()["id"], "inspection_date": "2026-07-01T00:00:00Z"},
    )
    assert ri.status_code == 201, ri.text
    return ri.json()["id"]


async def _dispatch(client, headers, insp_id, pilot_id) -> str:
    """Create a dispatch request; return its id."""
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=headers,
        json={"pilot_id": str(pilot_id)},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _setup_request(client, admin_headers, db, seeded_pilot) -> str:
    insp_id = await _make_inspection(client, admin_headers)
    return await _dispatch(client, admin_headers, insp_id, seeded_pilot.id)


# --- valid transitions ---


async def test_accept_requested_to_accepted(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "accepted"
    assert r.json()["id"] == req_id


async def test_decline_requested_to_declined(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/decline", headers=pilot_headers
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "declined"


async def test_complete_after_accept(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    ra = await client.post(
        f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers
    )
    assert ra.status_code == 200, ra.text
    rc = await client.post(
        f"/api/v1/pilot/requests/{req_id}/complete", headers=pilot_headers
    )
    assert rc.status_code == 200, rc.text
    assert rc.json()["status"] == "completed"


# --- illegal-transition guard (409) ---


async def test_complete_before_accept_conflicts(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/complete", headers=pilot_headers
    )
    assert r.status_code == 409, r.text


async def test_accept_twice_conflicts(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    await client.post(f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers
    )
    assert r.status_code == 409, r.text


async def test_decline_after_accept_conflicts(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    """Decline is only valid from 'requested'; you can't decline what you
    already accepted."""
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    await client.post(f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/decline", headers=pilot_headers
    )
    assert r.status_code == 409, r.text


# --- pilot-scoping (404) ---


async def test_action_on_other_pilots_request_404(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    """A pilot must not be able to accept a request targeting a different
    pilot — and 404, not 403, so the request's existence isn't leaked."""
    other = await _make_pilot(db, name="Other Otto", email="otto@test.dev")
    insp_id = await _make_inspection(client, admin_headers)
    other_req = await _dispatch(client, admin_headers, insp_id, other.id)

    r = await client.post(
        f"/api/v1/pilot/requests/{other_req}/accept", headers=pilot_headers
    )
    assert r.status_code == 404, r.text

    # And the other pilot's request is untouched (still 'requested').
    rq = await client.get(
        "/api/v1/pilot/requests",
        headers={"Authorization": "Bearer dev-pilot-otto@test.dev"},
    )
    assert rq.json()[0]["status"] == "requested"


async def test_action_on_unknown_request_404(client, seeded_pilot, pilot_headers):
    r = await client.post(
        f"/api/v1/pilot/requests/{uuid.uuid4()}/accept", headers=pilot_headers
    )
    assert r.status_code == 404, r.text


# --- auth ---


async def test_action_requires_bearer_token(client, seeded_pilot):
    r = await client.post(f"/api/v1/pilot/requests/{uuid.uuid4()}/accept")
    assert r.status_code == 401, r.text


async def test_action_rejects_user_token(
    client, seeded_org, admin_headers, seeded_pilot, db, capture_emails
):
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/accept", headers=admin_headers
    )
    assert r.status_code == 401, r.text


# --- audit ---


async def test_accept_writes_pilot_audit_row(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    """The pilot's action is recorded in the audit log under the request's
    customer org (so the customer sees the pilot responded), with
    actor_type='pilot' and no user_id."""
    org = seeded_org[0]
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    r = await client.post(
        f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers
    )
    assert r.status_code == 200, r.text

    rows = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.resource_type == "managed-flight-request",
                AuditLog.action == "accept",
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor_type == "pilot"
    assert row.actor_label == "pilot@test.dev"
    assert row.user_id is None
    assert str(row.organization_id) == str(org.id)
    assert str(row.resource_id) == req_id
    assert row.extra == {"from": "requested", "to": "accepted"}


async def test_customer_admin_sees_pilot_action_in_audit_log(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    """End-to-end: the customer org's admin sees the pilot's accept in their
    own (org-scoped) audit-log feed."""
    req_id = await _setup_request(client, admin_headers, db, seeded_pilot)
    await client.post(f"/api/v1/pilot/requests/{req_id}/accept", headers=pilot_headers)

    r = await client.get("/api/v1/audit-log", headers=admin_headers)
    assert r.status_code == 200, r.text
    items = r.json().get("items", r.json())
    pilot_events = [
        i for i in items
        if i.get("actor_type") == "pilot" and i.get("action") == "accept"
    ]
    assert len(pilot_events) == 1
