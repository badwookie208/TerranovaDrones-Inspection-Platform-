# 420MW Pilot — Delivery-Day Runbook

The end-to-end checklist for the complimentary 420MW utility-scale solar pilot
flight (Move #4 pilot-network free-first-flight). This is the **first real
reference deliverable** and the setup for the paid-conversion ask. Weather-gated
— run the pre-flight infra section as soon as a flight window firms up.

**Business gate (why this matters):** if this flight ships a great report **and**
converts to a multi-year LOI or a referred paid engagement within 90 days, the
business is validated. If not, that's the pivot signal. Treat the report quality
and the conversion ask as the two things that actually matter here.

Packet companions:
- [`interim-engagement-letter-DRAFT.md`](interim-engagement-letter-DRAFT.md) — liability cover for the free flight (attorney review first).
- [`conversion-ask-script.md`](conversion-ask-script.md) — the report-day paid-conversion script.

---

## Phase 0 — Before the flight window (do now / this week)

- [ ] **Attorney review of the interim engagement letter** (~$200–400). It must
      be signed by the customer **before** the flight. This is the long-pole item
      with an external dependency — start it first. See the letter's own checklist.
- [ ] **NERC CIP / BCSI check.** If the site is regulated, resolve data-handling
      with the customer + counsel **before** flying or ingesting. Hard gate.
- [ ] **Warm-intro alternates** — line up 2–3 backups in case weather slips or
      this site stalls (item d). Tracker below.
- [ ] **Insurance certificate** current and to hand (§7 of the letter).
- [ ] Confirm **FAA Part 107** currency + any site-specific airspace authorizations.

## Phase 1 — Infra readiness (when a flight window firms up)

The utility-scale render is heavy (stress test: **1.35 GB RSS, ~45 s** for 5K
defects). The async worker + Standard tier exist specifically so this doesn't
500 or OOM. Verify before you rely on it.

- [ ] **Merge + apply the Standard-tier bump** (PR: `feat(render): Standard tier…`).
      After merge, in the Render dashboard:
  - [ ] `terranova-backend` → Settings → Plan → **Standard** (2 GB RAM)
  - [ ] `terranova-report-worker` → Settings → Plan → **Standard** (2 GB RAM)
- [ ] **DATABASE_URL sanity (post-July-1 landmine).** Confirm **both** services
      still carry the **manual** `DATABASE_URL` override — internal host
      `dpg-d8urtf6rnols73fkqre0-a` (no `.oregon-postgres.render.com`) + db
      `terranova_jroz` + **live** password. Do **not** let it revert to
      `fromDatabase` (stale password → auth failure). See
      `docs/operator/runbooks/secrets-rotation.md` and the outage post-mortem.
- [ ] **Backend health:** `GET https://api.terranovadronesplatform.com/health` → **200**.
- [ ] **Worker health:** Render logs for `terranova-report-worker` show a clean
      claim/reclaim loop — **no** `password authentication failed`, no crash-loop.
- [ ] **Sentry on + asyncpg integration disabled** (both services). Sentry green
      confirms `disabled_integrations=[AsyncPGIntegration()]` is holding.
- [ ] **End-to-end render smoke test** against prod (or a staging inspection):
      enqueue a report job, watch the frontend poll `pending → rendering →
      completed`, confirm the PDF downloads and the top-50 critical-defect cap
      renders cleanly. This is the exact path the customer's report takes.
- [ ] **`ALEMBIC_RECOVERY_WIPE` confirmed absent / "0"** on both services
      (loaded-gun preDeployCommand — must never fire against real data).

## Phase 2 — Flight day

- [ ] Signed interim engagement letter in hand **before** wheels-up.
- [ ] Pre-flight conditions per `docs/operator/field-reference.md` (IEC §6.2:
      irradiance ≥ 600 W/m², clear sky, low wind, panels at operating temp).
- [ ] Aircraft calibration profile selected in the operator GUI (Aircraft screen
      → emissivity / sensor cal / NUC current). Fresh NUC before the radiometric run.
- [ ] Fly the array; capture radiometric + visual.
- [ ] Field notes on anything the crew flags on the ground.

## Phase 3 — Process + report

- [ ] Ingest the SD card (operator GUI → intake, or `tnv ingest`).
- [ ] Run the solar radiometric pipeline; validate the gate passes (no "Terra
      silent failure" — see field-reference.md).
- [ ] Review anomalies; classify per IEC TS 62446-3 / IEA PVPS T13. Sanity-check
      the critical findings by eye — this report is a reference deliverable.
- [ ] Generate the report (async worker path). Confirm the top-50 critical cap
      reads well and the Defect Inventory carries the full list.
- [ ] **Founder QC pass** on the rendered PDF before it leaves the building.

## Phase 4 — Delivery + the ask

- [ ] Deliver the report **in person** if at all possible.
- [ ] Run the [conversion-ask script](conversion-ask-script.md). Target: **$7,320/yr**.
- [ ] Generate the real quote on the tablet: `/admin/quotes/new` → solar → hand
      over the PDF.
- [ ] **Leave with a dated next step** (signed MSA / scheduled Q3 flight / named
      decision-maker + date). Log the outcome same-day.

## Phase 5 — Follow-up (90-day conversion window)

- [ ] Thank-you + report recap within 24h.
- [ ] MSA into signature if they're warm (the real MSA, successor to the interim
      letter — `docs/scoping/msa-template-arc-2026-06-30.md`).
- [ ] Track against the 90-day validation gate. Ask the customer for a referral
      into their network regardless of their own timeline.

---

## Warm-intro alternates tracker (item d)

Keep 2–3 live so a weather slip or a stall here doesn't stall the whole pilot goal.

| # | Company / site | ~MW | Intro via | Status | Next touch |
|---|---|---|---|---|---|
| 1 | [name] | [MW] | [contact] | [reached out / warm / scheduled] | [date] |
| 2 | | | | | |
| 3 | | | | | |

## Quick reference

| Thing | Value |
|---|---|
| Backend health | `https://api.terranovadronesplatform.com/health` → 200 |
| Frontend | `https://app.terranovadronesplatform.com` |
| DB (internal host) | `dpg-d8urtf6rnols73fkqre0-a` · db `terranova_jroz` |
| Target recurring ask | **$7,320 / yr** ($2,520 platform + $1,200 × 4 insp) |
| Render tier (backend + worker) | **Standard**, 2 GB RAM |
| Stress-test peak | 1.35 GB RSS / ~45 s @ 5K defects |
| Deploy runbook | `docs/operator/runbooks/render-deploy.md` |
| Secrets/rotation | `docs/operator/runbooks/secrets-rotation.md` |
| Incident post-mortem | project-state memo, 2026-07-01 |
