"""Quote PDF render — Quote arc PR β.2.

Renders a Quote row to PDF bytes via WeasyPrint, using a new Jinja
template under app/reporting/templates/quote.html.

v1 is render-on-demand: every GET /api/v1/quotes/{id}/pdf hits this
service. NO S3 upload, NO caching. The `pdf_s3_key` column on the
quote table stays unused; a future arc can add the cache layer if
download volume warrants.

WeasyPrint imported lazily — mirrors app/reporting/renderer.py and the
backend test convention. CI doesn't install the Cairo/Pango libs, so
tests inject a stub `writer` and assert on the HTML, not the PDF bytes.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.db.models import Quote
from app.reporting.renderer import TEMPLATES_DIR


_QUOTE_TEMPLATE = "quote.html"


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )


def _format_usd(value: str | Decimal | float | int) -> str:
    """Pretty $1,234.56 — used in the template for prices."""
    d = Decimal(str(value)) if not isinstance(value, Decimal) else value
    return f"${d:,.2f}"


# Maps the snake_case dict keys from Quote.inputs into human-legible labels for
# the PDF's site-details table. Anything not in the map renders as Title Case
# from the key itself, so adding a new descriptive input doesn't break the PDF.
_INPUT_LABELS: dict[str, str] = {
    "mw": "System size (MW)",
    "substations": "Number of substations",
    "inspections_per_year": "Inspections per year",
    "travel_distance_miles": "Travel distance (miles)",
    "years": "Contract length (years)",
    "acreage": "Acreage",
    "panel_count": "Panel count",
    "array_type": "Array type",
    "vendor_mix": "Vendor mix",
    "bay_count": "Bay count",
    "voltage_class": "Voltage class",
    "nerc_cip_scope": "NERC CIP scope",
    "vertical": "_skip_",  # already in the header; no need to repeat
}


def _humanize_key(key: str) -> str:
    label = _INPUT_LABELS.get(key)
    if label == "_skip_":
        return ""
    if label:
        return label
    return key.replace("_", " ").capitalize()


def build_quote_view_model(quote: Quote) -> dict[str, Any]:
    """Convert a Quote ORM row into the dict shape the template expects."""
    # Stable display order for inputs: formula drivers first, then descriptive.
    raw_inputs: dict[str, Any] = dict(quote.inputs or {})
    input_rows: list[dict[str, str]] = []
    for key, value in raw_inputs.items():
        label = _humanize_key(key)
        if not label:
            continue
        if value is None or value == "":
            continue
        input_rows.append({"label": label, "value": str(value)})

    line_items = [
        {
            "label": li.label,
            "amount_display": _format_usd(li.amount_usd),
            "is_credit": Decimal(str(li.amount_usd)) < 0,
        }
        for li in (quote.line_items or [])
    ]

    return {
        "quote": {
            "id": quote.id,
            "number": f"Q-{quote.created_at.year}-{quote.id:04d}",
            "customer_name": quote.customer_name,
            "customer_email": quote.customer_email,
            "customer_company": quote.customer_company,
            "customer_location": quote.customer_location,
            "vertical": quote.vertical,
            "status": quote.status,
            "tier_base_display": _format_usd(quote.tier_base_amount_usd),
            "total_display": _format_usd(quote.total_amount_usd),
            "expires_at": quote.expires_at,
            "created_at": quote.created_at,
            "notes": quote.notes,
        },
        "input_rows": input_rows,
        "line_items": line_items,
        "generated_at": datetime.now(timezone.utc),
    }


def render_quote_html(quote: Quote) -> str:
    """Render the quote template to HTML (no PDF). Useful for tests +
    future on-screen quote preview."""
    env = _jinja_env()
    template = env.get_template(_QUOTE_TEMPLATE)
    return template.render(**build_quote_view_model(quote))


def _default_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    from weasyprint import HTML

    return HTML(string=html_str, base_url=base_url).write_pdf()  # type: ignore[no-any-return]


def render_quote_pdf(
    quote: Quote,
    *,
    writer: Callable[[str, str | None], bytes] | None = None,
) -> bytes:
    """Render the quote to PDF bytes. Tests inject `writer` to skip
    the WeasyPrint dependency."""
    html = render_quote_html(quote)
    use = writer or _default_pdf_writer
    return use(html, str(TEMPLATES_DIR))
