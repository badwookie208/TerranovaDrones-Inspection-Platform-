"""Invoice PDF render + endpoint (org-hierarchy PR 10)."""
from __future__ import annotations

from decimal import Decimal

from app.db.models import Invoice, InvoiceLineItem, Organization
from app.services import invoice_pdf


async def test_render_invoice_html_contains_details(db):
    org = Organization(name="Orsted", slug="orsted-pdf")
    db.add(org)
    await db.flush()
    inv = Invoice(
        organization_id=org.id,
        amount_total_usd=Decimal("2100.00"),
        status="sent",
    )
    inv.line_items = [
        InvoiceLineItem(position=0, label="Solar inspection", amount_usd=Decimal("1500.00")),
        InvoiceLineItem(position=1, label="Travel", amount_usd=Decimal("600.00")),
    ]
    db.add(inv)
    await db.commit()
    await db.refresh(inv, ["line_items"])

    html = invoice_pdf.render_invoice_html(inv, bill_to=org.name)
    assert f"INV-{inv.id:05d}" in html
    assert "Orsted" in html  # bill-to
    assert "Solar inspection" in html and "Travel" in html
    assert "$2,100.00" in html  # total
    assert "Sent" in html  # status capitalized


async def _make_invoice(client, staff_headers, org_id, *, issue: bool = True) -> int:
    """Create an invoice. `issue=True` sends it, which is what a customer-facing
    PDF requires — a draft is refused (invoice_pdf._assert_renderable) and is
    not visible to the customer at all."""
    r = await client.post(
        "/api/v1/invoices",
        headers=staff_headers,
        json={"organization_id": str(org_id),
              "line_items": [{"label": "x", "amount_usd": "10.00"}]},
    )
    assert r.status_code == 201, r.text
    iid = r.json()["id"]
    if issue:
        sent = await client.patch(
            f"/api/v1/invoices/{iid}", headers=staff_headers,
            json={"status": "sent"},
        )
        assert sent.status_code == 200, sent.text
    return iid


async def test_invoice_pdf_endpoint_returns_pdf(
    client, seeded_org, staff_headers, admin_headers, monkeypatch
):
    # WeasyPrint isn't installed on CI; stub the writer.
    monkeypatch.setattr(
        invoice_pdf, "_default_pdf_writer",
        lambda html, base_url: b"%PDF-INVOICE-STUB",
    )
    org, _, _ = seeded_org
    iid = await _make_invoice(client, staff_headers, org.id)

    r = await client.get(f"/api/v1/invoices/mine/{iid}/pdf", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert "inline" in r.headers.get("content-disposition", "")
    assert r.content == b"%PDF-INVOICE-STUB"


async def test_invoice_pdf_cross_org_404(
    client, seeded_org, seeded_other_org, staff_headers, other_headers, monkeypatch
):
    monkeypatch.setattr(
        invoice_pdf, "_default_pdf_writer",
        lambda html, base_url: b"%PDF-INVOICE-STUB",
    )
    org, _, _ = seeded_org
    iid = await _make_invoice(client, staff_headers, org.id)
    # The other tenant cannot fetch this invoice's PDF.
    r = await client.get(f"/api/v1/invoices/mine/{iid}/pdf", headers=other_headers)
    assert r.status_code == 404
