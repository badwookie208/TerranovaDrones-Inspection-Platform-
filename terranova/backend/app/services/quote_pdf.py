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

# Terranova brand info baked into every quote. Env-overridable so a future
# white-label or pilot-team variation doesn't need a code change.
import os

COMPANY_NAME = "Terranova Drones LLC"
# Catch-all org email shown on the PDF when no specific rep is attached
# to the quote (e.g. seed data, automation, or a deleted rep account).
# Override per deployment via QUOTE_FALLBACK_EMAIL.
COMPANY_FALLBACK_EMAIL = os.environ.get(
    "QUOTE_FALLBACK_EMAIL", "info@terranovadrones.com"
)
COMPANY_WEBSITE = os.environ.get(
    "QUOTE_CONTACT_WEBSITE", "www.terranovadrones.com"
)

# Processing time / delivery turnaround is deliberately NOT on the quote.
# Reality varies by site size + complexity (founder call 2026-06-30); a
# committed-in-writing SLA on every quote would over-promise on big sites
# and under-promise on small ones. Communicate ETAs per-engagement instead.

_VERTICAL_LABELS = {
    "solar": "Solar PV",
    "substation": "Substation",
}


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
    "mw": "System size",
    "service": "Service",
    "substations": "Substations",
    "inspections_per_year": "Inspection cadence",
    "travel_distance_miles": "Distance to site",
    "years": "Contract length",
    "acreage": "Site acreage",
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


def _format_value(key: str, value: object) -> str:
    """Friendly display formatting for descriptive input values."""
    if value is None or value == "":
        return ""
    if key == "mw":
        return f"{value} MW"
    if key == "service":
        return {
            "census": "Full inspection (census)",
            "screening": "Thermal screening — confirmed findings in the flown area",
        }.get(str(value), str(value))
    if key == "inspections_per_year":
        n = int(value) if isinstance(value, (int, float)) else value
        return "1 per year" if n == 1 else f"{n} per year"
    if key == "travel_distance_miles":
        try:
            return f"{int(value):,} mi"
        except (TypeError, ValueError):
            return f"{value} mi"
    if key == "years":
        n = int(value) if isinstance(value, (int, float)) else value
        return "1 year" if n == 1 else f"{n} years"
    if key == "acreage":
        try:
            return f"{float(value):,.1f} acres"
        except (TypeError, ValueError):
            return f"{value} acres"
    if key == "panel_count":
        try:
            return f"{int(value):,} panels"
        except (TypeError, ValueError):
            return str(value)
    if key == "bay_count":
        try:
            return f"{int(value):,} bays"
        except (TypeError, ValueError):
            return str(value)
    if key == "substations":
        try:
            n = int(value)
            return "1 substation" if n == 1 else f"{n:,} substations"
        except (TypeError, ValueError):
            return str(value)
    if key == "array_type":
        return {"tracker": "Single-axis tracker", "fixed": "Fixed tilt"}.get(str(value), str(value).capitalize())
    if key == "vendor_mix":
        return {"single": "Single vendor", "multi": "Multi-vendor"}.get(str(value), str(value).capitalize())
    if key == "voltage_class":
        return {
            "mv": "Medium voltage (<69 kV)",
            "hv": "High voltage (69–230 kV)",
            "ehv": "Extra-high voltage (>230 kV)",
        }.get(str(value), str(value).upper())
    if key == "nerc_cip_scope":
        return {
            "none": "Non-CIP",
            "ceii": "CEII",
            "bcsi": "BCSI / BES Cyber System Information",
        }.get(str(value), str(value).upper())
    return str(value)


def _rep_block(quote: Quote) -> dict[str, str]:
    """Resolve the contact block shown to the customer.

    Prefers the rep / pilot who created this quote (their full_name +
    work email), falls back to the org-wide info@ address when no rep
    is attached. Title is the user role rendered as 'Pilot' / 'Sales'
    style; admins are framed as 'Pilot in Command' since the founder
    is the canonical day-1 admin.
    """
    rep = getattr(quote, "created_by_user", None)
    if rep is None:
        return {
            "contact_label": "General inquiries",
            "rep_name": COMPANY_NAME,
            "rep_email": COMPANY_FALLBACK_EMAIL,
            "rep_title": "",
        }
    role = (getattr(rep, "role", "") or "").lower()
    role_title = {
        "admin": "Pilot in Command",
        "analyst": "Inspection Analyst",
        "field_tech": "Field Technician",
        "viewer": "",
    }.get(role, role.replace("_", " ").title() if role else "")
    return {
        "contact_label": "Prepared by",
        "rep_name": rep.full_name or rep.email,
        "rep_email": rep.email,
        "rep_title": role_title,
    }


def build_quote_view_model(quote: Quote) -> dict[str, Any]:
    """Convert a Quote ORM row into the dict shape the template expects."""
    # Stable display order for inputs: formula drivers first, then descriptive.
    raw_inputs: dict[str, Any] = dict(quote.inputs or {})
    service = str(raw_inputs.get("service") or "census")
    is_screening = service == "screening"
    input_rows: list[dict[str, str]] = []
    for key, value in raw_inputs.items():
        # A screening quote prices the MW actually flown, not a site's
        # nameplate, and nothing in it recurs — so the two census-shaped rows
        # are relabelled or dropped rather than printed with a misleading name.
        if is_screening and key == "years":
            continue
        if is_screening and key == "mw":
            input_rows.append({"label": "MW flown (panel rated capacity; source named in notes)", "value": f"{value} MW"})
            continue
        label = _humanize_key(key)
        if not label:
            continue
        if value is None or value == "":
            continue
        formatted = _format_value(key, value)
        if not formatted:
            continue
        input_rows.append({"label": label, "value": formatted})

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
        "vertical_label": _VERTICAL_LABELS.get(quote.vertical, quote.vertical.capitalize()),
        # Header "Service" + the base line's secondary text. Screening must not
        # read as a full inspection anywhere on the document (2026-10-19).
        "service_label": (
            "Solar PV — thermal screening" if is_screening
            else _VERTICAL_LABELS.get(quote.vertical, quote.vertical.capitalize())),
        "tier_base_secondary": (
            "Thermal screening — confirmed findings in the flown area" if is_screening
            else f"{_VERTICAL_LABELS.get(quote.vertical, quote.vertical.capitalize())} inspection package"),
        "input_rows": input_rows,
        "line_items": line_items,
        "company": {
            "name": COMPANY_NAME,
            "website": COMPANY_WEBSITE,
            "fallback_email": COMPANY_FALLBACK_EMAIL,
        },
        "rep": _rep_block(quote),
        "generated_at": datetime.now(timezone.utc),
    }


def render_quote_html(quote: Quote, *, template_name: str | None = None) -> str:
    """Render the quote template to HTML (no PDF). Useful for tests +
    future on-screen quote preview.

    `template_name` defaults to the production template `quote.html`.
    Overridden during visual-iteration to compare alternate templates.
    """
    env = _jinja_env()
    template = env.get_template(template_name or _QUOTE_TEMPLATE)
    return template.render(**build_quote_view_model(quote))


def _default_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    from weasyprint import HTML

    return HTML(string=html_str, base_url=base_url).write_pdf()  # type: ignore[no-any-return]


def render_quote_pdf(
    quote: Quote,
    *,
    writer: Callable[[str, str | None], bytes] | None = None,
    template_name: str | None = None,
) -> bytes:
    """Render the quote to PDF bytes. Tests inject `writer` to skip
    the WeasyPrint dependency."""
    html = render_quote_html(quote, template_name=template_name)
    use = writer or _default_pdf_writer
    return use(html, str(TEMPLATES_DIR))
