"""Jinja → HTML → PDF via WeasyPrint.

WeasyPrint is imported lazily — many machines (especially Windows dev boxes)
lack the Cairo/Pango libs needed for the runtime PDF step. Unit tests that
only render the HTML (not the PDF bytes) don't need it installed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.reporting.filters import JINJA_FILTERS


TEMPLATES_DIR = Path(__file__).parent / "templates"
TEMPLATE_NAME = "inspection_report.html"
CSS_FILENAME = "report.css"


def _jinja_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters.update(JINJA_FILTERS)
    return env


def render_html(view_model: dict[str, Any]) -> str:
    env = _jinja_env()
    template = env.get_template(TEMPLATE_NAME)
    return template.render(**view_model)


# Default PDF writer — lazy import. Tests inject a stub via `writer=...`.
def _default_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    from weasyprint import HTML

    return HTML(string=html_str, base_url=base_url).write_pdf()  # type: ignore[no-any-return]


def render_pdf(
    view_model: dict[str, Any],
    *,
    writer: Callable[[str, str | None], bytes] | None = None,
    base_url: str | None = None,
) -> bytes:
    """Render the inspection report as PDF bytes.

    `base_url` is what WeasyPrint resolves relative URLs (linked CSS, images)
    against. Defaults to the templates directory so `report.css` loads.
    """
    html = render_html(view_model)
    use = writer or _default_pdf_writer
    return use(html, base_url or str(TEMPLATES_DIR))
