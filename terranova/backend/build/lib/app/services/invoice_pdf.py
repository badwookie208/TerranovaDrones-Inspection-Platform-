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


def build_invoice_view_model(invoice: Invoice, *, bill_to: str) -> dict[str, Any]:
    """Convert an Invoice ORM row into the dict shape the template expects."""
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
