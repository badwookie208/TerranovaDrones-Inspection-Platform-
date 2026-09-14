"""Invoices — staff manage + generate-from-quote + customer view (PR 7).

Staff (require_staff) raise/manage invoices across orgs; customers view their
own org's invoices; an invoice can be generated from an accepted quote.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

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


async def _accepted_quote(client, staff_headers, admin_headers, org_id):
    """Returns (quote_id, total_amount_usd_str) for an accepted, attached quote."""
    c = await client.post(
        "/api/v1/quotes", headers=staff_headers,
        json={**_QUOTE_BODY, "organization_id": str(org_id)},
    )
    assert c.status_code == 201, c.text
    qid = c.json()["id"]
    await client.patch(
        f"/api/v1/quotes/{qid}", headers=staff_headers, json={"status": "sent"}
    )
    a = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers, json={"signature_name": "Jane Buyer"},
    )
    assert a.status_code == 200, a.text
    return qid, a.json()["total_amount_usd"]


async def test_staff_creates_invoice(client, seeded_org, staff_headers):
    org, _, _ = seeded_org
    r = await client.post(
        "/api/v1/invoices",
        headers=staff_headers,
        json={
            "organization_id": str(org.id),
            "line_items": [
                {"label": "Solar inspection", "amount_usd": "1500.00"},
                {"label": "Travel", "amount_usd": "600.00"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "draft"
    assert body["number"].startswith("INV-")
    assert body["amount_total_usd"] == "2100.00"
    assert body["organization_id"] == str(org.id)


async def test_generate_from_accepted_quote(
    client, seeded_org, staff_headers, admin_headers
):
    org, _, _ = seeded_org
    qid, quote_total = await _accepted_quote(
        client, staff_headers, admin_headers, org.id
    )
    r = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["quote_id"] == qid
    assert body["organization_id"] == str(org.id)
    # Invoice copies the accepted quote's total verbatim.
    assert body["amount_total_usd"] == quote_total


async def test_generate_from_non_accepted_quote_rejected(
    client, seeded_org, staff_headers
):
    org, _, _ = seeded_org
    c = await client.post(
        "/api/v1/quotes", headers=staff_headers,
        json={**_QUOTE_BODY, "organization_id": str(org.id)},  # stays draft
    )
    qid = c.json()["id"]
    r = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert r.status_code == 409


async def test_customer_sees_own_issued_invoices(
    client, seeded_org, staff_headers, admin_headers
):
    """A customer sees invoices that have been ISSUED.

    This test used to create an invoice — which lands in `draft` — and assert
    the customer could list and fetch it, encoding the defect as the expected
    behaviour. A draft has no issue date, no due date and possibly no line
    items; putting one in front of a customer is a support call at best. It now
    issues the invoice first, which is what the assertion was always trying to
    prove.
    """
    org, _, _ = seeded_org
    inv = await client.post(
        "/api/v1/invoices", headers=staff_headers,
        json={"organization_id": str(org.id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    iid = inv.json()["id"]
    sent = await client.patch(
        f"/api/v1/invoices/{iid}", headers=staff_headers,
        json={"status": "sent"},
    )
    assert sent.status_code == 200, sent.text

    lst = await client.get("/api/v1/invoices/mine", headers=admin_headers)
    assert lst.status_code == 200
    assert iid in {x["id"] for x in lst.json()["items"]}
    one = await client.get(f"/api/v1/invoices/mine/{iid}", headers=admin_headers)
    assert one.status_code == 200


async def test_customer_cannot_see_a_draft_invoice(
    client, seeded_org, staff_headers, admin_headers
):
    """A half-built bill is staff-only. 404 rather than 403: a customer must
    not be able to tell "not yours" from "not yet issued"."""
    org, _, _ = seeded_org
    inv = await client.post(
        "/api/v1/invoices", headers=staff_headers,
        json={"organization_id": str(org.id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    assert inv.json()["status"] == "draft"
    iid = inv.json()["id"]

    lst = await client.get("/api/v1/invoices/mine", headers=admin_headers)
    assert iid not in {x["id"] for x in lst.json()["items"]}
    one = await client.get(f"/api/v1/invoices/mine/{iid}", headers=admin_headers)
    assert one.status_code == 404
    pdf = await client.get(f"/api/v1/invoices/mine/{iid}/pdf", headers=admin_headers)
    assert pdf.status_code == 404


async def test_customer_cannot_see_other_orgs_invoice(
    client, seeded_org, seeded_other_org, staff_headers, other_headers
):
    org, _, _ = seeded_org
    inv = await client.post(
        "/api/v1/invoices", headers=staff_headers,
        json={"organization_id": str(org.id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    iid = inv.json()["id"]
    lst = await client.get("/api/v1/invoices/mine", headers=other_headers)
    assert iid not in {x["id"] for x in lst.json()["items"]}
    one = await client.get(f"/api/v1/invoices/mine/{iid}", headers=other_headers)
    assert one.status_code == 404


async def test_customer_cannot_create_invoice(client, seeded_org, admin_headers):
    org, _, _ = seeded_org
    r = await client.post(
        "/api/v1/invoices", headers=admin_headers,
        json={"organization_id": str(org.id), "line_items": []},
    )
    assert r.status_code == 403  # require_staff


async def test_staff_marks_invoice_paid(client, seeded_org, staff_headers):
    org, _, _ = seeded_org
    inv = await client.post(
        "/api/v1/invoices", headers=staff_headers,
        json={"organization_id": str(org.id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    iid = inv.json()["id"]
    r = await client.patch(
        f"/api/v1/invoices/{iid}", headers=staff_headers, json={"status": "paid"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid"
    assert r.json()["paid_at"] is not None


async def test_non_staff_cannot_patch_status(client, seeded_org, staff_headers, admin_headers):
    org, _, _ = seeded_org
    inv = await client.post(
        "/api/v1/invoices", headers=staff_headers,
        json={"organization_id": str(org.id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    iid = inv.json()["id"]
    r = await client.patch(
        f"/api/v1/invoices/{iid}", headers=admin_headers, json={"status": "paid"}
    )
    assert r.status_code == 403


async def test_staff_list_includes_org_name(client, seeded_org, staff_headers):
    """The staff cross-org invoice list carries organization_name so invoices
    are identifiable in the admin UI (PR 11)."""
    org, _, _ = seeded_org
    await client.post(
        "/api/v1/invoices", headers=staff_headers,
        json={"organization_id": str(org.id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    lst = await client.get("/api/v1/invoices", headers=staff_headers)
    assert lst.status_code == 200
    names = {x["organization_name"] for x in lst.json()["items"]}
    assert org.name in names
