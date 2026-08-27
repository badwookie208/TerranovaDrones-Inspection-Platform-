# Frame-to-frame detection matching — scoping

**Status:** ✅ **ARC COMPLETE — PR-0 → PR-4 ALL MERGED (2026-07-29), validated on
real frames.** The matcher works, but the validation **REFRAMES C5**: matching
alone does **not** fix the count (see "PR-3 real-data result"). PR-4 therefore
shipped **reporting-only** — the association and a new label-free
detector-quality metric are recorded, and `anomaly_count` is deliberately
UNCHANGED.

| PR | what | state |
|---|---|---|
| PR-0 | measurement only, no production code | ✅ approach A viable |
| PR-1 | #477 persist `frame_id` / `pixel_polygon` / `frame_hw` | ✅ merged |
| PR-2 | #478 **found + fixed a real production sign bug** in `geo/transform.py`, plus its first-ever direct tests | ✅ merged |
| PR-3a | #480 persist `frame_timestamp_utc` (adjacency) | ✅ merged |
| PR-3 | #481 the matcher, side-effect-free | ✅ merged + validated on real frames |
| PR-4 | #483 **REPORTING-ONLY** — `frame_tracks.json` + `frame_matching` in the summary; count deliberately unchanged | ✅ merged (owner chose option (c)) |
**Raised:** 2026-07-29, after block 85 produced a count that cannot be trusted.
**Goal:** make a no-RTK flight produce a countable *per-physical-module* result,
by associating detections in **image space** instead of by absolute GPS distance.

---

## The problem, measured

Block 85 (2026-07-29, 2,206 frames, segment 1): `tnv.detect` emitted **4,127
detections**; `tnv.analyze` returned **anomaly_count 4,127 — unchanged**.
Clustering merged **nothing**. Every duplicate observation of the same physical
module stayed its own singleton.

A module appears in **~5.5 frames** (measured in PR-0 below, from an 82% overlap
at 3.09 m spacing), so the true module count is an unknown fraction of 4,127 — and `high_severity_count` (3,835) and
`annual_revenue_loss_usd` ($4,673) inherit the same unknown inflation. The
platform already says so itself: `rtk_status: no_rtk`,
`anomaly_count_caveat: "non-RTK — tolerance-dependent"`.

### Why no tolerance value fixes it

`tnv.cluster.cluster_anomalies` groups by `class_slug` then union-finds by
**pairwise haversine ≤ `spatial_tolerance_m`**, with the tolerance derived from
RTK status (`derive_spatial_tolerance_m`, PR #454). Without RTK:

- absolute GPS error is **1–3 m (~68 px at 3.3 cm/px)**
- module pitch is **~1.13 m**

⇒ a tolerance *below* the GPS error never merges the same module across frames;
a tolerance *above* it merges **neighbouring** modules. There is no correct
value — which is exactly C5's documented 15× count swing. **The fix has to stop
using absolute position as the association key.**

---

## ⛔ Blocker: the record has no pixel geometry (verified 2026-07-29)

`ml/inference/solar/thermal/record.py::SolarDetection` persists a **WGS84
shapely geometry** and an optional **`module_id`**. It carries:

- **no pixel polygon / bbox** — `predict()` computes `polygon_px`, projects it,
  and discards the pixel form
- **no `frame_id` field** — the only frame linkage is the `sha12:` prefix inside
  `module_id` (`"a043e8a878ae:r1m0"` = frame sha256[:12] + row/module index)
- row/module indices that are **per-frame segmenter ordering**, not stable
  identities across frames

⇒ **PR-1 of this arc is "persist pixel geometry + explicit frame identity."
Nothing else can start before it.** This is the same blocker that stopped the
queue→gold-set append; solving it once serves both.

---

## Three candidate approaches

| | mechanism | cost | main risk |
|---|---|---|---|
| **A. Pose reprojection** | project a detection's WGS84 centroid into a neighbouring frame's pixel space via the existing `geo.transform.wgs84_to_pixel`, associate by pixel proximity | lowest — the inverse transform already exists, no new deps | leans on *relative* pose accuracy between nearby frames being far better than absolute. Plausible (GPS drift is slow) but **UNMEASURED** — it may just re-inherit the error it is meant to dodge |
| **B. Image registration** | ORB/SIFT features on the paired **`_V` RGB** frames → frame-to-frame homography → transfer detection coordinates | moderate — `cv2` is already a dependency; compute per consecutive pair | needs texture. Bare desert is low-texture; `_V` RGB has more than `_T` but this is a real failure mode to measure, not assume |
| **C. Row/module index tracking** | make the segmenter's row ordering canonical, then track row identity across consecutive frames | cheapest to run | indices are currently per-frame ordering, so this requires making segmenter output stable first — a change to a `-candidate` model's contract |

**Do not pick one from this table.** The decisive unknown is **relative pose
accuracy between consecutive frames**, and it is measurable from data already in
hand: take a sample of consecutive frame pairs from block 85, compute the
GPS-predicted displacement and the image-registered displacement, and compare.
If the residual is sub-module, (A) wins on cost. If not, (B) is required.
**That measurement is PR-0 and should precede any design commitment.**

---

## PR-0 result — measured on block 85, 2026-07-29

**Verdict: approach A (pose reprojection) is viable. Relative pose between
nearby frames is roughly an order of magnitude better than absolute pose.**

### The real visibility window (was assumed, now measured)

This memo originally said "roughly 5–25 frames". The upper bound was wrong:

| measured | value |
|---|---|
| thermal frame | 640×512 px @ 0.033 m/px |
| ground footprint | **21.1 × 16.9 m** |
| median consecutive spacing | **3.09 m** (n=314) |
| **visibility window** | **5.5 frames** (82% overlap) along the short axis |

A 25-frame window would require 96% overlap. **It is ~5 frames, not 25** — which
matters, because it is the span the matcher must cover.

### Relative pose error vs frame separation

Reference = ORB + `estimateAffinePartial2D` on the `_T` frames; pose from
EXIF/XMP (`read_exif` + `_pose_from_exif`, no SDK needed). Module width 1.13 m.

| Δ frames | pairs ok | regfail | inliers p50 | err p50 | err p90 | < module |
|---|---|---|---|---|---|---|
| 1 | 57 | 0 | 296 | **0.22 m** | **0.46 m** | 96% |
| 2 | 58 | 0 | 234 | 0.34 m | 0.69 m | 98% |
| 3 | 57 | 0 | 128 | 0.52 m | 1.01 m | 93% |
| 4 | 49 | 5 | 41 | 0.83 m | 1.43 m | 73% |
| 5 | 5 | 45 | 23 | — | — | — |

Δ≥5 is **not measurable this way and is not evidence of anything**: at 3.09 m
spacing a Δ=5 gap is 15.5 m against a 16.9 m footprint, so overlap collapses to
~8% and the *registration reference* fails (45/60). The ruler broke, not the pose.

**Sub-module at p90 out to Δ=3; still sub-module at p50 at Δ=4.**

### The axis convention, measured rather than assumed

The image→ENU offset was *fitted* instead of read off `geo/transform.py`'s
documented (and untested) yaw conventions: **182.4°**, with per-pair deviation
**p50 1.8° / p90 4.5°, and 97% of pairs within 10°**. That tight clustering is
itself the finding — the recorded per-frame yaw is internally consistent and
usable. This number is a concrete cross-check for PR-2's `geo/transform.py` tests.

### Design consequence

Associate **consecutive** frames (Δ=1, gate at ~0.5 m) and build tracks
transitively, re-anchoring each hop on the *observed* detection in the previous
frame. Error then stays at the per-hop level (**0.46 m p90**, a 2.5× margin
against module pitch) instead of accumulating across the window. A direct Δ=5
reprojection is the thing to avoid, and it is also unnecessary.

**Approach B stays available but is not needed:** ORB on raw thermal registered
149/150 consecutive pairs (p50 ~300 inliers) and still worked at Δ=3. The
"bare desert is low-texture" worry did not materialise on `_T`. Useful as a
verification path or a fallback where pose is missing — not as the primary
mechanism.

### Methodology note (deliberately recorded)

This took three attempts; the first two produced confident, wrong verdicts, and
both are worth knowing about before anyone re-derives these numbers:

1. **Fitted one global image→ENU rotation** across all pairs → residual 4.11 m →
   "approach B required". Invalid: a lawnmower survey flips heading ~180° every
   pass, so no single rotation can fit. The tell was that the *magnitude*
   residual (0.16 m) contradicted the *vector* residual in the same run.
2. **Assumed a 25-frame window** and reported error growing to 86 m by Δ=30 →
   "must chain short hops". Invalid: those were spurious ORB matches at zero
   overlap. 86 m is geometrically impossible for frames 3 m apart — a physical
   plausibility check on the reference would have caught it, and now does.

Both failures were the *measurement* degrading while still printing a confident
number. Implausible registrations are now rejected and **counted** (`implaus`)
rather than silently entering the statistics as large residuals.

---

## PR-2 result — a real bug, found because the tests didn't exist

`geo/transform.py` had **zero direct tests**, so its documented yaw-sign traps
were unguarded. One was real: the per-frame path had the **image y axis
inverted**, placing every R-JPEG detection **mirrored fore/aft about the frame
centre** — up to ~8.5 m out at the frame edge against a ~2.3 m row pitch, so
detections landed on the **wrong panel row**.

It survived because **counts were unaffected** — the error moves a detection
without adding or removing one, and nothing tested position.

- **Affected:** every R-JPEG flight processed to date (block 85 + segments, the
  July Permian flight, `permian-r1-full`). All internal validation data.
- **NOT affected:** the ortho path (separate code, affine geotransform), and **no
  delivered customer artifact** — the tracked `acme-energy-*` deliverables are
  synthetic demo bundles, and nothing has been delivered from a no-RTK flight.
- **Fixed convention:** at yaw=0, top of frame → north (ahead), right of frame →
  east. Only y changed; x was already correct.

The two axes needed **different experiments**, which is the transferable lesson:

- **y** — 81 consecutive pairs. Before: p50 6.10 m disagreement = **1.99×** the
  3.07 m frame step, the arithmetic signature of a sign error. After: p50 0.24 m,
  landing on PR-0's independently measured 0.22 m relative-pose floor.
- **x** — **consecutive frames cannot constrain it at all.** They displace almost
  purely along-track, both frames apply the same x sign, and a lateral error
  cancels exactly; the four sign hypotheses collapse into two ties differing only
  in x. Settled on **85 cross-pass pairs** (headings reversed >120°) where an x
  error doubles instead of cancelling: `(+dx,-dy)` 1.38 m vs 11.65 / 19.08 / 22.21 m.

⚠️ **My first fix negated BOTH axes** — repairing the along-track error while
introducing a lateral one no consecutive-frame test can see. The unit test written
from the independent geometric spec caught it. Hence the test file pins the axes
**separately**, and a longhand reference implementation (not a consistency
property) is what actually holds the signs — a wrong-but-self-consistent
convention satisfies every cross-frame check.

---

## ⛔ Premise correction: `wgs84_to_pixel` cannot do this

The "Three candidate approaches" table above says approach A would "project a
detection's WGS84 centroid into a neighbouring frame's pixel space via the
existing `geo.transform.wgs84_to_pixel`". **That is false.** `wgs84_to_pixel` is
**ortho-only** — it requires `geotransform` + `crs` and has no pose branch at
all. Every block-85 frame has `geotransform=None`, so the function cannot be
called on this data.

---

## Revised PR-3 design (simpler than the memo assumed)

Because PR-2 made the forward per-frame transform *correct*, and PR-0 measured
relative pose at **0.22 m p50 / 0.46 m p90 between consecutive frames**, the
matcher does **not** need pixel reprojection or a new inverse transform at all:

> Detections already carry WGS84 geometry. Between **nearby frames** the relevant
> error is the **relative** pose error (0.22–0.52 m), not the absolute (1–3 m),
> because the GPS bias is common-mode and cancels. So associate detections whose
> WGS84 centroids are within a *relative*-error tolerance, **restricted to frames
> within Δ≤2–3 of each other**, and union-find the links into tracks.

That is why the original clustering failed: it was globally scoped with an
absolute-error-sized tolerance. Scoping the *same* mechanism to near-neighbour
frames changes which error term applies. Per PR-0, link at **Δ=1 with a ~0.5 m
gate** and build tracks transitively, re-anchoring each hop on the observed
detection rather than a propagated prediction, so error stays per-hop (0.46 m
p90, a 2.5× margin on the 1.13 m pitch) instead of accumulating.

**Known gap to close first:** frame *adjacency* is not yet derivable from a
record. `frame_id` is a content hash — it gives identity but **no ordering**, and
`extraction_provenance` carries no pose. PR-3 therefore needs one of:

1. a frame ordinal / `capture_timestamp_utc` on the record (frames are ~0.7 s
   apart, so Δt < ~2.5 s ⇒ within 3 frames), or
2. the frame's own pose on the record.

(1) is smaller and sufficient. This is a schema addition, so it lands as PR-3a
before the matcher itself — and `tests/test_detection_pixel_geometry.py`'s
exhaustive field-split guard will *force* the decision to be made explicitly.

---

## PR-3 real-data result (2026-07-29) — ⚠️ THIS REFRAMES C5

Ran the **real orchestrator** over 600 contiguous on-array block-85 frames
(1,777 s, **1,220 detections**). Not a fixture: a matcher validated only against
fixtures is the DJI Terra mistake.

### The matcher itself: confirmed working

- 1220/1220 records carry `frame_id`, `frame_timestamp_utc`, pixel geometry.
  **Zero unmatchable.** PR-1 + PR-3a wiring verified end to end.
- **No over-merged tracks** at the default gate. Widest track **1.65 m**; most
  frames in a track **6** — matching the independently measured ~5.5-frame
  visibility window.
- Multi-observation track diameter p50 **0.38 m** / p90 0.81 m — all sub-module.
- Exactly **1** merge refused by the frame-disjoint invariant: live, not spurious.

### The gate sweep: the repeats are not there to find

| gate m | tracks | reduction | widest m | suspicious |
|---|---|---|---|---|
| 0.3 | 1112 | 1.10× | 0.55 | 0 |
| **0.5 (default)** | **968** | **1.26×** | 1.65 | 0 |
| 0.7 | 901 | 1.35× | 2.05 | 0 |
| 1.0 | 836 | 1.46× | 2.05 | 0 |
| 1.5 | 792 | 1.54× | 2.62 | 1 |
| 2.0 | 772 | 1.58× | 3.16 | 3 |
| 3.0 | 734 | 1.66× | 4.13 | **23** |

**The curve is FLAT.** Widening 6× buys 1.26× → 1.66× while the widest track
reaches 4.13 m and 23 tracks trip the over-merge detector. The missing merges are
not hiding just outside the gate; widening only fuses distinct modules. (The gate
choice is vindicated — for a disappointing reason.)

### ⚠️ What this means: C5's premise is only ~26% true

A defect in a module visible in ~5.5 frames should give ~5 observations.
**Measured mean: 1.26** — the detector flags a given module in only **~23% of the
frames that module appears in.**

The gap review framed the inflated `anomaly_count` as **un-merged duplicates**.
On real data duplicates account for a **1.26×** inflation, not the ~5× the 82%
overlap implies. **The dominant inflation is detector inconsistency / false
positives, not duplication** — consistent with this block's measured ~14%
precision, so most singletons are one-off false alarms that *correctly* stay
unmerged.

⇒ **Frame-to-frame matching alone does not fix the count.** It is still worth
having: 1.26× is real, the count is now *interpretable* (tolerance and
over-merge evidence are reported rather than implied), and the matcher's value
scales up as the detector improves. But the count blocker returns to **detector
quality**, which is the `-prod` blocker already on record.

### ⭐ Useful byproduct: a LABEL-FREE detector-quality metric

**Frame-to-frame consistency needs no ground truth.** A real defect must persist
across consecutive views of the same module; a false positive generally will not.
"Observations per track" is therefore a cheap unlabelled quality signal usable on
**any** flight — unlike the gold set, which costs 2–3 h of expert labelling per
block. Worth folding into the active-learning loop
(`automation-active-learning` arc) as a screening metric.

### Process notes

- The first validation attempt returned **zero** detections. Not a bug — frames
  0–600 of this flight are **transit** (panel mask 0–2.4%, 0–9 module crops;
  on-array coverage of 18–35% starts ~frame 900). Diagnosed rather than guessed.
- Runs now dump raw records, so further analysis is a re-read rather than another
  30-minute detect.

---

## Risks to name up front

- **`geo/transform.py` has ZERO direct tests** (verified: only
  `test_geo_pipelines_scaffold.py` and `test_masking.py` reference `geo` at all,
  neither testing the transforms) and carries documented **yaw-sign traps**. Both
  (A) and (B) depend on `pixel_polygon_to_wgs84` / `wgs84_to_pixel`. Testing it
  is already a gap-review quick win; this arc makes it a **prerequisite**, not a
  nice-to-have.
- **Counts will change, including retroactively.** Anomaly count feeds the XLSX
  punch-list, the PDF report, the customer portal and the loss model. Any flight
  re-processed under the new matcher produces a *different, smaller* number than
  a report already delivered. That is a customer-facing consequence, not just an
  internal metric.
- **YoY depends on association too** (`analysis.repeat_anomalies_matched`,
  `tnv/yoy/`). Changing dedup changes year-over-year matching.
- **Every existing flight needs re-detecting** to benefit — detect is ~35 min per
  2,200 frames on the current machine.
- **The `-prod` question is downstream of this.** The gold set is pixel-space
  precisely *because* no-RTK GPS smears worse than a module; frame-to-frame
  matching is what would make a WGS84 per-module count trustworthy.

---

## What it unblocks

- A **countable per-module result for every existing no-RTK flight** — July's
  and today's, retroactively.
- A defensible `anomaly_count`, `high_severity_count` and $-loss figure, instead
  of one carrying a `tolerance-dependent` caveat.
- The `-prod` evaluation basis: "does this block contain actionable defects" only
  becomes answerable once observations collapse to modules.
- **Software-only.** The alternative route to the same outcome is an RTK
  airframe (see [`lidar-scanning-option-2026-07-29.md`](lidar-scanning-option-2026-07-29.md), which flags RTK as the
  uncounted second payoff of an M350-class purchase). This arc is the cheaper
  path and it also fixes flights **already flown**, which hardware cannot.

---

## Sketched PR sequence (not a commitment)

- **PR-0** — ✅ **DONE 2026-07-29.** Measured relative vs absolute pose accuracy
  on block-85 pairs. **Approach A chosen.** No production code (scratchpad only).
- **PR-1** — persist pixel geometry + explicit frame identity on
  `SolarDetection` (the blocker above). Additive; no behaviour change.
- **PR-2** — ✅ **DONE + MERGED (#478).** Tested `geo/transform.py` and, in doing
  so, found and fixed a real per-frame **y-axis sign bug**. See "PR-2 result".
- **PR-3a** — persist frame *ordering* (ordinal or `capture_timestamp_utc`).
  Required: `frame_id` is a content hash and gives no adjacency. See "Revised
  PR-3 design".
- **PR-3** — the matcher itself, behind a flag, emitting association groups
  *alongside* the existing GPS clusters so the two can be compared on real data.
  **No pixel reprojection needed** — near-neighbour-scoped WGS84 association.
- **PR-4** — switch `tnv.analyze` to the new association; record the count delta
  explicitly; decide the retroactive-reporting posture.

---

## Open owner decisions (NOT answered here)

1. **Does this replace the RTK airframe, or complement it?** RTK fixes future
   flights; this fixes past ones too. They are not mutually exclusive.
2. **Retroactive counts.** If a customer already received a report built on the
   old count, what happens when the number changes? (Nothing has been delivered
   from a no-RTK flight yet — so this is cheap to decide *now* and expensive
   later.)
2b. **Retroactive POSITIONS (new, from PR-2).** Re-processing any existing R-JPEG
   flight now yields *different detection positions* — same counts, different
   map. Verified that no delivered artifact is affected, so the only question is
   whether to re-run the internal flights (block 85 + segments, July Permian,
   `permian-r1-full`) to get correct geometry, at ~35 min of detect per 2,200
   frames. Anything that consumed the old positions — the gold-set design, YoY
   matching, review-queue adjudications keyed to a location — should be re-checked
   against corrected geometry before being trusted.
3. **Scope:** solar only, or substation too? Substation captures are described
   as tight RTK, so it may not need this at all.
4. **Is a flag-gated dual-count period acceptable** (PR-3), or should the switch
   be atomic?
5. ✅ **ANSWERED 2026-07-29 — PR-4 shipped as option (c), reporting-only (#483).**
   The measured payoff was **1.26×**, not the ~5× this memo assumed, and the
   remaining inflation is detector false positives which PR-4 does not touch. So
   `analysis/frame_tracks.json` + a `frame_matching` block in
   `detect_summary.json` record the association and the label-free consistency
   metric, while `raw_anomaly_count` / `detection_count` / `module_id` are left
   alone. Both non-change guarantees are mutation-verified (a PR whose purpose is
   *not* changing things needs negative tests that can actually fail — the first
   version of one could not).

---

## What this memo deliberately does NOT do

- Pick an approach — PR-0's measurement decides it.
- Assume relative pose accuracy is good enough. That is the central unverified
  premise and it is called out as such.
- Start code, or commit to a schedule.
