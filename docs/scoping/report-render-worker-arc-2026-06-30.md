# Async report-render worker arc — 420MW-flight prep (2026-06-30 → 2026-07-02)

**Status:** PR α SHIPPED at #245 (2026-06-30 late evening). PR β SHIPPED
at #246 (2026-07-01 morning). Cleanup at #247. Arc COMPLETE. **2026-07-02:
pre-delivery checklist executed + one hardening fix — the 420MW report path
is now pilot-ready** (Standard tier applied, poison-pill retry cap shipped,
delivery packet written). See the 2026-07-02 section below.

**Source:** mid-session mention that the founder is flying a **420MW
utility-scale solar site** once weather clears (Move #4 pilot-network
free-first-flight — NOT paid but IPP-class trust + first real reference
deliverable). Stress test at `terranova/backend/scripts/stress_test_report_pipeline.py`
showed 5,000 synthetic defects (746 critical = one full PDF page + 2
images each) → **45 s render + 1.35 GB RSS peak** — well past Render
starter-tier's ~512 MB budget + the 60 s request-timeout budget.
Utility-scale flights would 500-error today.

## Why this exists

Two acute problems the 420MW flight would hit head-on:

1. **PDF render blocks the web request thread.** At 45 s+ we blow past
   Render's 60 s HTTP timeout AND ossify one worker slot per client.
   Concurrent requests during a render tank the API for everyone else
   on the org.
2. **Render memory OOMs the web service.** 1.35 GB RSS on starter tier
   (~512 MB) kills the container mid-render; the customer sees a 500;
   the founder is on the phone with the IPP scrambling.

Both are fixable without a rewrite: move heavy work off the request
path via a job queue, and cap the biggest template loop.

## PRs

### PR α — Postgres SKIP LOCKED queue + worker + top-50 cap (#245)

**LBDs resolved via AskUserQuestion before code**:

- **D1 queue technology**: Postgres SKIP LOCKED vs arq/Redis. Chose
  Postgres for solo-founder ops-burden reasons at v1 volume. Zero new
  infra vendors ($0/mo added vs $7-14/mo arq+Redis); polling latency
  ~5 s invisible against 30-60 s render times; migration path to arq
  is clean once queue depth / worker fan-out justify it.
- **D2 template cap bundled here** (not a separate PR): critical-
  findings loop capped at `[:50]` cuts render time + memory ~10× in
  the utility-scale case. Industry-standard exec-summary depth;
  complete list still appears in the Defect Inventory table below.
- **D3 backwards compatibility**: keep old sync `POST /reports`
  endpoint alive; PR β flips the frontend; a follow-up cleanup PR
  removes the old endpoint once no callers remain.

**What lands**: migration 0011 `report_jobs` table (with partial index
on `(created_at) WHERE status='pending'` for O(1) claim), `ReportJob`
model, `app/services/report_job_service.py` (enqueue / claim / mark_*
/ reclaim / get), 2 new endpoints (POST enqueue → 202, GET poll),
`scripts/report_worker.py` (async loop with SIGTERM + parallel
`_reclaim_loop`), template cap + preamble.

**Load-bearing concurrency test**: spawns 5 parallel async workers
against a queue of 3 jobs, asserts exactly 3 jobs claimed by 3
distinct workers (no double-processing under SKIP LOCKED). 12 new
tests total.

### PR β — Frontend polling UX + render.yaml worker service (2026-07-01)

**LBDs resolved via AskUserQuestion before code**:

- **D4 jobId lifecycle**: URL query param `?job=<id>` vs component
  state vs localStorage. Chose URL param so a mid-render F5 or tab-
  return resumes polling automatically. The 420MW render will be
  45-60 s; losing polling on an accidental refresh mid-founder-day
  would be a nasty surprise. TanStack query cache keys off the
  jobId so multiple `InspectionReportsCard` instances subscribed to
  the same URL param share one underlying HTTP poll.
- **D5 failure UX**: inline error card + Retry button (visible to
  operator) vs toast-only vs Sentry-only. Chose inline card — fits
  the fresh-hire UX bar; operator can debug without pinging the
  founder. NODE_ENV-gates the raw exception detail (dev shows first
  line of traceback; prod shows the customer-facing copy only).
- **D6 Render worker plan**: starter with a `# BUMP TO STANDARD`
  comment in `render.yaml`, vs standard from the start. Chose
  starter for now; recalibrated critical-path item is to bump both
  backend AND worker to standard as part of the pre-420MW-delivery
  Render checklist (single step, single time, single reason).
  Standard from the start would burn $25/mo if the 420MW slips or
  falls through — starter matches the same conscious-bump-before-
  pilot pattern the backend service already uses.
- **D7 progress copy**: single "Generating report… (~30 seconds)"
  vs state-specific ("Queued" → "Rendering" → "Finalizing"). Chose
  single — operator doesn't care about pending vs claimed vs
  rendering; leaks internal state; more LOC + test surface.

**What lands**:

- `useEnqueueReportJobMutation(inspectionId)` + `useReportJobStatusQuery(jobId)`
  in `use-reports.ts`. Refetch interval returns `false` on terminal
  states so polling stops cleanly.
- `InspectionReportsCard` reads/writes `?job=<id>` via Next.js
  `useSearchParams` + `router.replace`. Renders progress banner
  while status ∈ {pending, claimed, rendering}; failure banner + Retry
  button on failed. Terminal (completed) fires
  `qc.invalidateQueries` for the by-inspection reports list + clears
  the URL param.
- `render.yaml` gains a `terranova-report-worker` service of
  `type: worker`, `runtime: docker`, `dockerCommand: python scripts/report_worker.py`,
  sharing DATABASE_URL + S3 credentials + Sentry DSN with the backend.
- `useGenerateReportMutation` (old sync flow) removed — sole caller
  was `InspectionReportsCard`; follow-up cleanup PR removes the
  backend endpoint.

**Tests**: 2 new Playwright specs pinning happy path + failure/retry
paths under mocked polling. Full frontend suite: 90/90 pass.

## 2026-07-02 — delivery prep executed + report-path hardening

The day the arc's pre-delivery checklist actually got done, plus a
failure-mode review of the render path before the pilot depends on it.

### #248 — button label "Generating…" during async render (polish)

The last thread of PR β, left open mid-session. `InspectionReportsCard`
now shows "Generating…" while a render is in flight, falling back to
"Generate report" / "Regenerate" otherwise. 1-file, +5 LOC; all 5 shards
green; merged.

### #256 — Standard tier for backend + worker + DATABASE_URL landmine kill

Executes critical-path item 1 (below), in git rather than dashboard-only.
`render.yaml`: `terranova-backend` + `terranova-report-worker`
`starter → standard` (2 GB RAM — the stress-test 1.35 GB RSS peak OOM-kills
starter, and the worker is where the heavy render runs). **Also** converts
`DATABASE_URL` from `fromDatabase` to `sync: false` on both services: per the
2026-07-01 outage post-mortem, the managed-PG password was rotated
out-of-band and never propagated to Render's stored copy, so
`fromDatabase`/`connectionString` carries a STALE password. Prod works only
because both services carry a manual `DATABASE_URL` override; codifying
`sync: false` means a blueprint re-sync (which the tier bump itself could
trigger) can never clobber the working override and re-break prod like
July 1. **Applied**: founder flipped both plan dropdowns to Standard;
`/health` stayed green through the deploy (confirms the override survived).
Do NOT revert to `fromDatabase` until the password is rotated THROUGH Render.

### #257 — 420MW delivery packet (docs)

Executes critical-path items 2, 3, 4 as founder-review / attorney-handoff
drafts under `docs/pilot-420mw/`:

- `interim-engagement-letter-DRAFT.md` — narrow, free-flight-specific
  limitation of liability (§5 is the load-bearing cap clause), marked NOT
  LEGAL ADVICE with an attorney checklist. Interim by design; the full MSA
  arc is blocked on the Q1 attorney consult.
- `conversion-ask-script.md` — report-day paid-conversion script for the
  **$7,320/yr** ask, with value recap + objection playbook + guardrails.
- `delivery-day-runbook.md` — the spine: Phase 0 legal/weather prep →
  Phase 1 infra readiness (tier verify, DATABASE_URL sanity, `/health` +
  worker-log + end-to-end render smoke test) → flight → process/QC →
  delivery + ask → 90-day follow-up. Includes the warm-intro alternates
  tracker (item 4).

### #258 — poison-pill retry cap (hardening the render path)

Found in a pre-pilot failure-mode review of the PR α/β code. **The bug:**
`attempt_count` was incremented on every claim but never checked, and
`reclaim_stuck_jobs` unconditionally re-pended any job stuck past the 15-min
lease. Since the only retry path is a worker *crash* (a clean render
exception is caught and marked `failed` = terminal), a render that
deterministically crashes/OOM-kills the worker — a real risk at 420MW scale
even on the fresh 2 GB tier — would loop **forever**: claim → OOM → reclaim →
claim → …, each attempt burning the worker's whole RAM budget and starving
every other queued job.

**Fix:** `reclaim_stuck_jobs` now marks a stuck job `failed` (terminal,
operator-readable message) once `attempt_count >= _MAX_ATTEMPTS` (3) instead
of re-pending it. It returns a `ReclaimOutcome(reclaimed, failed)` NamedTuple;
the worker logs failed-at-max at error level so a poison report is visible.
Capping at 3 also bounds the **duplicate-report** risk (`generate_report`
makes a new Report row + S3 object every call) from unbounded to ≤3.
2 existing reclaim tests updated + 2 new (give-up-at-max, re-pend-below-max);
13/13 service + 38/38 report-slice green. (The zombie-worker resurrection gap
this fix noted is closed in #260 below.)

### #260 — lease-guard mark_* transitions (idempotency)

Closes the gap #258 flagged. `mark_job_started/completed/failed` updated the
row unconditionally, so a slow-but-not-dead worker whose job was already
reclaimed (re-pended or cap-failed, `claimed_by` cleared) or reprocessed by
another worker could, on finally finishing, **resurrect a cap-failed job to
`completed`** (undoing #258's guard) or **clobber the `report_id`** set by the
worker that actually re-processed it. Fix: the three `mark_*` take an optional
`expected_worker`; when passed, the update only applies to a row still
`claimed`/`rendering` AND still `claimed_by` that worker (shared
`_lease_guarded` helper). Because `reclaim_stuck_jobs` clears/reassigns
`claimed_by`, a zombie worker's write becomes a no-op. Each returns rowcount;
the worker threads its id through and acts on `0` (mark_started 0 → abort
before rendering; mark_completed 0 → log `job_completion_rejected_lease_lost`,
leave the row for its owner; mark_failed 0 → don't overwrite). `expected_worker
=None` preserves unconditional behavior for direct/test callers. 4 new tests;
24/24 service + endpoint green; operator shard passed first-try.

**Remaining low-severity residuals** (separate follow-ups; not worth expanding
either PR, tracked here):

- **Orphan Report row + S3 object** if a lease is lost mid-render —
  `generate_report` creates the Report row + uploads before completion and
  isn't transactional with the job's terminal write, so a wasted render leaves
  an orphan. Bounded to ≤3 by the #258 attempt cap; the job row itself now
  points at the correct (winning) report. A real fix is render/complete
  idempotency (e.g. dedup by `(inspection_id, job_id)` or a transactional
  outbox) — deferred; low volume at v1.
- **No server-side enqueue dedup** — a double-submit (double-click / retry
  race) creates two pending jobs → two renders. Mitigated client-side by the
  #248 disabled button; a server-side guard (return the existing non-terminal
  job for an inspection instead of enqueuing a second) is the clean fix.

### Incident cleanup + dependency posture

- Removed the untracked `scripts/wipe_schema.py` — an **ungated**
  `DROP SCHEMA public CASCADE` ad-hoc tool, redundant vs the flag-gated
  `scripts/recovery_wipe.py`. (The `recovery_wipe.py` loaded gun stays; its
  `ALEMBIC_RECOVERY_WIPE` flag is confirmed absent on both services.)
- **Dependabot: HOLD all 7 open PRs until post-pilot** — no prod-redeploy or
  CI-infra churn while prod is freshly stabilized and the flight is imminent.
  Post-pilot batch order: CI actions (#160 checkout, #150 upload-artifact) →
  low-risk pip (#153 qrcode, #151 pdfplumber, #155 anthropic) → #154 fastapi
  SOLO with smoke test (0.115→0.128, core framework) → #152 pyside6 SOLO
  watching the operator shard (Qt bump may perturb the Qt-drain flake).

## Load-bearing architectural patterns (reuse for any future async work)

Postgres SKIP LOCKED job queue is the go-to pattern for ANY future
async heavy work on this platform (bulk operations, batch inserts,
scheduled tasks). To add a new job type: add a `job_type` column,
dispatch in the worker, reuse `claim_next_pending_job` shape + the
partial-index-on-pending + stuck-job reclaim scaffolding.

## Recalibrated 420MW-delivery critical-path items

(Per stress-test findings + honest business assessment; not this
arc's scope but tracked as pre-delivery checklist. Status as of 2026-07-02.)

1. ✅ **DONE** — **Upgrade Render backend AND worker to Standard tier**
   ($25/mo each, 2 GB RAM). Shipped in `render.yaml` at #256 and applied in
   the dashboard; `/health` stayed green through the deploy.
2. ✅ **DRAFTED (#257)** — **Interim engagement letter** at
   `docs/pilot-420mw/interim-engagement-letter-DRAFT.md`. Still needs the
   attorney review (§5 cap) + placeholder fill before it can be sent.
3. ✅ **DRAFTED (#257)** — **Pre-scripted conversion ask** at
   `docs/pilot-420mw/conversion-ask-script.md` ($2,520/yr platform +
   $1,200/insp × 4 quarterly = **$7,320/yr recurring** at 250+MW tier).
4. ⏳ **Founder-owned** — **2-3 warm-intro alternates**; tracker table is in
   `docs/pilot-420mw/delivery-day-runbook.md`, still to be filled.

## Follow-ups (out of arc scope)

- ✅ **DONE (#247)** — **Removed old sync `POST /reports` endpoint**;
  migrated the `@limiter.limit(upload_limit)` rate limit to the async
  enqueue endpoint and dropped the route from `KNOWN_ISOLATION_COVERED`.
  Net -87 LOC.
- **Restore a connection pool with `pool_pre_ping`** — post-incident,
  `app/db/session.py` runs `NullPool` (new conn per request) as the
  config that reliably talked to Render PG during the 2026-07-01 outage.
  Now that the root cause is understood (host, not pool), a proper pool is
  worth revisiting — but **deliberately NOT before the pilot** (re-pooling
  the exact subsystem that caused a multi-hour outage days before the flight
  is bad risk/reward; NullPool is acceptable at pre-pilot volume).
- **PDF caching layer** — `pdf_s3_key` column on `report_jobs` is
  reserved but unused. Add if download volume warrants (unlikely at
  v1 volume).
- **Multiple worker replicas** — Render's `numInstances` on the
  worker service; not needed until queue depth grows. SKIP LOCKED
  makes this safe.
