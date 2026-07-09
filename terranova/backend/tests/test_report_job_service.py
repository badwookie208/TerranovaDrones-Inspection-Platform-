"""report_job_service tests — SKIP LOCKED concurrency + state transitions.

The concurrency test is the load-bearing one: without it, a bug in the
SKIP LOCKED query would silently let two workers process the same job
+ upload two identical PDFs. Catches it deterministically.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.db.models import (
    Inspection, InspectionStatus, Organization, Report, ReportJob, Site,
    User, UserRole, VerticalType,
)
from app.db.session import AsyncSessionLocal
from app.services import report_job_service


async def _seed_org_site_inspection(db) -> tuple[Organization, User, Inspection]:
    org = Organization(name="Job-Test Org", slug="job-test-org")
    db.add(org)
    await db.flush()
    user = User(
        organization_id=org.id, clerk_user_id="job-test-user",
        email="jobuser@test.dev", full_name="Job User", role=UserRole.ADMIN,
    )
    db.add(user)
    site = Site(
        id=uuid4(), organization_id=org.id, name="Job Site",
        vertical=VerticalType.SOLAR, capacity_mw=10.0,
    )
    db.add(site)
    inspection = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(inspection)
    await db.commit()
    return org, user, inspection


async def _add_inspection(db, site_id) -> Inspection:
    """Add another inspection on an existing site — used by tests that need
    multiple jobs in the queue now that enqueue dedups per inspection."""
    insp = Inspection(
        id=uuid4(), site_id=site_id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    await db.commit()
    return insp


async def test_enqueue_creates_pending_job(db):
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    assert job.status == "pending"
    assert job.organization_id == org.id
    assert job.inspection_id == insp.id
    assert job.requested_by == user.id
    assert job.attempt_count == 0


async def test_claim_returns_none_on_empty_queue(db):
    result = await report_job_service.claim_next_pending_job(db, worker_id="worker-1")
    assert result is None


async def test_claim_transitions_pending_to_claimed(db):
    org, user, insp = await _seed_org_site_inspection(db)
    await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    claimed = await report_job_service.claim_next_pending_job(db, worker_id="worker-1")
    assert claimed is not None
    assert claimed.status == "claimed"
    assert claimed.claimed_by == "worker-1"
    assert claimed.claimed_at is not None
    assert claimed.attempt_count == 1


async def test_concurrent_claims_never_double_process(db, seeded_org):
    """Load-bearing SKIP LOCKED test: spawn 5 workers claiming from a
    queue of 3 jobs; each job should be claimed by exactly one worker.
    Without SKIP LOCKED this races + double-processes."""
    org, user, insp = await _seed_org_site_inspection(db)
    # Distinct inspections — enqueue now dedups per inspection, so 3 jobs need
    # 3 inspections. Still exercises SKIP LOCKED across a 3-job queue.
    inspections = [insp, await _add_inspection(db, insp.site_id),
                   await _add_inspection(db, insp.site_id)]
    for i_insp in inspections:
        await report_job_service.enqueue_report_job(
            db, org_id=org.id, inspection_id=i_insp.id, requested_by=user.id,
        )

    async def claim_with_own_session(worker_id: str):
        async with AsyncSessionLocal() as session:
            return await report_job_service.claim_next_pending_job(
                session, worker_id=worker_id,
            )

    results = await asyncio.gather(*[
        claim_with_own_session(f"worker-{i}") for i in range(5)
    ])
    claimed_jobs = [r for r in results if r is not None]
    # Exactly 3 jobs claimed (the 3 we enqueued); 2 workers got None.
    assert len(claimed_jobs) == 3
    # Each job claimed by exactly one worker (no duplicates).
    job_ids = [j.id for j in claimed_jobs]
    assert len(set(job_ids)) == 3
    # Each worker got a distinct job (no double-claim).
    workers = [j.claimed_by for j in claimed_jobs]
    assert len(set(workers)) == 3


async def test_claim_returns_oldest_first(db):
    org, user, insp = await _seed_org_site_inspection(db)
    insp2 = await _add_inspection(db, insp.site_id)  # distinct — dedup is per-inspection
    j1 = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    j2 = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp2.id, requested_by=user.id,
    )
    claimed = await report_job_service.claim_next_pending_job(db, worker_id="w")
    assert claimed.id == j1.id  # FIFO by created_at


async def test_enqueue_dedups_active_job(db):
    """A second enqueue while a job is in flight returns the existing job —
    no duplicate render."""
    org, user, insp = await _seed_org_site_inspection(db)
    first = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    second = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    assert second.id == first.id
    # Only one row exists for the inspection.
    rows = (await db.execute(
        select(ReportJob).where(ReportJob.inspection_id == insp.id)
    )).scalars().all()
    assert len(rows) == 1


async def test_enqueue_after_terminal_creates_new(db):
    """Once the prior job is terminal (completed/failed), a new enqueue makes
    a fresh job — dedup only collapses in-flight jobs."""
    org, user, insp = await _seed_org_site_inspection(db)
    first = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    from sqlalchemy import update
    await db.execute(
        update(ReportJob).where(ReportJob.id == first.id).values(status="completed")
    )
    await db.commit()
    second = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    assert second.id != first.id
    assert second.status == "pending"


async def test_mark_started_transitions_claimed_to_rendering(db):
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    await report_job_service.claim_next_pending_job(db, worker_id="w")
    await report_job_service.mark_job_started(db, job.id)
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "rendering"
    assert refreshed.started_at is not None


async def test_mark_completed_sets_report_id(db):
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    # Seed a real Report so the FK on report_id resolves.
    report = Report(
        id=uuid4(), inspection_id=insp.id, version=1,
        pdf_url="s3://test/dummy.pdf", template_version="v1",
    )
    db.add(report)
    await db.commit()

    await report_job_service.mark_job_completed(db, job.id, report.id)
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "completed"
    assert refreshed.report_id == report.id
    assert refreshed.completed_at is not None
    assert refreshed.error_message is None


async def test_mark_failed_stores_truncated_error(db):
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    # 5KB error message; should truncate to 4000 chars.
    await report_job_service.mark_job_failed(db, job.id, "X" * 5000)
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "failed"
    assert refreshed.error_message is not None
    assert len(refreshed.error_message) == 4000


async def test_mark_completed_succeeds_for_owning_worker(db):
    """The worker that holds the lease can complete its job."""
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    await report_job_service.claim_next_pending_job(db, worker_id="worker-A")
    report = Report(
        id=uuid4(), inspection_id=insp.id, version=1,
        pdf_url="s3://test/dummy.pdf", template_version="v1",
    )
    db.add(report)
    await db.commit()

    rows = await report_job_service.mark_job_completed(
        db, job.id, report.id, expected_worker="worker-A"
    )
    assert rows == 1
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "completed"
    assert refreshed.report_id == report.id


async def test_mark_completed_rejected_when_lease_lost(db):
    """A zombie worker whose job was reassigned to another worker cannot
    clobber the row — mark_completed(expected_worker=self) is a no-op."""
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    # worker-A claimed it, but the lease was reclaimed and re-taken by worker-B.
    await report_job_service.claim_next_pending_job(db, worker_id="worker-A")
    from sqlalchemy import update
    await db.execute(
        update(ReportJob).where(ReportJob.id == job.id).values(claimed_by="worker-B")
    )
    await db.commit()
    report = Report(
        id=uuid4(), inspection_id=insp.id, version=1,
        pdf_url="s3://test/dummy.pdf", template_version="v1",
    )
    db.add(report)
    await db.commit()

    rows = await report_job_service.mark_job_completed(
        db, job.id, report.id, expected_worker="worker-A"
    )
    assert rows == 0
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status != "completed"  # worker-A's stale write rejected
    assert refreshed.report_id is None


async def test_mark_completed_does_not_resurrect_failed_job(db):
    """A cap-failed (terminal) job cannot be flipped to completed by a late
    worker — protects the poison-pill guard from being undone."""
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    # reclaim_stuck_jobs cap-failed it: terminal + lease cleared.
    from sqlalchemy import update
    await db.execute(
        update(ReportJob)
        .where(ReportJob.id == job.id)
        .values(status="failed", claimed_by=None, error_message="gave up")
    )
    await db.commit()
    report = Report(
        id=uuid4(), inspection_id=insp.id, version=1,
        pdf_url="s3://test/dummy.pdf", template_version="v1",
    )
    db.add(report)
    await db.commit()

    rows = await report_job_service.mark_job_completed(
        db, job.id, report.id, expected_worker="worker-A"
    )
    assert rows == 0
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "failed"  # stays terminal


async def test_mark_started_rejected_when_reassigned(db):
    """If the lease was reassigned before mark_started, the worker aborts
    (returns 0) instead of rendering a job it no longer owns."""
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    await report_job_service.claim_next_pending_job(db, worker_id="worker-A")
    from sqlalchemy import update
    await db.execute(
        update(ReportJob).where(ReportJob.id == job.id).values(claimed_by="worker-B")
    )
    await db.commit()

    rows = await report_job_service.mark_job_started(
        db, job.id, expected_worker="worker-A"
    )
    assert rows == 0
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status != "rendering"


async def test_reclaim_stuck_jobs_flips_expired_leases_back_to_pending(db):
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    await report_job_service.claim_next_pending_job(db, worker_id="crashed-worker")
    await report_job_service.mark_job_started(db, job.id)
    # Backdate the claim by 20 minutes to simulate a hung worker.
    long_ago = datetime.now(timezone.utc) - timedelta(minutes=20)
    from sqlalchemy import update
    await db.execute(update(ReportJob).where(ReportJob.id == job.id).values(claimed_at=long_ago))
    await db.commit()

    outcome = await report_job_service.reclaim_stuck_jobs(db)
    assert outcome.reclaimed == 1
    assert outcome.failed == 0
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "pending"
    assert refreshed.claimed_by is None
    assert refreshed.claimed_at is None


async def test_reclaim_leaves_fresh_leases_alone(db):
    """A job claimed 30 seconds ago shouldn't be reclaimed (worker is
    presumably still working)."""
    org, user, insp = await _seed_org_site_inspection(db)
    await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    await report_job_service.claim_next_pending_job(db, worker_id="healthy-worker")
    outcome = await report_job_service.reclaim_stuck_jobs(db)
    assert outcome.reclaimed == 0
    assert outcome.failed == 0


async def test_reclaim_fails_job_after_max_attempts(db):
    """Poison-pill guard: a job that has crashed the worker max_attempts
    times is marked `failed` (terminal), NOT re-pended for an infinite loop."""
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    # Simulate a stuck lease that has already burned through all attempts.
    long_ago = datetime.now(timezone.utc) - timedelta(minutes=20)
    from sqlalchemy import update
    await db.execute(
        update(ReportJob)
        .where(ReportJob.id == job.id)
        .values(
            status="rendering",
            claimed_by="doomed-worker",
            claimed_at=long_ago,
            attempt_count=report_job_service._MAX_ATTEMPTS,
        )
    )
    await db.commit()

    outcome = await report_job_service.reclaim_stuck_jobs(db)
    assert outcome.failed == 1
    assert outcome.reclaimed == 0
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "failed"
    assert refreshed.error_message is not None
    assert "attempts" in refreshed.error_message
    assert refreshed.claimed_at is None
    assert refreshed.claimed_by is None


async def test_reclaim_repends_below_max_attempts(db):
    """A stuck job with attempts still remaining is re-pended, not failed."""
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    long_ago = datetime.now(timezone.utc) - timedelta(minutes=20)
    from sqlalchemy import update
    await db.execute(
        update(ReportJob)
        .where(ReportJob.id == job.id)
        .values(
            status="rendering",
            claimed_by="crashed-worker",
            claimed_at=long_ago,
            attempt_count=report_job_service._MAX_ATTEMPTS - 1,
        )
    )
    await db.commit()

    outcome = await report_job_service.reclaim_stuck_jobs(db)
    assert outcome.reclaimed == 1
    assert outcome.failed == 0
    refreshed = (await db.execute(select(ReportJob).where(ReportJob.id == job.id))).scalar_one()
    assert refreshed.status == "pending"


async def test_get_job_org_scoped(db):
    org, user, insp = await _seed_org_site_inspection(db)
    job = await report_job_service.enqueue_report_job(
        db, org_id=org.id, inspection_id=insp.id, requested_by=user.id,
    )
    # Same org (in the accessible set): found.
    same_org = await report_job_service.get_job(db, org_ids={org.id}, job_id=job.id)
    assert same_org is not None
    assert same_org.id == job.id
    # Different org outside the accessible set: 404-shaped (None returned).
    other_org_id = uuid4()
    cross = await report_job_service.get_job(
        db, org_ids={other_org_id}, job_id=job.id
    )
    assert cross is None
