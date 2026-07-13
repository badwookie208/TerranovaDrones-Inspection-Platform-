# First real-data validation — staged, block-first plan

**Status:** ACTIVE plan. **Date:** 2026-07-13. **Motivating case:** access to a
**~420 MW** utility solar site. **Owner action** (field ops + Terra processing);
this doc is the playbook + platform-side checklist.

## Framing — this is a platform stress-test, not just a solar inspection

The platform is **pre-first-paying-customer** and has **never run on real prod
data at scale**. So the first real flight validates two things at once:

1. **Correctness** — does the end-to-end pipeline produce a correct, defensible
   deliverable on real imagery + real Terra output?
2. **Scale** — does it hold up at utility volume (big orthos, tens of GB of S3,
   ~10k–30k anomalies, report render, DB writes, dashboard aggregation)?

**Do NOT fly all 420 MW for round 1.** A 420 MW site is ~900k–1M modules,
~2,500–3,400 acres, and a multi-day field operation; the ortho(s) are tens of GB
and the anomaly count (~9k–28k at 1–3%) **exceeds the current report-pipeline
stress-test ceiling of 10,000** (`scripts/stress_test_report_pipeline.py`). Carve
a representative block first, prove correctness cheaply, then scale up.

## The staging ladder

| Round | Scope | ~Modules | ~Anomalies¹ | Primary goal |
|---|---|---|---|---|
| **R1** | one inverter block / section, **~10–25 MW** | ~22k–55k | ~250–1,600 | **Correctness** end-to-end; surface pipeline bugs cheaply |
| **R2** | a larger section, **~50–100 MW** | ~110k–220k | ~1,300–6,600 | **Scale** — find the memory/timeout/perf limits |
| **R3** | full site, **~420 MW** | ~900k–1M | ~9k–28k | Full-site run once R1+R2 hold |

¹ At a typical 1–3% thermal-anomaly rate; a commissioning-fresh site will be at
the low end, an older O&M site higher.

**Even within a single field campaign, process R1's data through the platform
before flying the rest** — a pipeline bug then costs one block of rework, not
420 MW of it.

## The pipeline each round exercises (real components)

```
fly block ─► tnv ingest <folder>        # field EXIF/GPS audit of raw DJI frames
          ─► DJI Terra (external)        # radiometric ortho + defects.csv
          ─► run_ingestion(folder, …)    # app/ingestion/pipeline.py:
                                         #   scan_terra_folder → upload thermal/rgb
                                         #   orthos to S3 → parse_defects →
                                         #   classify (IEC TS 62446-3) → severity →
                                         #   production-loss → DB
          ─► deliverables                # report + punch list + dashboard KPIs
          ─► customer portal walk        # documents / notifications / quotes / invoices
```

Operators trigger ingestion via the GUI **New Inspection → Process** panel; the
underlying entry point is `run_ingestion`. For a commissioning-acceptance flight,
pass the post-commissioning inspection type (Move #5 Phase 1; `--commissioning`
on the operator ingest wrapper).

### High-value optional step — the shadow harness on REAL data

This is the payoff that's been gated on customer flights. On R1 (and every
round), run the in-house detector alongside Terra and record the comparison:

```
tnv detect <site_dir>                    # in-house HotspotUNet → raw_anomalies.json
tnv shadow <site_dir> --terra <folder>   # writes analysis/shadow_comparison.json
```

Nothing customer-facing (the publishability gate keeps non-`prod` detections out
of deliverables). It's the first real in-house-vs-Terra agreement metric — the
**volume half** of the train-detectors Phase 1 gate. (The **diversity half** still
needs multiple *different* sites — see that arc's memo.)

## Pre-flight checks — do these BEFORE the real flight

- [ ] **Report pipeline at the expected scale.** Run the stress test at R1's,
      then R2's, then R3's anomaly estimate — critically **above the 10,000
      default** for the full site:
      `python scripts/stress_test_report_pipeline.py --scales 1000,5000,10000,30000`
      Watch the reported RSS peak; if it OOMs/timeouts at 30k, the full-site
      report render needs a fix (chunking / streaming) **before** R3.
- [ ] **S3 headroom** — thermal + rgb orthos for a 420 MW site are tens of GB;
      confirm the bucket + the report-worker's `fromService` S3 vars are live
      (the #354 fix needs the one-time Render blueprint re-sync).
- [ ] **Terra capacity** — can Terra process the block's ortho in one job, or
      must it be tiled per block? Plan the flight/processing in block-sized
      chunks either way (matches how the site is built + the staging ladder).
- [ ] **Dedicated test tenant/org** — run R1/R2 under an isolated org so nothing
      lands in a real customer's portal; multi-tenant isolation
      (`accessible_org_ids` / `visible_site_ids`) is the guardrail.

## Where the pipeline will strain (watch these as you scale up)

| Surface | Risk at scale | Canary / mitigation |
|---|---|---|
| Report render | OOM / timeout at ~10k+ defects | Stress test above; the worker exists for this — verify it's used, not the sync path |
| Ortho upload | tens of GB to S3, slow / partial | Watch `run_ingestion` upload logs; retry/resume |
| DB write volume | ~10k–28k defect rows + thumbnails | Batch inserts; watch write latency |
| Thumbnail generation | per-anomaly crop × tens of thousands | Time-box; consider deferring/streaming |
| Dashboard aggregation | portfolio/acceptance KPIs over a huge site | Watch query time on `/dashboard` + the acceptance KPI |
| Punch-list synthesis | very large synthesized list | Verify pagination + PDF render survive |
| Customer portal lists | documents/notifications/invoices at volume | The just-shipped pagination (#383) + filters help; verify |

## Success criteria

- **R1** — pipeline completes end-to-end; the deliverable (report + punch list)
  is correct and defensible against the raw imagery; the publishability gate
  routes correctly (real Terra defects → `deliverable/`; any non-`prod` in-house
  run → `deliverable_unpublishable/`); the **customer portal shows the real data**
  (documents, notifications, quotes/invoices) — this closes the standing
  "never browser-walked on real prod data" gap; a `shadow_comparison.json` exists.
- **R2** — no OOM/timeout at section scale; report render, ortho upload, and
  dashboard aggregation all complete within acceptable time/memory.
- **R3** — full site holds; a real full-site shadow comparison is captured.

## Rollback / safety

- Isolated test org for R1/R2 (promote to the real customer org only once
  correctness is proven).
- The publishability gate + non-`prod` detector stages keep in-house ML out of
  any customer deliverable regardless.
- Process block-by-block; never let one bug cost the whole site.

## Open questions (resolve before R1)

1. **Site sectioning** — inverter-block MW size sets the ideal R1 carve.
2. **Real engagement vs test access** — optimize for a customer deliverable, or
   for platform validation? (Changes the tenant + the acceptance-report posture.)
3. **Who flies** — single M3T crew vs drone-in-a-box vs fixed-wing thermal; sets
   the per-block flight time + how the staging maps to field days.
4. **Terra throughput** — one job per block, or a single site-wide ortho?

## Cross-references

- `docs/scoping/train-detectors-arc-2026-07-13.md` — the shadow harness + the
  Phase 1 prod gate this real data unblocks (volume half).
- `scripts/stress_test_report_pipeline.py` — the utility-scale report-render check.
- `app/ingestion/pipeline.py` (`run_ingestion` / `scan_terra_folder` /
  `parse_defects`), `tnv/classify.py` (IEC TS 62446-3), `tnv/shadow_runner.py`
  (`tnv shadow`).
- `docs/operator/daily-workflow.md` — the per-flight operator flow this scales up.
