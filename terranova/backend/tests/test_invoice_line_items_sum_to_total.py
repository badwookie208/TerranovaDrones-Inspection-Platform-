"""An invoice's visible charges must add up to its "Total due".

🔴 THE DEFECT. A quote's total defaults to `tier_base_amount_usd +
sum(line_items)`, and the QUOTE pdf renders an explicit "Inspection program —
base" row so the customer sees it balance (`quote.html:90`).
`create_from_quote` copied the total verbatim but only the line items, and the
INVOICE template renders line items alone — its synthetic "Inspection services"
row appears ONLY when `line_items` is empty (`invoice.html:78`). So any quote
carrying even one line item produced an invoice reading:

    Expedited turnaround        $500.00
    Total due                 $5,020.00

— a $4,520 gap on a document sent to a paying customer.

⚠️ WHY THE GREEN SUITE MISSED IT. `tests/test_invoices.py::_QUOTE_BODY` builds a
quote with NO line items, so its generated invoice hits the empty-`line_items`
fallback and balances; `test_generate_from_accepted_quote` then asserts only
`amount_total_usd`. `tests/test_invoice_pdf.py` hand-builds an invoice whose
items already sum to its total. The failing shape — a quote WITH line items —
was never constructed. That is the shape this file constructs.

🔑 The base row is DERIVED as `total - sum(line_items)`, not copied from
`tier_base_amount_usd`. Per `app/schemas/quote.py`, `total_amount_usd` is
independently editable so the rep can negotiate; the system deliberately does
NOT enforce `total = tier_base + sum(items)`. Copying the tier base would
balance the ordinary path and stay wrong for every negotiated one — hence
`test_a_negotiated_total_still_balances`.
"""
from __future__ import annotations

from decimal import Decimal

_QUOTE_BODY = {
    "customer_name": "Acme Solar",
    "customer_email": "buyer@acme.com",
    "customer_location": "West Texas",
    "inputs": {
        "vertical": "solar",
        "mw": 10,
        "inspections_per_year": 2,
        "travel_distance_miles": 100,
    },
}


async def _accepted_quote(client, staff_headers, admin_headers, org_id, **extra):
    """Create → send → customer accepts. Same flow as `tests/test_invoices.py`,
    so this file exercises the real path rather than a shortcut."""
    c = await client.post(
        "/api/v1/quotes",
        headers=staff_headers,
        json={**_QUOTE_BODY, **extra, "organization_id": str(org_id)},
    )
    assert c.status_code == 201, c.text
    qid = c.json()["id"]
    total = c.json()["total_amount_usd"]

    s = await client.patch(
        f"/api/v1/quotes/{qid}", headers=staff_headers, json={"status": "sent"}
    )
    assert s.status_code == 200, s.text
    a = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers,
        json={"signature_name": "Jane Buyer"},
    )
    assert a.status_code == 200, a.text
    return qid, total


async def _invoice_from(client, staff_headers, qid):
    r = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert r.status_code == 201, r.text
    return r.json()


def _sum_items(invoice: dict) -> Decimal:
    return sum(
        (Decimal(str(li["amount_usd"])) for li in invoice["line_items"]),
        Decimal("0.00"),
    )


# --------------------------------------------------------------------------- #
# The defect                                                                   #
# --------------------------------------------------------------------------- #


async def test_invoice_from_quote_with_line_items_balances(
    client, seeded_org, staff_headers, admin_headers
):
    """🔴 THE DEFECT ITSELF — a quote WITH a line item, the shape no existing
    test built."""
    org, _, _ = seeded_org
    qid, _ = await _accepted_quote(
        client, staff_headers, admin_headers, org.id,
        line_items=[{"label": "Expedited turnaround", "amount_usd": "500.00"}],
    )
    inv = await _invoice_from(client, staff_headers, qid)

    assert _sum_items(inv) == Decimal(inv["amount_total_usd"]), (
        "the invoice's visible charges do not add up to Total due: "
        f"items={_sum_items(inv)} total={inv['amount_total_usd']}"
    )


async def test_the_base_row_is_labelled_as_the_customer_saw_it(
    client, seeded_org, staff_headers, admin_headers
):
    """The customer already received a quote with an "Inspection program — base"
    row. The invoice naming that same charge something else would read as a new
    one."""
    org, _, _ = seeded_org
    qid, _ = await _accepted_quote(
        client, staff_headers, admin_headers, org.id,
        line_items=[{"label": "Expedited turnaround", "amount_usd": "500.00"}],
    )
    inv = await _invoice_from(client, staff_headers, qid)

    labels = [li["label"] for li in inv["line_items"]]
    assert "Inspection program — base" in labels
    assert "Expedited turnaround" in labels


async def test_the_original_line_items_survive(
    client, seeded_org, staff_headers, admin_headers
):
    """Guards the guard: the fix must ADD the missing row, not rewrite what the
    customer agreed to."""
    org, _, _ = seeded_org
    qid, _ = await _accepted_quote(
        client, staff_headers, admin_headers, org.id,
        line_items=[
            {"label": "Expedited turnaround", "amount_usd": "500.00"},
            {"label": "Drone mobilisation", "amount_usd": "250.00"},
        ],
    )
    inv = await _invoice_from(client, staff_headers, qid)

    by_label = {li["label"]: Decimal(str(li["amount_usd"]))
                for li in inv["line_items"]}
    assert by_label["Expedited turnaround"] == Decimal("500.00")
    assert by_label["Drone mobilisation"] == Decimal("250.00")
    assert _sum_items(inv) == Decimal(inv["amount_total_usd"])


# --------------------------------------------------------------------------- #
# The cases the old code happened to get right — they must stay right          #
# --------------------------------------------------------------------------- #


async def test_a_quote_with_no_line_items_still_balances(
    client, seeded_org, staff_headers, admin_headers
):
    """The shape the existing suite DID cover. Its DATA never balanced — only
    the rendered page did, via the template's empty-`line_items` fallback row.
    It must now balance on the rows themselves."""
    org, _, _ = seeded_org
    qid, _ = await _accepted_quote(client, staff_headers, admin_headers, org.id)
    inv = await _invoice_from(client, staff_headers, qid)

    assert _sum_items(inv) == Decimal(inv["amount_total_usd"])


async def test_a_negotiated_total_still_balances(
    client, seeded_org, staff_headers, admin_headers
):
    """🔑 WHY THE BASE ROW IS DERIVED, NOT COPIED. `total_amount_usd` is
    independently editable, so `tier_base + sum(items)` need not equal the
    total. Copying `tier_base_amount_usd` would balance the ordinary case and
    leave this one broken."""
    org, _, _ = seeded_org
    qid, total = await _accepted_quote(
        client, staff_headers, admin_headers, org.id,
        line_items=[{"label": "Expedited turnaround", "amount_usd": "500.00"}],
        total_amount_usd="9999.00",
    )
    assert Decimal(total) == Decimal("9999.00"), "the override did not take"
    inv = await _invoice_from(client, staff_headers, qid)

    assert Decimal(inv["amount_total_usd"]) == Decimal("9999.00")
    assert _sum_items(inv) == Decimal("9999.00")


async def test_a_credit_shaped_residual_is_not_called_a_base_charge(
    client, seeded_org, staff_headers, admin_headers
):
    """A negotiated total BELOW the line items makes the residual negative. It
    is a discount, not a base charge, and must not be labelled as one."""
    org, _, _ = seeded_org
    qid, _ = await _accepted_quote(
        client, staff_headers, admin_headers, org.id,
        line_items=[{"label": "Expedited turnaround", "amount_usd": "500.00"}],
        total_amount_usd="400.00",
    )
    inv = await _invoice_from(client, staff_headers, qid)

    labels = [li["label"] for li in inv["line_items"]]
    assert "Inspection program — base" not in labels
    assert _sum_items(inv) == Decimal("400.00")
