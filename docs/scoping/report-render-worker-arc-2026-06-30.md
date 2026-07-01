# Async report-render worker arc — 420MW-flight prep (2026-06-30 → 2026-07-01)

**Status:** PR α SHIPPED at #245 (2026-06-30 late evening). PR β SHIPPED
at PR-forthcoming (2026-07-01 morning). Arc COMPLETE.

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

## Load-bearing architectural patterns (reuse for any future async work)

Postgres SKIP LOCKED job queue is the go-to pattern for ANY future
async heavy work on this platform (bulk operations, batch inserts,
scheduled tasks). To add a new job type: add a `job_type` column,
dispatch in the worker, reuse `claim_next_pending_job` shape + the
partial-index-on-pending + stuck-job reclaim scaffolding.

## Recalibrated 420MW-delivery critical-path items

(Per stress-test findings + honest business assessment; not this
arc's scope but tracked as pre-delivery checklist.)

1. **Upgrade Render backend AND worker to Standard tier** ($25/mo
   each, 2 GB RAM) before delivery for headroom.
2. **Interim engagement letter** — not full MSA — for free-flight-
   specific liability limitation ($200-400 attorney letter, faster
   than the MSA arc which blocks on Q1 attorney consult).
3. **Pre-scripted conversion ask** on report-delivery day
   ($2,520/yr platform + $1,200/insp × 4 quarterly = **$7,320/yr
   recurring** at 250+MW tier).
4. **2-3 warm-intro alternates** lined up in case weather slips.

## Follow-ups (out of arc scope)

- **Remove old sync `POST /reports` endpoint** once no callers
  remain (β merged; grep for `useGenerateReportMutation` returns
  zero hits). Small cleanup PR.
- **PDF caching layer** — `pdf_s3_key` column on `report_jobs` is
  reserved but unused. Add if download volume warrants (unlikely at
  v1 volume).
- **Multiple worker replicas** — Render's `numInstances` on the
  worker service; not needed until queue depth grows. SKIP LOCKED
  makes this safe.
