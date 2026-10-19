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


_SCREENING_BODY = {
    **_SOLAR_BODY,
    "inputs": {
        "vertical": "solar",
        "service": "screening",
        "mw": 100.0,
        "inspections_per_year": 1,
        "travel_distance_miles": 0,
    },
}


async def test_screening_preview_and_create_agree_and_persist_the_service(
    client, seeded_org, staff_headers
):
    """The schema docstring's drift warning, pinned: the preview the rep sees
    and the quote that follows share one code path, and the stored `inputs`
    (what the PDF reads) carry `service`."""
    p = await client.post(
        "/api/v1/quotes/preview", json={"inputs": _SCREENING_BODY["inputs"]},
        headers=staff_headers,
    )
    assert p.status_code == 200, p.text
    assert Decimal(p.json()["tier_base_amount_usd"]) == Decimal("6000.00")  # 100 MW × $60, no platform fee
    c = await client.post("/api/v1/quotes", json=_SCREENING_BODY, headers=staff_headers)
    assert c.status_code == 201, c.text
    body = c.json()
    assert Decimal(body["tier_base_amount_usd"]) == Decimal("6000.00")
    assert body["inputs"]["service"] == "screening"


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


# --------------------------------------------------------------------------- #
# POST /quotes/preview — the form reads its price from HERE, not from a copy   #
# --------------------------------------------------------------------------- #
#
# 🔴 The quote form used to compute the tier base in TypeScript from its own
# copy of the pricing formulas. #603 repriced solar to marginal per-MW brackets
# and updated the engine and the public pricing page; the form's copy was
# missed. A 250 MW quote displayed $1,200 against a backend billing $17,050,
# and the form still carried the NON-MONOTONIC curve #603 removed. The form's
# comment claimed a Playwright assertion pinned it to the backend; no such
# assertion existed — the test asserted the frontend's output back to itself.


async def test_preview_returns_the_same_base_the_quote_is_created_with(
    client, seeded_org, staff_headers,
):
    """⭐ THE ANTI-DRIFT TEST, and the reason this endpoint exists.

    Preview and create must agree because they are the same code path — not
    because two implementations happen to hold the same constants today.
    """
    preview = await client.post(
        "/api/v1/quotes/preview",
        json={"inputs": _SOLAR_BODY["inputs"]},
        headers=staff_headers,
    )
    assert preview.status_code == 200, preview.text

    created = await client.post("/api/v1/quotes", json=_SOLAR_BODY, headers=staff_headers)
    assert created.status_code == 201, created.text

    assert (
        Decimal(preview.json()["tier_base_amount_usd"])
        == Decimal(created.json()["tier_base_amount_usd"])
    ), "the price shown to the rep differs from the price the quote was written with"


async def test_preview_never_quotes_a_bigger_site_cheaper(client, seeded_org, staff_headers):
    """🔴 The defect the stale frontend copy still carried: a step function of
    capacity, so crossing a band boundary DROPPED the price (9.9 MW -> $2,800
    but 10.1 MW -> $2,200). Checked either side of all four old cliff points."""
    previous = None
    for mw in (5.0, 9.9, 10.1, 25.0, 49.9, 50.1, 99.9, 100.1, 249.9, 250.1, 500.0):
        r = await client.post(
            "/api/v1/quotes/preview",
            json={"inputs": {
                "vertical": "solar", "mw": mw,
                "inspections_per_year": 1, "travel_distance_miles": 0,
            }},
            headers=staff_headers,
        )
        assert r.status_code == 200, r.text
        base = Decimal(r.json()["tier_base_amount_usd"])
        if previous is not None:
            assert base >= previous[1], (
                f"{mw} MW quotes {base} but the smaller {previous[0]} MW "
                f"quotes {previous[1]} — a bigger site cannot cost less"
            )
        previous = (mw, base)


async def test_preview_prices_substation_inputs(client, seeded_org, staff_headers):
    r = await client.post(
        "/api/v1/quotes/preview",
        json={"inputs": {
            "vertical": "substation", "substations": 3,
            "inspections_per_year": 2, "travel_distance_miles": 120,
        }},
        headers=staff_headers,
    )
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["tier_base_amount_usd"]) > 0


async def test_preview_persists_nothing(client, seeded_org, staff_headers):
    """It is a calculator, not a draft. A rep dragging a slider must not leave
    a trail of phantom quotes for the list endpoint to show."""
    before = await client.get("/api/v1/quotes", headers=staff_headers)
    assert before.status_code == 200, before.text
    count_before = before.json()["total"]

    for mw in (10.0, 20.0, 30.0):
        r = await client.post(
            "/api/v1/quotes/preview",
            json={"inputs": {
                "vertical": "solar", "mw": mw,
                "inspections_per_year": 1, "travel_distance_miles": 0,
            }},
            headers=staff_headers,
        )
        assert r.status_code == 200, r.text

    after = await client.get("/api/v1/quotes", headers=staff_headers)
    assert after.json()["total"] == count_before


async def test_preview_as_viewer_403(client, seeded_org, viewer_headers):
    """The pricing model is commercially sensitive; a customer must not be able
    to probe it by sweeping capacities against this endpoint."""
    r = await client.post(
        "/api/v1/quotes/preview",
        json={"inputs": _SOLAR_BODY["inputs"]},
        headers=viewer_headers,
    )
    assert r.status_code == 403, r.text


async def test_preview_rejects_invalid_inputs_422(client, seeded_org, staff_headers):
    r = await client.post(
        "/api/v1/quotes/preview",
        json={"inputs": {
            "vertical": "solar", "mw": -5.0,
            "inspections_per_year": 1, "travel_distance_miles": 0,
        }},
        headers=staff_headers,
    )
    assert r.status_code == 422, r.text
