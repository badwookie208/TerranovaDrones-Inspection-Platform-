# Outage sizing + report fidelity — what a rendered report knows that CI doesn't

**Status:** ✅ **FINDINGS + shipped changes.** **Date:** 2026-08-05 (evening).
Follows [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md) and [`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md).
Shipped as **#542, #543, #544, #545, #546** (+ #547 wording).

## The one thing to take from this memo

**Four customer-facing defects shipped or nearly shipped tonight, every one of them
CI-green, and every one found by rendering a report or a sheet and READING it.**

| defect | what it did | found by |
|---|---|---|
| `f"P{i+1}"` action labels | a P0 (safety/fire) outage printed as **"P1"**; a 4th class produced **"P4"**, not a tier | reading a report |
| monitor tier in `anomaly_count` | headline "370 anomalies" where 289 were not-a-work-order; would have inflated **every site's first YoY delta** | reading a report |
| `affected_module_count_max` dropped in `raw_anomalies.json` | the loss bracket **silently never reached the report** — 0 of 340 anomalies got a range | rendering a report |
| display anchored per-frame | a 70-module outage rendered **flat grey** under a header saying +6.4 K | reading a sheet |

None of these fail a test, because each leaves a *plausible* number in place. The
tell is always the same: **a figure on the page contradicts a figure beside it.**

## Site topology — one inverter is one block

Owner, 2026-08-05: **each inverter produces 3.14 MW at this site.** Reconciled against
the site plan's own totals:

| | modules per block |
|---|---|
| 3.14 MW read as **AC** → 3.89 MW-DC ÷ 400 W | **9,719** |
| 3.14 MW read as DC | 7,850 |
| site plan (1,306,304 ÷ 135 blocks) | **9,676** |

⇒ **3.14 MW is the AC rating and one inverter = one block ≈ 9,700 modules** — two
independent sources agreeing to **0.4%**, with the DC reading 19% off and therefore
ruled out. This gives every outage a denominator that means something operationally:
the marked dead LBD is **~10% of an inverter**.

## Sizing an outage: two numbers, and the truth is between them

`n_distinct_modules` is the largest count in any ONE frame — exact for a fault that
fits, a **floor** for anything bigger, because a frame covers 21 × 17 m.

Validated against the only two faults whose true count is independently known (the
operator marked both from the ground before any analysis):

| marked fault | footprint | floor | **truth** | area estimate |
|---|---|---|---|---|
| region 2 (dead LBD) | 92 × 45 m | 62 | **~990** | 1,602 |
| region 1 (dead LBD) | 88 × 32 m | 67 | **~632** | 1,079 |

**The truth lies between the two on both, independently.** The floor understates an
LBD 10–16×; the area estimate overstates ~1.6× (its bounding box contains healthy
gaps). Shipped as a bracket (#545) and, for faults bigger than a frame, as a **price
range** (#546): `$1,311–$9,052/yr` instead of a confident `$1,311`.

⚠️ Faults that fit inside a frame keep a single exact number. A range there would
manufacture uncertainty that was measured away.
⚠️ `production_loss`'s low end is unchanged, so the CMMS payload, dashboard rollup
and YoY delta read exactly what they always read.

## ⛔ A premise I built on and had to retract

I diagnosed that a multi-row LBD **must** fragment across anomalies, since
`DEFAULT_LINK_M` is 3 m and rows sit ~6 m apart, and built a second-level grouping
pass on that basis. **Measured on the real flight it is false**: each dead LBD is
already ONE anomaly spanning 45 m and 32 m across rows — 1–3 m GPS scatter and ~3.7 m
module-edge gaps let single-linkage chain across. Grouping changed nothing for the
case it was built for, so it was **stripped rather than shipped**, on the same
standard that kept the phase-alignment work out.

I had also told the owner outages 2 and 3 were both fragments of region 2. They are
**one LBD each** — outage 3 on region 2 (7 m), outage 2 on region 1 (14 m) — which is
exactly what the recon reported.

📌 Both errors came from reasoning about geometry instead of measuring it. The
footprints were one query away the whole time.

## Seeing a fault too big for a frame (#544)

`scripts/render_uniform_cluster_sheets.py` renders, per outage, the frames that saw
it **in capture order** with that outage's modules outlined. Block 072 → 11 sheets;
outage 1 climbs 6 → 17 → 32 → 42 → 52 → **70** modules as the aircraft flies onto it.

🔴 **The display took three attempts and the second is the instructive one.** A
whole-frame stretch spent the greyscale on 15–25 K hotter ground. Anchoring on the
frame's OWN panel median then failed on exactly the frames that matter — the outage
fills the panel area, drags that median up to meet itself, and **cancels**. That is
the failure `uniform_anomaly` is built to avoid (*any fault larger than your
normalisation window is invisible to that normalisation*), reproduced in the display
layer. Shipped version uses the detector's own `rolling_baseline` (±20 frames).

## The site map: a real GeoPDF, useless for counting

`Avenza 2W Permian Solar Project Site Map (2).pdf` (OneDrive, not in the repo) is
**georeferenced** — `/VP` + `/Measure`, EPSG:2277 (NAD83 Texas Central, feet). The
page→world affine was fitted from its corner pairs and **checked against known
points**: block 072's flight centroid lands inside the array at page fraction
(0.42, 0.67), residual ~1.5 m.

* ✅ Usable as a **basemap** — plot outage footprints on the customer's own map.
* ❌ Useless for **counting**: 4.65 m per page point (a module is ¼ pt) and **zero
  extractable text** — 70 raster tiles exported from MicroStation in 2020, so no
  module schedule or string table to read.

⏭️ **Requested from the customer** (owner is asking): the **vector** source the PDF
was exported from (DGN/DWG/SHP/GeoJSON/KMZ with row or table polygons + block and
inverter IDs); the **electrical schedule** (modules per string, strings per combiner,
combiners per inverter); the **module datasheet**; and the **racking spec**
(1-up vs 2-up).

🔴 That last one is the quiet danger: `module_crops` hardcodes *"a row is one module
deep"*, verified only at this site. **A 2-up site would silently double every module
count and every dollar figure.**

## What is still open

* `(unaddressed)` on every punch-list row — the asset registry is built and dormant;
  the vector layout is what populates it.
* *"topology not supplied"* on the cluster sheets until `modules_per_string` /
  `strings_per_lbd` reach `site.toml`.
* Region 3 is in neither gold-set stratum; the 62 un-returned stratum-B frames are
  recorded as "some nothing found, some couldn't tell" — excluded, never clean.
* The hotspot class stays **floor-limited**: it needs a block with genuinely ≥10 K
  single-cell defects, which is a flight decision.

## Related

- [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md) · [`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md)
- [`uniform-scorer-finding-2026-08-05.md`](uniform-scorer-finding-2026-08-05.md) · [`asset-layout-importer-arc-2026-07-13.md`](asset-layout-importer-arc-2026-07-13.md)
