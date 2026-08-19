"""Report-job service: async PDF-render queue backed by Postgres SKIP LOCKED.

Design rationale (chose Postgres-only over arq/Celery/Redis):
- Zero new infrastructure vendors — Postgres is already there
- Job rows persist across worker restarts + are inspectable in psql
- Polling latency (~5s) is invisible against 30-60s PDF render times
- Solo-founder ops burden matters more than architectural purity at v1

Concurrency model:
- Multiple workers can safely claim from the same queue via
  `SELECT ... WHERE status='pending' ORDER BY created_at FOR UPDATE
  SKIP LOCKED LIMIT 1`. Postgres guarantees each row is claimed by
  exactly one transaction.
- The partial index `idx_report_jobs_pending` keeps this query O(1)
  regardless of overall table size.
- `claimed_at` + `claimed_by` identify the worker holding the lease.
  `reclaim_stuck_jobs` sweeps rows where the lease exceeded the
  render timeout budget (default 15 min) — those go back to `pending`
  and get retried by the next worker tick.

Multi-tenant isolation:
- `organization_id` denormalized on the row so the poll endpoint can
  scope by caller's org without joining through Inspection→Site.
- Cross-org poll returns 404 (info-theoretic isolation per #159).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Inspection, ReportJob, Site


_STUCK_LEASE_MINUTES = 15  # Beyond this, assume the worker crashed.
_MAX_ATTEMPTS = 3  # Give up (mark failed) after this many crash-retries.
# Non-terminal statuses — a job in any of these is "in flight" and dedups a
# duplicate enqueue for the same inspection.
_ACTIVE_STATUSES = ("pending", "claimed", "rendering")


class ReclaimOutcome(NamedTuple):
    """Result of a reclaim sweep.

    `reclaimed` = stuck jobs put back to `pending` for another attempt.
    `failed`    = stuck jobs that exhausted `_MAX_ATTEMPTS` and were marked
                  `failed` instead of retried (poison-pill guard).
    """

    reclaimed: int
    failed: int


async def enqueue_report_job(
    session: AsyncSession,
    *,
    org_id: UUID,
    inspection_id: UUID,
    requested_by: UUID | None,
    payload: dict | None = None,
) -> ReportJob:
    """Insert a new pending job — or return the existing in-flight job for
    this inspection if one is already active (dedup).

    Caller MUST have verified the inspection belongs to `org_id` (via the
    endpoint's auth dep); this function does not re-check.

    Dedup: a double-click / retry race would otherwise enqueue two jobs → two
    full 45s+ renders → duplicate reports. If a non-terminal job (pending /
    claimed / rendering) already exists for this inspection, return it instead
    of adding a second — the endpoint's response is transparently idempotent
    (the client just polls the returned job_id). This is a best-effort
    application-layer check, proportionate given the frontend also disables the
    button while a job is in flight (#248); a fully race-proof version would add
    a partial unique index on (inspection_id) WHERE status IN (active), which
    needs a migration (deferred)."""
    existing = (
        await session.execute(
            select(ReportJob)
            .where(
                ReportJob.inspection_id == inspection_id,
                ReportJob.organization_id == org_id,
                ReportJob.status.in_(_ACTIVE_STATUSES),
            )
            .order_by(ReportJob.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    job = ReportJob(
        inspection_id=inspection_id,
        organization_id=org_id,
        requested_by=requested_by,
        status="pending",
        payload=payload or {},
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


async def claim_next_pending_job(
    session: AsyncSession, *, worker_id: str
) -> ReportJob | None:
    """Atomically claim the oldest pending job for this worker.

    Uses `FOR UPDATE SKIP LOCKED LIMIT 1` — Postgres guarantees no two
    workers see the same row. Returns None if the queue is empty.

    On success the row transitions pending → claimed with claimed_at +
    claimed_by set. Caller runs the job then calls mark_job_started /
    mark_job_completed / mark_job_failed.
    """
    # Two-statement dance: SELECT ... FOR UPDATE SKIP LOCKED to grab the
    # row, then UPDATE it in the same transaction. commit() releases
    # the row lock; the status transition to 'claimed' is the durable
    # ownership marker.
    result = await session.execute(
        text(
            """
            SELECT id
            FROM report_jobs
            WHERE status = 'pending'
            ORDER BY created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
            """
        )
    )
    row = result.first()
    if row is None:
        return None
    job_id = row[0]

    now = datetime.now(timezone.utc)
    await session.execute(
        update(ReportJob)
        .where(ReportJob.id == job_id)
        .values(
            status="claimed",
            claimed_at=now,
            claimed_by=worker_id,
            attempt_count=ReportJob.attempt_count + 1,
        )
    )
    await session.commit()

    return (
        await session.execute(select(ReportJob).where(ReportJob.id == job_id))
    ).scalar_one()


def _lease_guarded(stmt, expected_worker: str | None):
    """Restrict a mark_* update to the row `expected_worker` still owns.

    When a worker passes its identity, the transition only applies if the row
    is still `claimed`/`rendering` (non-terminal) AND still claimed_by this
    worker. This makes mark_* a no-op for a worker that lost its lease — e.g. a
    slow-but-not-dead worker whose job `reclaim_stuck_jobs` already re-pended
    (claimed_by cleared) or cap-failed (claimed_by cleared, status terminal).
    Without it, such a zombie worker could resurrect a `failed` job to
    `completed` or clobber the result of the worker that re-processed the job.

    When `expected_worker` is None (direct/test callers), the update is
    unconditional — preserving the original behavior.
    """
    if expected_worker is not None:
        stmt = stmt.where(
            ReportJob.claimed_by == expected_worker,
            ReportJob.status.in_(["claimed", "rendering"]),
        )
    return stmt


async def mark_job_started(
    session: AsyncSession, job_id: int, *, expected_worker: str | None = None
) -> int:
    """Called by the worker just before invoking generate_report.

    Returns the number of rows updated (0 = the lease was lost, so the caller
    should abort without rendering)."""
    result = await session.execute(
        _lease_guarded(
            update(ReportJob).where(ReportJob.id == job_id), expected_worker
        ).values(status="rendering", started_at=datetime.now(timezone.utc))
    )
    await session.commit()
    return result.rowcount or 0


async def mark_job_completed(
    session: AsyncSession,
    job_id: int,
    report_id: UUID,
    *,
    expected_worker: str | None = None,
) -> int:
    """Called by the worker on successful render + upload.

    Returns rows updated (0 = lease lost; the render finished but the job was
    already reclaimed/reassigned/failed, so this completion is rejected)."""
    result = await session.execute(
        _lease_guarded(
            update(ReportJob).where(ReportJob.id == job_id), expected_worker
        ).values(
            status="completed",
            report_id=report_id,
            completed_at=datetime.now(timezone.utc),
            error_message=None,
        )
    )
    await session.commit()
    return result.rowcount or 0


async def mark_job_failed(
    session: AsyncSession,
    job_id: int,
    error: str,
    *,
    expected_worker: str | None = None,
) -> int:
    """Called by the worker on render or upload exception.

    Returns rows updated (0 = lease lost; don't overwrite a job that another
    worker may have already completed)."""
    # Truncate to 4KB so an accidentally-huge stack trace can't blow
    # up the row; the full trace should be in the worker's structured logs.
    truncated = (error or "")[:4000]
    result = await session.execute(
        _lease_guarded(
            update(ReportJob).where(ReportJob.id == job_id), expected_worker
        ).values(
            status="failed",
            completed_at=datetime.now(timezone.utc),
            error_message=truncated,
        )
    )
    await session.commit()
    return result.rowcount or 0


async def reclaim_stuck_jobs(
    session: AsyncSession,
    *,
    timeout_minutes: int = _STUCK_LEASE_MINUTES,
    max_attempts: int = _MAX_ATTEMPTS,
) -> ReclaimOutcome:
    """Reclaim jobs stuck in claimed/rendering for > timeout_minutes.

    Called periodically by the worker (every ~60s) to recover from crashed /
    OOM-killed prior workers. A crash is the *only* way a job gets retried:
    a clean render exception is caught by the worker and marked `failed`
    (terminal), while a hard crash/OOM/SIGKILL leaves the row in
    claimed/rendering with no terminal write, and that's what this sweep rescues.

    Poison-pill guard: a render that deterministically crashes the worker
    (e.g. OOM on a too-large report) would otherwise loop forever — claim →
    crash → reclaim → claim → … — burning the worker's whole RAM budget each
    time and starving every other queued job. So a stuck row that has already
    used up `max_attempts` is marked `failed` instead of re-pended. Attempts
    are counted at claim time, so `attempt_count == max_attempts` means the
    job has been tried `max_attempts` times and crashed each time.

    Returns a :class:`ReclaimOutcome` (reclaimed, failed).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    now = datetime.now(timezone.utc)
    stuck = (
        ReportJob.status.in_(["claimed", "rendering"]),
        ReportJob.claimed_at < cutoff,
    )

    # Exhausted crash-retries → give up (terminal). Run first; its WHERE is
    # disjoint from the re-pend below (attempt_count >= vs <), so ordering is
    # only for clarity, not correctness.
    failed_result = await session.execute(
        update(ReportJob)
        .where(*stuck, ReportJob.attempt_count >= max_attempts)
        .values(
            status="failed",
            completed_at=now,
            error_message=(
                f"Render did not complete after {max_attempts} attempts — the "
                f"worker crashed or was killed (likely out-of-memory on a report "
                f"too large to render) each time. Giving up rather than "
                f"retrying forever."
            ),
            claimed_at=None,
            claimed_by=None,
        )
    )

    # Still has attempts left → back to pending for another try.
    repend_result = await session.execute(
        update(ReportJob)
        .where(*stuck, ReportJob.attempt_count < max_attempts)
        .values(
            status="pending",
            claimed_at=None,
            claimed_by=None,
        )
    )
    await session.commit()
    return ReclaimOutcome(
        reclaimed=repend_result.rowcount or 0,
        failed=failed_result.rowcount or 0,
    )


async def get_job(
    session: AsyncSession, *, org_ids: set[UUID], job_id: int
) -> ReportJob | None:
    """Org-subtree-scoped fetch used by the poll endpoint. Returns None if the
    job doesn't exist OR is outside the caller's accessible org set (404 not
    403 per the multi-tenant info-theoretic pattern from #159)."""
    return (
        await session.execute(
            select(ReportJob).where(
                ReportJob.id == job_id,
                ReportJob.organization_id.in_(org_ids),
            )
        )
    ).scalar_one_or_none()


async def list_recent_jobs_for_org(
    session: AsyncSession, *, org_ids: set[UUID], limit: int = 50
) -> list[ReportJob]:
    """Admin observability query — most-recent-first across the caller's
    accessible org set (own org + sub-orgs)."""
    return list(
        (
            await session.execute(
                select(ReportJob)
                .where(ReportJob.organization_id.in_(org_ids))
                .order_by(ReportJob.created_at.desc())
                .limit(limit)
            )
        ).scalars()
    )


async def _verify_inspection_in_org(
    session: AsyncSession, *, org_id: UUID, inspection_id: UUID
) -> Inspection:
    """Multi-tenant check for the enqueue endpoint. Raises 404 (not 403)
    per the info-theoretic isolation pattern."""
    from fastapi import HTTPException, status

    result = await session.execute(
        select(Inspection)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id == org_id)
    )
    insp = result.scalar_one_or_none()
    if insp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return insp
