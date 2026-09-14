from __future__ import annotations

"""An invoice a customer can download is a real invoice.

⛔ THE FABRICATED $0. `InvoiceCreate.line_items` defaulted to `[]` and
`amount_total_usd` had no lower bound, so

    POST /api/v1/invoices {"organization_id": "..."}

returned 201 with a total of 0.00 — and the template then INVENTED a row to
describe it:

    {% if not line_items %}
      <tr class="charge"><td>Inspection services</td>...

"Inspection services" exists nowhere in the database. The document asserted
what the money was FOR. That is the sixth instance of the fabricated-$0 pattern
this codebase has found, and the first where the invented text is a label
rather than a number.
"""

from decimal import Decimal

import pytest

from app.db.models import Invoice, InvoiceLineItem
from app.services import invoice_pdf
from app.services.invoice_pdf import InvoiceNotRenderable


def _invoice(**over) -> Invoice:
    kwargs = dict(
        id=1,
        status="sent",
        amount_total_usd=Decimal("100.00"),
        line_items=[InvoiceLineItem(position=0, label="Inspection", amount_usd=Decimal("100.00"))],
    )
    kwargs.update(over)
    inv = Invoice(**{k: v for k, v in kwargs.items() if k != "line_items"})
    inv.line_items = kwargs["line_items"]
    return inv


# ---------------------------------------------------------------------------
# The three refusals
# ---------------------------------------------------------------------------

def test_a_zero_total_invoice_is_refused():
    with pytest.raises(InvoiceNotRenderable) as exc:
        invoice_pdf.render_invoice_html(
            _invoice(amount_total_usd=Decimal("0.00")), bill_to="Acme"
        )
    assert exc.value.detail["details"]["reason"] == "zero_total"


def test_an_invoice_with_nothing_to_describe_is_refused():
    """`create_from_quote` always writes line items that sum to the total, so
    an invoice with none did not come from a quote — it came from the
    unguarded API path."""
    with pytest.raises(InvoiceNotRenderable) as exc:
        invoice_pdf.render_invoice_html(_invoice(line_items=[]), bill_to="Acme")
    assert exc.value.detail["details"]["reason"] == "no_line_items"


def test_a_draft_is_refused():
    with pytest.raises(InvoiceNotRenderable) as exc:
        invoice_pdf.render_invoice_html(_invoice(status="draft"), bill_to="Acme")
    assert exc.value.detail["details"]["reason"] == "draft"


def test_a_real_invoice_still_renders():
    """The guard must refuse the fabricated case and nothing else."""
    html = invoice_pdf.render_invoice_html(_invoice(), bill_to="Acme Energy")
    assert "Acme Energy" in html
    assert "$100.00" in html


# ---------------------------------------------------------------------------
# The template can no longer invent a charge
# ---------------------------------------------------------------------------

def test_the_template_has_no_invented_line_item():
    """Belt and braces: even if the guard were bypassed, the template must not
    name a charge the database does not contain."""
    from app.reporting.renderer import TEMPLATES_DIR

    body = (TEMPLATES_DIR / "invoice.html").read_text(encoding="utf-8")
    # The string may survive only inside the comment explaining its removal.
    rendered_rows = [
        ln for ln in body.splitlines()
        if "Inspection services" in ln and not ln.strip().startswith("{#")
    ]
    assert not rendered_rows, rendered_rows


# ---------------------------------------------------------------------------
# The API cannot mint one either
# ---------------------------------------------------------------------------

async def test_the_api_refuses_a_zero_dollar_invoice(client, seeded_org, staff_headers):
    org, _, _ = seeded_org
    r = await client.post(
        "/api/v1/invoices",
        headers=staff_headers,
        json={"organization_id": str(org.id), "amount_total_usd": "0.00"},
    )
    assert r.status_code == 422, r.text


async def test_the_api_refuses_an_invoice_with_no_charge_at_all(
    client, seeded_org, staff_headers
):
    """The exact call that used to return 201 with a $0.00 total."""
    org, _, _ = seeded_org
    r = await client.post(
        "/api/v1/invoices",
        headers=staff_headers,
        json={"organization_id": str(org.id)},
    )
    # Either refused at the schema, or created and then refused at render —
    # what must NOT happen is a downloadable $0.00 bill.
    if r.status_code == 201:
        iid = r.json()["id"]
        await client.patch(
            f"/api/v1/invoices/{iid}", headers=staff_headers,
            json={"status": "sent"},
        )
        pdf = await client.get(
            f"/api/v1/invoices/mine/{iid}/pdf", headers=staff_headers
        )
        assert pdf.status_code != 200, pdf.text


# ---------------------------------------------------------------------------
# A 422 must not arrive as a 500
# ---------------------------------------------------------------------------

async def test_a_bounded_decimal_violation_is_a_422_not_a_500(
    client, seeded_org, staff_headers
):
    """🔴 PRE-EXISTING, surfaced by adding a bound to the invoice total.

    Pydantic coerces a numeric bound to the FIELD's type, so a constraint on a
    Decimal column puts a Decimal in the error `ctx` — which `JSONResponse`
    cannot encode. The handler raised TypeError and the caller got a 500,
    telling them the server broke when their input was simply invalid, and
    hiding which field was wrong. `app/schemas/pilot.py` has bounded Decimals
    too, so this was live before this change.
    """
    org, _, _ = seeded_org
    r = await client.post(
        "/api/v1/invoices",
        headers=staff_headers,
        json={"organization_id": str(org.id), "amount_total_usd": "-5.00"},
    )
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    # The caller can still see WHICH field and WHAT bound.
    blob = str(body["error"]["details"])
    assert "amount_total_usd" in blob
