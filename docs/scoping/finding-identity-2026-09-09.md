# Finding identity — what is durable, what is not, and what is refuted

**Date:** 2026-09-09
**Status:** measured. Part 1 implemented; parts 2–3 open.
**Supersedes nothing.** The 2026-07-29 frame-to-frame decision (matching
REPORTED not APPLIED) is **unchanged** — see "What this does not touch".

---

## The question

A verdict is recorded against `module_id`. Is that a durable identity for a
physical module?

**No, and not only across flights.** `module_id` is

```
sha256(<raw frame bytes>)[:12] + ":r{row}m{index}"
```

— content-addressed **per frame**. So it names *an observation in one frame*,
not a module.

---

## Measured on block 087 (9,858 detections, 1,532 adjudications)

### 1. Across flights: 0%, by mechanism

Different frame bytes ⇒ different sha256 ⇒ **no module_id can match.** Not
degraded — zero.

⛔ **And no guard fires.** `crop_grid_version` would be *identical* between the
two runs, so `grid_join_decision` never returns STALE. `apply_verdicts` would
report every verdict as unjoined and `rank_confirmed` would simply render a
short document. There is no second flight of any site in this repo, so this is
inference from the mechanism — but the mechanism is certain.

### 2. Within one flight: the same module has many module_ids

`analysis/frame_tracks.json` already groups observations of one physical module
across frames (6,732 tracks from 9,858 detections; `max_distance_m = 0.5`,
`max_time_gap_s = 2.0`).

| quantity | value |
|---|---|
| confirmed verdicts that join | 452 |
| **distinct tracks they resolve to** | **308** |
| tracks carrying more than one confirmed verdict | 99 (243 verdicts) |

### 3. The delivered document

The 150 findings sent to Permian on 2026-09-07 are **~102 distinct physical
modules**. 33 tracks appear more than once, covering 81 of the 150 entries.
Four modules appear **four times**:

```
trk:6c607c7f2398:r2m4   ranks 22, 37, 55, 87
   frames …0691 / …0693 / …0694 / …0695
   all multi_cell_hotspot, centroids within 0.43 m
```

⚠️ An earlier note recorded "150 findings ≈ 148 physical defects". That came
from deduping on the per-**observation** `detection_id` (#811) and is wrong at
the module level. The module-level figure is ~102.

🔴 Separately: **all 150 delivered entries carry a `detection_id` that does not
exist in the current detection set** — stale uuids from the run that built the
review queue. The `module_id` fallback is what makes the document render at
all.

### 4. A positional cross-flight join is REFUTED

The obvious fix — join a stored verdict to a new run's nearest detection — does
not survive contact with the geometry.

| quantity | value |
|---|---|
| track-to-track nearest-neighbour separation | p10 0.31 m · **p50 0.88 m** · p75 1.00 m |
| tracks with another track within 0.5 m | 19.6% |
| **tracks with another track within 1.0 m** | **75.8%** |
| tracks with another track within 2.0 m | 97.5% |

Module width is 1.002 m, so tracks sit about one module apart — as they should.
Positioning is **metre-grade** (no RTK; a 4.77 m tracker pitch). Any radius
wide enough to absorb cross-flight positional error is ambiguous for most of
the array.

⛔ **Do not re-scope a positional join without new positioning.** It needs RTK
or an as-built module map, not code. `test_a_positional_cross_flight_join_stays_refuted`
fails if the geometry ever changes, which is the signal to re-measure.

### 5. Adjudications recorded no position at all

Fields written before this change: `verdict`, `verdict_class`, `module_id`,
`crop_grid_version`, `rejection_reason`, `decided_at_utc`. **Every one is
meaningful only relative to a particular detect run.**

⇒ The 64 confirmed verdicts that failed to join block 087's current detection
set are **unrecoverable even in principle**. There is nothing to search with.

---

## What was done (part 1)

1. **`track_id` on the detection record**, stamped in `tnv.detect` where the
   tracks were already computed and then discarded. Additive; serialised in
   `SolarDetection.to_dict`.
2. **The finding locator on the adjudication** — `track_id`, `lat`, `lon`,
   `asset_address` — stamped at save time by `stamp_finding_locator`. Never
   overwrites; best-effort so it can never cost a save of human judgement.

## What this does NOT touch

⛔ **`stamp_track_ids` stays uncalled.** It *overwrites* `module_id`, and the
2026-07-29 owner decision ([`frame-to-frame-matching-arc-2026-07-29.md`](frame-to-frame-matching-arc-2026-07-29.md)
decision 5) holds that matching is REPORTED not APPLIED: collapsing the census
count gains only 1.26x while the dominant inflation is detector false
positives, which matching does not address. Every census number —
`raw_anomaly_count`, `anomaly_count`, the loss model — is byte-identical after
this change. `test_module_id_is_NOT_rewritten` still passes.

The distinction that makes both true at once: **the census counts
OBSERVATIONS; a screening list is a set of MODULES a crew will visit.** The
2026-07-29 decision is about the first. The screening deliverable did not exist
then (D-SP1 is 2026-08-22).

---

## Open

**Part 2 — the screening export should rank and dedupe by `track_id`.**
Deduping does *not* shrink the document: 308 distinct confirmed tracks are
available and only 102 are shown, so the 48 duplicate entries are replaced by
findings currently pushed off the end by them. Same 150 entries, 150 distinct
modules. ⚠️ Because dedupe must happen BEFORE the `top_n` slice (#811), the
duplicates are currently *consuming slots real findings would have taken*.

**Part 3 — `rank_confirmed` should refuse, not render short.** `apply_verdicts`
has an `orphaned` check; `rank_confirmed` has none, so a wholesale join failure
renders a short document rather than raising.

**Owner decision — whether to re-send Permian a corrected bundle.** The list
they hold is accurate per entry; it repeats 33 modules and omits 48 findings
that the repeats displaced. This is the same standing question as the duplicate
note, now with a bigger number attached.

**Not code — a durable cross-flight identity needs one of:** RTK/PPK
positioning, or the as-built module map (`project-asbuilt-circuit-address`
gives a *circuit* address, 588 modules, which is the right anchor but the wrong
granularity for a per-module key).
