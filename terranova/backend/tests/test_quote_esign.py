"""Customer quote view + e-sign — /quotes/mine + accept (org-hierarchy PR 6).

Staff attach a quote to a customer org; the customer views it in the portal
and the org admin accepts + e-signs it. Reads/accept are org-scoped.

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


async def _make_quote(client, staff_headers, org_id, *, sent: bool):
    c = await client.post(
        "/api/v1/quotes",
        headers=staff_headers,
        json={**_QUOTE_BODY, "organization_id": str(org_id)},
    )
    assert c.status_code == 201, c.text
    qid = c.json()["id"]
    assert c.json()["organization_id"] == str(org_id)
    if sent:
        p = await client.patch(
            f"/api/v1/quotes/{qid}", headers=staff_headers, json={"status": "sent"}
        )
        assert p.status_code == 200, p.text
    return qid


async def test_customer_sees_attached_quote(
    client, seeded_org, staff_headers, admin_headers
):
    org, _, _ = seeded_org
    qid = await _make_quote(client, staff_headers, org.id, sent=True)

    lst = await client.get("/api/v1/quotes/mine", headers=admin_headers)
    assert lst.status_code == 200
    assert qid in {q["id"] for q in lst.json()["items"]}

    one = await client.get(f"/api/v1/quotes/mine/{qid}", headers=admin_headers)
    assert one.status_code == 200
    assert one.json()["status"] == "sent"


async def test_customer_cannot_see_other_orgs_quote(
    client, seeded_org, seeded_other_org, staff_headers, other_headers
):
    org, _, _ = seeded_org
    qid = await _make_quote(client, staff_headers, org.id, sent=True)
    # The other tenant sees nothing + 404 on the id.
    lst = await client.get("/api/v1/quotes/mine", headers=other_headers)
    assert qid not in {q["id"] for q in lst.json()["items"]}
    one = await client.get(f"/api/v1/quotes/mine/{qid}", headers=other_headers)
    assert one.status_code == 404


async def test_admin_accepts_and_signs(
    client, seeded_org, staff_headers, admin_headers
):
    org, admin, _ = seeded_org
    qid = await _make_quote(client, staff_headers, org.id, sent=True)
    r = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers,
        json={"signature_name": "Jane Buyer"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "accepted"
    assert body["signature_name"] == "Jane Buyer"
    assert body["accepted_by"] == str(admin.id)
    assert body["accepted_at"] is not None


async def test_accept_non_sent_quote_rejected(
    client, seeded_org, staff_headers, admin_headers
):
    org, _, _ = seeded_org
    qid = await _make_quote(client, staff_headers, org.id, sent=False)  # draft
    r = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers, json={"signature_name": "Jane"},
    )
    assert r.status_code == 409


async def test_accept_requires_admin(
    client, seeded_org, staff_headers, viewer_headers
):
    org, _, _ = seeded_org
    qid = await _make_quote(client, staff_headers, org.id, sent=True)
    r = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=viewer_headers, json={"signature_name": "Nope"},
    )
    assert r.status_code == 403


async def test_accept_is_idempotent_terminal(
    client, seeded_org, staff_headers, admin_headers
):
    org, _, _ = seeded_org
    qid = await _make_quote(client, staff_headers, org.id, sent=True)
    first = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers, json={"signature_name": "Jane"},
    )
    assert first.status_code == 200
    # Already accepted → no longer 'sent' → 409.
    second = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers, json={"signature_name": "Jane Again"},
    )
    assert second.status_code == 409
