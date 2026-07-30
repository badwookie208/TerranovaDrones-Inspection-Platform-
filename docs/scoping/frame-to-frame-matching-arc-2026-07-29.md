# Frame-to-frame detection matching — scoping

**Status:** SCOPED, NOT STARTED. No code. Closes the mechanism gap behind
gap-review **C5**.
**Raised:** 2026-07-29, after block 85 produced a count that cannot be trusted.
**Goal:** make a no-RTK flight produce a countable *per-physical-module* result,
by associating detections in **image space** instead of by absolute GPS distance.

---

## The problem, measured

Block 85 (2026-07-29, 2,206 frames, segment 1): `tnv.detect` emitted **4,127
detections**; `tnv.analyze` returned **anomaly_count 4,127 — unchanged**.
Clustering merged **nothing**. Every duplicate observation of the same physical
module stayed its own singleton.

With 80/80 overlap a module appears in roughly 5–25 frames, so the true module
count is an unknown fraction of 4,127 — and `high_severity_count` (3,835) and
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
  airframe (see `lidar-scanning-option-2026-07-29.md`, which flags RTK as the
  uncounted second payoff of an M350-class purchase). This arc is the cheaper
  path and it also fixes flights **already flown**, which hardware cannot.

---

## Sketched PR sequence (not a commitment)

- **PR-0** — measure relative vs absolute pose accuracy on block-85 consecutive
  frame pairs. Decides A vs B. No production code.
- **PR-1** — persist pixel geometry + explicit frame identity on
  `SolarDetection` (the blocker above). Additive; no behaviour change.
- **PR-2** — test `geo/transform.py` (pixel↔world round-trip, yaw sign).
  Prerequisite, and a standing quick win.
- **PR-3** — the matcher itself, behind a flag, emitting association groups
  *alongside* the existing GPS clusters so the two can be compared on real data.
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
3. **Scope:** solar only, or substation too? Substation captures are described
   as tight RTK, so it may not need this at all.
4. **Is a flag-gated dual-count period acceptable** (PR-3), or should the switch
   be atomic?

---

## What this memo deliberately does NOT do

- Pick an approach — PR-0's measurement decides it.
- Assume relative pose accuracy is good enough. That is the central unverified
  premise and it is called out as such.
- Start code, or commit to a schedule.
