"""Tests for the pilot self-service portal (Move #4 PR δ.1).

Auth surface (`get_current_pilot`, Model A): a platform-scoped pilot identity
distinct from `get_current_user`. The load-bearing invariant is **pilot
scoping** — a pilot sees ONLY the dispatch requests targeting them, across any
customer org, and never another pilot's queue.
"""
from __future__ import annotations

import pytest

from app.db.models import Pilot


@pytest.fixture(autouse=True)
def _disable_rate_limit():
    """The dispatch-create endpoint (used to set up requests) is rate-limited;
    the slowapi store is a module-level singleton, so disable for determinism."""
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


async def _make_pilot(db, *, name, email, status="active", clerk=None) -> Pilot:
    p = Pilot(
        name=name,
        email=email,
        clerk_user_id=clerk,
        home_location="SRID=4326;POINT(-102.1 31.9)",
        service_radius_km=500,
        status=status,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


async def _make_inspection(client, headers, *, site_name="Portal Site") -> str:
    rs = await client.post(
        "/api/v1/sites", headers=headers, json={"name": site_name}
    )
    assert rs.status_code == 201, rs.text
    site_id = rs.json()["id"]
    ri = await client.post(
        "/api/v1/inspections",
        headers=headers,
        json={"site_id": site_id, "inspection_date": "2026-07-01T00:00:00Z"},
    )
    assert ri.status_code == 201, ri.text
    return ri.json()["id"]


async def _dispatch(client, headers, insp_id, pilot_id, *, notes=None) -> None:
    r = await client.post(
        f"/api/v1/inspections/{insp_id}/managed-flight-request",
        headers=headers,
        json={"pilot_id": str(pilot_id), "notes": notes},
    )
    assert r.status_code == 201, r.text


# --- auth ---


async def test_me_requires_bearer_token(client):
    r = await client.get("/api/v1/pilot/me")
    assert r.status_code == 401, r.text


async def test_me_rejects_a_user_token(client, seeded_org, admin_headers):
    """A customer/staff user token must NOT authenticate as a pilot."""
    r = await client.get("/api/v1/pilot/me", headers=admin_headers)
    assert r.status_code == 401, r.text


async def test_me_unknown_pilot_401(client):
    r = await client.get(
        "/api/v1/pilot/me",
        headers={"Authorization": "Bearer dev-pilot-nobody@test.dev"},
    )
    assert r.status_code == 401, r.text


async def test_me_inactive_pilot_403(client, db):
    await _make_pilot(db, name="Pending Pat", email="pending@test.dev", status="pending")
    r = await client.get(
        "/api/v1/pilot/me",
        headers={"Authorization": "Bearer dev-pilot-pending@test.dev"},
    )
    assert r.status_code == 403, r.text


async def test_me_returns_profile(client, seeded_pilot, pilot_headers):
    r = await client.get("/api/v1/pilot/me", headers=pilot_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == str(seeded_pilot.id)
    assert body["name"] == "Pat Pilot"
    assert body["email"] == "pilot@test.dev"
    assert body["status"] == "active"
    assert body["credential_level"] == "part107_ir_insured"


# --- request queue ---


async def test_requests_empty_when_none(client, seeded_pilot, pilot_headers):
    r = await client.get("/api/v1/pilot/requests", headers=pilot_headers)
    assert r.status_code == 200, r.text
    assert r.json() == []


async def test_requests_lists_own_with_context(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    insp_id = await _make_inspection(client, admin_headers, site_name="Permian A")
    await _dispatch(client, admin_headers, insp_id, seeded_pilot.id, notes="fly this week")

    r = await client.get("/api/v1/pilot/requests", headers=pilot_headers)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["inspection_id"] == insp_id
    assert row["status"] == "requested"
    assert row["notes"] == "fly this week"
    assert row["site_name"] == "Permian A"
    assert row["customer_org_name"] == "Test Org"
    assert row["inspection_date"].startswith("2026-07-01")


async def test_requests_scoped_to_pilot_not_leaking_other_pilot(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    """The isolation gate: a request targeting pilot B must never appear in
    pilot A's queue."""
    other_pilot = await _make_pilot(db, name="Other Otto", email="otto@test.dev")
    insp_id = await _make_inspection(client, admin_headers)
    await _dispatch(client, admin_headers, insp_id, other_pilot.id)  # targets B, not A

    r = await client.get("/api/v1/pilot/requests", headers=pilot_headers)  # A
    assert r.status_code == 200, r.text
    assert r.json() == []


async def test_requests_visible_across_customer_orgs(
    client, admin_headers, other_headers, seeded_org, seeded_other_org,
    seeded_pilot, pilot_headers, db, capture_emails,
):
    """Pilots are platform-scoped: a pilot sees their dispatches from ANY
    customer org, not just one."""
    insp_a = await _make_inspection(client, admin_headers, site_name="Org A Site")
    insp_b = await _make_inspection(client, other_headers, site_name="Org B Site")
    await _dispatch(client, admin_headers, insp_a, seeded_pilot.id)
    await _dispatch(client, other_headers, insp_b, seeded_pilot.id)

    r = await client.get("/api/v1/pilot/requests", headers=pilot_headers)
    assert r.status_code == 200, r.text
    orgs = {row["customer_org_name"] for row in r.json()}
    assert orgs == {"Test Org", "Other Org"}


async def test_requests_status_filter(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    insp_id = await _make_inspection(client, admin_headers)
    await _dispatch(client, admin_headers, insp_id, seeded_pilot.id)

    r_match = await client.get(
        "/api/v1/pilot/requests?status=requested", headers=pilot_headers
    )
    assert r_match.status_code == 200
    assert len(r_match.json()) == 1

    r_none = await client.get(
        "/api/v1/pilot/requests?status=accepted", headers=pilot_headers
    )
    assert r_none.status_code == 200
    assert r_none.json() == []


async def test_requests_newest_first(
    client, seeded_org, admin_headers, seeded_pilot, pilot_headers, db, capture_emails
):
    insp1 = await _make_inspection(client, admin_headers, site_name="First Site")
    await _dispatch(client, admin_headers, insp1, seeded_pilot.id)
    insp2 = await _make_inspection(client, admin_headers, site_name="Second Site")
    await _dispatch(client, admin_headers, insp2, seeded_pilot.id)

    r = await client.get("/api/v1/pilot/requests", headers=pilot_headers)
    assert r.status_code == 200, r.text
    names = [row["site_name"] for row in r.json()]
    assert names == ["Second Site", "First Site"]  # newest dispatch first


async def test_requests_requires_pilot_auth(client, seeded_org, admin_headers):
    r = await client.get("/api/v1/pilot/requests", headers=admin_headers)
    assert r.status_code == 401, r.text
