# The thermal and RGB module crops do not frame the same patch

**Status:** **SCOPED, not started — and as of 2026-08-13 this is THE critical
path, not cleanup.** Marker already mitigated (thermal-only); the two RGB gates
are still operating on the defect.

🔴 **2026-08-13: 500 adjudicated detections put a number on it.** On block 087's
top-500 queue, **80% of all false positives are `ground`** (317 of 398) and
precision is **20.1%**. Counterfactual: **55.2%** if the ground gate worked,
**99.0%** if ground and reflection both worked. The two gates that would remove
397 of those 398 are exactly the two this defect breaks. Full analysis and its
scope limits: `block087-adjudication-results-2026-08-13.md`. This memo's
prediction — "very likely why crops with obvious ground contamination pass the
gate" — is now measured at scale rather than inferred from 72 modules.
**Date:** 2026-08-12
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py::warp_visible_to_crop`
and `_map_thermal_pt_to_visible`; consumers `is_ground_crop`,
`is_specular_reflection`, and the review panel.
**Found by** the sub-string shape pass, which surfaced a known-rejected artifact
as its top candidate and would not explain why.

## The claim, and the measurement that contradicts it

`warp_visible_to_crop`'s docstring:

> "Same corner order crop_to_array uses, so the module is de-rotated upright and
> **the RGB crop is pixel-aligned to the thermal crop (256×256)**."

Measured 2026-08-12 through the **production path** — `rjpeg.extract_frame` for
real °C, `ModuleSegmenter` + `crop_to_array` for the thermal crop,
`warp_visible_to_crop` for the RGB crop — over 72 modules from 6 frames of block
087:

| | median |
|---|---|
| thermal crop, fraction ≥ 70 °C (bare ground on this flight) | **0.002** |
| RGB crop, fraction matching the ground gate's dirt window | **0.193** |
| correlation between the two, per module | **−0.082** |

Of the 16 modules whose **thermal** crop is >20% ground, the **RGB** crop called
38% of them under 5% dirt.

⇒ The thermal crop sits cleanly on the module — the segmenter is doing its job —
while the RGB crop pulls in ~19% surroundings. **This is an extent/scale
discrepancy, not a translation.**

⚠️ **Two earlier attempts at this were unsound and are recorded so nobody repeats
them.** (1) Cross-correlating column profiles looked for a TRANSLATION and found
no reliable peak (median +2 px, sd 109) — the wrong model of the defect.
(2) Using the saved thermal PNG as a temperature proxy is invalid because
`save_thermal_crop` applies a **per-crop p2–p98 stretch**, which destroys
cross-crop comparability by construction. Only the real °C array settles it.

## What it breaks

**1. `is_ground_crop` mode 2** rejects when `dirt[foot].mean() >= 0.5` — dirt in
the RGB **at the thermal hot footprint**. If the crops frame different patches,
that indexes the wrong pixels. This is very likely why crops with obvious
ground contamination pass the gate, which is where this investigation started.

**2. `is_specular_reflection`** co-locates the hot footprint with a near-white
RGB patch. Same defect, same failure mode.

**3. The review marker (#643)** — ✅ **already mitigated.** It drew one bbox on
both panes on the strength of the docstring claim. `defect_bbox_crop_px` is in
THERMAL crop pixels, so on the RGB pane it pointed where the head never fired —
in a labelling tool, which manufactures confidently wrong labels. Now
thermal-only, pinned by a mutation-tested guard.

🔑 Note what mode 1 of `is_ground_crop` does NOT depend on: it reads the RGB
crop's own centre and never indexes it by thermal coordinates, so it is unaffected
by registration. Only the footprint-indexed paths are broken.

## 🔴 PR-1 RESULT (2026-08-13): the defect is NOT scale

Measured with `ml/eval/solar/thermal/crop_registration.py` (run it with
`scripts/measure_crop_registration.py`), over 60 sampled frames of block 087
through the production extractor and the shipped segmenter:

| | value | n |
|---|---|---|
| **CONTROL**, across-row | **1.013** | 16 |
| **k**, across-row | **0.998** | 27 |
| CONTROL, along-row | 1.060 | 3 |
| k, along-row | 1.114 | 42 |

The control is the same autocorrelation estimator run on the THERMAL mask, where
the geometric answer is already known from row centroids. It reads 1.013, which
is what licenses the across-row figure.

⇒ **Across-row scale is correct.** The FOV-constant hypothesis below is refuted
for that axis. The along-row figure has **no valid control** and must not be
acted on: `ModuleSegmenter` emits ROW-level components and
`module_crops_from_mask` subdivides them by an *estimated* pitch, so along-row
thermal autocorrelation has measured prominence **0.000** — there is no observed
periodic signal to control against.

⚠️ **Pitch is offset-blind by construction**, so this does NOT clear the mapping.
Correct scale plus a large, variable translation reads `k = 1` here and is still
badly wrong. That now looks like the live hypothesis: the earlier
cross-correlation attempt's "no reliable peak, median +2 px, **sd 109**" reads
much better as a *large per-frame varying offset* than as an absent signal — and
a range-dependent offset is exactly what parallax produces.

⇒ **PR-2 should target the OFFSET, not the FOV constants.**

### Three methods that failed first, so they are not retried

1. **IoU between the mapped thermal mask and an RGB module mask.** The thermal
   mask is a strict SUBSET of what RGB shows (tens of modules vs the whole
   array), so IoU is capped near 0.2 by construction and says nothing about
   registration.
2. **Module-edge position inside the mapped crop.** Goes blind wherever the
   thing beyond the crop edge is another module rather than ground — and blind
   returns "the module fills the crop", which is what a CORRECT mapping looks
   like. On one 20 m flight **55 of 55 crops were blind on both axes** while the
   naive form of the test reported `k = 1.004`: a confident "no error" from zero
   evidence. Adding a per-axis power check is what exposed this.
3. **The 5 m pairing flight is not an altitude control.** Its gimbal is
   **−24.5°**, not nadir, so it is not comparable to the 20 m and 22.9 m
   near-nadir flights. The memo's original "5 m / 20 m / 22.9 m are all in the
   corpus" is true but misleading.

## Probable cause

`_map_thermal_pt_to_visible` converts thermal pixel → visible pixel through
fixed half-angle constants (`_THERMAL_HFOV/VFOV`, `_WIDE_HFOV/VFOV`), assuming
both cameras share an optical axis and that centre maps to centre. Two candidate
faults:

* **FOV constants wrong for this payload.** A wrong ratio scales the mapped box,
  so the RGB crop covers more (or less) ground than the thermal one — which is
  exactly the observed signature.
* **Parallax ignored.** The two lenses are physically offset, so the mapping is
  range-dependent; a fixed angular mapping cannot be right at both 5 m and 23 m.
  This would add a per-crop error on top of any scale error.

⛔ Do not guess between them. They are distinguishable by measurement.

## Proposed shape

**PR-1 — characterise, don't fix.** Measure the mapping error against known
geometry: take frames where a module's outline is visible in BOTH channels, and
compare the mapped box to where the module actually is in the visible frame.
Report scale factor and any residual offset, per altitude. Altitude matters: 5 m
(2026-08-11 pairing), 20 m (2026-08-12 hovers) and 22.9 m (mapping) are all in
the corpus, which is enough to separate a fixed scale error from a
range-dependent parallax one.

**PR-2 — fix the mapping** according to what PR-1 finds, and re-verify with the
same test. ⚠️ The verification must be the 72-module comparison above, not the
docstring.

**PR-3 — re-enable the dependent gates and re-measure their effect.**
`is_ground_crop` mode 2's documented "7.3% → 13.0% rejections" improvement was
measured on this same broken mapping and **must be re-derived**, not assumed to
carry over.

**PR-4 — restore the marker on the RGB pane**, with evidence, and delete the
guard that currently forbids it.

## Why this matters beyond the gates

The RGB channel is the platform's only independent check on the thermal head —
it is what distinguishes a real hot cell from glint, dirt and shadow. While the
crops are misregistered, **every RGB-based judgement is weaker than it appears**,
including the ones already recorded as measured improvements. It also blocks the
competitor benchmark's suggestion of using RGB as a DETECTION source (11% of
their findings are RGB-only) — that cannot be built on a mapping that does not
land.

## Related

- `competitor-deliverable-benchmark-2026-08-12.md` — the RGB-as-detection idea.
- `submodule-diode-detection-2026-08-12.md` — its shape pass surfaced this, and
  its dirt filter is unsound until this is fixed.
- `rgb-shadow-gate-2026-08-12.md` — ⛔ **do not start that arc first.** It adds a
  THIRD RGB-indexed gate on top of a mapping that is known broken.
