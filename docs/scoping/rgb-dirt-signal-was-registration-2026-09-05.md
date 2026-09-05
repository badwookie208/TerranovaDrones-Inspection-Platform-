# "The RGB dirt feature has no signal" was false. It was pointing at the wrong glass.

**Status:** 🔴 **MEASURED, 2026-09-05. This RETRACTS the founding measurement of
the crop-registration arc and the headline of the ground-gate ceiling memo.**
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py` — `is_ground_crop`,
`is_specular_reflection`, `warp_visible_to_crop`.
**Evidence:** 168 operator-adjudicated block-087 modules across 117 frames, and
415 module crops across 35 frames, both re-cut through the production path.
**Prompted by:** the open confound #816 wrote into `is_ground_crop`'s own
docstring — every RGB-dirt number in this arc was measured on a misregistered
crop, so *"the RGB has no signal"* and *"the RGB was pointing at the wrong
glass"* had never been separated. #812 made separating them possible. They are
now separated.

---

## The headline

Re-scoring the ground gate's own feature against the operator labels, on crops
cut through the shipped path with the #812 capture-skew correction applied and
with everything else byte-identical:

| RGB dirt measured over | memo, 2026-08-13 | **legacy arm** | **CORRECTED** | wrong-sign decoy | perpendicular decoy |
|---|---|---|---|---|---|
| crop centre | 0.431 | 0.465 | **0.629** | 0.405 | 0.528 |
| border ring | 0.444 | 0.451 | **0.776** | 0.441 | 0.444 |
| whole crop | 0.441 | 0.441 | **0.775** | 0.425 | 0.449 |
| the exact thermal footprint | 0.624 | 0.618 | **0.813** | 0.457 | 0.471 |

AUC, ground-vs-real, n=168 (71 ground / 97 confirmed), 117 frames.
Frame-grouped bootstrap 95% CI: whole **[0.694, 0.849]**, footprint
**[0.730, 0.894]** — both exclude 0.5.

⇒ **The feature was never the problem.** `docs/scoping/ground-gate-ceiling-2026-08-13.md`
concluded "no single feature and no hand-tuned threshold gets near it" from a
table whose best row read 0.624 and whose whole-crop row read *below chance*. On
correctly registered crops the same statistic, computed the same way, reads
**0.775 whole-crop and 0.813 at the footprint** — above the 0.734 that memo
recorded for the best single crop feature of any kind, and approaching the 0.815
it called "the hand-feature ceiling" for six features combined.

---

## Why this is believable: the legacy arm reproduces the published table

This is the part that licenses the rest. The two arms differ in **one boolean** —
`warp_visible_to_crop(..., skew_px=None)` versus the measured value — on the same
detections, the same labels, the same code, the same run:

    region        published (n=500)    legacy arm here (n=168)
    centre              0.431                0.465
    border ring         0.444                0.451
    whole crop          0.441                0.441
    footprint           0.624                0.618

Four numbers, two differently drawn populations, one of them a third the size
of the other: **the instrument reproduces the published result when run in the
published condition.** A re-measurement that could not do that would be
measuring its own differences and calling them a finding.

## Why it is registration and not a lucky slide

The correction is one-signed (dy p50 **+96.7 visible px**, 35 frames; the shipped
figure is +96.0 over 75). The inter-row shadow band is the coldest, most
dirt-coloured thing in the scene. So *any* downward slide might land the window
on more apparent ground and score better. Three arms separate these:

* **Wrong-sign** — the same vector negated. AUC 0.405–0.457: **at or below
  chance on every region.**
* **Perpendicular** — the same magnitude rotated 90°. AUC 0.444–0.528: **chance.**
* **Dose-response** — the measured vector scaled, and the strongest of the
  three, because the peak's location is a PREDICTION rather than a fit:

| fraction of the measured skew applied | whole crop | footprint |
|---|---|---|
| x0.00 (= the legacy arm) | 0.441 | 0.618 |
| x0.25 | 0.475 | 0.633 |
| x0.50 | 0.573 | 0.693 |
| x0.75 | 0.686 | 0.718 |
| **x1.00 — what XMP predicts, no free parameters** | **0.775** | **0.813** |
| x1.25 | 0.765 | 0.796 |
| x1.50 | 0.734 | 0.796 |
| x2.00 | 0.650 | 0.743 |

  Monotone up to the prediction, monotone down after it, on both regions,
  **peaking exactly at x1.00**. Nothing in this curve was fitted: the magnitude
  comes from `UTCAtExposure` and ground speed, and the flight itself offers no
  low-dose contrast to tune against (every frame's skew is 71-103 visible px),
  which is why the dose had to be imposed.

Only the correctly-signed, correctly-directed, correctly-scaled shift lifts
anything. A window that merely moved would have lifted the decoys too, and a
gain from a lucky slide would not know where to stop.

**Label-permutation control:** 0.505–0.566 across the four regions (the memo's
own control on its GBM read 0.489). The scoring machinery is not leaking.

### A fourth, independent replication of the offset — from the crops themselves

Measuring the contiguous band of soil along each edge of the saved 256 px RGB
crops, on the pre-#812 imagery:

    CONFIRMED real defects   top: median 47 px, p90 106 px, >8 px on 69.7%
                             bottom 0.4%   left 4.1%   right 4.7%
    operator GROUND          top: median 16 px, p90 105 px, >8 px on 52.1%

**70% of confirmed real-defect crops carry a soil band on the top edge and
nothing on any other edge.** The control that makes this registration rather
than loose boxes: the paired thermal crop's row profile is **flat** across the
whole crop (index 103→110 top to bottom) while the RGB shows 30–45% soil at the
top. A box straddling the row gap would show a hot ground band in the thermal
too. It does not.

Converting: crop rows map the row-depth axis at ~6.9 mm/px, so a 47 px band is
~0.32 m of visible soil ⇒ ~0.44 m median displacement ⇒ **15–29 thermal px**,
bracketing the ~24 px #812 measured — from an instrument that shares no code
with it.

⚠️ **And the direction never flips: 340 crops with a top band, 2 with a bottom
band, across 332 frames and all three sorties.** A pure along-track `v·dt` term
should reverse sign on alternate boustrophedon passes. It does not. That is
consistent with `capture_skew_offset_px`'s own note (the direction is computed
from `course − gimbal_yaw`, and the aircraft yaws to face travel so the
image-frame motion never reverses), but a 340:2 split is worth reconciling
explicitly against the motion model rather than assumed.

---

## The founding measurement, and why it never could have worked

[`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) founded this arc on three numbers over 72
modules:

    thermal crop, fraction >= 70 C ("bare ground on this flight")   0.002
    RGB crop, fraction matching the ground gate's dirt window       0.193
    correlation between the two, per module                        -0.082

⇒ "The thermal crop sits cleanly on the module — the segmenter is doing its job —
while the RGB crop pulls in ~19% surroundings. **This is an extent/scale
discrepancy, not a translation.**"

**All three numbers are unusable, for three separate reasons, and the conclusion
is the opposite of the truth.**

### 1. The `>= 70 °C` rail sits above the population it was meant to select

Not because the sign was backwards — that was my own working premise and it is
**refuted**. Ground here is *hotter* than glass, and three independent
measurements agree on it:

    this run, 35 frames, production extractor     panel 57.74 C, off-panel 64.81 C   +7.07 K
    12 frames, pixel level, production extractor  ground ~9 K warmer, positive 12 of 12
    174 frames, all 3 sorties, independent route  +6.8 / +7.3 / +6.8 K, 172 of 174 frames

Faiman closes it from theory: `U = 25.0 + 6.84 x 3.58 = 49.49 W/m²K` at this
site's own G/Ta/v gives **T_mod = 55.1 °C**, against a measured panel median of
54.0-60.1 °C and a `baseline_temp_c` median of 55.4 °C over 416 confirmed
defects. Soil is hotter not because it absorbs more but because it is a
one-sided surface sheltered between rows: back-solved h_eff ≈ 5-10 W/m²K against
the module's 49.5.

The rail is simply ~10 K too high:

    P(a ground pixel >= 70 C)  =  0.199
    P(a panel  pixel >= 70 C)  =  0.005
    best absolute threshold: 60 C, Youden J = +0.593
    at the memo's 70 C,             Youden J = +0.194

A crop that is **100% ground reads 0.199**, not 1.0. So the entire dynamic range
of the founding proxy is 0.005 → 0.199 and the memo compares a reading against
an intuition calibrated for 0 → 1.

Measured on the memo's own population: median fraction `>= 70 °C` is **0.0000**
over 415 crops, **82.9% of crops contain not one qualifying pixel**, and the
median crop's *hottest pixel* is 62.16 °C — the rail sits 8 K above it.

**And the statistic has no resolution over the range the question lives in.**
7,920 random 48x48 windows binned by their TRUE ground fraction (segmenter
mask), median `frac >= 70 °C`:

| true ground fraction | 087a | 087b | 087c |
|---|---|---|---|
| 0-2% | 0.0000 | 0.0000 | 0.0000 |
| 2-10% | 0.0000 | 0.0000 | 0.0000 |
| 10-25% | 0.0000 | 0.0000 | 0.0000 |
| 25-50% | 0.0000 | 0.0030 | 0.0122 |
| 50-75% | 0.0052 | 0.0276 | 0.0816 |
| 75-100% | 0.1016 | 0.1903 | 0.3819 |

⇒ **On sortie 087a it is flat at zero from 0% ground all the way to 50% ground.**
A reading of 0.002 is consistent with anywhere between **0% and ~50% ground
contamination**. It cannot distinguish "clean" from "half ground", which is
precisely the distinction the memo drew from it. Its recall also moves **2.8x**
across the 50 minutes of the flight on an unchanged scene (0.135 → 0.372).

🔴 **The deepest defect, and the one to carry forward: the memo compared two
instruments with different GAINS and attributed the difference to the crops.**
Measured slope against true ground fraction on 087a:

    fraction >= 70 C            0.12 per unit   (100% ground reads only 0.10)
    T >= panel_median + 2.5 K   0.88 per unit
    the RGB dirt window         ~1

So "thermal 0.002 vs RGB 0.193" is roughly what you get from pointing an
8x-insensitive instrument and an ~1:1 instrument at the SAME patch. The
founding comparison needed the two statistics to be commensurable and never
checked that they were.

🔑 **This is the third instance of one mistake in this file.** #719 removed
`_GLINT_PEAK_C_MIN = 75.0` and `_GLINT_PEAK_C_NONPHYSICAL = 85.0` for being
absolute rails on a drifting sensor, and the second is recorded in
`crop_thumbnails.py` as "sits at the top of the real range rather than above it —
it was mis-set, not conceptually absurd". Write the finding down as **an absolute
°C rail placed above the population it selects**, not as "the sign was
backwards", or the next rail gets placed the same way. And it is
sensor-state-contaminated on top: across 1,070 crops the median `frac >= 70`
is 0.0010 in the cold tercile of frame panel median and 0.0062 in the hot
tercile — a **6.2x swing from NUC state** while the hot tercile contains *less*
ground.

### 2. The correlation had no room to say anything

Correlated against a *perfect* ground indicator — the operator label itself —
`frac >= 70 C` reaches **r = +0.119**. That is the ceiling of the founding
measurement's dependent variable under flawless registration.

Its partner was measured, one day later and over 500 labels, at AUC **0.441** —
below chance, i.e. weakly inverted. The expected product of a +0.12-ceiling
detector and a 0.44-AUC detector is ≈ **−0.012**. The observed **−0.082** is
fully explained with no registration defect at all, and the Fisher interval on
it at n=72 from 6 frames — ICC 0.231, so ~20 effective observations — is
**[−0.51, +0.37]**. Simulating the memo's own method under *perfect* registration
returns r ≤ −0.082 in **10.3%** of runs. The observed value is not rare under
the hypothesis it was used to reject.

### 3. The tail statistic does not reproduce

The memo's "Of the 16 modules whose **thermal** crop is >20% ground, the **RGB**
crop called 38% of them under 5% dirt" is the one sentence that reads as direct
evidence of misregistration.

    memo                          16 / 72   = 22.2%   Wilson95 [0.142, 0.331]
    this re-run                    8 / 415  =  1.9%
    independent reproduction       3 / 448  =  0.7%   Wilson95 [0.002, 0.020]
    all labelled block-087 crops  22 / 1275 =  1.7%   Wilson95 [0.011, 0.026]

**Disjoint by 12-30x.** The medians agree (0.000 / 0.0027 against the memo's
0.002), so the definition is probably shared — it is the *tail* that cannot be
found. And of the 22 crops in the labelled pool above 0.20, **9 are reflection,
7 ground, 5 confirmed**; above 0.30, **none** are ground. ⇒ the "16 modules
>20% ground" are most likely **specular glint on modules**, and "the RGB called
38% of them under 5% dirt" is then exactly what a *correctly registered* RGB
crop should say: bright module, no dirt.

### 4. And the memo refutes its own sentence, twice, further down its own page

* PR-1 (2026-08-13) measured across-row scale at **k = 0.998** against a control
  reading 1.013 ⇒ the *scale* half is refuted.
* PR-2 concluded "the remaining error is a translation" ⇒ the *not a translation*
  half is refuted.
* #810-#812 then named the translation: capture skew, ~96 visible px.

The sentence "an extent/scale discrepancy, not a translation" stands unqualified
at the top of that memo and is what the downstream work cites. Anyone reading it
cold today is sent down two dead ends this arc has already paid for.

---

## Supporting measurement: what the dirt mask actually lands on

A second instrument, 415 module crops over 35 frames, paired within crop:
`dT = mean(thermal[dirt]) − mean(thermal[not dirt])`, which needs no absolute
threshold and cancels frame-level sensor drift by construction.

    positive control: plant +8.0 K on the dirt pixels   recovered +8.000 K
    within-frame shuffle (another crop's mask)          -0.12 K
    size-matched random mask of the same pixel count    0.043 K

    median dirt fraction, corrected mapping             0.0314
    median dirt fraction, legacy mapping                0.2985   <- the memo's 0.193
    mode 2's own quantity, dirt at the hot footprint    0.0011 corrected
                                                        0.2489 legacy

⇒ **The "RGB crop pulls in ~19% surroundings" reproduces under the legacy
mapping (0.2985) and collapses to 3.1% when the capture skew is removed.** The
19% was the misregistration. The RGB crop frames the module about as cleanly as
the thermal crop does, once the two are actually co-registered.

**And the gate's dirt window is two opposite physical things ORed together:**

| band | median ΔT | median coverage in a corrected crop |
|---|---|---|
| sunlit (`_GROUND_SAT_MIN` / `_GROUND_VAL_MIN`) | −0.21 K | 0.0014 |
| inter-row shadow (`_GROUND_SHADOW_*`) | **−1.82 K** | **0.0108** |

The shadow band is **8x** the coverage of the sunlit band inside a corrected
module crop, and it is *cold* — while real ground at frame scale is 7 K *warm*.
The mask that fires most is not selecting hot desert; it is selecting cool
shadowed soil, thermally indistinguishable from the tracker shadow itself. Any
future thermal ground rule has to pick which of the two it means.

### If a thermal ground rule is ever wanted, it is relative — and it still must not delete

Per-frame Youden-optimal thresholds over 174 frames across all three sorties,
via an independent extraction route (raw APP3 payload calibrated against the
production `scene_temperatures.json`, validated out-of-sortie at bias +0.054 K,
sd 0.139 K):

| | mean | sd | range | correlation with the frame's own panel median |
|---|---|---|---|---|
| absolute threshold, °C | 59.29 | 3.50 | 51.50-68.25 (**16.8 K**) | **+0.992** |
| offset above panel median, K | **2.47** | **0.44** | 1.41-4.19 (2.8 K) | **+0.014** |

That pair is the argument in two numbers: the absolute rail is **99% explained
by frame state** (FPA drift, FFC phase, the diurnal ramp); the relative offset
is explained by it not at all. Youden J is 0.67 either way, so going relative
costs no discriminating power — it only stops paying for drift. Pixel recall
0.698 / 0.726 / 0.726 across the three sorties (drift 1.04x) against
0.135 / 0.217 / 0.372 for the 70 °C rail (drift 2.8x).

⛔ **But not as a gate.** Conditioned on already being a hot anomaly on a module
crop — which is the only population a gate sees — thermal separation collapses:
`peak_temp_c` scores **AUC 0.553** ground-vs-real over 1,014 joined
adjudications, and a `>= 70 °C` delete rail would discard **33.7% of
human-confirmed defects** to catch 45.6% of ground. Unconditionally ground and
panel do separate; conditioned on the overlapping tail they do not. Same
conclusion as the RGB path: a feature for the rejector, not a gate ahead of it.

⚠️ **Radiometric caveat on every absolute number above.** The extraction applies
ε = 0.88 (a *glass* value) scene-wide with Trefl assumed equal to ambient
rather than clear-sky. That is not common-mode — soil's true ε is 0.92-0.95 —
so the reported 9.7 K panel→sunlit-soil gap corresponds to a true gap of about
**2.9-6.7 K**. The physical contrast is smaller than the imagery says, which
makes an absolute rail worse still and leaves a relative rule unaffected.

⚠️ **A population trap this arc should stop walking into.** Two correct
measurements point opposite ways: *ground pixels in a frame* are +9 K (mostly
sunlit desert outside the array), while *ground inside a module-grid crop that
produced a detection* is −1.27 K relative to its frame's panel median (mostly
inter-row shadow and array edge). A threshold fitted on the first is wrong for
the second, in the wrong direction. Fit on the population the gate runs on.

---

## What this does NOT license

⛔ **Do not restore the ground gate's delete authority.** Point 2 of
`is_ground_crop`'s docstring is untouched by this: an 841-point sweep of both
constants over four populations found no operating point meeting this arc's
0.5%-wrongly-rejected bar. An AUC of 0.81 is a usable *feature*, not a licence
to drop a module. The docstring's own conclusion stands — *"if this predicate is
to earn its place it has to be as a FEATURE of the rejector, not as a gate ahead
of it"* — and it is now much better supported than when it was written.

⛔ **Do not relax the operator-facing "the RGB pane is UNREGISTERED" warnings**
in `scripts/holdout_contact_sheet.py` and
`terranova_operator/screens/pipeline_panels/review_adjudication.py`. **The code
is fixed; the artifacts are not.** Every crop on disk under
`sites/permian-block087-2026-08-11/analysis/thumbnails/` was written on
2026-08-11 or 2026-09-01, before #808 and #812. The warning is still true of
every image the owner is about to adjudicate, and stays true until `detect` is
re-run. Artifacts are not repaired by code.

⛔ **These numbers describe gate SURVIVORS.** A crop the old ground gate dropped
never became a `SolarDetection` and cannot appear in `adjudications.json`. The
+154% pre-filter volume finding is unaffected and still unadjudicated.

---

## What it does open — in order of what it costs to be wrong

### 1. 🔴 The reflection gate still DELETES, and shares the defect exactly

`detect._gated_module_verdict` still does `return None, "reflection"`.
`is_specular_reflection` co-locates the hot footprint with a near-white RGB
patch through the **same** thermal→visible indexing, and its constants —
`_GLINT_FOOTPRINT_FRAC = 0.50`, `_GLINT_MAX_FOOTPRINT_FRAC_OF_CROP = 0.75`, both
moved on 156 operator-labelled reflections — were tuned on crops displaced by
~96 visible px. `is_ground_crop` was demoted to annotating in #732; this one was
not, and nothing anywhere flags it for re-derivation.

⚠️ **I tried to measure it here and the measurement cannot work — which is
itself the finding.** Per-arm firings over the 168 adjudicated modules:

    arm          fires on CONFIRMED REAL   fires on labelled GROUND
    legacy               0 / 97                    1 / 71
    corrected            0 / 97                    1 / 71
    wrong-sign           0 / 97                    1 / 71
    perpendicular        1 / 97                    0 / 71

Read naively that says the reflection gate is harmless and registration-immune.
It says no such thing. **This gate DELETES, so every crop it fires on is absent
from `adjudications.json` by construction** — the population is its own
survivors, and a survivor population can never show you what a filter removed.
The near-zero row is the failure path emitting the value that means "fine".
Measuring it needs the pre-filter population, the same way the ground gate's
+154% volume finding did.

### 2. 🔴 `crop_grid_version` has no RGB component, so nothing can see this shift

`crop_grid_version` is `semver + dims + gsd` — all three thermal. #808 (ratio
4.0776 → 3.956) and #812 (skew) moved the RGB crop by ~85 visible px **without
changing one byte of that string.** Thirteen of the artifact rejector's 54
features (`r_dirt_all`, `r_dirt_centre`, `r_dirt_ring`, `r_dirt_foot`, `r_H_*`,
`r_S_*`, `r_V_*`, `r_dark`, `r_bright`, `r_tex`) are read off the warped RGB
crop, and the shipped checkpoint was trained on the legacy distribution — in
which the median dirt fraction is 9.5x higher and dirt-at-footprint is 226x
higher. `train_artifact_rejector.py`'s `stale_crop_grid` check passes, and
`tnv.verdicts._same_crop_grid` joins pre-#812 labels to post-#812 detections as
identical. **Open call for the owner: does the RGB mapping belong in the
crop-grid identity, or does the rejector need its own stamp?**

### 3. The rejector should be retrained on post-#812 crops

Its RGB features just got materially more informative. Nothing in this memo
says how much of the rejector's frame-grouped CV AUC 0.938 was carried by the
other 41 features; that is measurable and worth measuring before the next
promotion decision.

### 4. `capture_skew_offset_px` has no plausibility rail

Across 35 frames, dy runs 1.3–147.2 px with p50 +96.7 and dx p50 −3.1 — but one
frame returns dx = **−114 px**, about 0.7 of a module sideways, from a term the
function's own docstring calls "at the measurement noise". A `None` gets the
fail-safe (no correction); a *wrong* value has no handler. One frame in 35 also
returned no skew at all, so a run silently mixes corrected and uncorrected
frames.

### 5. 🔴 4.5% of frames silently have NO visible sibling at all — same cause

`resolve_visible_frame` derives the `_V` path by `str.replace("_T.JPG",
"_V.JPG")`. But the visible exposure leads the thermal by ~150 ms, so when a
pair straddles a clock second the DJI filename's timestamp field differs while
the index matches:

    DJI_20260811141936_0009_T.JPG      <- thermal
    DJI_20260811141935_0009_V.JPG      <- visible, SAME index, PREVIOUS second

**165 of 3,638 frames on this flight (4.5%)** fail to resolve — 61/1372,
76/1834, 28/432 by sortie. This run saw the same thing independently: 13 of ~160
frames skipped for no visible frame or no skew. Those frames get **no RGB crop
at all**, so both RGB gates fail open and the rejector's 13 RGB features go NaN,
silently and per-frame.

🔑 **It is the same physical fact as #812, surfacing in the filenames instead of
the pixels** — which is a nice confirmation and an unnecessary loss. Matching on
the frame INDEX rather than the full timestamp recovers all of them. Scoped, not
built: it is a separate piece of value from this memo.

⚠️ Downstream of it: **adjudicated crops that are a blurred false-colour teal
image, not RGB at all**, every one from a frame in that unmatched set.

✅ **TRACED, same day — and it is item 6 of this list, not a separate bug.**
The pre-fix resolver's second case variant (`"_t.jpg" -> "_v.jpg"`) is a NO-OP
on an uppercase path, so `swapped == ps` — the THERMAL file — which exists, and
`cv2.imread` returned the DJI palette render. **The no-op could only ever fire
on exactly the frames where the exact name missed**, so items 5 and 6 of this
list are one event, and I wrote them as two. Measured: 435 of 9,131 detections
come from those 165 frames, **all 435 carry an `rgb_thumbnail`**, HSV median
H 57.0 / S 177.0 against H 115.0 / S 44.0 for every other crop.

🔴 So the damage model in item 5 above is wrong in the direction that matters:
the gates did not fail open and the 13 RGB features were not NaN. **They voted
on a false-colour rendering of the thermal image they exist to be independent
of** — and 101 operator adjudications were recorded against those crops, at a
29.7% confirmed rate against 40.5% for the rest. See
[`visible-sibling-index-fallback-2026-09-05.md`](visible-sibling-index-fallback-2026-09-05.md).

### 6. ✅ FIXED IN THIS CHANGE — `resolve_visible_frame` could return the thermal as its own sibling

`resolve_visible_frame_path` carries a `if swapped == ps: continue` guard,
earned earlier in this arc, because `str.replace` on a non-matching case is a
NO-OP and the thermal path then exists and resolves. That guard was never
back-ported to `resolve_visible_frame` — the one `detect` actually calls for the
RGB crop. A path ending `_T.jpg` passes the `.upper()` entry test, misses all
three case-sensitive patterns, and the function hands back the **thermal JPEG as
the visible frame**: every RGB gate would then vote on a false-colour render of
the very image it exists to be independent of. Back-ported here, with the guard
verified RED on both mixed-case spellings before shipping.

### 7. There is no visible-side fabricated mask

`fabricated_mask` inverse-maps against the **thermal** frame bounds.
`warp_visible_to_crop` maps into the **visible** frame, adds `skew_px`, and warps
with `BORDER_REPLICATE`. A thermal box that is fully interior can now sample
outside the visible frame, and those replicated pixels are counted as real by
both gates and by every `r_*` rejector feature. `valid_frac` reads 1.0000 —
which is exactly the reassuring number a mask that cannot see the problem gives.

---

## Limits of this measurement, stated rather than assumed away

* **n = 168, not 500.** These are every adjudication that resolves to a module
  in the CURRENT crop grid within the 160 frames sampled: 513 ground and 404
  confirmed labels exist, but 138 do not resolve to a detection record and 51
  more name a module the current grid no longer has. So this is a different and
  smaller population than the memo's ranked-500 queue. The comparison that
  carries weight is the paired A/B within this sample, plus the legacy arm's
  agreement with the published table — not a digit-for-digit contest.
* **The "legacy" arm is not a time machine.** It is today's code with `skew_px`
  set to `None`, so it still carries #808's projection fix and #815's ratio. It
  is not the 2026-08-13 pipeline. That it nonetheless reproduces the 2026-08-13
  table is the evidence that the capture skew was the dominant term and the rest
  were minor — but the claim is "skew explains it", not "nothing else changed".
* **Gate survivors only.** A crop the old ground gate dropped never became a
  `SolarDetection` and cannot be adjudicated. The +154% pre-filter volume
  finding is untouched, and the reflection gate cannot be measured on this
  population at all (see below).
* **Frame clustering is real and handled, not eliminated.** Detections cluster
  heavily within frames, so all CIs here are frame-grouped bootstraps. The
  label-permutation control sits at 0.505-0.566 rather than exactly 0.5, which
  is the residue of that clustering, not leakage.
* **The dose-response imposes its dose.** This flight offers no natural
  low-dose contrast (every frame 71-103 visible px), so x0.25-x2.00 are scaled
  synthetically. A hover sortie would give the same curve from real variation
  and is the stronger version of this control if one is ever flown.

## How it was measured

Two read-only instruments in the workbench, outside the repo
(`C:\Users\badwo\terranova-workbench\scripts\`):

* `ground_auc_remeasure_2026_09_05.py` — the AUC table, the decoy arms, the
  dose-response, the label-permutation control, the frame-grouped bootstrap and
  the reflection-gate firing counts.
* `founding_remeasure_2026_09_05.py` — the paired within-crop ΔT, the band
  split, mode 2's own quantity, and the founding triple's replication, with a
  planted-contrast positive control, a within-frame shuffle and a size-matched
  null.

Both read the GSD through `tnv.detect._gsd_calibration_from_cfg` and refuse a
site without one, import the gate's constants rather than copying them, and
write nothing into the repo or into `sites/`.

⚠️ **Design notes worth carrying forward.** The A/B toggles exactly one
parameter (`skew_px`), because the alternative — comparing today's pipeline
against the pre-#808 one — would confound the projection model, the 3.94→3.956
ratio, the #728 inset change and the #740/#741 dims+GSD change with the thing
under test. The shuffle control permutes **within frame**: a cross-frame shuffle
tests "is there frame-level covariance", which is guaranteed here (per-frame
ground share 0.68–0.92, statistic ICC 0.231), and would certify a broken
registration as good in 67% of runs on data with no correspondence at all.

## Related

- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — the founding memo. Its §"The claim, and the
  measurement that contradicts it" is retracted here.
- [`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md) — its RGB-dirt AUC table is
  registration-confounded. Its *rescope* — stop hand-tuning, build a learned
  rejector — is unaffected and was correct.
- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — the labels used here.
- [`uniform-head-ground-finding-2026-08-31.md`](uniform-head-ground-finding-2026-08-31.md) — "only a same-frame comparison
  is usable, and that is drift-immune by construction", reached independently.
