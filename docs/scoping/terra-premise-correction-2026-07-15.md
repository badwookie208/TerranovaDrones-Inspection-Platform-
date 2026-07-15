# Correction — DJI Terra is not (and cannot be) our defect-detection source

**Status:** **FINDING — accepted 2026-07-15.** No code changed by this memo; it
records a false premise that several shipped surfaces were built on, so the next
session doesn't rebuild on it. **Date:** 2026-07-15. **Domain:** solar detection
sourcing (`app/ingestion/terra_parser.py`, `tnv/terra_ingest.py`, `tnv/shadow.py`).

## The premise (wrong)

Multiple memos, and the arc framing in
`docs/scoping/train-detectors-arc-2026-07-13.md`, assert some form of:

> Today production defects come from **DJI Terra** (commercial, a competitor to
> Raptor Maps); in-house ML (`ml/inference/*`) is trained but NOT wired into
> production.

Everything downstream followed from that: the backend ingests a Terra folder
keyed on a `defects.csv`; `tnv/terra_ingest.py` (#379) ports that parser so the
operator package can read Terra "exactly as the backend ingests it"; and
`tnv/shadow.py` (#378) + `tnv shadow` (#380) score the in-house detector against
**Terra as the reference oracle**, naming every agreement metric `*_vs_terra`.

## What's actually true

**DJI Terra has no solar/PV thermal inspection capability, in any version.**
Four independent lines of evidence, gathered 2026-07-15:

1. **DJI's own version/function matrix** (support.dji.com, article 01700004862)
   enumerates all four tiers. Agriculture, Pro, Electricity, Cluster. The
   Electricity tier — the one assumed to cover solar — adds "Electricity
   Application" and "Detailed Inspection", which are *power-transmission*
   features (lines, poles, towers, LiDAR). No PV thermal inspection, no
   radiometric thermal orthomosaic, no defect export is listed for any tier.
2. **The installed DJI Terra 5.2.8 does not contain the feature.** In the 174 MB
   `AppFiles/app.asar`: `photovoltaic` occurs **0** times. `solar` occurs 265
   times and every occurrence is noise — `solaris` (an FFI header path),
   `czm_solarRadius` (a Cesium shader constant for the Sun's radius), and a
   generic TLD list. The 8 `radiometric` hits are all "Radiometric Correction",
   which is **multispectral** reflectance calibration (agriculture), not thermal.
   The 11 `hotspot` hits are a JavaScript comment about a performance hotspot.
3. **A real run produces exactly what the matrix predicts.** The 2026-07-14
   Permian flight was processed through Terra's 2D-reconstruction workflow
   (`G:\TERRANOVA PROJECTS\testthermal`). Output: `map/result.tif`, 10795×4033,
   **4-band uint8 RGBA** — the Iron palette rendered as colour (band means
   180/83/60). No float32 band. No `defects.csv`. No radiometric export anywhere
   in the project tree.
4. **The repo already said so.** `terranova/backend/tests/fixtures/terra_sample/
   README.md` opens: *"Synthetic Terra output fixture"*, and describes the CSV as
   mimicking *"a plausible DJI Terra defect export"*. The two `.tif` files are
   placeholders. **The Terra ingest path was built against an imagined format and
   never once checked against a real export.** Phase 0 shipped CI-green because
   every test mocked or synthesized the Terra side, so nothing forced contact
   with reality.

Confidence: not a proof that no Terra build anywhere emits a defect CSV, but the
burden of proof has flipped. The cheap confirmation — re-running Terra in a mode
that doesn't exist — costs an afternoon.

## What this invalidates

- **`tnv/shadow.py` + `tnv shadow` (#378, #380) have no oracle.** The
  `*_vs_terra` precision/recall/F1 design compares in-house detections against a
  reference that cannot be produced. The harness runs — it was dress-rehearsed
  green on *synthetic co-located Terra data* on 2026-07-14, which is precisely
  the problem: synthetic data can't fail this way.
- **The Terra ingest path** (`app/ingestion/terra_parser.py`, `tnv/terra_ingest.py`,
  `terranova-ingest --folder`) has no real producer for its input.
- **The train-detectors arc's "PAUSED — gated on validating against Terra"
  framing.** There is nothing to validate against. The volume-gated half of the
  arc was waiting on a gate that doesn't exist.

## What this does NOT invalidate

Scope the damage honestly:

- **The raw flight data is genuinely radiometric.** The `_T.JPG` R-JPEGs carry
  real per-pixel temperature; 22.46–53.59 °C was extracted from
  `DJI_20260714124708_0001_T.JPG` on 2026-07-15 via `dirp_measure_ex`. Only
  Terra's *reconstruction* discarded the radiometry.
- **The `validated_ortho` path is not dead — but its source is not Terra.**
  Pix4D genuinely does radiometric thermal ortho processing. If we want a
  georeferenced radiometric ortho, that's the tool to evaluate. Any memo phrasing
  of "Terra/Pix4D radiometrics baked in" should drop the Terra half.
- **The parser is format-generic.** Column aliases + type mapping would likely
  survive being re-pointed at a real third-party export. It's misnamed, not
  necessarily wrong.

## Decisions (owner, 2026-07-15)

1. **In-house ML is the detection source — it always was the plan.** Terra was an
   unverified assumption, not a shipped dependency. The in-house HotspotUNet is
   not a someday-replacement for Terra; **it is the only detector we have.**
2. **Leave the Terra-premised code in place for now.** Correct the docs and the
   memories first so nothing else gets built on the phantom. The code's fate
   (delete vs. re-point as a generic third-party defect-CSV importer) is decided
   once a real source is actually chosen — and it may be that no third-party
   source is ever needed.

## Consequences

- **The train-detectors arc un-pauses, as critical path, not as an investment
  arc.** Its Phase 0 postscript's "gated on real customer flight volume" still
  holds for honest `-prod` promotion metrics, but the Terra-oracle gate is void.
- **PR ε' is the critical path.** `dirp_measure_ex` → real °C per frame →
  `[detect] source_type = "rjpeg_frame"` → HotspotUNet is now the *entire*
  detection chain, and the only one that works with the hardware and licences in
  hand. The `libdirp` blocker is also gone — see that PR.
- **The R1 runbook's Terra steps are void** (`docs/scoping/
  r1-permian-validation-runbook-2026-07-14.md`, §2–§4). Updated in the same
  change as this memo.
- **Standing lesson.** Phase 0's tests were all green against a fixture the repo
  itself labelled synthetic. Green CI over invented fixtures proves the code
  parses what we imagined, not what exists. **Before building an ingest path for
  a third-party format, obtain one real export first** — or mark the path
  explicitly unvalidated so the next reader doesn't mistake green for true.
