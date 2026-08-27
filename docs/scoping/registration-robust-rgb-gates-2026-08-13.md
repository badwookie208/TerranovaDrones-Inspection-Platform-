# Make the RGB gates stop depending on a registration they cannot have

**Status:** ⛔ **SUPERSEDED SAME DAY by [`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md).** Both
proposed options were measured against the 500 labels and REFUTED: the border-ring
test has AUC 0.444 (no signal) and dilating the footprint makes it monotonically
WORSE (0.624 → 0.566). Mode 2's real problem is that its threshold is 26x the
observed signal, which is independent of registration. Kept for the record.

**Status (original):** SCOPED, not started. This REPLACES the original PR-2/PR-3 of
[`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) ("fix the mapping", then "re-enable the
gates"). The mapping cannot be fixed with a constant — see below — so the gates
have to stop needing one.
**Date:** 2026-08-13
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py::is_ground_crop`
(mode 2) and `::is_specular_reflection`; both called from
`detect.py:465,470`.

## Why the original plan is dead

PR-1 (#653) settled scale: across-row `k = 0.998`, control 1.013. PR-2 (#654)
measured the residual translation and found it is **not a constant**:

| flight | n | dx | dy |
|---|---|---|---|
| 004, 2026-08-12 | 116 | −20.0 (sd 2.6) | +16.0 (sd 2.2) |
| 005, 2026-08-13 | 141 | −20.0 (sd 1.4) | +12.0 (sd 1.4) |
| 006, 2026-08-13 | 90 | +0.0 (sd 6.3) | +24.0 (sd 7.2) |

and tracking flight 006 through time shows it **drifts within a single flight**,
at fixed altitude and fixed gimbal yaw, from `dx = 0` at t+0 s to `dx = −20` at
t+202 s — ending exactly where 004 and 005 sat throughout.

Refuted as causes: **NUC/FFC state** (`dx` is unchanged across NUC steps that
move the scene median 7 K; correlations −0.155 / −0.006 / +0.034),
**vertical speed** (006 gives `dx = 0` at every `|vz|` band), **gimbal yaw**
(range 83.9–84.1° within 006, corr −0.040), and **altitude** (PR-1/PR-2: flat
20→30 m, which is what ruled out parallax).

⇒ A constant correction would be wrong by its own magnitude depending on *when
in the flight* a frame was taken. And a per-frame correction is not available:
it needs a non-periodic feature in view, and flight 007 — a 7-minute mapping-like
hover over mid-array — yielded **0 usable frames out of 550**, because a
mid-array scene is pure lattice. Production frames look like 007, not like the
truck passes.

## How big the error is, in the units that matter

The offset is measured in visible-frame pixels, but the gates work on the
**256×256 crop**. At 20 m the visible GSD is 7.03 mm/px, so a 1.13 m module
spans ~161 visible px and is resampled up to 256 — a factor of **1.59**.

| | visible px | crop px | as % of the 256 crop |
|---|---|---|---|
| typical offset | 25 | ~40 | **15.6%** |
| within-flight drift | 20 | ~32 | **12.5%** |

A defect footprint is a handful of pixels. Indexing it 40 crop-pixels away does
not degrade the test — it lands somewhere else entirely.

## What is actually broken, and what is not

✅ **`is_ground_crop` mode 1 is FINE and must not be touched.** It reads
`dirt[0.18:0.82, 0.18:0.82]` — the RGB crop's own centre — against
`_GROUND_WHOLE_CROP_FRAC`. It never indexes by thermal coordinates, so
registration cannot affect it. It is also the existence proof for this whole
approach: a useful RGB gate that needs no registration already ships.

🔴 **`is_ground_crop` mode 2** (`crop_thumbnails.py:322`):

```python
foot = t >= (float(peak_temp_c) - 2.0)          # THERMAL crop
return int(foot.sum()) >= 4 and float(dirt[foot].mean()) >= _GROUND_FOOTPRINT_FRAC
```

`dirt` is RGB, `foot` is thermal. This is the defect.

🔴 **`is_specular_reflection`** (`crop_thumbnails.py:207-213`): identical shape —
`foot` from the thermal crop, then `V[foot]` / `S[foot]` from the RGB crop.

⚠️ Its first clause is unaffected and should stay: `peak_temp_c > 85 °C` is
non-physical for silicon and rejects outright without touching RGB.

## Proposed shape

**PR-3a — make mode 2 registration-robust.** Options in preference order:

1. **Dilate the footprint** by the measured uncertainty (~40 crop px) before
   indexing, and raise the threshold to compensate for the larger region. Cheap,
   local, keeps the mode's intent ("the hot region sits on dirt").
2. **Drop footprint-indexing entirely** and test the crop's **border ring**
   against the centre — the docstring already records the measurement that makes
   this work: **30.7% dirt in the border ring vs 7.4% in the centre**. That is a
   registration-free discriminator and it is already measured.

⭐ Option 2 is probably right. It uses evidence the code has already quantified,
needs no uncertainty constant, and does not inherit a number that drifts.

**PR-3b — same treatment for `is_specular_reflection`.** Glint is a bright,
saturation-collapsed patch; whether it must co-locate with the thermal footprint
or merely be present in the crop is a precision/recall trade to measure, not to
assume.

**PR-3c — re-derive the effect.** ⚠️ Mode 2's recorded **"7.3% → 13.0%
rejections"** was measured on the broken mapping and must be re-derived, not
carried over. The re-derivation now has ground truth it did not have before: the
2026-08-13 adjudication of **500 detections**, of which **317 are `ground`** and
**80 are `reflection`**. Score the gates against those labels directly —
precision and recall per gate — instead of against a rejection-rate delta.

## Why this is the critical path

[`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md): **80% of all false positives are
`ground`** (317 of 398), precision on the top-500 slice is **20.1%**, and it
would be **55.2%** if the ground gate worked. The gate that would remove them is
the one this defect breaks. Nothing else on the roadmap moves precision that far.

🔑 And unlike every other route tried this week, this one needs **no further
flying**.

## Related

- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — PR-1/PR-2 measurements and the three
  methods that failed first.
- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — the 500 labels this should be
  scored against.
- [`rgb-shadow-gate-2026-08-12.md`](rgb-shadow-gate-2026-08-12.md) — ⛔ still do not start that first; it would add
  a THIRD footprint-indexed gate. Fold it in only after PR-3 establishes the
  registration-free pattern.
