"""End-to-end ingestion pipeline tests — hit the real test DB."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.db.models import (
    Defect,
    Inspection,
    InspectionStatus,
    InspectionType,
    Site,
    VerticalType,
)
from app.db.session import AsyncSessionLocal
from app.ingestion.pipeline import run_ingestion
from app.ingestion.storage import LocalStore

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "terra_sample"


@pytest_asyncio.fixture
async def site(db, seeded_org):
    org, _, _ = seeded_org
    s = Site(
        organization_id=org.id,
        name="Pipeline Test Site",
        vertical=VerticalType.SOLAR,
        settings={"kwh_price_usd": 0.05, "sun_hours_per_day": 4.5},
    )
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return s


async def test_pipeline_end_to_end(
    db, site, seeded_full_taxonomy, tmp_path
):
    store = LocalStore(tmp_path / "uploads")
    async with AsyncSessionLocal() as session:
        result = await run_ingestion(
            session,
            folder=FIXTURE_DIR,
            site_id=site.id,
            inspection_id=None,
            store=store,
        )

    # Fixture has 10 rows; 1 (UnknownExperimental) gets skipped.
    assert result.parsed == 10
    assert result.skipped == 1
    assert result.inserted == 9
    assert result.mapped + result.unmapped == 9

    # Sanity: all 9 defects landed in DB
    count = (
        await db.execute(select(func.count(Defect.id)).where(Defect.inspection_id == result.inspection_id))
    ).scalar_one()
    assert count == 9

    # Inspection got marked processed + has processing_log
    insp = (
        await db.execute(select(Inspection).where(Inspection.id == result.inspection_id))
    ).scalar_one()
    assert insp.status == InspectionStatus.PROCESSED
    assert insp.processing_log["inserted"] == 9
    assert insp.processing_log["skipped_unknown_type"] == 1

    # Orthos got "uploaded" (LocalStore copies to disk and returns a file:// URI)
    assert result.thermal_url is not None and result.thermal_url.startswith("file://")
    assert result.rgb_url is not None
    assert insp.orthomosaic_thermal_url == result.thermal_url


async def test_pipeline_creates_new_inspection_when_id_omitted(
    db, site, seeded_full_taxonomy, tmp_path
):
    store = LocalStore(tmp_path / "uploads")
    async with AsyncSessionLocal() as session:
        result = await run_ingestion(
            session,
            folder=FIXTURE_DIR,
            site_id=site.id,
            inspection_id=None,
            store=store,
        )
    # Inspection was created (id is set)
    assert result.inspection_id is not None


async def test_pipeline_defaults_to_routine_inspection_type(
    db, site, seeded_full_taxonomy, tmp_path
):
    """No inspection_type passed → the created inspection stays 'routine'
    (backend acceptance grading does NOT fire)."""
    store = LocalStore(tmp_path / "uploads")
    async with AsyncSessionLocal() as session:
        result = await run_ingestion(
            session, folder=FIXTURE_DIR, site_id=site.id,
            inspection_id=None, store=store,
        )
    insp = (
        await db.execute(select(Inspection).where(Inspection.id == result.inspection_id))
    ).scalar_one()
    assert insp.inspection_type == InspectionType.ROUTINE.value


async def test_pipeline_commissioning_marks_post_commissioning(
    db, site, seeded_full_taxonomy, tmp_path
):
    """`--commissioning` (inspection_type=POST_COMMISSIONING) types the created
    inspection as post_commissioning — the linchpin that turns on the shipped
    IEC 62446-1 acceptance grading/banner/report for a commissioning flight."""
    store = LocalStore(tmp_path / "uploads")
    async with AsyncSessionLocal() as session:
        result = await run_ingestion(
            session, folder=FIXTURE_DIR, site_id=site.id,
            inspection_id=None, store=store,
            inspection_type=InspectionType.POST_COMMISSIONING,
        )
    insp = (
        await db.execute(select(Inspection).where(Inspection.id == result.inspection_id))
    ).scalar_one()
    assert insp.inspection_type == InspectionType.POST_COMMISSIONING.value


async def test_pipeline_commissioning_retypes_existing_inspection(
    db, site, seeded_full_taxonomy, tmp_path
):
    """Attaching to an existing inspection with commissioning set re-types it."""
    import datetime as _dt

    insp = Inspection(
        site_id=site.id,
        status=InspectionStatus.DRAFT,
        inspection_date=_dt.datetime.now(),
    )
    db.add(insp)
    await db.commit()
    await db.refresh(insp)

    store = LocalStore(tmp_path / "uploads")
    async with AsyncSessionLocal() as session:
        await run_ingestion(
            session, folder=FIXTURE_DIR, site_id=site.id,
            inspection_id=insp.id, store=store,
            inspection_type=InspectionType.POST_COMMISSIONING,
        )
    async with AsyncSessionLocal() as fresh:
        refreshed = (
            await fresh.execute(select(Inspection).where(Inspection.id == insp.id))
        ).scalar_one()
        assert refreshed.inspection_type == InspectionType.POST_COMMISSIONING.value


def test_cli_parses_commissioning_flag():
    """The --commissioning flag parses (default off)."""
    from uuid import uuid4

    from app.ingestion.cli import parse_args

    sid = str(uuid4())
    base = ["--folder", ".", "--site-id", sid]
    assert parse_args(base).commissioning is False
    assert parse_args(base + ["--commissioning"]).commissioning is True


async def test_pipeline_uses_existing_inspection(
    db, site, seeded_full_taxonomy, tmp_path
):
    # Pre-create an inspection
    insp = Inspection(
        site_id=site.id,
        status=InspectionStatus.DRAFT,
        inspection_date=__import__("datetime").datetime.now(),
    )
    db.add(insp)
    await db.commit()
    await db.refresh(insp)

    store = LocalStore(tmp_path / "uploads")
    async with AsyncSessionLocal() as session:
        result = await run_ingestion(
            session,
            folder=FIXTURE_DIR,
            site_id=site.id,
            inspection_id=insp.id,
            store=store,
        )
    assert result.inspection_id == insp.id

    # Status flipped to processed — refresh through a fresh session because the
    # ingestion committed via its own session and our `db` session has the row
    # cached in its identity map.
    async with AsyncSessionLocal() as fresh:
        refreshed = (
            await fresh.execute(select(Inspection).where(Inspection.id == insp.id))
        ).scalar_one()
        assert refreshed.status == InspectionStatus.PROCESSED


async def test_pipeline_rolls_back_on_upload_failure(
    db, site, seeded_full_taxonomy, tmp_path
):
    class ExplodingStore:
        def upload(self, *_args, **_kwargs):
            raise RuntimeError("simulated S3 outage")

    store = ExplodingStore()
    pre_defect_count = (
        await db.execute(select(func.count(Defect.id)))
    ).scalar_one()

    with pytest.raises(RuntimeError, match="simulated S3 outage"):
        async with AsyncSessionLocal() as session:
            await run_ingestion(
                session,
                folder=FIXTURE_DIR,
                site_id=site.id,
                inspection_id=None,
                store=store,
            )

    # No defects added
    post_defect_count = (
        await db.execute(select(func.count(Defect.id)))
    ).scalar_one()
    assert post_defect_count == pre_defect_count

    # And no inspection persisted either
    insp_count = (
        await db.execute(
            select(func.count(Inspection.id)).where(Inspection.site_id == site.id)
        )
    ).scalar_one()
    assert insp_count == 0


async def test_pipeline_raises_for_unknown_site(
    db, seeded_full_taxonomy, tmp_path
):
    from uuid import uuid4

    from sqlalchemy.exc import NoResultFound

    store = LocalStore(tmp_path / "uploads")
    with pytest.raises(NoResultFound):
        async with AsyncSessionLocal() as session:
            await run_ingestion(
                session,
                folder=FIXTURE_DIR,
                site_id=uuid4(),
                inspection_id=None,
                store=store,
            )


async def test_pipeline_writes_orthos_to_store(
    db, site, seeded_full_taxonomy, tmp_path
):
    upload_root = tmp_path / "uploads"
    store = LocalStore(upload_root)
    async with AsyncSessionLocal() as session:
        result = await run_ingestion(
            session,
            folder=FIXTURE_DIR,
            site_id=site.id,
            inspection_id=None,
            store=store,
        )
    expected_thermal = (
        upload_root / "sites" / str(site.id) / "inspections" / str(result.inspection_id)
        / "orthomosaic_thermal.tif"
    )
    expected_rgb = (
        upload_root / "sites" / str(site.id) / "inspections" / str(result.inspection_id)
        / "orthomosaic_rgb.tif"
    )
    assert expected_thermal.exists()
    assert expected_rgb.exists()
