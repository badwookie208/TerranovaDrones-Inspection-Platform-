"""delete_report — orphan cleanup when a worker loses its lease mid-render.

Covers residual (a) of the report-render-worker arc: generate_report creates a
Report row + object before the job's terminal write, so a lease lost mid-render
leaves an orphan. delete_report is what the worker calls to sweep it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select

from app.db.models import (
    Inspection, InspectionStatus, Organization, Report, Site, VerticalType,
)
from app.ingestion.storage import LocalStore
from app.services import report_service


async def _seed_site_inspection(db) -> tuple[Site, Inspection]:
    org = Organization(name="Orphan Org", slug="orphan-org")
    db.add(org)
    await db.flush()
    site = Site(
        id=uuid4(), organization_id=org.id, name="Orphan Site",
        vertical=VerticalType.SOLAR, capacity_mw=5.0,
    )
    db.add(site)
    insp = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    await db.commit()
    return site, insp


async def test_delete_report_removes_row_and_object(db, tmp_path):
    site, insp = await _seed_site_inspection(db)
    report_id = uuid4()
    store = LocalStore(tmp_path)
    key = report_service._report_object_key(site.id, insp.id, report_id)
    obj_path = tmp_path / key
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    obj_path.write_bytes(b"%PDF-1.4\n%orphan\n")
    report = Report(
        id=report_id, inspection_id=insp.id, version=1,
        pdf_url=f"file://{obj_path.as_posix()}", template_version="v1",
    )
    db.add(report)
    await db.commit()

    deleted = await report_service.delete_report(db, report_id, store=store)
    assert deleted is True
    assert not obj_path.exists()  # object swept
    row = (await db.execute(select(Report).where(Report.id == report_id))).scalar_one_or_none()
    assert row is None  # row swept


async def test_delete_report_missing_is_noop(db):
    """Deleting a report that doesn't exist returns False, doesn't raise."""
    deleted = await report_service.delete_report(db, uuid4())
    assert deleted is False


async def test_delete_report_row_deleted_even_if_object_delete_fails(db):
    """The object delete is best-effort: a store failure must not leave the
    dangling DB row behind."""
    site, insp = await _seed_site_inspection(db)
    report_id = uuid4()
    report = Report(
        id=report_id, inspection_id=insp.id, version=1,
        pdf_url="s3://bucket/key.pdf", template_version="v1",
    )
    db.add(report)
    await db.commit()

    class _BoomStore:
        def upload(self, *a, **k):  # pragma: no cover — unused
            raise NotImplementedError

        def delete(self, dest_key: str) -> None:
            raise RuntimeError("object store unavailable")

    deleted = await report_service.delete_report(db, report_id, store=_BoomStore())
    assert deleted is True
    row = (await db.execute(select(Report).where(Report.id == report_id))).scalar_one_or_none()
    assert row is None  # row still gone despite the object-delete failure
