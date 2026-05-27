"""Report generation orchestration.

Generates a versioned PDF for an inspection, uploads it to the configured
object store, and persists a Report row. Synchronous for v1 — well under 30s
for a 200-defect report against in-process WeasyPrint.
"""
from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import Inspection, Report, Site
from app.ingestion.storage import ObjectStore, make_store_from_settings
from app.reporting.renderer import render_pdf
from app.reporting.view_model import build_report_view_model
from app.schemas.report import ReportRead

log = get_logger(__name__)


async def generate_report(
    session: AsyncSession,
    org_id: UUID,
    inspection_id: UUID,
    generated_by: UUID | None,
    *,
    store: ObjectStore | None = None,
    pdf_writer: Callable[[str, str | None], bytes] | None = None,
    terranova_logo_url: str = "",
) -> ReportRead:
    """Build view model → render PDF → upload → persist Report row."""
    inspection = await _load_inspection(session, org_id, inspection_id)

    # Compute next version
    max_version = (
        await session.execute(
            select(func.coalesce(func.max(Report.version), 0)).where(
                Report.inspection_id == inspection.id
            )
        )
    ).scalar_one()
    version = int(max_version) + 1
    report_id = uuid4()

    view_model = await build_report_view_model(
        session,
        org_id=org_id,
        inspection_id=inspection.id,
        report_id=report_id,
        terranova_logo_url=terranova_logo_url,
    )

    log.info(
        "report_render_start",
        inspection_id=str(inspection.id),
        report_id=str(report_id),
        defect_count=view_model["summary"]["total_defects"],
    )

    pdf_bytes = render_pdf(view_model, writer=pdf_writer)
    log.info("report_render_done", bytes=len(pdf_bytes))

    # Upload — ObjectStore takes a local path, so spool to a tempfile.
    obj_store = store or make_store_from_settings()
    site_id = inspection.site_id
    key = f"sites/{site_id}/inspections/{inspection.id}/reports/{report_id}.pdf"

    with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = Path(tmp.name)
    try:
        pdf_url = obj_store.upload(tmp_path, key)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass

    report = Report(
        id=report_id,
        inspection_id=inspection.id,
        version=version,
        pdf_url=pdf_url,
        generated_by=generated_by,
        template_version="v1",
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)
    return ReportRead.model_validate(report)


async def list_reports(
    session: AsyncSession, org_id: UUID, inspection_id: UUID
) -> list[ReportRead]:
    await _load_inspection(session, org_id, inspection_id)
    result = await session.execute(
        select(Report)
        .where(Report.inspection_id == inspection_id)
        .order_by(Report.version.desc())
    )
    return [ReportRead.model_validate(r) for r in result.scalars().all()]


async def get_report(
    session: AsyncSession, org_id: UUID, report_id: UUID
) -> ReportRead:
    result = await session.execute(
        select(Report)
        .join(Inspection, Report.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Report.id == report_id, Site.organization_id == org_id)
    )
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return ReportRead.model_validate(report)


async def _load_inspection(
    session: AsyncSession, org_id: UUID, inspection_id: UUID
) -> Inspection:
    result = await session.execute(
        select(Inspection)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id == org_id)
    )
    insp = result.scalar_one_or_none()
    if insp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return insp
