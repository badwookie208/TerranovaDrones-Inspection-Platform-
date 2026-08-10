"""Quote endpoint tests — Quote arc PR β.1.

All routes are admin-only by design (memo D1 + leads-precedent
admin-cross-org pattern). Tests pin role-gating + happy-paths +
basic 404 + 422 paths.
"""
from __future__ import annotations

from decimal import Decimal

from app.schemas.quote import SolarQuoteInputs
from app.services.pricing import compute_tier_base

_SOLAR_BODY = {
    "customer_name": "Acme Solar",
    "customer_email": "ops@acme-solar.com",
    "customer_location": "Midland, TX",
    "inputs": {
        "vertical": "solar",
        "mw": 50.0,
        "inspections_per_year": 1,
        "travel_distance_miles": 0,
    },
}

#: The tier base the pricing service computes for ``_SOLAR_BODY``.
#:
#: 🔴 DERIVED, NOT HARDCODED — that is the fix, not a shortcut. These tests are
#: about the ENDPOINT: does it 201, does it store the computed base, does an
#: explicit override win, is the base immutable on update. They are not about
#: what solar costs. Pinning the literal $2,100 here meant a pricing change
#: broke SEVEN tests across two files with nothing to do with pricing — noise
#: that teaches people to bulk-update expected values without reading them.
#:
#: ``tests/test_pricing.py`` owns the price levels and asserts the literals
#: there, exactly once, in the module whose subject they actually are.
_EXPECTED_BASE = compute_tier_base(
    SolarQuoteInputs(mw=50.0, inspections_per_year=1, travel_distance_miles=0, years=1)
)


async def test_create_quote_as_staff_201(client, seeded_org, staff_headers):
    r = await client.post("/api/v1/quotes", json=_SOLAR_BODY, headers=staff_headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["customer_name"] == "Acme Solar"
    assert body["vertical"] == "solar"
    assert body["status"] == "draft"
    assert Decimal(body["tier_base_amount_usd"]) == _EXPECTED_BASE
    assert Decimal(body["total_amount_usd"]) == _EXPECTED_BASE
    assert body["line_items"] == []


async def test_create_quote_as_viewer_403(client, seeded_org, viewer_headers):
    r = await client.post("/api/v1/quotes", json=_SOLAR_BODY, headers=viewer_headers)
    assert r.status_code == 403


async def test_create_quote_as_plain_admin_403(client, seeded_org, admin_headers):
    # Quotes are cross-org (Terranova staff only). A customer-org admin —
    # NOT platform staff — must be rejected, else one tenant's admin could
    # read/create another tenant's quotes. Regression guard for the
    # require_role('admin') -> require_staff migration (PR 3).
    r = await client.post("/api/v1/quotes", json=_SOLAR_BODY, headers=admin_headers)
    assert r.status_code == 403


async def test_create_quote_anonymous_401(client, seeded_org):
    r = await client.post("/api/v1/quotes", json=_SOLAR_BODY)
    assert r.status_code == 401


async def test_create_quote_negative_mw_422(client, seeded_org, staff_headers):
    bad = {**_SOLAR_BODY, "inputs": {**_SOLAR_BODY["inputs"], "mw": -1.0}}
    r = await client.post("/api/v1/quotes", json=bad, headers=staff_headers)
    assert r.status_code == 422


async def test_create_quote_with_line_items_and_override(client, seeded_org, staff_headers):
    body = {
        **_SOLAR_BODY,
        "line_items": [
            {"label": "Travel surcharge", "amount_usd": "400.00"},
            {"label": "Discount", "amount_usd": "-150.00"},
        ],
        "total_amount_usd": "2000.00",
    }
    r = await client.post("/api/v1/quotes", json=body, headers=staff_headers)
    assert r.status_code == 201
    out = r.json()
    assert len(out["line_items"]) == 2
    assert Decimal(out["total_amount_usd"]) == Decimal("2000.00")
    assert Decimal(out["tier_base_amount_usd"]) == _EXPECTED_BASE


async def test_list_quotes_paginated_and_filtered(client, seeded_org, staff_headers):
    for i in range(3):
        await client.post(
            "/api/v1/quotes",
            json={**_SOLAR_BODY, "customer_email": f"c{i}@example.com"},
            headers=staff_headers,
        )
    # Mark one as sent.
    list_r = await client.get("/api/v1/quotes", headers=staff_headers)
    first_id = list_r.json()["items"][0]["id"]
    await client.patch(
        f"/api/v1/quotes/{first_id}",
        json={"status": "sent"},
        headers=staff_headers,
    )

    all_r = await client.get("/api/v1/quotes", headers=staff_headers)
    assert all_r.json()["total"] == 3

    sent_r = await client.get("/api/v1/quotes?status=sent", headers=staff_headers)
    assert sent_r.json()["total"] == 1


async def test_list_quotes_viewer_forbidden(client, seeded_org, viewer_headers):
    r = await client.get("/api/v1/quotes", headers=viewer_headers)
    assert r.status_code == 403


async def test_get_quote_404_on_missing(client, seeded_org, staff_headers):
    r = await client.get("/api/v1/quotes/999999", headers=staff_headers)
    assert r.status_code == 404


async def test_patch_quote_replaces_line_items(client, seeded_org, staff_headers):
    created = await client.post(
        "/api/v1/quotes",
        json={**_SOLAR_BODY, "line_items": [{"label": "A", "amount_usd": "100.00"}]},
        headers=staff_headers,
    )
    quote_id = created.json()["id"]

    patched = await client.patch(
        f"/api/v1/quotes/{quote_id}",
        json={
            "line_items": [
                {"label": "X", "amount_usd": "50.00"},
                {"label": "Y", "amount_usd": "75.00"},
            ]
        },
        headers=staff_headers,
    )
    assert patched.status_code == 200
    items = patched.json()["line_items"]
    assert [it["label"] for it in items] == ["X", "Y"]
    assert [it["position"] for it in items] == [0, 1]


async def test_patch_quote_404_on_missing(client, seeded_org, staff_headers):
    r = await client.patch(
        "/api/v1/quotes/999999", json={"status": "sent"}, headers=staff_headers
    )
    assert r.status_code == 404


# ---- GET /quotes/{id}/pdf (β.2) ----

async def test_get_pdf_admin_returns_application_pdf(
    client, seeded_org, staff_headers, monkeypatch
):
    # WeasyPrint isn't installed on CI; stub the writer used by the renderer.
    from app.services import quote_pdf as quote_pdf_module
    monkeypatch.setattr(
        quote_pdf_module, "_default_pdf_writer",
        lambda html, base_url: b"%PDF-FAKE-STUB",
    )
    created = await client.post("/api/v1/quotes", json=_SOLAR_BODY, headers=staff_headers)
    quote_id = created.json()["id"]

    r = await client.get(f"/api/v1/quotes/{quote_id}/pdf", headers=staff_headers)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers.get("content-disposition", "") or \
        "inline" in r.headers.get("content-disposition", "")
    assert r.content == b"%PDF-FAKE-STUB"


async def test_get_pdf_viewer_forbidden(client, seeded_org, viewer_headers):
    r = await client.get("/api/v1/quotes/1/pdf", headers=viewer_headers)
    assert r.status_code == 403


async def test_get_pdf_404_on_missing(client, seeded_org, staff_headers, monkeypatch):
    from app.services import quote_pdf as quote_pdf_module
    monkeypatch.setattr(
        quote_pdf_module, "_default_pdf_writer",
        lambda html, base_url: b"%PDF-FAKE-STUB",
    )
    r = await client.get("/api/v1/quotes/999999/pdf", headers=staff_headers)
    assert r.status_code == 404
