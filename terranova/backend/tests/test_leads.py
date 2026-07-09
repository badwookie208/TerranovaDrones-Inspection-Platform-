"""Lead intake endpoints — free-first-flight funnel (Move #2 PR β).

Public POST creates leads. Admin-only GET lists them.

Pre-customer surface: POST has no auth (anyone with the URL can
submit); GET is global-across-all-orgs because the founder reviewing
leads sees everyone's submission. Both are documented exemptions in
`KNOWN_ISOLATION_COVERED` of test_multi_tenant_isolation.
"""
from __future__ import annotations

from sqlalchemy import select

from app.db.models import Lead
from app.middleware.rate_limit import limiter


_VALID_PAYLOAD = {
    "name": "Asset Manager",
    "email": "am@example-utility.com",
    "vertical": "solar",
    "capacity_mw": 45.0,
    "location": "Midland, TX",
    "description": "We have 4 sites, want to evaluate.",
}


async def test_post_creates_a_lead_anonymously(client, db):
    r = await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    assert r.status_code == 201, r.text
    assert r.json() == {"ok": True}

    rows = (await db.execute(select(Lead))).scalars().all()
    assert len(rows) == 1
    assert rows[0].name == "Asset Manager"
    assert rows[0].email == "am@example-utility.com"
    assert rows[0].vertical == "solar"
    assert rows[0].capacity_mw == 45.0
    assert rows[0].status == "new"
    assert rows[0].source == "pricing_page"


async def test_post_normalizes_email_to_lowercase(client, db):
    payload = {**_VALID_PAYLOAD, "email": "MixedCase@Example.COM"}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 201
    row = (await db.execute(select(Lead))).scalar_one()
    assert row.email == "mixedcase@example.com"


async def test_post_accepts_substation_with_no_capacity_mw(client, db):
    payload = {
        **_VALID_PAYLOAD,
        "vertical": "substation",
        "capacity_mw": None,
        "description": "3 substations, NERC CIP scope TBD.",
    }
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 201
    row = (await db.execute(select(Lead))).scalar_one()
    assert row.vertical == "substation"
    assert row.capacity_mw is None


async def test_post_rejects_invalid_email(client):
    payload = {**_VALID_PAYLOAD, "email": "not-an-email"}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 422


async def test_post_rejects_invalid_vertical(client):
    payload = {**_VALID_PAYLOAD, "vertical": "wind"}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 422


async def test_post_rejects_negative_capacity(client):
    payload = {**_VALID_PAYLOAD, "capacity_mw": -5.0}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 422


async def test_post_is_rate_limited_after_burst(client):
    """The 11th submission from the same IP within 60s gets a 429.

    Prod limit is 10/min/IP per `config.rate_limit_lead_create`. This
    proves the @limiter.limit decoration is wired correctly.
    """
    limiter.reset()
    limiter.enabled = True
    try:
        for i in range(11):
            r = await client.post(
                "/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD
            )
            if r.status_code == 429:
                assert "Rate limit" in r.json()["detail"]
                return
        assert False, "expected a 429 within 11 requests, got none"
    finally:
        limiter.reset()


async def test_get_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers
):
    # Seed a lead via the public endpoint first.
    await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)

    # Anonymous → 401
    r_anon = await client.get("/api/v1/leads")
    assert r_anon.status_code == 401

    # Viewer → 403
    r_viewer = await client.get("/api/v1/leads", headers=viewer_headers)
    assert r_viewer.status_code == 403

    # Plain customer-org admin → 403. Leads are cross-org; only Terranova
    # staff may read the pipeline (regression guard for the admin->staff
    # migration — a customer admin must not see other tenants' leads).
    r_admin = await client.get("/api/v1/leads", headers=admin_headers)
    assert r_admin.status_code == 403

    # Terranova staff → 200
    r_staff = await client.get("/api/v1/leads", headers=staff_headers)
    assert r_staff.status_code == 200
    body = r_staff.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "Asset Manager"


async def test_get_returns_newest_first(client, seeded_org, staff_headers):
    for i in range(3):
        payload = {**_VALID_PAYLOAD, "name": f"Lead {i}"}
        await client.post("/api/v1/leads/free-flight-request", json=payload)

    r = await client.get("/api/v1/leads", headers=staff_headers)
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 3
    # Newest first.
    assert items[0]["name"] == "Lead 2"
    assert items[2]["name"] == "Lead 0"


async def test_get_filters_by_status(client, seeded_org, staff_headers, db):
    await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    payload2 = {**_VALID_PAYLOAD, "name": "Different Status"}
    await client.post("/api/v1/leads/free-flight-request", json=payload2)

    # Manually flip one lead's status to 'contacted' so the filter has
    # something to distinguish.
    rows = (await db.execute(select(Lead))).scalars().all()
    rows[0].status = "contacted"
    await db.commit()

    r_new = await client.get("/api/v1/leads?status=new", headers=staff_headers)
    assert r_new.status_code == 200
    assert r_new.json()["total"] == 1

    r_contacted = await client.get(
        "/api/v1/leads?status=contacted", headers=staff_headers
    )
    assert r_contacted.status_code == 200
    assert r_contacted.json()["total"] == 1
