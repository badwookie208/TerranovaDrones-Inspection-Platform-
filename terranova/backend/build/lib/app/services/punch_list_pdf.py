"""Branded EPC punch-list PDF.

Mirrors app/services/quote_pdf.py: own Jinja env, WeasyPrint lazy-imported, a
stub-injectable `writer` so CI shards without Cairo/Pango (or the endpoint test)
can skip real rendering. Data comes from punch_list_service.gather_punch_list
(shared with the CSV export). See docs/scoping/epc-punch-list-arc-2026-07-02.md.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable
from uuid import UUID

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.ext.asyncio import AsyncSession

from app.reporting.renderer import TEMPLATES_DIR
from app.services import punch_list_service

_PUNCH_LIST_TEMPLATE = "punch_list.html"


def _fmt_date(d: datetime | None) -> str:
    return d.strftime("%d %b %Y") if d else ""


def _fmt_usd(v: float | None) -> str:
    return f"${v:,.0f}" if v is not None else "—"


def _jinja_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["fmt_date"] = _fmt_date
    env.filters["fmt_usd"] = _fmt_usd
    return env


def build_punch_list_view_model(
    data: punch_list_service.PunchListData,
    *,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    return {
        "site_name": data.site_name,
        "capacity_mw": data.capacity_mw,
        "epc_name": data.epc_name or "Unassigned",
        "inspection_date": data.inspection_date,
        "generated_at": generated_at or datetime.now(timezone.utc),
        "defect_count": len(data.rows),
        "critical_count": sum(1 for r in data.rows if r.severity >= 4),
        "rows": data.rows,
    }


def render_punch_list_html(
    view_model: dict[str, Any], *, template_name: str | None = None
) -> str:
    env = _jinja_env()
    template = env.get_template(template_name or _PUNCH_LIST_TEMPLATE)
    return template.render(**view_model)


def _default_pdf_writer(html_str: str, base_url: str | None) -> bytes:
    from weasyprint import HTML

    return HTML(string=html_str, base_url=base_url).write_pdf()  # type: ignore[no-any-return]


def render_punch_list_pdf(
    view_model: dict[str, Any],
    *,
    writer: Callable[[str, str | None], bytes] | None = None,
) -> bytes:
    html = render_punch_list_html(view_model)
    use = writer or _default_pdf_writer
    return use(html, str(TEMPLATES_DIR))


# The punch-list PDF is rendered synchronously on the request thread (WeasyPrint).
# At utility scale (tens of thousands of defects) that single table would blow the
# request timeout and risk OOM, pinning an event-loop worker. Hard-cap it and point
# the caller at the CSV export, which streams cheaply and is the exhaustive
# per-defect artifact anyway. (A future async-job variant could lift the cap.)
PUNCH_LIST_PDF_MAX_ROWS = 2000


class PunchListTooLargeForPdf(Exception):
    """Punch list has too many rows to render as a synchronous PDF."""

    def __init__(self, count: int, limit: int) -> None:
        self.count = count
        self.limit = limit
        super().__init__(
            f"Punch list has {count} defects (PDF limit {limit}); use the CSV export."
        )


async def build_and_render_pdf(
    session: AsyncSession,
    *,
    org_ids: set[UUID],
    inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
    writer: Callable[[str, str | None], bytes] | None = None,
    generated_at: datetime | None = None,
    user_role: str | None = None,
) -> tuple[bytes, str]:
    """Gather → view-model → PDF bytes. Returns (pdf_bytes, filename).
    Org-subtree-scoped + field_tech site-scoped (404 via gather_punch_list).

    Raises :class:`PunchListTooLargeForPdf` when the punch list exceeds
    ``PUNCH_LIST_PDF_MAX_ROWS`` — the endpoint maps that to 413 + a pointer to
    the CSV export."""
    data = await punch_list_service.gather_punch_list(
        session, org_ids=org_ids, inspection_id=inspection_id,
        visible_sites=visible_sites, user_role=user_role,
    )
    if len(data.rows) > PUNCH_LIST_PDF_MAX_ROWS:
        raise PunchListTooLargeForPdf(len(data.rows), PUNCH_LIST_PDF_MAX_ROWS)
    view_model = build_punch_list_view_model(data, generated_at=generated_at)
    pdf = render_punch_list_pdf(view_model, writer=writer)
    return pdf, data.filename("pdf")
