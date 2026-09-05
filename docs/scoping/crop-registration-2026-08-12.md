# The thermal and RGB module crops do not frame the same patch

> ⭐ **2026-08-28 — the along-row half of this arc is resolved, and a lead on the
> across-row half.** The crop grid is statistically indistinguishable from
> placing module boundaries at random (10.0% within 2 px vs 10.7% for a random
> shift, P=0.939), and the module lattice it fails to find is blatant: ~3,300
> inter-module gaps by plain peak-finding, 5.51 K deep, confirmed against the
> RGB frames as genuine module boundaries. See
> [`crop-grid-version-stamp-2026-08-28.md`](crop-grid-version-stamp-2026-08-28.md)
> for the measured ordering of fixes and the label-safety prerequisite.
>
> ⛔ **SUPERSEDED 2026-09-05.** The mechanism below was measured and is only a
> minor term: #808 corrected the projection model (the mapping used the
> equidistant/fisheye form for rectilinear lenses) and #815 settled the ratio at
> 3.956, together worth ~11 px. The DOMINANT term is that the two cameras do not
> fire together — `UTCAtExposure` differs ~150 ms = ~96 visible px at cruise
> (#810-#812), which also explains the "drift" (ground speed collapses at
> row-end turns). Left below as written because the reasoning was sound and the
> shape it predicted was real.
>
> ⭐ **A candidate mechanism for THIS memo's offset drift:**
> `crop_thumbnails.py` L33-34 implies a thermal→RGB scale of 4.0776 against a
> measured 3.93–3.95. At ±320 thermal px from centre that 3.5% is ~10 px of
> position-dependent error growing from the frame centre — which, as panels
> traverse the frame, would present as the temporal 0 → −20 px drift this memo
> records as unexplained. Untested. Also: the RGB frames are **not fully
> dewarped** (local seam pitch −3.9% from centre to r=2000), so no single scale
> constant is right everywhere in the frame.

**Status:** **SCOPED, not started — and as of 2026-08-13 this is THE critical
path, not cleanup.** Marker already mitigated (thermal-only); the two RGB gates
are still operating on the defect.

🔴 **2026-08-13: 500 adjudicated detections put a number on it.** On block 087's
top-500 queue, **80% of all false positives are `ground`** (317 of 398) and
precision is **20.1%**. Counterfactual: **55.2%** if the ground gate worked,
**99.0%** if ground and reflection both worked. The two gates that would remove
397 of those 398 are exactly the two this defect breaks. Full analysis and its
scope limits: [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md). This memo's
prediction — "very likely why crops with obvious ground contamination pass the
gate" — is now measured at scale rather than inferred from 72 modules.
**Date:** 2026-08-12
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py::warp_visible_to_crop`
and `_map_thermal_pt_to_visible`; consumers `is_ground_crop`,
`is_specular_reflection`, and the review panel.
**Found by** the sub-string shape pass, which surfaced a known-rejected artifact
as its top candidate and would not explain why.

## ⛔ RETRACTED 2026-09-05 — this section's conclusion is the opposite of the truth

**Everything from here to the end of the next section is superseded by
[`rgb-dirt-signal-was-registration-2026-09-05.md`](rgb-dirt-signal-was-registration-2026-09-05.md).** Kept in place, not
deleted, because three weeks of work cite it and a reader needs to find the
retraction where they find the claim.

Three things went wrong and each is worth carrying:

1. **The `>= 70 °C` thermal ground proxy is degenerate.** It is ~10 K above the
   real panel/ground boundary (measured optimum 59.3 °C, drifting 51.5-68.3 °C
   across one flight). A crop that is 100% ground reads **0.199**, not 1.0, and
   on sortie 087a the statistic is **flat at zero from 0% ground to 50% ground**
   — so 0.002 is consistent with anywhere in that range. Ground here is 7-9 K
   *hotter* than glass, so the sign was right; the rail was placed above the
   population it was meant to select. **That is the third absolute-°C rail in
   this codebase to fail that way** (see #719).
2. **The `-0.082` correlation licenses nothing.** Its dependent variable's
   ceiling against a *perfect* ground label is r = +0.119, its partner was
   measured at AUC 0.441, and the effective 95% CI at 72 crops from 6 frames
   (ICC 0.231, ~20 independent observations) is **[-0.51, +0.37]**. A perfectly
   registered simulation returns r <= -0.082 in 10.3% of runs.
3. **"16 of 72 modules >20% ground" does not reproduce** — 8/415, 3/448 and
   22/1275 on three separate re-measurements, Wilson intervals disjoint from
   22.2%. And that tail is mostly *reflections on modules*, not ground.

⇒ The defect was **a translation after all** — the two cameras do not fire
together, ~96 visible px at cruise (#810-#812). The memo's own PR-1 refutes the
"scale" half (k = 0.998 against a control at 1.013) and its own PR-2 refutes the
"not a translation" half. Correcting it drops the RGB crop's dirt fraction from
0.2985 to 0.0314, and lifts the ground gate's own feature from AUC 0.441 to
0.775 against operator labels.

---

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

## 🟢 PR-2 RESULT (2026-08-13): a fixed BORESIGHT, not parallax

PR-1 cleared scale. The remaining error is a translation, and it is now measured
— on flights flown for the purpose on 2026-08-13 (`DJI_202608131419_006`,
`DJI_202608131549_008`).

Flight 006, hovering, filtered to horizontally AND vertically stationary frames
(`|vz| < 0.05`, because it is a climb-and-pause ladder):

| altitude, hovering | n | offset |
|---|---|---|
| **18–22 m** | **78** | **24.0 px** |
| **28–32 m** | **42** | **25.3 px** |

**Flat from 20 to 30 m.** That is the discriminator: parallax scales as 1/range,
so a 50% increase in altitude should drop it by a third. It does not move.
(A 15–18 m bin exists but never had more than n=2 and is not cited.)

⇒ **The offset is a fixed boresight misalignment (~0.5°) between the thermal and
visible cameras, not a range-dependent parallax error.** PR-3 can correct it with
a constant, with no per-frame range term.

At 20 m, 26–28 px is 18–20 cm on the ground, or **~17% of a module width** — and
a 1.13 m module spans only ~161 visible px at that height. That is the mechanism
behind the original observation of RGB crops holding 19.3% dirt while the thermal
crops held 0.2% ground.

### 🔴 BUT THE BORESIGHT IS NOT REPRODUCIBLE BETWEEN FLIGHTS

Measured on every eligible frame of four separate 18–22 m hovers:

| flight | n | dx | dy |
|---|---|---|---|
| 004, 2026-08-12 | 116 | **−20.0** (sd 2.6) | +16.0 (sd 2.2) |
| 005, 2026-08-13 | 141 | **−20.0** (sd 1.4) | +12.0 (sd 1.4) |
| 006, 2026-08-13 | 90 | **+0.0** (sd 6.3) | +24.0 (sd 7.2) |
| 007, 2026-08-13 | 0 of 550 | — | — |

Two flights agree tightly on `dx = −20`; a third, taken **8 minutes after 005**,
says `dx = 0`. Within-flight scatter is 1.4–7.2 px, so the ~20 px disagreement
is a between-flight systematic, not noise. Ruled out: vertical speed (006 gives
`dx = 0` at every `|vz|` band), gimbal yaw (005 and 004 differ by 15° and agree;
005 and 006 differ by 9° and do not), and the day.

⛔ **THIS BLOCKS THE FIX.** The disagreement (~20 px) is the same size as the
quantity being corrected (24–26 px), so a constant boresight correction would be
right for two flights and wrong by its own magnitude on the third — worse than
no correction at all. Do not implement one until this is explained.

🔑 007 refusing all 550 frames is the guard working as intended, not a failure:
it is a pairing hover over the marked module with no vehicle, road or array edge
in view, so the scene is purely periodic and the answer is genuinely
undetermined.

Untested candidates for the systematic: NUC/FFC state at capture (some
microbolometers shift the image on flat-field correction), gimbal pitch trim
(−90.0 vs −89.9), and which modules occupy the frame.

### The speed term is real but NOT pinned

`dy` grows with ground speed — 28 px hovering, rising to ~136 px near 5.5 m/s.
Two independent fits disagree on the slope (**+9.7** px per m/s from flight 006,
**~+20** from flight 008), on thin bins. Consistent with capture-timing skew
between the thermal and visible exposures, but ⛔ **do not implement a speed
correction from these numbers.**

⚠️ **The reverse-heading pass did not discriminate, and the protocol was at
fault.** The aircraft yaws to face its direction of travel, so the camera rotates
with it and the motion direction in IMAGE coordinates never reverses. A real test
needs the same ground track flown both ways with **yaw locked** — i.e. flying
sideways one way.

### Two guards the method needs, both learned from failures

1. **`MIN_MATCH_RATIO`** — an array is periodic, so a translation against it is
   determined only MODULO the row pitch. Unguarded, matching returned `|d|`
   clustered at 822 px with `dx` alternating **+820 / −820**, and a median of
   +28 px that was two opposite-signed clusters cancelling.
2. **`MAX_OFFSET_PITCH_FRACTION`** — the ratio guard tests whether ONE peak
   dominates; it cannot tell WHICH lattice cell that peak sits in. A 4-frame bin
   returned `dx = −852 px` (≈ one row pitch) while passing the ratio test. Past
   half a pitch the answer is reported as unmeasurable.

🔑 The template must be the **thermal image**, not the module mask. With the mask,
the non-periodic features that break the ambiguity — a vehicle, a road, an array
edge — are in the FRAME but not in the thing being matched: 86 of 87 boundary
frames came back ambiguous. Switching to the thermal image resolved them.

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

⛔ **PR-2/PR-3 BELOW ARE SUPERSEDED (2026-08-13).** The mapping cannot be fixed
with a constant: the offset **drifts within a single flight**, 0 → −20 px at
fixed altitude and gimbal yaw, and a per-frame estimate is unavailable on
production scenes (flight 007: 0 usable frames of 550 over mid-array). The gates
must instead stop depending on registration —
see [`registration-robust-rgb-gates-2026-08-13.md`](registration-robust-rgb-gates-2026-08-13.md).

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

- [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) — the RGB-as-detection idea.
- [`submodule-diode-detection-2026-08-12.md`](submodule-diode-detection-2026-08-12.md) — its shape pass surfaced this, and
  its dirt filter is unsound until this is fixed.
- [`rgb-shadow-gate-2026-08-12.md`](rgb-shadow-gate-2026-08-12.md) — ⛔ **do not start that arc first.** It adds a
  THIRD RGB-indexed gate on top of a mapping that is known broken.
