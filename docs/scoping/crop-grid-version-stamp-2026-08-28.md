# Stamp the crop grid, and make the verdict join refuse across versions

**Status:** ✅ **SHIPPED** 2026-08-28 as `e153d732`, `9bf35ee5`, `771475a9` —
⚠️ **those SHAs are LOCAL-ONLY and are not on `origin`.** They sat unpushed on a
local `main` until 2026-08-30, when a branch cut from that local `main` carried
them into #740 and the squash merge collapsed all four commits plus #740's own
into **`264a66d1`**, whose message describes only the GSD calibration. The
CONTENT is intact (`git diff 264a66d1 <local main + #740>` was empty); only the
history is merged. 🔑 Cite `264a66d1` for this arc, not the four SHAs above.
🔑 And verify a branch's range against `origin/main`, never the local ref —
`git log main..HEAD` read a `main` that was four commits behind the remote.
The prerequisite for the registration fix — no grid change can land before it.

⛔ **2026-08-30: the CONTENT-ONLY CARRY built on this (#752) rested on the wrong
inset, and its 368 stamps have been removed.** Block 087 ran at inset **0.12**,
not the 0.06 assumed — so the transition was a crop that GREW, not one that
shrank. Read [the last section](#-2026-08-30--the-content-only-carry-was-built-on-the-wrong-inset)
before touching anything carry-shaped. The stamping machinery in THIS memo is
unaffected and still correct.
**Date:** 2026-08-28
**Domain:** `ml/inference/solar/thermal/module_crops.py`,
`ml/inference/solar/thermal/detect.py`, `tnv/review_queue.py`, `tnv/verdicts.py`
**Owner decision 2026-08-28:** fix crop registration; version-stamp first.

## Why this exists

`module_key` is `f"r{row}m{index_in_row}"` and `module_id` is
`f"{frame_key}:{module_key}"`. It is the **only re-run-survivable join key** the
platform has: `detection_id` is `uuid4` and 0 of 102 survived a 60-frame re-run
of block 087, while 101 of 101 `module_id`s did.

That key is a **position in a grid**, not a property of a module. Change the grid
and the same string points at different glass — silently, with no error. Joined
on it today:

| | |
|---|---|
| adjudications on block 087 | **1,425** |
| D-BD3 verdict stamps reaching the deliverable (#726/#727) | **1,274** |

`site.toml` already records the precedent in its own `[array]` comment: a
**0.088%** change to the module dimension ratio re-indexed modules on 1 of 60
frames. `tnv/review_queue.py::stamp_module_ids` already anticipates this work —
*"a later detect run that re-keys the crop grid (the pending registration fix
does exactly that) must not silently rewrite that history."* It protects the
stamp from being overwritten. **Nothing yet detects that the grid moved.**

## What the registration fix will do to the grid (measured 2026-08-28)

| | |
|---|---|
| measured lattice pitch (regress gap position on ordinal) | **37.79 px** (1σ 0.148) = 1.1385 m |
| `derive_pitch_px` (`short_m / gsd`) | 37.45 px — measured is **+0.91%** |
| grid `step` (`long_side / round(long_side / pitch)`) | 37.09 px — measured is **+1.89%** |
| `\|1 − step/measured\|` per row | **p50 4.37%, p90 10.62%** |

Current grid vs independently detected boundaries: **10.0%** within 2 px, against
**10.7%** for a random shift (P = 0.939) and **56.2%** for a best rigid fit. The
grid is statistically indistinguishable from random and there is 5.6x of
headroom — so the fix will move crops, substantially, on purpose.

## The design

**A grid version is not a model version.** `_combine_model_versions` composes the
models that shaped a record and feeds the publishability gate. The crop grid is
*geometry*, it gates nothing, and folding it into `model_version` would make
`_is_publishable_model_version` parse a component that has no `-prod` stage. It
gets its own field.

```
cropgrid-<semver>+dims:<short>x<long>      e.g. cropgrid-1.1.0+dims:1.130x2.280
```

Two components, because two independent things move the grid:

* the **semver** — bumped by hand whenever pitch derivation, `step`, the anchor
  (`start = -long_side/2 + step/2`) or `MODULE_CROP_DEPTH_INSET_FRAC` changes;
* the **dims** — per-site `[array]` values, which change the grid without any
  code change at all (that is the 0.088% precedent).

⚠️ A pure hash of the parameters was rejected: it cannot see an *algorithm*
change. A pure hand-bumped constant was rejected: it cannot see a *config*
change. Each covers the other's blind spot.

## The PR

Roughly 350–450 LOC including tests. One discrete piece: nothing about it
changes a single crop.

1. **`module_crops.py`** — `CROP_GRID_VERSION` (shipped at **`"1.1.0"`**, see
   below) and
   `crop_grid_version(module_dims) -> str`. The docstring carries the bump rule
   and names the four things that require one.
2. **`SolarDetection`** — new `crop_grid_version: Optional[str]` field.
   🔴 **`_with_refined_hint` (`pattern_classifier.py:319`) rebuilds the dataclass
   field-by-field, so a new field is SILENTLY DROPPED.** The only thing that
   would catch it is `tests/test_detection_pixel_geometry.py:339`
   (`test_field_split_is_exhaustive_and_the_enumeration_is_not_empty`). Both must
   be updated in this PR, and the refinement path needs its own test.
3. **`detect.py`** — stamp it on every detection that carries a `module_id`, on
   **both** emitting paths (the hotspot head and the sub-module path at ~L381).
   Keyword-only, no default, for the reason `segmenting` is: *a convention you
   must remember is a convention that gets forgotten*.
4. **`review_queue.py::stamp_module_ids`** — carry `crop_grid_version` from the
   detection onto the adjudication alongside `module_id`, and **never overwrite
   an existing one**, exactly as `module_id` is treated today.
5. **`verdicts.py`** — a `skipped_stale_grid` counter on `VerdictOverlay`, and
   the **`module_id` fallback refuses when the versions differ**. An exact
   `detection_id` match still joins: that key is unambiguous and grid-independent.
6. **Migration** — the existing `scripts/backfill_adjudication_module_ids.py`
   needed no new script: it round-trips through the shipped save path, so it
   picks the version up for free once detections carry one. It reports 1,424 of
   1,425 already stamped with `module_id`.

### 🔴 The back-compat decision — and the bug it had on the first attempt

A missing `crop_grid_version` resolves to `_PRE_VERSIONING_ALGORITHM`, **not** to
"matches whatever is running". Treating absent as a match is the platform's
signature defect — *the failure path producing the value that means "fine"*.

**The first cut got the constant wrong, and it defeated the whole PR.** It shipped
`CROP_GRID_VERSION = "1.0.0"` alongside `_PRE_VERSIONING_ALGORITHM = "1.0.0"`, so
"absent" compared **equal to the running grid** and every pre-existing label would
have sailed through.

And the grid had **already moved**. #728 (2026-08-26 18:17) changed
`derive_pitch_px` from the row-depth form to `short_m / gsd` while its commit
message argued only the crop inset; its safety sweep varied the **inset** with the
pitch held fixed, so it never tested the change it shipped alongside. Measured off
the boxes on disk — `solar_detections.json` was written 2026-08-23, three days
earlier:

| | |
|---|---|
| shipped module box short side | p50 **32.63 px** |
| today's `derive_pitch_px` | **37.42 px** (+14.7%) |
| module ids that re-key on the next detect run | **3,885 / 5,834 = 66.6%** |
| rows losing one to four modules | **2,275 / 3,078** |

⇒ **"1.0.0" denotes the PRE-#728 grid**, which is what every existing
adjudication was recorded against, and the running grid must not share that
number. Fixed by bumping to **1.1.0** (`9bf35ee5`, local-only; see Status).

🔑 The guard that catches this pins to the **live constant**, not a literal: a
test written against `"cropgrid-1.0.0+..."` passes no matter what the code
emits, which is exactly why the original six tests missed it.

### 🔴 A correct refusal must not read as an empty review queue

With 1.1.0 and 0 of 1,425 adjudications stamped, the next detect+analyse refuses
**every** verdict on block 087. That is correct. But `matched = 0` is precisely
what a site nobody has adjudicated produces, and `skipped_stale_grid` was written
by one line and **read by nothing** — no log, no warning, no gate. Fixed in
`771475a9` (local-only; see Status): a `stale_grid_wholesale` flag, WARNING on any refusal, ERROR when
total, both naming the backfill as the remedy.

## Tests — each verified RED before its fix

1. An adjudication stamped with a **different** grid version does **not** join by
   `module_id`, and lands in `skipped_stale_grid`.
2. A matching version **does** join by `module_id` (the guard is not simply off).
3. An exact `detection_id` match joins **regardless** of grid version.
4. An unstamped adjudication joins against v1 and does not silently pass against v2.
5. `crop_grid_version` survives `_with_refined_hint` — build a detection, refine
   it, assert the field is still there. This is the silent-drop guard.
6. Changing `CROP_GRID_VERSION` **or** the site's `[array]` dims changes the
   emitted string. Two separate tests: each component must be load-bearing on
   its own.

⚠️ **This PR changes no behaviour** — everything is v1, so every join behaves
exactly as it does today. That is what makes it safe to land, and it is also the
risk: *a flag that makes a feature safe hides whether the thing behind it works*.
So the tests must construct the version **mismatch explicitly**. None of them may
depend on a future bump to have something to assert.

## Explicitly out of scope

* Any change to the grid itself. `step`, the pitch source and the anchor are
  untouched here. That is the next PR.
* `estimate_row_phase_px`. It stays uncalled. Phase alone buys ~17% of the
  available gain and a per-row lattice fit is **refuted** — see
  [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md).
* `sample_row_profile`. Sampling variants move the lattice excess by ≤3%.

## Then, in order

🔴 **THIS ORDERING WAS WRONG AND IS CORRECTED. Measured 2026-08-28, same day.**
It read *"1. Fix `step` … removes the dominant error"*. It does not. Scored
against independently detected module boundaries:

| grid | within 2 px |
|---|---|
| current | 9.5% |
| **fix the period only** | **9.2%** ← a no-op |
| random shift (baseline) | 10.7% |
| + phase | 18.1% (see the caveat below) |
| phase + period | 16.7% |

Correcting the period while the starting offset stays arbitrary buys **nothing**,
and `corr(step, a row's true period) = +0.003` — the mask-snapped step carries no
information about a row's real scale, so the "flight-level pitch" rationale is
gone too. Shipping step 1 as written would have moved half the adjudicated crops
for zero benefit.

⚠️ **And the 18.1% is roughly 3x inflated by circularity.**
`estimate_row_phase_px` reads the Fourier phase of the inter-module dips; the
ground truth is peak-finding on the *same* profile. A broadband, lattice-free
null scores **15.0%** on that arm at matched peak density. The honest number is
held-out — fit the phase on one half of a row, score only the disjoint other
half: **+2.1 points, CI [+1.4, +2.8]**, with the null collapsing to +0.2 ± 0.4.

**The corrected order:**

1. **Phase, gated.** It is the only arm that moves anything. But
   `estimate_row_phase_px` has **no confidence gate**, and ⛔ `ROW_PERIOD_CONFIDENCE_MIN`
   is *not* the gate to use — the codebase already records it scoring 0.925 on a
   plain gradient. Gate on fitted-period peak height against the in-band
   background: bare ground measures 1.09, real rows 3.97.
   🔴 **Blocker:** 371 of 1,424 adjudications (26%) sit in rows carrying fewer
   than 6 modules, which every measurement on both sides excluded. On a short,
   lattice-free row an ungated estimator returns a *confident* half-module shift.
   Those rows must be **gated, not shifted blind**.
2. **The period**, second and small: with the phase fixed, a period fitted to the
   ground truth itself buys only 0.7 further points.
3. **Cross-frame pooling** if more is needed (~25 looks per module at 80/80
   overlap ⇒ ~5x phase-error reduction; band-passed frame registration lands
   within 3.2 px of GPS on 91% of pairs). 2–4 weeks.

⚠️ Ceiling check before spending any of that: a rigid (period, phase) fitted
directly to the ground truth reaches **61.3%**, and **27% of ground-truth
boundaries lie >4 px off any rigid lattice**. Nobody has characterised that
irregularity, and it caps every arm.

⚠️ `estimate_row_phase_px` hard-codes gap-is-darkest polarity — at a site or
hour where the inter-row strip reads hot it returns a *confident* half-module
error, which is worse than today's random.

## ✅ The reversal test was RUN, and the premise HOLDS (2026-08-28)

The thermal dips **are** module boundaries. Table joints are necessarily module
boundaries, so `distance(joint → nearest feature) / pitch` is 1.0 for boundaries
and 0.5 for centres: **thermal 1.004, RGB 1.046**, ~88% within ±0.15 of 1.0 and
~1% near 0.5. Both modalities independently find **8 modules per table** and
track k/8 with a max divergence of 0.112 of a pitch. None of it needed
cross-modal alignment. Figure: `terranova-workbench/out/visual_table_*.png`.

⚠️ **It nearly died on an artefact.** DJI's `FocalLengthIn35mmFilm` is
**diagonal**-based, so the RGB EXIF GSD is ~8% wrong and the first pass showed a
9% pitch disagreement. Caught by a seam-free panel-mask registration control
(3.948 vs the seam ratio 3.932; mask seam leak 0.032%) and by asking whether the
implied cell size is one anyone manufactures.

⛔ **REFUTED 2026-08-30 — see
[`gsd-per-sortie-calibration-2026-08-30.md`](gsd-per-sortie-calibration-2026-08-30.md).**
The owner's datasheet (JinkoSolar JKM405M-72HL-V, 2008x1002 mm) makes 1.13
**12.8% too big**; the cell is 166 mm (M6), not 182 mm (M10), and this RGB
cross-check inherited the thermal GSD's ~11% per-sortie altitude error. The
paragraph below is kept as the record of how a wrong answer looked confirmed.

~~✅ **`module_width_m = 1.13` is CORRECT.**~~ The RGB resolves the cell grid at
182 mm (M10); six across plus two 21 mm rails = **1134 mm**. The value has
carried an `inferred_not_datasheet` flag since 2026-08-17 and it is right. This
also dissolves the "pitch below the glass" paradox: the thermal pitch is ~38.2 px
= 1.155 m against a 1.134 m module, a ~21 mm gap.

⭐ **LEAD — this may be the arc's central mystery.** `crop_thumbnails.py` L33-34
implies a thermal→RGB scale of 4.0776 against a measured 3.93–3.95. That 3.5% is
**~10 thermal px of position-dependent error growing linearly from the frame
centre**, and as panels traverse the frame it would masquerade as *temporal*
drift — the exact shape of the "offset drifts 0 → −20 px within a flight"
symptom that defeated seven approaches. Not confirmed; first mechanism that fits.

⚠️ Unexplained: a GPS-baseline scale estimate gives RGB 0.833 cm/px (bimodal,
n=8), favouring the EXIF value. Discounted on scatter and because it implies an
unmanufacturable 198 mm cell, but not explained. **A tape measure on one module
settles it in thirty seconds** and retires the `inferred_not_datasheet` flag that
three separate findings now lean on.

## 🔴 2026-08-30 — THE PRESCRIBED ORDER IS REFUTED. RE-MEASURED, DO NOT SHIP THE PHASE FIX.

Every A/B above was taken with `module_width_m = 1.13` and an uncalibrated GSD.
**Both moved on 2026-08-30** (#741 datasheet dims + calibration + gap, #742 the
catalogue, #743 the self-check), so the ordering had to be re-derived rather
than carried — the platform's own rule about re-opening what a corrected
measurement decided.

Re-run on 120 block-087 frames, 339 rows, with today's config
(`1.002 x 2.008`, `gap 0.010`, `gsd_calibration 0.894`).
⚠️ **Every arm scored on the SAME held-out half of each row** — the first pass
scored the non-held-out arms on the whole row, which flattered them against a
phase arm restricted to half the data. Script: `scripts/grid_ab_2026_08_30.py`.

    grid                            n bnds   median |d|   within 2px
    A  current (mask-snapped step)    2341        9.27        9.8%
    B  physical pitch (config)        2341        9.93        9.4%
    C  + phase, HELD OUT              2341       11.05        9.0%
    R  random shift (baseline)        2341        9.43       10.6%

⇒ **All four are indistinguishable from random, and random is nominally the
best.** The held-out phase measures **−0.8 points**, against the **+2.1 [+1.4,
+2.8]** this memo records. That number does not reproduce under corrected
dimensions.

### The instrument was checked before the negative was believed

| check | result | expected |
|---|---|---|
| detected boundary spacing | **36–37 px**, stable across a 4-point prominence/distance sweep | the real lattice, ~37.5 |
| boundary depth | **5.34 K** | memo: 5.51 K |
| profile length / mask long_side | **1.0010** | 1.0 — no unit mismatch |
| best rigid (phase+period) fit, per row | **63–67% within 2 px** | memo ceiling 56.2% |

The lattice is real, the ground truth is sound, and a correctly placed grid
reaches **two thirds** — so the ~10% is a statement about the candidate grids,
not about the signal.

### What this means

* ⛔ **Do not ship the "phase, gated" fix.** Its evidence does not survive the
  corrected config. A half-row phase estimate is underpowered by construction
  (this memo already records per-half fundamental SNR ~2.5 ⇒ best-case phase sd
  1.7–2.4 px), and the measurement now agrees.
* ✅ **The period half is already done** — not by fixing `step`, but by #741/#742
  making `derive_pitch_px` correct at source. `step` still snaps to mask extent
  and it no longer matters much: A and B differ by 0.4 points.
* ⭐ **The ceiling is only reachable PER ROW**, by fitting phase *and* period —
  and a per-row lattice fit is refuted above (per-row pitch scatters ±5% against
  a pooled 1σ of 0.4%; the SNR gate does not select recoverable rows; split-half
  scoring of a fitted period is circular).
* ⇒ **The one route left with enough power is cross-frame phase pooling** (~25
  looks per module at 80/80 overlap ⇒ ~5x phase-error reduction). That is the
  2–4 week arc this memo already scoped, not a PR.

🔑 The reusable half: **a fix whose evidence was measured against inputs that
have since been corrected is not a fix, it is a leftover.** This one would have
shipped a grid change that moves half the adjudicated crops for a measured
*loss*.

---

## ⛔ 2026-08-30 — THE CONTENT-ONLY CARRY WAS BUILT ON THE WRONG INSET

`CONTENT_ONLY_GRID_TRANSITIONS` and
`scripts/stamp_content_invariant_adjudications.py` (#752) declared **one**
carryable transition, `("1.1.0", "1.2.0")` = inset **0.06 → 0.09**, and stamped
**368** of block 087's adjudications as proven unaffected by it.

**Block 087 never made that move.** Its detections carry
`created_at_utc = 2026-08-12`; #728 (inset 0.12 → 0.06) landed **2026-08-26**,
two weeks later. Checking out the tree as of 2026-08-12 shows
`MODULE_CROP_DEPTH_INSET_FRAC = 0.12`.

    the corpus's real move       0.12 -> 0.09    the crop GREW +7.9%
    what was assumed             0.06 -> 0.09    a 6.8% SHRINK
                                                 same magnitude, opposite sign

    of the new crop, never adjudicated           7.3%, all top and bottom
    mean ground content, crop they judged        0.0787
    mean ground content, crop that ships now     0.1004   (+27.6% relative)

⇒ **The 368 stamps were removed.** They may well be carryable; they were not
carryable *on that evidence*, and a proof computed for the wrong geometry is
worse than no proof.

### 🔑 It verified the destination and assumed the origin

    before, after = TRANSITION_GEOMETRY[pair]
    if abs(after - MODULE_CROP_DEPTH_INSET_FRAC) > 1e-9:   # DESTINATION: checked
        ...refuse...
    lo, hi = retained_band(before, after)                  # ORIGIN: on faith

`after` was checked against the code actually running. `before` came from a
hard-coded table with nothing tying it to the corpus, so the script could not
tell it was reasoning about the wrong move — and reported a confident, specific,
entirely wrong breakdown (856/50/180/368). **`corpus_grid_semver` closes it:**
the detections must *state* their grid, unanimously, and it must match `from`.
An unstamped corpus — every corpus produced before 2026-08-28 — now refuses.

### ⭐⭐ The question was vacuous, and the real risk points the other way

Under a **grow**, nothing is cropped out, so *"is the defect box still inside?"*
has no force. What a grow does is **add ground at the top and bottom edges** —
exactly where ground enters (non-panel fraction top 0.2983 / bottom 0.3987,
against ~0.13 left and right).

⇒ **A rejection is only reinforced by more ground. A confirmation can flip.**
Owner decision 2026-08-30: carry rejections, re-adjudicate confirmations.

### 🔴 And the guard has never once run on real data

Block 087 predates grid stamping, so **both sides are `None`** and
`_same_crop_grid(None, None)` is `True` — 100% of the corpus joins unchecked.
`tnv.verdicts.GRID_JOIN_UNGATED` (#753) makes that visible instead of letting
silence read as approval. A check that cannot fail is not a check.

### ⏭️ What the carry actually needs

`pitch_px` moved only **+0.19%** across the dims/GSD correction (the two errors
nearly cancelled), so module *positions* are preserved — but
`round(long_side / pitch)` flips on **4.9%** of row lengths, and on those rows
every index shifts. A string comparison cannot tell which 5%.

⇒ An exact old→new map keyed on `frame_id` + **pixel-space** polygon centroid,
which is grid-independent and survives a re-run. The pre-regrid corpus is
snapshotted at `sites/permian-block087-2026-08-11/analysis/_pre_regrid_snapshot/`
because the next detect run overwrites the evidence.

🔑 **The reusable half:** *a transition has two ends, and checking the one you
control is not checking the transition.* The origin was the half that could not
be seen from inside the running code — so it was the half that went unverified,
and it was wrong.
