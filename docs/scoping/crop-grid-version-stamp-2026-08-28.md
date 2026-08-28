# Stamp the crop grid, and make the verdict join refuse across versions

**Status:** SCOPED, not started. **This is the prerequisite for the registration
fix** — no grid change can land before it.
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
cropgrid-<semver>+dims:<short>x<long>      e.g. cropgrid-1.0.0+dims:1.130x2.280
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

1. **`module_crops.py`** — `CROP_GRID_VERSION = "1.0.0"` and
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
6. **Migration** — one-time stamp of existing adjudications with
   `cropgrid-1.0.0+dims:...`, mirroring the D-BD3 `module_id` migration that
   stamped 1,274 of 1,275. Existing labels *were* made on today's grid, so this
   records a fact rather than assuming one.

### The back-compat decision, stated because it is the dangerous one

A missing `crop_grid_version` is treated as **v1** (today's grid), not as
"matches whatever is running". Treating it as a match is the platform's signature
defect — *the failure path producing the value that means "fine"* — and it would
make every pre-existing label silently survive the very change this PR exists to
catch. The migration is what makes v1 a recorded fact instead of an assumption.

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

1. **Fix `step`** — flight-level fitted pitch; stop re-deriving it from the mask
   extent; let the grid not exactly tile a ragged mask. Removes the p50 4.4% /
   p90 10.6% per-row term, the dominant error.
2. **Correct `MODULE_SHORT_M`-as-pitch** — it is the module WIDTH used as a
   PITCH; true pitch is width + gap, +0.91%, implying a 0.8 cm gap.
3. **The anchor**, via phase pooled **across frames** (~25 looks per module at
   80/80 overlap ⇒ ~5x phase-error reduction). Band-passed frame registration
   lands within 3.2 px of GPS on 91% of pairs, so the blocker there opens. 2–4
   weeks.

⚠️ Carried into step 1: **8.3% of production crops (860/10,403) come from rows
with n<6**, which every measurement on both sides of this review excluded. And
`estimate_row_phase_px` hard-codes gap-is-darkest polarity — at a site or hour
where the inter-row strip reads hot it returns a *confident* half-module error.

⚠️ The cheapest thing that would reverse the whole programme: overlay the
detected thermal minima on the `_V.JPG` RGB siblings, where module edges are
visible without any thermal interpretation. The data is already on disk.
