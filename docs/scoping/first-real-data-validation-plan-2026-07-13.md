# First real-data validation — staged, block-first plan

**Status:** ACTIVE plan. **Date:** 2026-07-13. **Updated 2026-07-14** with the
authoritative engineering site plan (owner supplied the Ørsted/Blattner overall
site plan PDF + field-map photos). **Motivating case:** access to the **420 MW-AC
/ 520 MW-DC "2W Permian Solar Project"** — Ørsted (owner) · Blattner Energy (EPC)
· Ulteig (engineer), **Andrews County, TX** (site straddles the Andrews/Ector line;
Andrews is the title-block county). **Owner action** (field ops + Terra
processing); this doc is the playbook + platform-side checklist.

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

## Authoritative site facts (from the Ørsted/Blattner overall site plan, 2026-07-14)

The engineering site plan PROJECT INFORMATION table pins every figure the ladder
was estimating. **These numbers are internally consistent** (46,618 strings ÷ 135
inverters = 345 strings/block × 28 modules/string = 9,676 modules/block ✓):

- **420 MW-AC / 520.05 MW-DC**, DC/AC ratio 1.238.
- **135 inverter blocks** = the field map's numbered blocks **001–135** (each block
  carries one inverter marker → clean 1:1). Inverters: 135 × GE LV5+ 3266 kVA.
- **1,306,304 modules total** (mixed: JA 390 W 225,652 + JA 395 W 334,208 +
  Jinko 400 W 376,984 + Jinko 405 W 369,460), 46,618 strings × 28 modules.
- **Single-axis trackers.** Azimuth JA 180° / Jinko 166°; GCR 0.32 (JA) / 0.38
  (Jinko). Two module vendors in distinct sections ("Jinko Cutover" / "Jinko Fence
  Rd" on the map) → a fully representative validation eventually samples both.

**Per inverter block (the R1 unit):** **~3.11 MW-AC · ~3.85 MW-DC · ~9,676 modules
(~345 strings) · ~97–290 anomalies** at 1–3%.

## The staging ladder (pinned to the authoritative numbers)

| Round | Scope | ~Modules | ~Anomalies¹ | Primary goal |
|---|---|---|---|---|
| **R1** | **1 inverter block** (~3.1 MW-AC) | ~9,700 | ~100–290 | **Correctness** end-to-end; surface pipeline bugs cheaply |
| **R2** | ~16–32 blocks, **~50–100 MW-AC** | ~155k–310k | ~1,500–9,300 | **Scale** — find the memory/timeout/perf limits |
| **R3** | full site, **135 blocks / 420 MW-AC** | **1,306,304** | **~13k–39k** | Full-site run once R1+R2 hold |

¹ At a typical 1–3% thermal-anomaly rate; a commissioning-fresh site will be at
the low end, an older O&M site higher.

⚠️ **R3 anomaly ceiling revised UP.** The full site is **1.31M modules → ~13k–39k
anomalies**, above the plan's original 9k–28k estimate (which assumed 900k–1M
modules). **Run the stress test to `--scales …,40000` before R3**, not 30000 (see
Pre-flight). The 30k run already showed render time + RSS flat vs N, so 40k is
expected to hold — but confirm it.

**Even within a single field campaign, process R1's data through the platform
before flying the rest** — a pipeline bug then costs one 3-MW block of rework, not
420 MW of it. Because a block is only ~3 MW, R1 is *cheaper* than first assumed:
a single block, a few hundred anomalies, minutes of Terra + pipeline time.

## Site: 2W Permian Solar, Andrews County TX (~420 MW) — from the site plan + field map

Center ≈ **32.1052, -102.5574** (West Texas; northern boundary is **SW 8000 Rd**;
site straddles the Andrews/Ector county line). Blocks are on a lettered street grid
(East/West/Central 1st–11th St, Makers Mark Way, JA Ring Rd, Jack Daniels Way). From
the authoritative site plan + the field-map photos:

- **Blocked layout — confirms block-first.** The array is built as discrete
  road-bounded sections: a large contiguous field to the **NE/E** (subdivided
  into sub-blocks, extending off-frame) and a separate **SW cluster** of blocks.
  Each road/gap boundary is a natural R1/R2 carve line.
- **Single-axis trackers (long continuous rows).** Trackers move, so **flight
  timing vs. sun angle** affects the hotspot ΔT signal — schedule thermal lines
  inside the IEC-compliant irradiance/time window, not "whenever."
- **Active oil & gas woven through the site.** The scattered pads / tank
  batteries / spur roads are live Permian O&G — the solar was built *around*
  existing wells, so blocks are **irregular with undeveloped interior gaps**.
  Flight-ops consequences to plan for:
  - **Keep-out features (authoritative — from the site-plan legend):** *Oil Pad
    Sites (DO NOT DISTURB)*, *Active Well Roads* (blue on the plan), and the
    pipeline ROWs crossing the site — **DCP, Centurion, Enterprise, Plains** — plus
    *Nonparticipating (do not disturb)* parcels. These are the NOTAM / keep-out
    radii and the no-overfly-descend zones; the pads sit in the array's interior
    gaps. "Oil Access 1/2 Rd" are the shared lease roads.
  - **Irregular carves** — size R1 to a *road-bounded block*, not a nominal
    rectangle.
  - **Shared access** — lease roads carry O&G traffic; coordinate ground access.

**Recommended R1 carve — the detached southern cluster.** The field map shows a
**fully detached, self-fenced rectangle at the south** (blocks **116–123**, ~8
inverter blocks ≈ 25 MW-AC), bounded by East 4th/5th/6th St and SW-1501 Rd and
physically separated from the main field — the single most discrete, road-bounded
group with the fewest interior O&G pads. **Fly ONE block inside it for R1** (e.g.
its SW-corner block ~3.1 MW-AC, ~9.7k modules, ~100–290 anomalies), process it,
review the deliverable, then expand to the rest of 116–123 as an R2 section. Owner
picks the exact block on ground-access grounds; the platform side is
block-agnostic.

**Per-block MW — RESOLVED (2026-07-14).** The site plan gives 135 inverter blocks
= the numbered blocks 001–135 → ~3.11 MW-AC / ~3.85 MW-DC / ~9,676 modules each
(see Authoritative site facts above). No polygon measurement needed.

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

- [x] **Report pipeline at the expected scale — VERIFIED (code) 2026-07-13.**
      Ran `python scripts/stress_test_report_pipeline.py --scales 1000,5000,10000,30000`
      (real WeasyPrint + Postgres) after the #389 cap landed. Result holds flat:
      **30k defects → 6.4 s render, +121 MB RSS, 0.3 MB PDF, 50 critical rendered**
      (vs the pre-fix prediction of 1.35 GB RSS at just 5k). RSS + render time do
      not grow with N. ⚠️ Now that the authoritative module count is known (1.31M
      → **~13k–39k anomalies at R3**, above the earlier 9k–28k estimate), **re-run
      to `--scales …,40000`** and on the real R3 dataset / on prod before the
      full-site run — the local harness didn't decode images (a Windows `file://`
      quirk), so image-decode memory wasn't exercised (bounded by the 50-image cap
      regardless).
- [ ] **S3 headroom** — thermal + rgb orthos for a 420 MW site are tens of GB;
      confirm the bucket + the report-worker's `fromService` S3 vars are live
      (the #354 fix needs the one-time Render blueprint re-sync).
- [ ] **Terra capacity** — can Terra process the block's ortho in one job, or
      must it be tiled per block? Plan the flight/processing in block-sized
      chunks either way (matches how the site is built + the staging ladder).
- [ ] **Dedicated test tenant/org** — run R1/R2 under an isolated org so nothing
      lands in a real customer's portal; multi-tenant isolation
      (`accessible_org_ids` / `visible_site_ids`) is the guardrail.

## Where the pipeline strains — AUDITED 2026-07-13 (performance-reviewer)

A code-level audit of the ingestion → deliverable path found five real scale
bottlenecks; **all five are now fixed** (shipped before any flight — the three
HIGH ones were the flight-blockers, the two MEDIUM/LOW followed):

| Surface | Finding | Status |
|---|---|---|
| **Report render** | Loaded *every* defect into one WeasyPrint doc + inlined an image per critical defect → worker OOM at ~30k → job fails after retries → **customer report never arrives** | ✅ **FIXED #389** — cap imagery to top-50 critical + inventory to 1000 rows; aggregates still cover all defects; punch-list CSV stays exhaustive |
| **Punch-list PDF** | Rendered synchronously on the HTTP request over all defects → gateway timeout + OOM | ✅ **FIXED #390** — hard-cap → 413 pointing at the scale-safe CSV export |
| **Ingestion match** | `match_defect_to_asset` per defect (2 PostGIS queries) → ~56k sequential round-trips | ✅ **FIXED #391** — batched via `unnest` CTE, one query per 1000 points |
| **Dashboard acceptance** | N+1 (2·N queries) over commissioning inspections on the hot portfolio request | ✅ **FIXED #393** — one grouped query + grade in Python |
| **Documents hub** | Unbounded aggregation + Python sort, no pagination | ✅ **FIXED #394** — cap each source + merged result at the most-recent 500 (keeps client-side search) |

**Confirmed safe at scale (no action):** defect-list pagination, `_batch_asset_paths`
(one CTE, not N+1), notifications feed, the portfolio SQL aggregates, and the
report *queue* mechanism (SKIP-LOCKED).

Still watch operationally (not code-fixable here): **ortho upload** (tens of GB
to S3 — watch `run_ingestion` logs) and **thumbnail generation** if enabled at
volume. And run the stress test above at **40k** before R3 (1.31M modules → up to
~39k anomalies; see the ladder note).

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

1. ~~**Per-block MW**~~ — ✅ **RESOLVED 2026-07-14** from the site plan: 135
   inverter blocks (001–135), ~3.11 MW-AC / ~9,676 modules each. R1 = 1 block.
2. **Real engagement vs test access** — optimize for a customer deliverable, or
   for platform validation? (Changes the tenant + the acceptance-report posture.)
3. **Who flies** — single M3T crew vs drone-in-a-box vs fixed-wing thermal; sets
   the per-block flight time + how the staging maps to field days.
4. **Terra throughput** — one job per block, or a single site-wide ortho?
5. **O&G overflight** — keep-out features now enumerated from the site-plan legend
   (oil pad sites, active well roads, DCP/Centurion/Enterprise/Plains pipeline ROWs,
   nonparticipating parcels; see the Site section). Still owner-side: the actual
   **keep-out radii / NOTAMs / lease-road access approvals** for the R1 block.

## Cross-references

- `docs/scoping/train-detectors-arc-2026-07-13.md` — the shadow harness + the
  Phase 1 prod gate this real data unblocks (volume half).
- `scripts/stress_test_report_pipeline.py` — the utility-scale report-render check.
- `app/ingestion/pipeline.py` (`run_ingestion` / `scan_terra_folder` /
  `parse_defects`), `tnv/classify.py` (IEC TS 62446-3), `tnv/shadow_runner.py`
  (`tnv shadow`).
- `docs/operator/daily-workflow.md` — the per-flight operator flow this scales up.
