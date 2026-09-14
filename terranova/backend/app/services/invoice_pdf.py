"""Invoice PDF render (org-hierarchy PR 10).

Renders an Invoice row to PDF bytes via WeasyPrint, using a Jinja template
under app/reporting/templates/invoice.html (reuses quote.css for styling).
Mirrors app/services/quote_pdf.py: render-on-demand, WeasyPrint imported
lazily, and a `writer` injectable so CI (no Cairo/Pango) tests the HTML.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

from jinja2 import Environment, FileSystemLoader, select_autoescape

from fastapi import status as http_status

from app.middleware.errors import AppError
from app.db.models import Invoice
from app.reporting.renderer import TEMPLATES_DIR
from app.services.quote_pdf import (
    COMPANY_FALLBACK_EMAIL,
    COMPANY_NAME,
    COMPANY_WEBSITE,
    _format_usd,
)

_INVOICE_TEMPLATE = "invoice.html"


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )


class InvoiceNotRenderable(AppError):
    """This invoice must not be shown to a customer.

    A refusal, not a formatting problem. Raised where the document is BUILT, so
    the HTML preview and the PDF cannot diverge on what counts as sendable.
    """

    def __init__(self, message: str, invoice_id: int, reason: str) -> None:
        super().__init__(
            http_status.HTTP_409_CONFLICT,
            "INVOICE_NOT_RENDERABLE",
            message,
            {"invoice_id": invoice_id, "reason": reason},
        )


def _assert_renderable(invoice: Invoice) -> None:
    """Refuse to produce a document that asserts something untrue.

    ⛔ THE THREE THINGS AN INVOICE MAY NOT DO:

    1. Bill nothing. `InvoiceCreate.line_items` defaulted to `[]` and
       `amount_total_usd` had no lower bound, so `POST /invoices
       {"organization_id": ...}` returned 201 with a total of 0.00 — and the
       template then INVENTED a line item to describe it ("Inspection
       services — $0.00"), a label that exists nowhere in the database. That
       is the fabricated-$0 pattern this codebase has now found six times.
    2. Bill without saying what for. `create_from_quote` always writes line
       items that sum to the total, so an invoice with none did not come from
       a quote — it came from the unguarded API path.
    3. Be a draft. A draft is an internal working state; a customer-visible
       bill is one someone decided to send.
    """
    total = Decimal(str(invoice.amount_total_usd or 0))
    if total <= 0:
        raise InvoiceNotRenderable(
            "This invoice has no amount to bill, so it cannot be issued.",
            invoice.id,
            "zero_total",
        )
    if not (invoice.line_items or []):
        raise InvoiceNotRenderable(
            "This invoice does not say what is being billed for.",
            invoice.id,
            "no_line_items",
        )
    if invoice.status == "draft":
        raise InvoiceNotRenderable(
            "This invoice is still a draft and has not been issued.",
            invoice.id,
            "draft",
        )


def build_invoice_view_model(invoice: Invoice, *, bill_to: str) -> dict[str, Any]:
    """Convert an Invoice ORM row into the dict shape the template expects."""
    _assert_renderable(invoice)
    line_items = [
        {
            "label": li.label,
            "amount_display": _format_usd(li.amount_usd),
            "is_credit": Decimal(str(li.amount_usd)) < 0,
        }
        for li in (invoice.line_items or [])
    ]
    return {
        "invoice": {
            "id": invoice.id,
            "number": f"INV-{invoice.id:05d}",
            "status": invoice.status,
            "total_display": _format_usd(invoice.amount_total_usd),
            "issued_at": invoice.issued_at,
            "due_at": invoice.due_at,
            "paid_at": invoice.paid_at,
            "created_at": invoice.created_at,
            "notes": invoice.notes,
        },
        "bill_to": bill_to,
        "line_items": line_items,
        "company": {
            "name": COMPANY_NAME,
            "website": COMPANY_WEBSITE,
            "fallback_email": COMPANY_FALLBACK_EMAIL,
        },
        "generated_at": datetime.now(timezone.utc),
    }


def render_invoice_html(
    invoice: Invoice, *, bill_to: str, template_name: str | None = None
) -> str:
    """Render the invoice template to HTML (no PDF). Used by tests + a
    future on-screen invoice preview."""
    env = _jinja_env()
    template = env.get_template(template_name or _INVOICE_TEMPLATE)
    return template.render(**build_invoice_view_model(invoice, bill_to=bill_to))


def _default_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    from weasyprint import HTML

    return HTML(string=html_str, base_url=base_url).write_pdf()  # type: ignore[no-any-return]


def render_invoice_pdf(
    invoice: Invoice,
    *,
    bill_to: str,
    writer: Callable[[str, str | None], bytes] | None = None,
    template_name: str | None = None,
) -> bytes:
    """Render the invoice to PDF bytes. Tests inject `writer` to skip the
    WeasyPrint dependency."""
    html = render_invoice_html(invoice, bill_to=bill_to, template_name=template_name)
    use = writer or _default_pdf_writer
    return use(html, str(TEMPLATES_DIR))
