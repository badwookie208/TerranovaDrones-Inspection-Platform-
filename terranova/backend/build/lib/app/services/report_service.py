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
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import Inspection, InspectionType, Report, Site
from app.ingestion.storage import ObjectStore, make_store_from_settings
from app.services import acceptance_service
from app.reporting.renderer import render_pdf
from app.reporting.view_model import build_report_view_model
from app.schemas.report import ReportRead

log = get_logger(__name__)


def _report_object_key(site_id, inspection_id, report_id) -> str:
    """Canonical object-store key for a report PDF. Single source of truth so
    generate_report (upload) and delete_report (cleanup) always agree."""
    return f"sites/{site_id}/inspections/{inspection_id}/reports/{report_id}.pdf"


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
    # Report generation is a write — scoped to the caller's own org (PR 2).
    inspection = await _load_inspection(session, {org_id}, inspection_id)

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

    # Post-commissioning inspections get an IEC 62446-1 acceptance grade
    # rendered as a banner + baseline callout; routine inspections are
    # unchanged (no `acceptance` key → template skips the banner).
    template_version = "v1"
    if inspection.inspection_type == InspectionType.POST_COMMISSIONING.value:
        acceptance = await acceptance_service.compute_inspection_acceptance(
            session, org_ids={org_id}, inspection_id=inspection.id
        )
        view_model["acceptance"] = acceptance.to_dict()
        template_version = "commissioning-v1"
        log.info(
            "acceptance_evaluated",
            inspection_id=str(inspection.id),
            grade=acceptance.grade.value,
            total_defects=acceptance.total_defects,
            critical_defects=acceptance.critical_defects,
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
    key = _report_object_key(inspection.site_id, inspection.id, report_id)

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
        template_version=template_version,
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)
    return ReportRead.model_validate(report)


async def delete_report(
    session: AsyncSession,
    report_id: UUID,
    *,
    store: ObjectStore | None = None,
) -> bool:
    """Delete a Report row and its object-store PDF.

    Used by the worker to clean up an orphan report: if the render finished but
    the worker had already lost its lease (job reclaimed/reassigned/failed), the
    Report row it created is a dead-end — the job points at a different report
    or none — so leaving it would show a duplicate in the inspection's report
    list. Returns True if a row was deleted.

    The object delete is best-effort (logged, never raises): an orphaned PDF is
    a minor storage cost, whereas the dangling DB row is the user-visible
    problem. Deletes the object first, then the row, so a failure never leaves a
    row pointing at a missing PDF."""
    report = await session.get(Report, report_id)
    if report is None:
        return False

    inspection = await session.get(Inspection, report.inspection_id)
    if inspection is not None:
        key = _report_object_key(inspection.site_id, report.inspection_id, report_id)
        obj_store = store or make_store_from_settings()
        try:
            obj_store.delete(key)
        except Exception as exc:  # noqa: BLE001 — best-effort cleanup
            log.warning(
                "orphan_report_object_delete_failed",
                report_id=str(report_id),
                key=key,
                error=str(exc),
            )

    await session.execute(delete(Report).where(Report.id == report_id))
    await session.commit()
    return True


async def list_reports(
    session: AsyncSession, org_ids: set[UUID], inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
) -> list[ReportRead]:
    await _load_inspection(session, org_ids, inspection_id, visible_sites)
    result = await session.execute(
        select(Report)
        .where(Report.inspection_id == inspection_id)
        .order_by(Report.version.desc())
    )
    return [ReportRead.model_validate(r) for r in result.scalars().all()]


async def get_report(
    session: AsyncSession, org_ids: set[UUID], report_id: UUID,
    visible_sites: set[UUID] | None = None,
) -> ReportRead:
    stmt = (
        select(Report)
        .join(Inspection, Report.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Report.id == report_id, Site.organization_id.in_(org_ids))
    )
    if visible_sites is not None:
        stmt = stmt.where(Site.id.in_(visible_sites))
    report = (await session.execute(stmt)).scalar_one_or_none()
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return ReportRead.model_validate(report)


async def _load_inspection(
    session: AsyncSession, org_ids: set[UUID], inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
) -> Inspection:
    stmt = (
        select(Inspection)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id.in_(org_ids))
    )
    if visible_sites is not None:
        stmt = stmt.where(Site.id.in_(visible_sites))
    result = await session.execute(stmt)
    insp = result.scalar_one_or_none()
    if insp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return insp
