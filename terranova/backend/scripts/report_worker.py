"""Async PDF-render worker — long-running Python process that pulls
jobs off the report_jobs Postgres queue and runs generate_report.

Design (see docs/scoping/report-render-worker-arc-2026-06-30.md for full rationale):
- Postgres SKIP LOCKED job queue; no Redis / Celery / arq
- Async loop: try to claim every ~5s (empty queue = idle poll)
- On claim: mark_started → generate_report → mark_completed (or _failed)
- Every ~60s: reclaim_stuck_jobs (rescue rows from a crashed prior worker)
- SIGTERM handling for graceful shutdown (Render sends SIGTERM before restart)
- Structured logging: job_id + org_id + phase on every log line

Deploys on Render as `type: worker` service reading the same Postgres
as the API. Multiple worker replicas can run safely thanks to SKIP LOCKED.
"""
from __future__ import annotations

import asyncio
import os
import signal
import socket
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

# Allow running as `python scripts/report_worker.py` from terranova/backend
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.logging import get_logger  # noqa: E402
from app.db.session import AsyncSessionLocal  # noqa: E402
from app.services import report_job_service, report_service  # noqa: E402


log = get_logger(__name__)

_POLL_INTERVAL_S = 5.0        # Time between empty-queue polls
_RECLAIM_INTERVAL_S = 60.0    # Time between stuck-job reclaim sweeps
_shutdown = asyncio.Event()


def _worker_id() -> str:
    """Unique-per-process identifier for lease bookkeeping."""
    return f"{socket.gethostname()}:{os.getpid()}"


def _install_signal_handlers() -> None:
    """SIGTERM / SIGINT set the shutdown event so in-flight loops
    finish cleanly and mid-render jobs complete before exit."""
    loop = asyncio.get_running_loop()

    def _stop(signame: str) -> None:
        log.info("worker_shutdown_requested", signal=signame)
        _shutdown.set()

    # SIGTERM is what Render sends before container restart.
    # SIGINT is Ctrl-C during local dev.
    for signame in ("SIGTERM", "SIGINT"):
        try:
            loop.add_signal_handler(getattr(signal, signame), _stop, signame)
        except (NotImplementedError, AttributeError):
            # Windows doesn't support add_signal_handler for SIGTERM;
            # local dev on Windows uses Ctrl-C which still gets caught
            # via KeyboardInterrupt in the main loop.
            pass


async def _process_one_job(job) -> None:
    """Render + upload + mark completed/failed for a single job.

    Each phase uses its own DB session so a mid-render commit failure
    doesn't roll back the mark_completed write."""
    worker = _worker_id()
    log.info(
        "job_processing_start",
        job_id=job.id,
        inspection_id=str(job.inspection_id),
        org_id=str(job.organization_id),
        attempt=job.attempt_count,
        worker=worker,
    )

    # Phase: mark_started. Guarded by worker identity — if this returns 0 the
    # lease was already lost (job reclaimed/reassigned), so don't waste a
    # render on a job we no longer own.
    async with AsyncSessionLocal() as session:
        started = await report_job_service.mark_job_started(
            session, job.id, expected_worker=worker
        )
    if not started:
        log.warning("job_lease_lost_before_start", job_id=job.id, worker=worker)
        return

    # Phase: generate_report (the heavy lifting)
    started_at = datetime.now(timezone.utc)
    try:
        async with AsyncSessionLocal() as session:
            report = await report_service.generate_report(
                session,
                org_id=job.organization_id,
                inspection_id=job.inspection_id,
                generated_by=job.requested_by,
            )
        elapsed_s = (datetime.now(timezone.utc) - started_at).total_seconds()
        log.info(
            "job_render_completed",
            job_id=job.id,
            report_id=str(report.id),
            elapsed_s=f"{elapsed_s:.1f}",
            worker=worker,
        )
    except Exception as exc:  # noqa: BLE001
        elapsed_s = (datetime.now(timezone.utc) - started_at).total_seconds()
        error = f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}"
        log.error(
            "job_render_failed",
            job_id=job.id,
            error_type=type(exc).__name__,
            error_message=str(exc),
            elapsed_s=f"{elapsed_s:.1f}",
            worker=worker,
        )
        async with AsyncSessionLocal() as session:
            marked = await report_job_service.mark_job_failed(
                session, job.id, error, expected_worker=worker
            )
        if not marked:
            log.warning("job_failure_mark_rejected_lease_lost", job_id=job.id, worker=worker)
        return

    # Phase: mark_completed (guarded). If the lease was lost mid-render the
    # render is wasted — the resulting Report row is an orphan — but the job
    # row is left for whoever now owns it, not clobbered by us.
    async with AsyncSessionLocal() as session:
        marked = await report_job_service.mark_job_completed(
            session, job.id, report.id, expected_worker=worker
        )
    if not marked:
        log.warning(
            "job_completion_rejected_lease_lost",
            job_id=job.id,
            report_id=str(report.id),
            worker=worker,
        )
        # The render is a dead-end — the job is owned by someone else or already
        # terminal, so this Report row is an orphan. Best-effort clean it up so
        # it doesn't show as a duplicate in the inspection's report list.
        try:
            async with AsyncSessionLocal() as session:
                await report_service.delete_report(session, report.id)
        except Exception as exc:  # noqa: BLE001 — never crash the loop on cleanup
            log.warning(
                "orphan_report_cleanup_failed",
                job_id=job.id,
                report_id=str(report.id),
                error=str(exc),
                worker=worker,
            )


async def _reclaim_loop() -> None:
    """Background task: sweep stuck jobs every ~60s. Runs in parallel
    with the main claim loop."""
    while not _shutdown.is_set():
        try:
            async with AsyncSessionLocal() as session:
                outcome = await report_job_service.reclaim_stuck_jobs(session)
            if outcome.reclaimed:
                log.warning("stuck_jobs_reclaimed", count=outcome.reclaimed)
            if outcome.failed:
                # Jobs that crashed the worker max_attempts times running —
                # surfaced at error level so a poison report is visible.
                log.error("stuck_jobs_failed_max_attempts", count=outcome.failed)
        except Exception as exc:  # noqa: BLE001
            log.error(
                "reclaim_loop_error",
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
        # Sleep in short slices so shutdown responds quickly.
        for _ in range(int(_RECLAIM_INTERVAL_S)):
            if _shutdown.is_set():
                return
            await asyncio.sleep(1)


async def _claim_loop() -> None:
    """Main worker loop: try to claim + process one job per iteration."""
    worker = _worker_id()
    log.info("worker_started", worker=worker)

    while not _shutdown.is_set():
        try:
            async with AsyncSessionLocal() as session:
                job = await report_job_service.claim_next_pending_job(
                    session, worker_id=worker
                )
        except Exception as exc:  # noqa: BLE001
            log.error(
                "claim_error",
                error_type=type(exc).__name__,
                error_message=str(exc),
                worker=worker,
            )
            await asyncio.sleep(_POLL_INTERVAL_S)
            continue

        if job is None:
            # Empty queue — idle poll.
            for _ in range(int(_POLL_INTERVAL_S)):
                if _shutdown.is_set():
                    return
                await asyncio.sleep(1)
            continue

        try:
            await _process_one_job(job)
        except Exception as exc:  # noqa: BLE001
            # _process_one_job already catches render errors + marks
            # failed; a raise here would be an infrastructure bug
            # (session, worker, etc.). Log + continue so the loop
            # doesn't die on one bad job.
            log.error(
                "process_loop_error",
                job_id=job.id,
                error_type=type(exc).__name__,
                error_message=str(exc),
                worker=worker,
            )

    log.info("worker_stopped", worker=worker)


async def _main() -> None:
    _install_signal_handlers()
    # Run claim + reclaim loops concurrently.
    await asyncio.gather(_claim_loop(), _reclaim_loop())


if __name__ == "__main__":
    asyncio.run(_main())
