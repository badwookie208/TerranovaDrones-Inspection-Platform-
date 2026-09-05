from __future__ import annotations

"""Per-detection crop thumbnails for the review-queue adjudication card.

The production detector computes each defective module's crop to classify it, then
returns only WGS84 geometry — the pixels are discarded, so a real run's detections
carry no image and the Review queue has nothing to show. This module saves, per
defective module, a **thermal** crop (the °C array colorised) and, when the sibling
visible frame is available, an **RGB** crop of the same module — so the operator
adjudicates on the actual defect, not just numbers. The saved crops double as the
labelled training data the queue→corpus append will need.

Thermal↔RGB mapping is APPROXIMATE. The DJI M3T's thermal (640×512, ~46°×37° FOV)
and wide (4000×3000, ~70°×56° FOV) cameras are co-located but see different fields
of view; the thermal frame is a narrower, centred view inside the wide frame. We
map a thermal pixel box to the visible frame by the FOV ratio about the centre —
good enough to show the operator the right module in RGB, NOT survey-grade
registration (no parallax/lens-distortion correction; the arc's thermal↔RGB
alignment work hit a ~82% floor from per-frame pose jitter). Treat the RGB crop as
a visual cross-reference, the thermal crop as the measurement.
"""

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

#: DJI M3T camera fields of view (degrees), derived from sensor/focal geometry:
#: thermal 7.68×6.14 mm @ 9.1 mm ⇒ ~45.8°×37.3°; wide 4/3 @ ~12.3 mm ⇒ ~70.2°×55.8°.
#:
#: ⚠️ RETAINED FOR REFERENCE ONLY — the mapping no longer uses them.
#: See :data:`_THERMAL_TO_VISIBLE_RATIO`.
_THERMAL_HFOV, _THERMAL_VFOV = 45.8, 37.3
_WIDE_HFOV, _WIDE_VFOV = 70.2, 55.8

#: Thermal→visible pixel ratio at native resolutions (thermal 640×512, wide
#: 4000×3000). MEASURED, because every derivation of it disagrees with the
#: image and with the others.
#:
#: 🔴 THE OLD MAPPING USED THE WRONG OPTICAL MODEL, and that is where
#: its 4.11% anisotropy came from.
#:
#: It converted a pixel offset to an angle LINEARLY (`deg = px * FOV/npx`) and
#: back again. That is the EQUIDISTANT (fisheye) projection. These are
#: rectilinear lenses, where image position is `f_px * tan(theta)` — and for two
#: cameras sharing an optical axis the tangents CANCEL exactly:
#:
#:     x_v = f_v * tan(atan(x_t / f_t)) = x_t * (f_v / f_t)
#:
#: ⇒ **the exact mapping is a single scale, with no trigonometry in it at
#: all.** The old form was an approximation to a relationship that is already
#: linear, and because `tan` is nonlinear the approximation error differs
#: between axes with different FOVs: it produced **x 4.0776 against y 3.9168**,
#: a 4% aspect distortion that no pair of coaxial square-pixel cameras can have.
#:
#: ⚠️ The FOV constants themselves are NOT the fault, and each pair is
#: internally consistent — thermal implies a focal length of 757.5 px on x and
#: 758.5 on y (square pixels, as required), wide 2845.7 and 2833.0. The model
#: around them was wrong. Nothing measured the result, and it shipped.
#:
#: Three independent determinations, none needing altitude or absolute GSD:
#:
#:     local-offset 3x3 sub-blocks   3.956   16 frames / 85 cells  <- USED
#:     pitch ratio at frame centre   3.957
#:     panel-mask registration      3.948   +/- 0.029   n=30
#:     module-seam period ratio     3.9321  IQR [3.907, 4.001]  n=40
#:     exact rectilinear f_v/f_t  3.7565  from the FOVs above
#:     camera intrinsics (EXIF)   3.6573                      <- REJECTED
#:     this file, before          4.0776 (x) / 3.9168 (y)     <- REJECTED
#:
#: ⚠️ Note the exact model on the stated FOVs gives 3.7565, still 4.5%
#: below what the image shows. So the FORM is now right and one constant behind
#: it is still off: the measurement implies a wide HFOV of **67.8 deg, not
#: 70.2**. Rather than back-solve a FOV nobody measured, the scale is taken
#: from the image directly.
#:
#: The first is the RATIO OF THE SAME PHYSICAL FEATURE'S PERIOD in the two
#: images, so it needs neither camera's GSD and cancels altitude — it is exactly
#: the quantity this mapping wants, measured without the intrinsics chain that
#: disagrees with it. Reproduced 2026-09-04 (`terranova-workbench/scripts/
#: pitch_pair.py 40`): p50 3.9321. 3.94 is the pooled value of the two
#: measurements, which agree to 0.4%.
#:
#: ⚠️ THE INTRINSICS DISAGREEMENT IS UNRESOLVED and is not this
#: constant's problem. Both EXIF chains are internally self-consistent and
#: predict 3.657; the image says 3.93. `docs/scoping/crop-registration-
#: 2026-08-12.md` records the same gap on absolute GSD, and a ground tape
#: measure on one module settles it. What is NOT in doubt is that the thermal
#: dips and the RGB seams are the same physical feature — the table-joint test
#: put both modalities at 1.00 pitch from a joint (thermal 1.004 n=207, RGB
#: 1.046 n=269), where a half-module error would sit at 0.50.
#:
#: ⛔⛔ THIS DOES NOT FIX THE REGISTRATION, and must not be described
#: as having done so. It corrects the SCALE and the projection MODEL. The
#: dominant term in this arc is the OFFSET — measured drifting 0 → −20 px
#: within a single flight, cause unknown after seven investigations — and
#: nothing here touches it.
#:
#: Checked by eye on the six most edge-of-frame detections in the corpus, where
#: the correction is largest (`terranova-workbench/out/mapping_visual.png`):
#: old and new RGB crops differ by a visible but modest shift, and in most
#: pairs the thermal crop and BOTH RGB crops still show different scene
#: content. An 11 px scale correction does not close a 20+ px offset.
#:
#: ✅ VERIFIED END TO END, 2026-09-05 — this supersedes the
#: "not demonstrated" caveat this comment carried on the day it shipped.
#: Paired within-frame comparison at MATCHED template size (the old and new
#: mappings produce different patch extents, so unmatched peaks are not
#: comparable), scored by `crop_registration.thermal_in_visible_grid` +
#: `matchTemplate`, with a null arm (the new template against a DIFFERENT
#: frame's visible image):
#:
#:     dataset        peak delta (new-old)   95% CI              better on
#:     087 sortie 3   +0.0419               [+0.0355, +0.0482]   54 of 55
#:     block 072      +0.0225               [+0.0162, +0.0288]   57 of 58
#:     087 sortie 1   +0.0125               [+0.0097, +0.0153]   50 of 56
#:
#: 161 of 169 frames improve, three flights, two sites, two dates, every CI
#: excluding zero (sign-test p < 1e-9 each). The null arm's peak sits at
#: 0.18-0.38 against 0.43-0.51 for both real arms, so the match is real rather
#: than an artifact of the estimator.
#:
#: ⚠️ TWO EARLIER VERIFICATION ATTEMPTS FAILED, and the reasons are
#: worth keeping. (1) Cross-correlating thermal and warped-RGB edge profiles
#: returned median |lag| 20.0 px out of a ±40 px search, which is exactly what
#: a uniform random lag gives — that is refuted approach #1 in this arc, and it
#: was re-run by mistake. (2) `ml/eval/solar/thermal/crop_registration.py`, the
#: instrument that DOES carry a control, yields zero `ModuleCrop`s on these
#: frames, so it could not be pointed at the change. The axis it validates
#: (across-row, k = 0.998) is in any case the one that was already right; the
#: axis corrected here is the one its own docstring marks UNCONTROLLED.
#:
#: ⇒ What made the third attempt work: comparing the two mappings WITHIN each
#: frame at matched template size, instead of trying to measure an absolute
#: offset. Scene difficulty varies far more than the mapping does, so pairing
#: cancels the term that had been swamping the signal — and the question
#: "which mapping matches better" is answerable on data where "what is the
#: offset" is not.
#:
#: ⛔ The OFFSET is still unmeasured and unfixed. On 087 sortie 1 the
#: match ratio (1.022) is indistinguishable from the null (1.025), so that
#: scene does not determine a translation at all; 0 of 142 frames clear the
#: anti-aliasing guard. A scale error is also a position-dependent offset, so
#: this may have removed part of the "0 → −20 px drift" — but the drift itself
#: remains unmeasurable on this data with this instrument.
#: ⭐ 3.956 RATHER THAN 3.94, and the reason is CONVERGENCE, not any
#: single measurement. Three independent methods land at 3.948-3.957, and a
#: sweep of the ratio through the production code path -- paired within-frame,
#: matched template size, capture-skew corrected, site GSD applied, 45 frames --
#: peaks at 3.956 with both neighbours below it:
#:
#:     3.900  0.47718      3.948  0.48888
#:     3.920  0.48433      3.956  0.48898   <- peak, interior
#:     3.932  0.48697      3.970  0.48794
#:     3.940  0.48819      4.020  0.47168
#:
#: ⚠️ THE SWEEP CANNOT SEPARATE 3.956 FROM 3.94 ON ITS OWN: the
#: winner beats the incumbent on 26 of 45 frames, sign-test **p = 0.186**. The
#: curve rules out 3.90 and 4.02 decisively and is FLAT across 3.94-3.97. So
#: this change is justified by three methods agreeing plus a peak that is never
#: worse -- not by a demonstrated improvement, and it should not be quoted as
#: one.
#:
#: 🔑 The module-seam period ratio (3.9321) is the OUTLIER of the four,
#: and the sweep ranks it BELOW the incumbent. It was the value this constant
#: was originally set from. Its own IQR [3.907, 4.001] contains 3.956.
#:
#: Worth ~10 visible px = 2.6 thermal px at the frame corner, zero at centre.
_THERMAL_TO_VISIBLE_RATIO = 3.956

#: Identity of the THERMAL->VISIBLE mapping that produced a warped RGB crop.
#: Hand-bumped for any change to `_map_thermal_pt_to_visible`, the skew
#: correction, or the crop's visible extent.
#:
#: 🔴 WHY THIS EXISTS, AND WHY IT IS NOT PART OF `crop_grid_version`.
#: `crop_grid_version` answers exactly one question -- *is this `module_key`
#: still valid?* -- and all three of its components (semver, dims, gsd) move
#: `index_in_row`. #808 (projection model), #815 (ratio 3.94 -> 3.956) and #812
#: (capture skew, ~96 visible px) moved the warped RGB crop by ~85 visible px
#: and did not touch `module_crops.py` at all, so the grid string is correctly
#: byte-identical across them.
#:
#: But 13 of the artifact rejector's 54 features are read off that crop,
#: `is_specular_reflection` DELETES a record on it, and `save_bgr_crop` writes
#: the PNG an operator adjudicates against. Measured across the change on 415
#: crops: whole-crop dirt 0.2985 -> 0.0314, dirt at the footprint 0.2489 ->
#: 0.0011. Nothing in the pipeline could see any of it.
#:
#: ⛔ Folding this into `crop_grid_version` was considered and REJECTED: it
#: would refuse 1,251 of 1,277 block-087 adjudications for a change that
#: re-keys zero modules, and it is not even available -- `verdicts
#: .may_carry_across_grid` requires an identical `_grid_tail`, and the tail is
#: defined as the identity half. See
#: `docs/scoping/rgb-dirt-signal-was-registration-2026-09-05.md`.
VISIBLE_MAPPING_VERSION = "1.0.0"


def visible_mapping_version(skew_applied: bool) -> str:
    """Identity of the mapping that produced a warped RGB crop.

    ``viscrop-<semver>+ratio:<r>+skew:<xmp|none>``.

    ⚠️ **`skew:none` is WRITTEN, not omitted** -- the opposite of
    `crop_grid_version`'s `+gsd:` rule, and deliberately. There, an omitted
    component keeps an uncalibrated site's string byte-identical to what it was
    before the component existed, so adding it invalidates nothing. Here the two
    states are not "same as before" and "extra information": they are two
    DIFFERENT mappings ~96 visible px apart, and a run mixes them frame by frame
    because `capture_skew_offset_px` returns ``None`` on an unreadable XMP.
    Measured on this flight: 165 of 3,638 frames (4.5%) resolve no ``_V``
    sibling at all. Omitting the component would make an uncorrected crop
    indistinguishable from a corrected one, which is the whole defect this
    stamp exists to close.

    `warp_visible_to_crop` already states the principle for the value; this
    states it for the record.
    """
    return "%s+skew:%s" % (visible_mapping_code_version(),
                           "xmp" if skew_applied else "none")


def visible_mapping_code_version() -> str:
    """The half of the mapping identity the CODE fixes, with no per-frame part.

    ``viscrop-<semver>+ratio:<r>``. Split out because the two halves answer
    different questions and are checked in different places:

    * this half is identical for every frame in a run, so it is what a trained
      checkpoint can be compared against at LOAD time;
    * the ``+skew:`` half varies frame by frame (4.5% of block-087 frames have
      no readable ``_V`` sibling), so it can only be checked per RECORD.

    Comparing the whole string at load time would make every checkpoint refuse,
    since no single run has one value.
    """
    return "viscrop-%s+ratio:%.4f" % (VISIBLE_MAPPING_VERSION,
                                      _THERMAL_TO_VISIBLE_RATIO)


#: What a record or checkpoint that carries no mapping stamp is TAKEN to mean.
#: ⚠️ Never "matches whatever is running" -- the same rule
#: `tnv/verdicts.py` applies to a missing `crop_grid_version`. Everything
#: written before this stamp existed was produced by the pre-#812 mapping, and
#: reading absence as agreement is exactly the check that cannot fail.
PRE_STAMP_VISIBLE_MAPPING = "viscrop-0.0.0+pre-skew"

_RATIO_AT_THERMAL_W, _RATIO_AT_VISIBLE_W = 640, 4000

#: Where thumbnails are written (relative to the site's ``analysis/`` dir) and the
#: prefix the stored ``thermal_thumbnail`` / ``rgb_thumbnail`` paths carry, so the
#: operator GUI resolves them against ``<site>/analysis/``.
THUMBNAIL_SUBDIR = "thumbnails"

_OUT = 256  # crop thumbnail is 256×256 (matches the classifier crop size)

# Sun-glint / specular-reflection discriminators, from the 2026-07-23 thermography
# analysis of the real 2026-07-14 Permian flight: normal modules read HSV V≈138 /
# S≈68 under the thermal-hot region; genuine glint reads V>225 / S<20 (near-white,
# saturation-collapsed). The separation is wide, so the false-drop risk on a real
# hot module is near zero.
#
# ⛔ REMOVED 2026-08-25 — `_GLINT_PEAK_C_NONPHYSICAL = 85.0` ("silicon cell can't
# exceed ~85-90 °C") and `_GLINT_PEAK_C_MIN = 75.0`. Both were ABSOLUTE rails in
# a gate that decides whether a finding reaches a customer, and both were wrong:
# 85 °C is not a ceiling for a reverse-biased hot-spotted cell (it is where the
# most SEVERE faults live), a resolved specular glint saturates rather than
# reading 90-120 °C, and the rail's coverage moved with ambient and NUC phase —
# 12.26% of detections crossed it on the measured ±6.5 K sawtooth alone. Do not
# reintroduce a temperature threshold here; see `is_specular_reflection`.
#
# The gate is now relative. This band defines the hot footprint against the
# DETECTION's peak (`peak_temp_c`), falling back to the crop maximum only when no
# peak is supplied — a rigid per-frame NUC offset shifts both equally, so the
# sawtooth cancels either way.
#
# ⚠️ An earlier cut anchored on the crop maximum unconditionally and was REVERTED
# in review as a measured regression: a 4 px glint elsewhere in the crop became
# the anchor and deleted a 3,600 px 20 K defect. Two prose sites still described
# that reverted version; corrected 2026-08-26.
_GLINT_FOOTPRINT_BAND_K = 2.0      # footprint = within this of the DETECTION's peak
#: A specular highlight is a LOCAL excess over its own surroundings. Without
#: this, any uniformly bright crop — snow, a white TPO membrane, a blown-out
#: exposure — reads as glint, and so does a bird dropping (a white deposit over
#: a warm spot), which is a REPORTABLE IEC soiling anomaly rather than an
#: artifact. Both were suppressed until this was added.
_GLINT_V_EXCESS_MIN = 40           # footprint must out-brighten its background by this
#: 🔴 ...UNLESS the footprint is at the sensor's WHITE RAIL, which bypasses the
#: excess test entirely. A clipped white patch IS a specular highlight whatever
#: its background does.
#:
#: Without this bypass the locality guard fires HARDEST ON THE STRONGEST GLINTS,
#: which is the opposite of its intent: a real specular return blows out the
#: WHOLE crop, so `median(V_footprint) - median(V_background) ~ 0` and the guard
#: vetoes. Measured on 5,639 real module crops — of 86 unambiguous saturated
#: specular artifacts (median |dT| 17.4 K, peak up to 241 C), the guard blocked
#: **68 of them, and blocked zero for any other reason**. Recall on that class
#: was 79% before the guard and 21% after.
#:
#: Measured: real glint reads V_med 255 / S_med 0-1 with no tail; the white
#: aluminium module FRAME reads V_med ~229 / S_med ~20. The rail separates them.
#:
#: ⚠️ **THE BYPASS REOPENS, FOR CLIPPED CROPS ONLY, THE HOLE THE EXCESS GUARD WAS
#: ADDED TO CLOSE** — a genuinely blown-out crop (snow, a white membrane, haze)
#: has no local excess AND is at the rail, so it now reads as glint. Verified
#: against synthetic nulls. That is the right trade HERE — a Permian tracker
#: array has none of those confusers, and precision measured UP (53.0% -> 72.4%)
#: — but it is a SITE-GENERALISATION exposure, not a solved problem.
#: `project-multi-site-generalisation` already names contrast polarity as the
#: first thing to measure at site #2; add this to that list.
#:
#: ⚠️ These four constants were tuned against the same 156 operator-labelled
#: reflections they are scored on, so the 64.4% recall carries an unmeasured
#: optimism. The cheap correction is a frame-disjoint cross-fit (GroupKFold over
#: 731 `source_frame_name` groups) — pure compute, no new labels.
_GLINT_RAIL_V_MIN = 250
_GLINT_RAIL_S_MAX = 10
#: At ~3 cm GSD a specular lobe does not cover a 1.13 x 2.28 m module. A
#: footprint that is most of the crop means the crop is bright, not reflecting.
#: 🔴 0.35 -> 0.75, measured. "A specular lobe does not cover a whole module" is
#: false at this site: 41% of the 156 operator-labelled reflections have a
#: footprint over 0.35 of the crop, p90 = 0.99. At a low sun angle a whole module
#: washes out. The old value discarded 64 of 156 known reflections for free.
_GLINT_MAX_FOOTPRINT_FRAC_OF_CROP = 0.75
_GLINT_V_MIN = 225                 # near-white value (HSV V) of a specular highlight
_GLINT_S_MAX = 45                  # saturation collapses at a specular highlight
#: 🔴 0.25 -> 0.50. Removing the 75 C floor exposed the gate to the 70% of
#: detections it never used to see, and the brightest thing down there is not
#: glint — it is the white aluminium module FRAME and mounting rail. Those come
#: through this branch at a median spec_frac of 0.44 against 1.00 for real glint,
#: so 0.50 separates them. Measured: 59 white-frame false suppressions -> 25.
_GLINT_FOOTPRINT_FRAC = 0.50       # min fraction of the hot footprint that is specular

#: 🔴 THE SIZE VETO. Bright is not enough: the white aluminium frame a module is
#: bolted into clips the sensor exactly as a sun lobe does. This guard asks how
#: much bright area there is per unit of its length — normalised by the crop's
#: own long side, so the constant cannot move with `out_hw`.
#:
#: ⛔ IT IS NOT A SHAPE TEST, though an earlier version of this comment said it
#: was ("a lobe is an AREA, a frame is a LINE") and named elongation as the thing
#: it improved on. The field data refutes that outright, and the refutation is
#: kept because the story was so plausible:
#:
#:     1/elongation — the literal line-vs-blob statistic:  glint  0.695
#:                                                         ground 0.710  INVERTED
#:     82% of firings have the component's long side CLAMPED at the crop edge, so
#:     this reduces to bright-area-fraction there: r = 0.985 between the two.
#:     Raw area, carrying no shape term at all, reproduces every number below.
#:
#: The synthetic rails and discs it was first tested against matched the story
#: rather than the field; a fixture drawn from the hypothesis cannot test it. What
#: the field actually contains is thin members CROSSING the crop — two 9 px
#: members simulate to thickness 17.68 / fill 0.069 against a measured worst-case
#: false fire of 17.77 / 0.069. So 20 px is not "several times a frame member": it
#: is 2.2 of them, and a crop holding three scores 26.4 and passes. #728 moved the
#: crop inset 0.12 -> 0.06, which raised members-per-crop. Watch this constant.
#:
#: ⛔ AND THE ANCHOR THAT ONCE JUSTIFIED 20 PX WAS INADMISSIBLE. It read a length
#: off the crop's short-axis scale; `module_crops.py` warps a 1.13 x 2.28 m module
#: onto a SQUARE grid and says in terms: the scale is anisotropic, "do not reuse
#: this for a distance, a length, or a projection". 20 px is 88 mm or 178 mm
#: depending on orientation. The value stands on its measured stability instead —
#: a frame-disjoint cross-fit (GroupKFold over `source_frame_name`) refits to
#: 19.2-23.5 and puts total fitting optimism at ONE firing in 87.
#:
#: Scored on the full production crop path over the 1,275 operator adjudications
#: of the 2026-08-11 Permian flight, paired on the same crop, veto toggled
#: (baseline = the gate as merged in #719):
#:
#:     real defects no longer deleted as glint    10/432 -> 2/432
#:     reflection catches retained                86/146 -> 84/146
#:     ground crops still held by THIS gate           16 -> 0
#:
#: ⚠️ THE THIRD ROW IS NOT A BENEFIT — it was first written up as this change's
#: strongest result, and it is not one. Those 16 are crops the operator rejected
#: as GROUND, which this gate was suppressing for the wrong reason. The row
#: measures WHICH GATE suppresses, not WHETHER anything is suppressed, and
#: `is_ground_crop` catches 0 of the 16.
#:
#: ⛔ BUT `is_ground_crop` IS NOT THE END OF THE CHAIN, AND TWO SUCCESSIVE
#: READINGS OF THIS STOPPED THERE. The learned `artifact_rejector` suppresses
#: downstream in `tnv.analyze`, and on this population it separates the two
#: classes completely:
#:
#:     the 8 real defects      score 0.000 - 0.019   -> all 8 DELIVERED
#:     the 18 rejected crops   score 0.463 - 0.999   -> 15 suppressed, 3 through
#:                             (threshold 0.734, the owner's 10% cost)
#:
#: A 24x gap, with every real defect below every artifact. So the customer-facing
#: trade is +8 real defects for +3 ground artifacts, ~2.7:1 IN FAVOUR — not the
#: 1:2.25 against that a `_gated_module_verdict`-only trace reports. The review
#: queue does carry all 18, because a suppressed finding stays in the queue by
#: design; the adjudication cost is real and the DELIVERY cost is three crops.
#:
#: 🔑 The general lesson, which cost two wrong write-ups: in a pipeline with
#: gates at more than one LAYER, "run the chain to its end" means the end of the
#: PIPELINE, not the end of the FUNCTION you are editing. Both readings stopped
#: at the last gate in this file.
#:
#: ⚠️ One flight, one sun angle, and the constant is now COUPLED to the brightness
#: gate above it — which changed twice this month. 40% of operator-labelled
#: reflections that the gate does NOT currently fire on are below this floor, so
#: any loosening upstream pulls them into range and this veto releases them.
#: Re-measure the two together, never one alone. A 27% shift in bright-component
#: area closes the separation entirely.
_GLINT_MIN_LOBE_THICKNESS_FRAC = 0.078
#: The lobe mask uses the LOOSE pre-2026-08-25 spectral band on purpose: this is a
#: SIZE probe, not a spectral gate, and the tight 250/10 rail fragments a real lobe
#: at its dimmer margin, shrinking the very measurement being taken.
#: ⚠️ Deliberately the SAME numbers as `_GLINT_V_MIN`/`_GLINT_S_MAX`, which is what
#: makes the abstention branch below unreachable. Read the note there before
#: decoupling them.
_GLINT_LOBE_V_MIN = 225
_GLINT_LOBE_S_MAX = 45

# Ground / bare-desert discriminators, from the 2026-07-24 field analysis of the
# real flight: ~40% of flagged hotspots are hot desert ground the -candidate
# segmenter masked as "panel rows". Dark module glass stays dark blue-grey in RGB
# even when thermally hot (RGB colour is temperature-independent), so a warm-hued
# (tan/brown), bright, saturated footprint is dirt, not a module — a baseline-temp
# ceiling was refuted (it drops real hot modules AND misses cool ground). Measured:
# ground crops median HSV V≈156 / dirt-fraction 0.52; module crops V≈87 / ≈0.09.
_GROUND_HUE_MIN, _GROUND_HUE_MAX = 5, 35   # OpenCV hue (0-179): tan/brown desert
_GROUND_SAT_MIN = 50
_GROUND_VAL_MIN = 100
_GROUND_WHOLE_CROP_FRAC = 0.55     # whole crop is dirt -> ground outright
_GROUND_FOOTPRINT_FRAC = 0.5       # the hot footprint itself sits on dirt (loose box)

# Second, dimmer dirt band: ground lying in the INTER-ROW SHADOW (2026-08-02).
# `_GROUND_VAL_MIN = 100` made the gate blind to it — measured over 24 real frames,
# 32.6% of ground pixels are too dark to qualify, and 9.2% of crops verified to hold
# no panel at all survived the gate as a result.
#
# The V floor is not arbitrary and is NOT simply lowered: hue is meaningless in a
# near-black pixel, and module GLASS is dark too. At V<100 the two populations
# overlap badly (dark glass median hue 114, dark ground 50, but their 10-90 ranges
# nearly coincide), so this band is deliberately narrow and keeps the SAME hue
# window — it only relaxes saturation and brightness, and stops well short of black.
#
# Earned on both controls, 25 frames (`shadow_rule_eval`):
#   crops verified 100% ground -> rejected  90.8% -> 97.2%
#   crops verified ~100% panel -> rejected   0.5% ->  0.5%   (unchanged)
# The second row is the one with teeth: a wrongly rejected module is an
# UN-INSPECTED module — it emits no detection and so cannot appear in any count of
# what went wrong. This band is allowed to exist only because that number did not
# move. If a future change lifts it, revert rather than retune.
_GROUND_SHADOW_SAT_MIN = 30
_GROUND_SHADOW_VAL_MIN = 25


def _rel(base: str, kind: str) -> str:
    return f"{THUMBNAIL_SUBDIR}/{base}_{kind}.png"


def save_thermal_crop(temp_crop_c: np.ndarray, thumbnail_dir: Path, base: str) -> Optional[str]:
    """Colorise a module's °C crop and save it. Returns the analysis-relative path,
    or None on failure (best-effort — a thumbnail must never sink a detect run)."""
    try:
        import cv2

        arr = np.asarray(temp_crop_c, dtype=np.float32)
        # Per-crop robust contrast stretch (p2–p98) so a mild module still reads.
        lo, hi = np.percentile(arr, 2), np.percentile(arr, 98)
        if not np.isfinite(lo) or not np.isfinite(hi) or hi - lo < 1e-6:
            lo, hi = float(arr.min()), float(arr.max() or lo + 1.0)
        norm = np.clip((arr - lo) / (hi - lo + 1e-9), 0.0, 1.0)
        u8 = (norm * 255).astype(np.uint8)
        colored = cv2.applyColorMap(u8, cv2.COLORMAP_INFERNO)
        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(thumbnail_dir / f"{base}_thermal.png"), colored)
        return _rel(base, "thermal")
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("thermal crop thumbnail failed for %s: %s", base, exc)
        return None


def thermal_visible_capture_skew_px(
    dt_s: "Optional[float]",
    ground_speed_m_per_s: "Optional[float]",
    gsd_visible_m_per_px: "Optional[float]",
) -> "Optional[float]":
    """Platform motion between the thermal and visible exposures, in visible px.

    🔴 THE TWO CAMERAS DO NOT FIRE TOGETHER, and this is the offset
    this arc has been chasing since 2026-08-12.

    Measured on block 087 sortie 1 (`drone-dji:UTCAtExposure` on both the
    `_T.JPG` and its `_V.JPG` sibling, 38 frame pairs):

        t_V - t_T   min 44.2   p05 123.2   p50 149.5   p95 167.1   max 188.6 ms
                    sd 21.8 ms
        |v|         p50 4.34 m/s
        => |v| * dt / GSD_rgb = 94 visible px = 23.9 THERMAL px

    ⭐ It reproduces the signature that defeated seven investigations.
    The arc records the offset "drifting 0 -> -20 px within a single flight at
    fixed altitude and fixed gimbal yaw", with vertical speed, gimbal yaw and
    altitude all ruled out. HORIZONTAL speed was never examined, and it
    collapses to zero at every row-end turn while `dt` varies +/-22 ms
    independently of it. An offset proportional to `v * dt` is ~24 thermal px
    at cruise and ~0 in the turns -- which is what was seen and called drift.
    The arc's hover measurements (24.0 px n=78, 25.3 px n=42, flat 20-30 m) are
    the v~0 case, i.e. the fixed boresight with the motion term absent.

    ⭐ REPLICATED on a different flight, site and date, with ZERO free
    parameters. Block 072 (2026-07-31), 6 frames that clear the offset
    instrument's guards:

        predicted from XMP alone   88.9 visible px
        measured by image matching 88.0 visible px
        corr +0.920, permutation p = 0.0145

    ⚠️ n = 6 on the replication, and the fitted slope (1.263) and
    intercept (-25.1 px) are NOT well determined at that n -- it is the median
    point prediction agreeing to 1% that carries the claim, not the
    coefficients. Do not quote the slope.

    ✅ VALIDATED END TO END (the figures below use the RAW GSD and so
    understate the result; with the site calibration it is 96.1 -> 11.3 px,
    88%). Measured the offset with the repo's own
    `measure_frame_offset`, subtracted this prediction, and reported the
    residual -- with a shuffle control, because a prediction unrelated to the
    offset makes the residual LARGER, which is a real way for this to fail:

        block 087 sortie 3   n=75   96.1 px -> 10.7 px residual   89% removed
                                    (24.3 -> 2.7 THERMAL px)
                                    beats 99.6% of shuffled pairings
        block 072            n=18   92.2 px ->  8.4 px residual   91% removed
                                    (23.3 -> 2.1 THERMAL px)
                                    beats 97.2% of shuffled pairings

    Two flights, two sites, two dates. An independent review reached the same
    model on 192 frames and hold-out validated it over 400 random splits: no
    correction 100.0 px median error, single constant 12.0 px, this model
    7.1 px.

    🔑 IN UNITS THAT MEAN SOMETHING. These are VISIBLE-frame pixels;
    the ratio is 3.94 and the module along-row pitch is 37.6 thermal px, so
    a module is ~148 visible px. The in-flight offset is 96 visible px =
    **65% of a module**, and the residual after correction is **7%**.

    ⚠️ AND THE ARC WAS WATCHING THE WRONG AXIS. Its headline
    "drifts 0 -> -20 px" is `dx`, the cross-track component -- 20 visible px is
    5.1 thermal px, 13.5% of a module. The motion term lives on `dy`, along
    track, where the number is 96. Seven investigations chased the small axis.

    ⚠️ MAGNITUDE ONLY. This returns the along-track displacement;
    turning it into a (dx, dy) needs the heading, and the cross-track
    component measured at median +0.0 px (sd 13.0) is under the measurement
    noise. A caller that needs a vector must supply the heading and say so.

    Returns ``None`` when any term is missing -- an unmeasured skew is not a
    zero one, and a caller must not silently apply "no correction" as though it
    had been measured.
    """
    if dt_s is None or ground_speed_m_per_s is None or gsd_visible_m_per_px is None:
        return None
    if gsd_visible_m_per_px <= 0:
        return None
    # 🔴 A PLAUSIBILITY RAIL ON dt_s, because `abs()` is applied to the SPEED
    # and was never applied here -- and the direction logic in
    # `capture_skew_offset_px` assumes the visible fires AFTER the thermal, so a
    # negative dt does not merely shrink the correction, it points it backwards
    # and DOUBLES the offset it exists to remove. That function's own docstring
    # says "a sign error here doubles the offset instead of removing it"; there
    # was no assertion of the sign anywhere.
    #
    # And the magnitude was unbounded. `capture_skew_from_xmp._secs` parses
    # SECONDS-WITHIN-DAY, so a pair straddling UTC midnight yields dt ~ -86400
    # and a magnitude of ~5.5e7 px. That does not fail loudly: the warp is
    # BORDER_REPLICATE, so the crop comes back 100% invented and uniform, and a
    # uniform bright crop reads as a specular reflection.
    #
    # Measured on every real pair inspected: 0.137-0.155 s. The rail is
    # deliberately an order of magnitude looser than that -- it is here to
    # reject the nonsense, not to re-derive the physics.
    dt = float(dt_s)
    if not (0.0 < dt <= _MAX_PLAUSIBLE_CAPTURE_DT_S):
        logger.warning(
            "capture skew dt_s=%.4gs is outside (0, %g]; refusing to derive a "
            "correction from it. A negative dt would point the correction "
            "BACKWARDS and a midnight-straddling one is a parsing artifact, "
            "not a measurement.", dt, _MAX_PLAUSIBLE_CAPTURE_DT_S)
        return None
    return abs(float(ground_speed_m_per_s)) * dt / float(gsd_visible_m_per_px)


def capture_skew_from_xmp(thermal_path, visible_path) -> dict:
    """``{dt_s, ground_speed_m_per_s, ...}`` read from the two frames' XMP.

    ⚠️ Reads the VISIBLE sibling, which the thermal extraction path does
    not currently open. That is the whole reason the skew was invisible: the
    quantity is a DIFFERENCE between two files and every instrument in this arc
    looked at one of them.

    Every field is ``None`` when unreadable; nothing here raises, and nothing
    substitutes a default. See :func:`thermal_visible_capture_skew_px`.
    """
    import re

    def _xmp(p) -> str:
        try:
            b = Path(p).read_bytes()
        except Exception:
            return ""
        i, j = b.find(b"<x:xmpmeta"), b.find(b"</x:xmpmeta>")
        return b[i:j + 12].decode("utf-8", "replace") if i >= 0 and j > i else ""

    def _field(doc: str, key: str):
        m = (re.search(rf'{key}\s*=\s*"([^"]*)"', doc)
             or re.search(rf"<{key}>([^<]*)<", doc))
        return m.group(1) if m else None

    def _secs(t):
        m = re.match(r".*?(\d\d):(\d\d):(\d\d)\.(\d+)", t or "")
        if not m:
            return None
        h, mi, sec, frac = m.groups()
        return int(h) * 3600 + int(mi) * 60 + int(sec) + float("0." + frac)

    td, vd = _xmp(thermal_path), _xmp(visible_path)
    t0, t1 = _secs(_field(td, "drone-dji:UTCAtExposure")), _secs(
        _field(vd, "drone-dji:UTCAtExposure"))
    vx, vy = _field(td, "drone-dji:FlightXSpeed"), _field(td, "drone-dji:FlightYSpeed")
    speed = None
    if vx is not None and vy is not None:
        try:
            speed = float((float(vx) ** 2 + float(vy) ** 2) ** 0.5)
        except ValueError:
            speed = None
    # The angle between the ground track and where the camera is pointing.
    # Small (4.4 deg measured) but it is what puts the cross-track component on
    # the right side of zero.
    crab = None
    gy = _field(td, "drone-dji:GimbalYawDegree")
    if vx is not None and vy is not None and gy is not None:
        try:
            import math
            course = math.degrees(math.atan2(float(vy), float(vx)))
            crab = math.radians(course - float(gy))
        except (TypeError, ValueError):
            crab = None
    return {
        "dt_s": (t1 - t0) if (t0 is not None and t1 is not None) else None,
        "ground_speed_m_per_s": speed,
        "gimbal_yaw_deg": gy,
        "crab_rad": crab,
    }


def capture_skew_offset_px(
    thermal_path, visible_path, gsd_thermal_m_per_px: "Optional[float]",
) -> "Optional[tuple[float, float]]":
    """``(dx, dy)`` in VISIBLE px to add to a mapped point, or ``None``.

    The magnitude is :func:`thermal_visible_capture_skew_px`; this adds the
    DIRECTION, which is what turns the finding into a correction.

    🔴 THE SIGN IS MEASURED, NOT DERIVED. A sign error here doubles the
    offset instead of removing it, so it was determined empirically before
    anything was applied. On block 087 sortie 3, 75 frames that clear the
    offset instrument's guards:

        dy  p50 **+96.0 px, positive on 75 of 75**   sd 23.3
        dx  p50   -4.0 px                            sd 10.0
        predicted magnitude p50 94.0

    The visible frame is exposed ~150 ms AFTER the thermal, so the platform has
    moved on and the same ground point appears displaced. ``measure_frame_offset``
    reports where the content actually is relative to where the mapping puts it,
    so the correction ADDS this vector.

    ⭐ WHY +y IS STABLE ACROSS A BOUSTROPHEDON SURVEY. Alternate flight
    lines fly opposite headings, so a naive "along track" term would flip sign
    every line. It does not, because the aircraft yaws to face travel and the
    gimbal follows -- this arc's refuted approach #7 recorded exactly that
    ("the image-frame motion direction never reverses"), and 75 of 75 positive
    confirms it. The direction is nonetheless COMPUTED from
    ``course - gimbal_yaw`` rather than hardcoded to +y, so a flight flown with
    a locked gimbal does not silently get a correction pointing the wrong way.

    Measured crab on that sortie: course −103.4 deg, gimbal −107.8 deg ⇒ 4.4 deg,
    predicting dx = −96·sin(4.4 deg) = −7.4 against a measured −4.0 ± 10. Same
    sign, same order; the cross-track term is at the measurement noise and is
    included for completeness rather than because it is resolved.

    ✅ THE GSD IS ALREADY SETTLED, and an earlier version of this
    comment said otherwise. It claimed an "~11% unresolved spread" between
    3.02 and 2.716 cm/px and called for a ground tape measure. Both halves were
    wrong:

    * The owner measured the module on 2026-08-30 -- nameplate photo (Jinko
      JKM405M-72HL-V, "2008x1002x40 mm") plus a tape frame-to-frame reading
      39 7/16" x 79" = 1001.7 x 2006.6 mm, agreeing with the datasheet to
      0.3 and 1.4 mm. `sites/.../site.toml` carries `gsd_calibration = 0.894`
      derived from it.
    * 3.02 cm/px is the RAW, uncalibrated GSD. `rjpeg.py` applies the
      calibration at the single point the GSD is produced, so every production
      consumer already sees **2.696 cm/px** -- which is the 2.716 the reviews
      used, to 0.6%.

    🔑 The "discrepancy" was an artifact of a measurement harness that
    called `extract_frame` with a bare `RJPEGExtractionParams()`, omitting the
    site's calibration, and then compared its number against production's. A
    scratch script that bypasses the site config does not reproduce the
    pipeline; it reproduces the pipeline minus whatever the config supplies.

    Measured end to end through the shipped path with the calibration applied:

        |offset| before  96.1 visible px = 24.4 thermal px
        |offset| after   11.3 visible px =  2.9 thermal px   88% removed

    ``None`` whenever any input is missing. An unmeasured skew is not a zero
    one, and a caller must not apply "no correction" believing it measured one.
    """
    import math

    if gsd_thermal_m_per_px is None or gsd_thermal_m_per_px <= 0:
        return None
    meta = capture_skew_from_xmp(thermal_path, visible_path)
    gsd_visible = float(gsd_thermal_m_per_px) / _THERMAL_TO_VISIBLE_RATIO
    mag = thermal_visible_capture_skew_px(
        meta["dt_s"], meta["ground_speed_m_per_s"], gsd_visible)
    if mag is None:
        return None
    theta = meta.get("crab_rad")
    if theta is None:
        # No heading available: fall back to pure along-track. The cross-track
        # term is 4% of the magnitude and at the measurement noise, so this is
        # a small, stated approximation rather than a guess at the main term.
        theta = 0.0
    return -mag * math.sin(theta), mag * math.cos(theta)


def resolve_visible_frame_path(extraction_provenance: dict):
    """Path of the sibling ``_V`` frame, or ``None``.

    :func:`resolve_visible_frame` returns the decoded ARRAY, which is what the
    warp needs -- but the capture skew is a property of the two files' XMP, so
    the path has to survive too. That the path was never kept is a large part
    of why the skew went unnoticed: the quantity is a difference between two
    files and every instrument in this arc held only one of them.
    """
    raw_paths = (extraction_provenance.get("raw_paths")
                 if isinstance(extraction_provenance, dict) else None)
    if not raw_paths:
        return None
    for p in raw_paths:
        ps = str(p)
        if "_T.JPG" in ps.upper() or ps.upper().endswith("_T.JPG"):
            for a, b in (("_T.JPG", "_V.JPG"), ("_t.jpg", "_v.jpg"),
                         ("_T.jpg", "_V.jpg")):
                swapped = ps.replace(a, b)
                # 🔴 `replace` on a case that does not match is a NO-OP,
                # so `cand` comes back as the THERMAL path -- which exists, and
                # would be returned as its own visible sibling. The skew would
                # then be computed between a file and itself: dt exactly 0, a
                # correction of exactly 0 px, and a confident "measured" that
                # says the two cameras fired together. Caught by a test that
                # asked for a frame with no sibling.
                if swapped == ps:
                    continue
                cand = Path(swapped)
                if cand.is_file():
                    return Path(ps), cand
            # 🔴 THE EXACT NAME MISSES ON 4.5% OF FRAMES, and until 2026-09-05
            # that meant NO RGB CROP AT ALL for them -- both RGB gates failing
            # open, 13 of the rejector's 54 features NaN, and no thumbnail for
            # the operator to adjudicate against. Silently, per frame.
            #
            # The cameras do not fire together (~150 ms), so a pair whose
            # filename stamps land either side of a clock tick differs in the
            # TIMESTAMP field while the 4-digit index still matches:
            #
            #     DJI_20260811141936_0009_T.JPG
            #     DJI_20260811141935_0009_V.JPG   <- same index, 1 s earlier
            #
            # Measured over 3,638 frames on three sorties: 165 (4.54%) miss the
            # exact name, EVERY one has exactly one index candidate, and the
            # true deltas are -1 s on 163 and +1 s on 2.
            #
            # ⭐ The pairing is confirmed by a source the filenames cannot
            # reach: `capture_skew_from_xmp` on these fallback pairs reports
            # dt_s = 0.137 and 0.155 s, indistinguishable from the 0.141 s of
            # an exact-name control. They are genuinely the right partners.
            #
            # ⚠️ And the filename order is OPPOSITE to the exposure order --
            # the visible file is stamped a second EARLIER while its XMP
            # `UTCAtExposure` is ~150 ms LATER. So the filename timestamp is
            # not the capture time and must never be used as one; that is why
            # the rail below is a loose plausibility bound and not a model of
            # the offset.
            got = _sibling_by_frame_index(Path(ps))
            if got is not None:
                return Path(ps), got
    return None


#: How far apart the two filename timestamps may be before an index match is
#: refused. The real separation is one clock tick; 2 s is deliberately loose,
#: because the filename stamp is NOT the exposure time (see above) and a tight
#: rail would be a false precision. Its job is only to reject a pairing from a
#: different pass over the array, which would be seconds to minutes away.
#: Upper bound on the thermal->visible capture separation. The M3T's measured
#: value is 0.137-0.155 s; this is ~7x looser on purpose. Its job is to reject a
#: dt that is not a measurement at all -- a negative one (which would point the
#: correction backwards) or a ~86400 s one from `_secs` parsing
#: seconds-within-day across UTC midnight.
_MAX_PLAUSIBLE_CAPTURE_DT_S = 1.0

_MAX_SIBLING_FILENAME_SKEW_S = 2

_DJI_FRAME_RE = re.compile(
    r"^(?P<prefix>.*?)(?P<ts>\d{14})_(?P<idx>\d+)_(?P<kind>[TV])\.(?P<ext>JPG)$",
    re.IGNORECASE)

#: (dir, dir mtime_ns) -> {index: [visible paths]}.
#: ⚠️ Every hit is re-checked with `is_file()` before it is returned, so a
#: stale entry can only cause a MISS -- today's behaviour -- never a pairing
#: with a file that is no longer there.
_VISIBLE_INDEX_CACHE: "dict[str, dict[str, list]]" = {}


def _list_visible_by_index(folder: "Path"):
    """``{frame index: [visible paths]}`` for one directory, or None on error.

    ⛔ ``None`` and ``{}`` are different answers and the caller must keep them
    apart: an empty map is "this directory holds no visible frames", which is a
    MEASUREMENT, while None is "the listing failed", which is not. Caching the
    second as the first would turn a pulled card into a measured absence for
    every remaining frame of the run.
    """
    out: "dict[str, list]" = {}
    try:
        for entry in folder.iterdir():
            em = _DJI_FRAME_RE.match(entry.name)
            if em is not None and em.group("kind").upper() == "V":
                out.setdefault(em.group("idx"), []).append(entry)
    except OSError as exc:
        # SAY so. This and a frame that genuinely has no sibling both end in
        # None at the call site, and only one of them is a reason to stop.
        logger.error(
            "cannot list %s while resolving a visible sibling (%s). Every "
            "frame under it will now be processed with NO RGB crop -- both RGB "
            "gates fail open and 13 of the rejector's features go NaN. Check "
            "the card is still mounted.", folder, exc)
        return None
    return out


def _sibling_by_frame_index(thermal: "Path"):
    """The ``_V`` frame with the same DJI frame INDEX, or None.

    Two rails, and both must hold:

    * **exactly one candidate.** Ambiguity is refused rather than resolved by a
      tie-break, because a wrong pairing is worse than a missing one: it yields
      a confidently incorrect RGB crop that both gates vote on and an operator
      adjudicates against, where a missing one merely fails open. Measured on
      block 087: 0 of 165 fallbacks were ambiguous, and no sortie contains a
      duplicate ``_V`` index.
    * **filename timestamps within** ``_MAX_SIBLING_FILENAME_SKEW_S``.
    """
    m = _DJI_FRAME_RE.match(thermal.name)
    if m is None or m.group("kind").upper() != "T":
        return None
    folder = thermal.parent
    key = str(folder)
    index = _VISIBLE_INDEX_CACHE.get(key)
    if index is None:
        index = _list_visible_by_index(folder)
        if index is None:
            return None
        _VISIBLE_INDEX_CACHE[key] = index
    cands = index.get(m.group("idx")) or []
    if not cands:
        # 🔴 A MISS IS NEVER SERVED FROM CACHE. `is_file()` below already makes
        # a stale PRESENCE safe -- a deleted file yields a miss -- but a stale
        # ABSENCE is the dangerous direction and that guard cannot see it.
        # `tnv.detect.run` runs IN-PROCESS in the operator app's worker, so an
        # operator who runs detect against a half-copied card, finishes the
        # copy and re-runs without restarting the app would otherwise get the
        # first run's empty answer for the whole second run, silently.
        #
        # ⚠️ Directory mtime is NOT a usable invalidation key here: measured on
        # this machine, creating a file leaves the parent's `st_mtime_ns`
        # byte-identical, so an mtime check would have looked like a fix and
        # changed nothing. Re-listing on a miss is the version that works, and
        # it is cheap because a miss is rare once the index fallback exists.
        index = _list_visible_by_index(folder)
        if index is None:
            return None
        _VISIBLE_INDEX_CACHE[key] = index
        cands = index.get(m.group("idx")) or []
    if len(cands) != 1:
        return None
    cand = cands[0]
    cm = _DJI_FRAME_RE.match(cand.name)
    if cm is None:
        return None
    try:
        t0 = datetime.strptime(m.group("ts"), "%Y%m%d%H%M%S")
        t1 = datetime.strptime(cm.group("ts"), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    if abs((t1 - t0).total_seconds()) > _MAX_SIBLING_FILENAME_SKEW_S:
        return None
    return cand if cand.is_file() else None


def _map_thermal_pt_to_visible(
    x: float, y: float, thermal_hw: tuple[int, int], visible_hw: tuple[int, int]
) -> tuple[float, float]:
    th, tw = thermal_hw
    vh, vw = visible_hw
    # Both cameras share the optical axis, so centre maps to centre and the
    # only free parameter is the scale. ONE scale, applied to both axes: see
    # `_THERMAL_TO_VISIBLE_RATIO` for why the previous per-axis form was
    # 4.11% anisotropic and why that is impossible.
    #
    # Rescaled from the resolutions the ratio was measured at, so a different
    # thermal or visible frame size stays correct rather than silently
    # inheriting a constant that belonged to 640x512 -> 4000x3000.
    s = (_THERMAL_TO_VISIBLE_RATIO
         * (vw / _RATIO_AT_VISIBLE_W) / (tw / _RATIO_AT_THERMAL_W))
    vx = vw / 2.0 + (x - tw / 2.0) * s
    vy = vh / 2.0 + (y - th / 2.0) * s
    return vx, vy


def warp_visible_to_crop(
    visible_bgr: Optional[np.ndarray],
    thermal_box_px: list,
    thermal_hw: tuple[int, int],
    skew_px: "Optional[tuple[float, float]]" = None,
) -> Optional[np.ndarray]:
    """256×256 BGR crop of the same module from the visible frame, or None.

    Shared by the RGB thumbnail and the specular-reflection test so the
    (expensive) warp runs once per detection.

    ``skew_px`` is the ``(dx, dy)`` from :func:`capture_skew_offset_px` -- the
    platform motion between the thermal and visible exposures, which are ~150 ms
    apart. It is ADDED to every mapped corner.

    🔴 THIS IS THE OFFSET THE ARC SPENT SEVEN INVESTIGATIONS ON. Not a
    boresight and not a lens error: the two cameras do not fire together, so at
    4.34 m/s the ground has moved 96 visible px between them. Applying it
    removes 89-91% of the measured misregistration on two flights at two sites
    (96.1 -> 10.7 px and 92.2 -> 8.4 px, both beating a shuffled-pairing
    control).

    ⚠️ ``None`` leaves the mapping exactly as it was. That is the
    fail-safe direction: a frame whose XMP cannot be read gets today's
    behaviour rather than a correction built from a default, and the caller
    that could not measure the skew does not get to pretend it measured zero.
    """
    if visible_bgr is None:
        return None
    try:
        import cv2

        vh, vw = visible_bgr.shape[:2]
        sx, sy = (float(skew_px[0]), float(skew_px[1])) if skew_px else (0.0, 0.0)
        vis_box = np.array(
            [(_map_thermal_pt_to_visible(x, y, thermal_hw, (vh, vw))[0] + sx,
              _map_thermal_pt_to_visible(x, y, thermal_hw, (vh, vw))[1] + sy)
             for x, y in thermal_box_px],
            dtype=np.float32,
        )
        # Same corner order crop_to_array uses, so the module is de-rotated upright
        # and the RGB crop is pixel-aligned to the thermal crop (256×256).
        dst = np.array([[0, _OUT - 1], [0, 0], [_OUT - 1, 0], [_OUT - 1, _OUT - 1]],
                       dtype=np.float32)
        M = cv2.getPerspectiveTransform(vis_box, dst)
        return cv2.warpPerspective(visible_bgr, M, (_OUT, _OUT),
                                   flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("visible warp failed: %s", exc)
        return None


def save_bgr_crop(crop_bgr: Optional[np.ndarray], thumbnail_dir: Path, base: str) -> Optional[str]:
    """Save a pre-warped 256×256 BGR crop as ``<base>_rgb.png``; rel path or None."""
    if crop_bgr is None:
        return None
    try:
        import cv2

        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(thumbnail_dir / f"{base}_rgb.png"), crop_bgr)
        return _rel(base, "rgb")
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("rgb crop save failed for %s: %s", base, exc)
        return None


def save_rgb_crop(
    visible_bgr: Optional[np.ndarray],
    thermal_box_px: list,
    thumbnail_dir: Path,
    base: str,
    thermal_hw: tuple[int, int],
) -> Optional[str]:
    """Convenience: warp the module out of the visible frame and save it."""
    return save_bgr_crop(warp_visible_to_crop(visible_bgr, thermal_box_px, thermal_hw),
                         thumbnail_dir, base)


def _bright_lobe_thickness_frac(
    V_all: np.ndarray, S_all: np.ndarray, foot: np.ndarray,
    fabricated: Optional[np.ndarray] = None,
) -> Optional[float]:
    """Normalised area-per-unit-length of the bright blob the footprint sits on.

    Bright-component area per unit of its long side, normalised by the crop's own
    long side. NOT a shape discriminator, though it was introduced as one — see
    the constant block for the elongation measurement that refutes that reading.

    Returns ``None`` when no bright blob overlaps the footprint - an ABSTENTION,
    not a "small" verdict. The caller must leave its decision unchanged.
    """
    import cv2

    bright = (V_all >= _GLINT_LOBE_V_MIN) & (S_all <= _GLINT_LOBE_S_MAX)
    # 🔴 The caller's contract says invented pixels are excluded from EVERY
    # statistic, and this one was violating it. `foot` is fabricated-excluded, but
    # the COMPONENT whose area decides the verdict was measured over the whole
    # crop. `BORDER_REPLICATE` smears a bright edge pixel into a full-length
    # stripe, inflating the area - in the direction that makes the veto NOT fire,
    # so the gate silently reverts to its pre-veto behaviour. 9 of 116 firings
    # carry fabricated pixels, one at 49% of the crop. Correcting it moved 0 of
    # 1,167 verdicts on THIS flight; it is the contract that justifies it, not a
    # measured delta.
    if fabricated is not None and fabricated.shape == bright.shape:
        bright = bright & ~fabricated
    overlap = foot & bright
    if not overlap.any():
        return None
    _, labels = cv2.connectedComponents(bright.astype(np.uint8))
    touched = np.unique(labels[overlap])
    touched = touched[touched > 0]
    if touched.size == 0:  # pragma: no cover - overlap implies a label
        return None
    # 🔴 The LARGEST touched blob, not the first. A footprint straddling a frame
    # rail AND the lobe beside it touches both; scoring the smaller one would let
    # a real glint be vetoed by a rail it merely overlaps.
    areas = {int(t): int((labels == t).sum()) for t in touched}
    big = max(areas, key=lambda t: areas[t])
    ys, xs = np.nonzero(labels == big)
    long_side = max(int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1)
    # area-per-unit-length, then normalised by the crop's own long side so the
    # constant cannot move with `out_hw`. Raw px scaled linearly with resolution
    # and raw area quadratically, with nothing tying either to the 256 default:
    # measured, the same scene at 128 px destroyed real glints and at 512 px
    # reverted to pre-veto behaviour.
    crop_side = float(max(bright.shape))
    return (float(areas[big]) / float(long_side)) / crop_side


#: Excess above the crop's own in-frame baseline beyond which the radiometry is
#: not describing a PV module.
#:
#: 🔑 This is the RELATIVE form `is_specular_reflection`'s docstring asks
#: for, below: *"148-241 C at dT 77-173 K against a ~50 C panel baseline is not
#: a module. A frame-relative form of that would be a legitimate, drift-free
#: discriminator -- it just is not this gate."* dT is peak minus the crop's own
#: baseline in the SAME frame, so the NUC sawtooth and the +/-6.5 K weather
#: swing that killed the absolute 85 C rail both cancel. It needs no RGB, so it
#: is immune to the crop-registration defect that makes the spectral gate
#: sample the wrong patch (dy up to ~136 px of a 256 px crop).
#:
#: 🔴 WHY IT CAME BACK. The absolute rail was removed 2026-08-25 on a
#: cost calculation done against the OLD crop grid: *"the 55 detections above
#: the rail had median |dT| 7.09 K"*. On the current grid there are **237
#: reportable crossings of 85 C with median dT 48.0 K**, max peak **235.9 C** --
#: not 55 at 7.09 K. The removal's justifying measurement expired when the
#: quantity it measured changed, and nothing re-ran it.
#:
#: ⚠️ 35.0 K IS NOT FREE, and the number that was first reported for it
#: was wrong. Measured against the 396 operator-CONFIRMED defects in the
#: block-087 reportable population (not the 385/31.9 K figure quoted in review;
#: the real ceiling is 63.0 K and 113.5 C):
#:
#:     rail   withheld   % pop   confirmed lost   rejected caught
#:     30 K        218    4.8%                6                10
#:     35 K        169    3.8%                3                 9
#:     40 K        147    3.3%                3                 8
#:     50 K        113    2.5%                1                 5
#:
#: Confirmed dT runs p50 11.1 / p95 22.9 / **p99 34.1** / max 63.0, so 35.0
#: sits just above the 99th percentile of things a human called real. The three
#: it costs are 40.5, 45.7 and 63.0 K.
#:
#: ⛔ SO IT ROUTES TO REVIEW, IT DOES NOT DELETE. A reverse-biased cell
#: CAN exceed this (IEA PVPS T13-10 2.2.4, smouldering), and those three may be
#: exactly that. A finding above the ceiling is either a fire risk or a glint;
#: both need a human, and neither belongs silently inside a counted population.
#: Nothing may branch on it for severity, price, publishability or delivery.
RADIOMETRIC_CEILING_EXCESS_K: float = 35.0


def exceeds_radiometric_ceiling(
    delta_t_c: "Optional[float]",
    ceiling_k: float = RADIOMETRIC_CEILING_EXCESS_K,
) -> bool:
    """Is this excess beyond what a PV module can produce at this site?

    ⚠️ ``None`` returns ``False``. An unmeasured excess is not a
    ceiling crossing, and answering ``True`` would withhold every finding whose
    dT failed to compute -- the failure path producing the value that means
    "suspicious". The caller that needs to know dT was absent must ask
    separately.
    """
    if delta_t_c is None:
        return False
    return float(delta_t_c) >= float(ceiling_k)


def is_specular_reflection(
    thermal_crop_c: np.ndarray,
    visible_crop_bgr: Optional[np.ndarray],
    peak_temp_c: Optional[float],
    *,
    fabricated: Optional[np.ndarray],
) -> bool:
    """True when a module's hot region is a specular sun reflection, not a defect.

    The hot footprint — thermal pixels within 2 °C of the DETECTION's peak —
    must co-locate with a near-white, saturation-collapsed patch in the
    co-registered 256x256 RGB crop. That is the literal "cross-check with RGB"
    IEC TS 62446-3 prescribes for ``reflection_artifact``, and §4.3 requires a
    visual photo of every thermal abnormality. Best-effort: any error ⇒ not-glint
    (keep the detection).

    🔴 **REWRITTEN 2026-08-25: the two ABSOLUTE-temperature rails are gone.**
    They were `peak > 85 °C ⇒ glint outright, no RGB consulted` and
    `peak < 75 °C ⇒ never test`. Both were wrong, and both failed in the
    direction that costs findings:

    * **85 °C is not a physical ceiling for silicon.** A reverse-biased
      hot-spotted cell dissipates the full string current — of order kW/m²,
      several times solar flux — and IEA-PVPS T13-10 §2.2.4 notes hot spots can
      "lead to smouldering fires".

      ⛔ **CORRECTED 2026-08-26. This paragraph used to claim the rail
      "preferentially suppressed the most SEVERE findings", and the repo's own
      data refutes it.** Of 488 operator-confirmed findings, ZERO exceed 85 °C
      and the maximum is 84.6 K. In the uncensored channel — `sub_floor_single
      _cell`, which short-circuited before the gates — 7 of 4,286 exceed 85 °C
      and all 7 carry ΔT of just 5.1-9.3 K. The 55 detections above the rail had
      median |ΔT| **7.09 K**, which is LOW; that figure was cited as evidence of
      severity and in fact says the opposite.

      **The honest reason to remove the rail is DRIFT, not lost severity** (see
      the third bullet). 85 °C sits at the top of the real range rather than
      above it — it was mis-set, not conceptually absurd.

      🔑 The RELATIVE version of the idea survives and is worth keeping in mind:
      148-241 °C at ΔT 77-173 K against a ~50 °C panel baseline is not a module.
      A frame-relative form of that would be a legitimate, drift-free
      discriminator — it just is not this gate.
    * **A real specular glint does not sit at 90-120 °C.** At this GSD the solar
      disk is resolved across ~7 px and a clean glint SATURATES; the apparent
      temperature of a partial-fill lobe is a continuum from a few K above
      background to the sensor rail. There is no threshold to place in it.
    * **And the rail moved with the weather.** 12.26% of detections cross it on
      the measured ±6.5 K NUC swing alone; on a 25 °C-ambient site the gate
      never executes on 99.9% of detections. It failed CLOSED when hot and OPEN
      when cool — a site-specific constant in a gate that decides delivery.

    ⇒ the gate is now entirely RELATIVE: the footprint is anchored on the
    DETECTION's own peak (same frame, so a rigid offset cancels), and the
    discrimination is spectral (HSV V/S) plus two locality ratios, none of which
    has any temperature dependence. It therefore runs on EVERY detection with a
    visible crop rather than the 25% that happened to exceed 75 °C.

    ⚠️ **A specular highlight is LOCAL.** Two guards enforce that, and without
    them removing the 75 °C floor suppressed things the floor had been shielding
    by accident: a uniformly bright crop (snow, white membrane, blown exposure)
    read as glint, and so did a warm spot under a white deposit.

    🔴 **Known limitation, not solved here.** A bird dropping — a localized white
    deposit over a warm spot — is still suppressed as glint, and no spectral test
    can separate the two: measured, it sits 195 V above its background across
    0.6% of the crop, which IS the definition of a specular highlight. It is a
    reportable IEC soiling anomaly being deleted. The discriminators that would
    work are non-spectral: PERSISTENCE across the 80/80 overlap stack (a deposit
    stays on the module, a glint tracks the aircraft) and specular GEOMETRY. See
    the test that pins today's wrong answer so a fix has something to flip.

    ⏭️ Not built here: a specular-GEOMETRY predicate (glint can only appear where
    the module normal bisects the sun and camera vectors — sun vector, gimbal
    attitude, AGL and tracker tilt are all available). That is the stronger test
    and belongs in its own bite.

    ``fabricated`` is the ``fabricated_mask`` for this crop — True where
    ``crop_to_array``'s ``BORDER_REPLICATE`` smear INVENTED the pixel. Those
    pixels are excluded from every statistic below, because a gate that votes on
    made-up content can suppress a real defect. Keyword-only with NO DEFAULT on
    purpose (the ``segmenting=None`` convention): a caller that forgets it would
    silently get the pre-2026-08-21 behaviour, which is the bug. Pass ``None``
    explicitly to say "this crop has no fabricated region".
    """
    if visible_crop_bgr is None:
        return False
    try:
        import cv2

        t = np.asarray(thermal_crop_c, dtype=np.float32)
        # 🔴 Anchor on the DETECTION's peak, not the crop's maximum. Reverted
        # 2026-08-25 after review: `peak_temp_c` is the max over the DETECTED
        # REGION (`hotspot_unet` takes `temp_array[sub_mask].max()`), while
        # `nanmax` is the max over the whole crop — so a 4 px bright spot
        # anywhere captured the footprint and deleted a 3,600 px 20 K defect
        # beside it. Measured, not hypothesised.
        #
        # ⚠️ And the change was never needed. `peak_temp_c` comes from the SAME
        # FRAME as this crop, so the NUC sawtooth — a rigid per-frame offset —
        # already cancelled in this subtraction. Only the two removed RAILS were
        # drift-exposed. Using it as a relative ANCHOR introduces no absolute
        # threshold.
        anchor = float(peak_temp_c) if peak_temp_c is not None else float(np.nanmax(t))
        if not np.isfinite(anchor):
            return False
        foot = t >= (anchor - _GLINT_FOOTPRINT_BAND_K)
        if fabricated is not None and fabricated.shape == foot.shape:
            # The thermal crop is smeared by the SAME warp, so an edge pixel near
            # the peak replicates a near-peak temperature across the invented
            # region — measured inflating this footprint up to 13.3x. Dropping
            # those pixels leaves the footprint the sensor actually saw; if that
            # is smaller than 4 px the gate declines below, keeping the detection.
            foot = foot & ~fabricated
        if int(foot.sum()) < 4:
            return False
        # A glint is LOCAL. Both guards are pure spectral/geometric ratios — no
        # temperature enters, so neither reintroduces an absolute threshold.
        if float(foot.mean()) > _GLINT_MAX_FOOTPRINT_FRAC_OF_CROP:
            return False
        hsv = cv2.cvtColor(visible_crop_bgr, cv2.COLOR_BGR2HSV)
        V_all = hsv[..., 2].astype(np.float32)
        S_all = hsv[..., 1].astype(np.float32)
        V = V_all[foot]
        S = S_all[foot]
        background = V_all[~foot]
        # 🔴 THE RAIL BYPASS. A footprint clipped at the sensor's white point is a
        # specular highlight on its own evidence, and it is the case where the
        # locality guard is guaranteed to fail — a strong return blows out the
        # background too, so there is no excess left to measure. Checked BEFORE
        # the excess test for exactly that reason.
        at_rail = (float(np.median(V)) >= _GLINT_RAIL_V_MIN
                   and float(np.median(S)) <= _GLINT_RAIL_S_MAX)
        # A glint is LOCAL. Pure spectral/geometric ratios — no temperature
        # enters, so neither guard reintroduces an absolute threshold.
        if not at_rail and background.size and (
            float(np.median(V)) - float(np.median(background)) < _GLINT_V_EXCESS_MIN
        ):
            return False
        spec_frac = float(np.mean((V >= _GLINT_V_MIN) & (S <= _GLINT_S_MAX)))
        verdict = (
            spec_frac >= _GLINT_FOOTPRINT_FRAC
            # 🔴 210/45 -> 250/10. The loose band was eating the white aluminium
            # module frame (V_med ~229, S_med ~20); real glint sits at 255/0-1.
            # Same test as `at_rail`: one number, checked once. It reads twice
            # only because `at_rail` has to be known BEFORE the excess guard.
            or at_rail
        )
        if not verdict:
            return False
        # 🔴 SIZE VETO, last. Everything above votes on how BRIGHT the footprint
        # is, and the white module frame is exactly as bright as a sun lobe. This
        # one asks how much bright area there is per unit of its length.
        extent = _bright_lobe_thickness_frac(V_all, S_all, foot, fabricated)
        # ⛔ ABSTAIN, do not suppress. `None` means no bright blob overlaps the
        # footprint at all, so there is no shape to judge — and a gate that
        # silently votes "not glint" whenever its measurement is unavailable is
        # the failure-path-produces-the-value-that-means-fine shape.
        #
        # ⚠️ As the constants stand this branch is UNREACHABLE, and the honest
        # reason is STRUCTURAL, not empirical: `_GLINT_LOBE_*` and the `spec_frac`
        # band are the SAME two numbers, so a `spec_frac >= 0.50` verdict
        # guarantees a non-empty overlap by construction. `at_rail` cannot reach
        # it either - a footprint needs V_med >= 250 with S_med <= 10, and
        # lifting the median that far requires its dim half to sit above 225,
        # which puts those pixels in the mask anyway.
        #
        # It is kept because that coupling is INCIDENTAL. Tighten the lobe band
        # relative to the spectral one - a reasonable thing to try at site #2 -
        # and this goes live the same day. An earlier comment here claimed
        # "measured 0 such cases among the 116 firings", which dressed a
        # structural impossibility as an empirical rarity.
        # `test_the_veto_ABSTAINS_when_the_bands_are_DECOUPLED` builds the case;
        # without it, mutating `is not None and` to `is None or` survived the
        # entire suite.
        if extent is not None and extent < _GLINT_MIN_LOBE_THICKNESS_FRAC:
            return False
        return True
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("specular test failed: %s", exc)
        return False


def resolve_visible_frame(extraction_provenance: dict) -> Optional[np.ndarray]:
    """Load the sibling ``_V`` visible frame for a thermal extraction, or None.

    🔑 DELEGATES to :func:`resolve_visible_frame_path` rather than repeating
    the filename surgery, and that is the whole point of the function now.

    The two used to resolve the sibling independently, and they drifted: the
    `swapped == ps` guard (a no-op `str.replace` returns the THERMAL path,
    which exists) was earned in the path resolver and never back-ported here,
    so a `_T.jpg` path would have handed the thermal JPEG to every RGB gate as
    its own visible frame. That was fixed on 2026-09-05 by copying the guard --
    and copying it was the wrong shape of fix, because it left two
    implementations to drift again. The index fallback that followed would have
    had to be written twice for the same reason.

    Best-effort by contract: a missing key, a missing sibling or an
    undecodable file all yield None (⇒ thermal-only card), and the caller
    must treat that as "no measurement", never as "no dirt".
    """
    got = resolve_visible_frame_path(extraction_provenance)
    if got is None:
        return None
    try:
        import cv2

        return cv2.imread(str(got[1]))
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("visible frame resolve failed: %s", exc)
        return None


def is_ground_crop(
    thermal_crop_c: np.ndarray,
    visible_crop_bgr: Optional[np.ndarray],
    peak_temp_c: Optional[float],
    *,
    fabricated: Optional[np.ndarray],
) -> bool:
    """True when a module's hot region is bare desert ground, not a defect.

    ⚠️ **A TRUE FROM THIS NO LONGER DELETES ANYTHING (2026-08-27).** `detect`
    records it as `rgb_gate_hint` on the verdict and the module continues through
    every remaining gate.

    **The evidence that the predicate cannot carry a delete decision, strongest
    first — none of it depends on the artifact rejector:**

    1. ⛔ **THIS POINT WAS ALSO WRONG AND IS RETRACTED (2026-09-05).** It read:
       *"The FEATURE has no signal. `ground-gate-ceiling-2026-08-13.md` measured
       RGB dirt independently over 500 labels: crop centre AUC 0.431 — below
       chance, border ring 0.444, whole crop 0.441, exact footprint 0.624."*

       The feature was never the problem. Every one of those numbers was
       computed on an RGB crop indexed by the thermal footprint while the two
       cameras were ~96 visible px apart, so what was being scored was the dirt
       content of glass a quarter of a module away. Re-scored against the same
       operator labels through the shipped path, with #812 applied and one
       boolean (`skew_px`) as the only difference between arms:

           region        published   legacy arm   CORRECTED   wrong-sign   perp
           centre          0.431        0.465       0.629       0.405      0.528
           border ring     0.444        0.451       0.776       0.441      0.444
           whole crop      0.441        0.441       0.775       0.425      0.449
           footprint       0.624        0.618       0.813       0.457      0.471

       n=168 (71 ground / 97 confirmed) over 117 frames; frame-grouped 95% CI
       [0.694, 0.849] whole and [0.730, 0.894] footprint.

       ⭐ **The legacy arm reproduces the published table**, which is what
       licenses the rest — the instrument returns the old answer when run in the
       old condition. Both decoys (same magnitude, wrong direction) sit at
       chance, and scaling the correction traces a dose-response that peaks
       exactly at the XMP prediction (whole crop: 0.441 / 0.475 / 0.573 / 0.686
       / **0.775** / 0.765 / 0.734 / 0.650 at x0.00-x2.00) with no free
       parameter anywhere in it.

       See `docs/scoping/rgb-dirt-signal-was-registration-2026-09-05.md`.
    2. No threshold rescues it. An 841-point sweep of both constants
       (0.30-1.00 x 0.30-1.00, step 0.025) over four populations found **no
       operating point meeting this arc's 0.5% wrongly-rejected bar at all** — not
       even the degenerate one. There is no narrower gate; there is no gate.

       ⭐ **This is now the ONLY surviving reason, and it is enough.** Points 1
       and 3 are both retracted below. An AUC of 0.81 makes this a usable
       FEATURE; it does not make it a licence to drop a module, and the sweep
       that found no acceptable operating point was run on the labels, not on
       the feature's separability. ⚠️ It was however run on misregistered crops
       like everything else, so its NUMBERS are stale even though its conclusion
       is the one this docstring still rests on. Re-run it before anyone argues
       from the sweep itself.
    3. ⛔ **THIS POINT WAS FALSE AND IS RETRACTED.** It read:
       *"`_GROUND_FOOTPRINT_FRAC` is 0.5 against a median observed signal of
       0.019 — 26x the signal — so mode 2 barely fires by construction."*

       Measured 2026-09-05 by recomputing MODE 1 from the saved RGB crops
       (`save_bgr_crop` writes the exact array the gate saw, and mode 1 reads
       only the crop's own centre, so it is reproducible from disk) and
       comparing against the recorded `rgb_gate_hint` over 2,000 detections of
       block 087:

           rgb_gate_hint == "ground"              1117   (55.9%)
           mode 1 fires (registration-FREE)        385
           ground-flagged, mode 1 does NOT fire    732

       ⇒ **mode 2 accounts for 65.5% of all firings.** It is the DOMINANT path,
       not a negligible one. An independent review reached 67.4% on a different
       sample.

       ⚠️ The 0.019 figure itself is not reproducible here -- recomputing
       `dirt[foot].mean()` needs real-°C crops aligned to the 256x256 RGB, and
       the °C cache is native-resolution. So what is established is that the
       CONCLUSION is wrong; whether 0.019 was mis-derived or has simply gone
       stale is not settled. It predates #728 (inset 0.12->0.06), #740/#741
       (dims + GSD, ~13%/11%) and #808, each of which moved the crop.

       🔑 **This is the pattern this file keeps recording, applied to
       itself**: a justifying measurement outliving the quantity it measured.
       Points 1 and 2 above are untouched -- the feature still has no signal,
       and no threshold rescues it. What changes is that "mode 2 barely fires"
       can no longer be used to argue the registration-dependent path does not
       matter. It does 65% of the work.

       ✅ **THE CONFOUND THIS PARAGRAPH NAMED HAS NOW BEEN RESOLVED, AGAINST
       THE GATE.** It said "RGB dirt has no signal" and "the RGB was pointing at
       the wrong glass" were indistinguishable in points 1-3 and needed a
       re-measurement on post-#812 crops. That was done on 2026-09-05 and the
       answer is the second one — see point 1 above.

       Mode 2's own quantity moves with it: dirt coverage at the thermal
       footprint has median **0.2489 under the legacy mapping and 0.0011 under
       the corrected one** over 415 random module crops, and the whole-crop dirt
       fraction goes 0.2985 → 0.0314. The founding memo's "the RGB crop pulls in
       ~19% surroundings" reproduces under the legacy mapping and collapses to
       3% when the capture skew is removed. The 19% WAS the misregistration.

    On model-unseen data, tier-weighted to the site, the gate's incremental cost
    is **~20x the rejector's** (95% bootstrap [6.9, 74.3]).

    ⛔ **Earlier drafts of this docstring said ~100x, and "unique contribution:
    six".** Both were artifacts of the sample. The adjudicated corpus is four
    differently-drawn queues mixed into one average, and `queue.ranked-500.json`
    is *strictly ascending by artifact_score* (max 0.4816) — so "the rejector
    scores these as real" was forced by the sampling rule for 20 of the 34 cases
    it was claimed of. The 6.7 figure was that stratum; out-of-sample it is 1.5.

    ⚠️ And the whole corpus is **post-filter**: a crop this gate dropped never
    became a `SolarDetection`, so it cannot appear in `adjudications.json`. Every
    number above describes gate SURVIVORS. Measured on the pre-filter population
    (40 random frames, 1,596 crops), lifting the drop changes record volume by
    **+154%** [+105%, +225%] — about 6,484 new records site-wide, ~1,472 of which
    the rejector does not suppress. Those crops have never been looked at by
    anyone. The open question is their real-defect rate, and the only thing that
    settles it is adjudicating ~150 of them.

    ⛔ Do not restore the drop, and do not hand-tune these constants. If this
    predicate is to earn its place it has to be as a FEATURE of the rejector, not
    as a gate ahead of it.

    Dark module glass stays dark blue-grey in the visible crop even when it is
    thermally hot (RGB colour is temperature-independent), so a warm-hued
    (tan/brown), bright, saturated footprint is dirt. Two modes: the WHOLE crop is
    dirt (segmenter masked ground as a panel row), or the hot FOOTPRINT itself sits
    on inter-row dirt (segmenter box too loose). Fail-open: no ``_V`` crop, or any
    error, ⇒ keep the detection (never reject a real module for lack of RGB).

    Deliberately NOT a baseline-temperature test — that was measured to drop real
    hot modules (midday July glass runs 55-66 °C) and miss cool ground.

    ⚠️ The 2026-08-02 re-confirmation of that ban — *"operator-CONFIRMED faults sit
    further below their frame's module median (-11.2 K) than ordinary detections do
    (-2.9 K)"* — **DOES NOT REPRODUCE** and should not be cited again without being
    re-derived. Measured 2026-08-13 over 398 adjudicated block-087 detections, stable
    across min-detections-per-frame filters of 2/3/5/10: confirmed faults sit at
    **+0.10 K** relative to their frame's module median and ground sits at
    **-1.32 K** — opposite direction, two orders of magnitude smaller.

    ✅ **The ban still holds, for a different and better reason: at an acceptable
    false-rejection cost a baseline floor buys nothing.** At 2% real-defect loss it
    catches 0.0% of ground; it only reaches 61% of ground at 10% real-defect loss,
    and this arc's own bar (crop-to-module, 2026-08-02) licensed the shadow band
    only because wrongly-rejected panels stayed at 0.5% — a wrongly rejected module
    is an UN-INSPECTED module. See docs/scoping/ground-gate-ceiling-2026-08-13.md.

    Dirt is matched in TWO brightness bands, same hue window: sunlit, and the dimmer
    inter-row SHADOW band (see ``_GROUND_SHADOW_*``). Without the second one the gate
    was blind to a third of all ground pixels.

    Region choice, which differs per mode ON PURPOSE:

    - **Mode 1 (whole crop is dirt)** reads the crop's **centre**. A legitimate
      module box clips a sliver of row gap at its edges, and counting that would
      make every edge module look like ground.
    - **Mode 2 (loose box)** reads the **whole** crop, because ``peak_temp_c`` is
      the *whole* crop's peak. Slicing the centre while thresholding against a
      whole-crop peak compares two different regions: measured on block 85, the
      centre held nothing within 2 °C of the peak for **21.2%** of crops, so
      ``foot.sum() >= 4`` failed and the crop was declared not-ground **without
      any test having been applied**. This mode exists precisely for boxes loose
      enough to swallow inter-row dirt, and that dirt sits at the EDGES (measured:
      **30.7%** dirt in the border ring vs **7.4%** in the centre) — so the centre
      slice blinded the check to the very thing it was written to catch.
      Matching the domains raises rejections **7.3% → 13.0%** on real frames.
    """
    if visible_crop_bgr is None:
        return False
    try:
        import cv2

        hsv = cv2.cvtColor(visible_crop_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        hue_ok = (H >= _GROUND_HUE_MIN) & (H <= _GROUND_HUE_MAX)
        # Sunlit dirt, plus the dimmer band for dirt lying in the inter-row shadow.
        # Same hue window for both — only saturation and brightness are relaxed, and
        # not to black. See the constants for the two controls this was earned on.
        dirt = (
            (hue_ok & (S >= _GROUND_SAT_MIN) & (V >= _GROUND_VAL_MIN))
            | (hue_ok & (S >= _GROUND_SHADOW_SAT_MIN)
               & (V >= _GROUND_SHADOW_VAL_MIN) & (V < _GROUND_VAL_MIN))
        )

        # Invented pixels must not be counted as dirt OR as clean glass. This
        # gate is the one most exposed to the smear: its own docstring measured
        # dirt at 30.7% in the border ring vs 7.4% in the centre, and the border
        # ring is precisely what BORDER_REPLICATE copies outward.
        valid = None
        if fabricated is not None and fabricated.shape == dirt.shape:
            valid = ~fabricated

        # Mode 1 — centre only; see docstring.
        vh, vw = dirt.shape
        sl = (slice(int(vh * 0.18), int(vh * 0.82)),
              slice(int(vw * 0.18), int(vw * 0.82)))
        dirt_centre = dirt[sl]
        if valid is not None:
            keep = valid[sl]
            # All-invented centre: no evidence either way, so do not claim ground.
            dirt_centre = dirt_centre[keep] if keep.any() else np.zeros(0, dtype=bool)
        if dirt_centre.size and float(dirt_centre.mean()) >= _GROUND_WHOLE_CROP_FRAC:
            return True

        # Mode 2 — whole crop, matching the region peak_temp_c came from.
        if peak_temp_c is None:
            return False
        t = np.asarray(thermal_crop_c, dtype=np.float32)
        if t.shape != dirt.shape:  # not the same 256×256 geometry -> can't align
            return False
        foot = t >= (float(peak_temp_c) - 2.0)
        if valid is not None:
            foot = foot & valid
        return int(foot.sum()) >= 4 and float(dirt[foot].mean()) >= _GROUND_FOOTPRINT_FRAC
    except Exception as exc:  # pragma: no cover — best-effort, fail-open
        logger.warning("ground-crop test failed: %s", exc)
        return False


__all__ = [
    "THUMBNAIL_SUBDIR",
    "save_thermal_crop",
    "save_rgb_crop",
    "save_bgr_crop",
    "warp_visible_to_crop",
    "is_specular_reflection",
    "is_ground_crop",
    "resolve_visible_frame",
]
