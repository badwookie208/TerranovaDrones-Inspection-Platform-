"""Sub-string (bypass-diode) candidate geometry.

A bypass diode protects one of a module's three cell strings, so when one fails
the module goes hot in a CONTIGUOUS ~1/3 or ~2/3 block. A single-cell hotspot on
a 6x10 module is ~1/60 = 1.7% of its area. The two separate on GEOMETRY alone,
with no trained model — which is the whole reason this is a rule and not a head.

## Why a rule at all

`hotspot_unet` is trained on IRSAD + synthetic HOTSPOT tiles, and measured on
block 087 it **never produces a number** for ~90% of the modules whose geometry
looks like this (PR-2a: 103 of 115 never detected at all). That is the
`uniform_anomaly` situation — not a threshold that is too high, not a ranking
problem. Nothing downstream can reclassify a detection that was never made, so
the candidate has to be manufactured here.

## The constants HAVE now met labels — 2026-08-25

PR-1 chose `_HOT_DELTA_K` and an AREA band **to make a measurement, not to
ship**, and this docstring used to say so. They have since been re-derived
against 42 operator-labelled `bypass_diode` faults with 118 rejected
adjudications from the same site as controls, and the estimator itself was
replaced: an area-of-the-largest-2-D-blob rule became a widest-hot-COLUMN-RUN
rule, because a sub-string fault is constant down the module and fragments into
several blobs. That took the labels from 2/42 to 22/42 at 2/118 on the controls.

⚠️ What that does NOT establish: these are operator LABELS from a single queue
tier at a single site, so 52.4% is recall against them, not against ground
truth. `TWO_THIRDS_BAND` and `HALF_LENGTH_FILL_BAND` fire on ZERO of the 42, so
neither has been confirmed by a LABEL — but both do occur in the field. Swept
over 1,973 real modules from 40 frames of the same flight, the rule fires on
2.38% of modules (1.2 per frame, p90 3, max 6), split one_third 34 /
two_thirds 9 / half_cut 4.

And emission remains OFF — but NOT for the reason previously written down. See
`docs/scoping/submodule-emitter-dead-path-2026-08-25.md`: the emitter cannot
construct a record at all, and the "~100 candidates per frame" flood that was
recorded as the reason is not what this rule does.

Two hazards from the original derivation remain worth keeping in view:

* 🔴 **PR-1'S 2/3 ZERO WAS AN ARTEFACT OF ITS OWN BASELINE, MEASURED 2026-08-20.**
  PR-1 took the baseline from the crop's own median. Once MORE THAN HALF a
  module is hot, that median sits INSIDE the hot region, so `>= median + delta`
  matches nothing and the region vanishes. Detection dies exactly at 0.50:

  | hot fraction | 0.33 | 0.42 | 0.48 | 0.50 | 0.58 | 0.67 |
  |---|---|---|---|---|---|---|
  | crop-median result | 1/3 | 1/3 | none | none | none | none |

  So the 2/3 band was not rare at that site — it was **unreachable by
  construction**, and PR-1's 1.26% class rate is a LOWER BOUND that structurally
  excludes every two-string fault. The memo posed this as "rare, or merging with
  the module edge"; it was neither.

  ⇒ the baseline must come from OUTSIDE the module. `frame_panel_median_c` — the
  median over all panel pixels in the frame — barely moves when one module is
  two-thirds hot, so it does not collapse.
* `_GROUND_FOOTPRINT_FRAC` in the ground gate was 26x the observed signal when
  someone finally measured it. A constant that has never met a label is a
  hypothesis wearing a number's clothing.

## What this is NOT

It does not decide whether a candidate is a real fault. PR-1 established the
geometry is present at ~1.26% of modules, matching a competitor's 1.00% at the
same site, but the three candidates the head DID find were all rejected by the
operator. Whether this class is real here is an open question that adjudication
answers — which is why every candidate is stamped `-scaffold` and cannot reach a
customer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

#: Kelvin above the baseline that counts as "hot".
#:
#: 🔴 5.0 -> 3.0, measured 2026-08-25. A bypassed sub-string stops converting, so
#: the ~16% of absorbed flux that used to leave as electricity becomes heat over
#: the same area: dT = 0.16 x 982 / (20-30) = 5.2-7.9 K. Measured band BULK dT is
#: 5.5 K. At a 5.0 K threshold the band fragments — it was cutting through the
#: middle of the signal. `[anomaly_classes.string_outage]` in
#: config/iec_thresholds.toml already carried the same physics from the other
#: direction: four operator-located faults at +5.38/+5.31/+5.39/+8.74 K.
#:
#: 🔑 This is the single most valuable constant in the file. Measured against
#: the 42 labels, 5.0 K finds 6 of them and 3.0 K finds 22 — it is worth 16 of
#: the 22, with NO cost in false positives (2/118 either way).
_HOT_DELTA_K: float = 3.0

#: Band widths as a fraction of the crop's WIDTH axis.
#:
#: 🔑 The crop's columns ARE the module pitch, at full width and with no inset
#: (`module_crops_from_mask` sets `w=step`), while its rows carry `crop_depth`,
#: inset 12% at each end by `MODULE_CROP_DEPTH_INSET_FRAC`. So a band measured on
#: the WIDTH axis is a true fraction of the module and needs no correction — and
#: three bypass diodes make thirds of exactly that dimension.
ONE_THIRD_BAND: tuple[float, float] = (0.25, 0.45)
TWO_THIRDS_BAND: tuple[float, float] = (0.55, 0.80)

#: A sub-string fault is CONSTANT ALONG THE MODULE'S LENGTH, so the band must
#: fill most of it. This is what separates a diode band from a hotspot's halo.
#:
#: 🔑 Measured 2026-08-25 on 42 operator-labelled diode faults and 118 rejected
#: adjudications from the same site: 0.75 and 0.60 have the SAME recall (22/42),
#: and 0.75 HALVES the false positives (2/118 vs 4/118), taking enrichment from
#: 15.5x to 30.9x. It is free precision, which is why it is not looser.
MIN_LENGTH_FILL: float = 0.75

#: Half-cut modules put two cell strings in parallel halves, so a fault can take
#: one half of one string — the band's LENGTH fill lands here instead. Kept as a
#: distinct outcome rather than widened into MIN_LENGTH_FILL: omitting a real
#: variant is exactly how the 2/3 band came to read as absent for months.
#:
#: ⚠️ **THIS BAND HAS MET NO LABEL**, though it is not inert. It fires on 0 of
#: the 42 diode labels and 0 of the 118 rejected controls — but on a sweep of
#: 1,973 real modules it is 4 of the 47 candidates (two_thirds is 9). So the
#: geometry OCCURS; what is missing is any adjudicated verdict on whether it is
#: a fault. NOTHING in the platform records whether this site's modules are
#: half-cut — no make, model or cell layout is captured anywhere, including
#: `site.toml` — so the interpretation is a hypothesis even though the shape is
#: real. Confirm it with a label before anyone reports it to a customer.
HALF_LENGTH_FILL_BAND: tuple[float, float] = (0.35, 0.60)

#: Morphological opening kernel, to drop single-pixel noise before measuring.
_OPEN_KERNEL: int = 3


@dataclass(frozen=True)
class SubmoduleGeometry:
    """The widest contiguous hot COLUMN BAND on one module."""

    band_width_frac: float       # widest contiguous hot run / module width
    length_fill: float           # fraction of that band's pixels that are hot
    hot_fraction: float          # all hot pixels / module area (context only)
    band: Optional[str]          # "one_third" | "two_thirds" | "half_cut" | None

    @property
    def is_candidate(self) -> bool:
        return self.band is not None


def hot_geometry(
    thermal_crop: "np.ndarray",
    baseline_c: Optional[float] = None,
) -> Optional[SubmoduleGeometry]:
    """Measure the largest hot region on one module crop, or None.

    ``thermal_crop`` is degrees C for exactly one module — the crop IS the
    module, by construction of ``module_crops_from_mask``. Returns None when
    there is nothing hot, which is the common case and not an error.

    ``baseline_c`` is the reference the hot threshold sits above, and should be
    ``frame_panel_median_c`` — a frame-wide panel median. **Passing None falls
    back to the crop's own median, which CANNOT see a fault covering more than
    half the module** (see the module docstring); the fallback exists only so the
    function stays usable for single-crop analysis, and the emitter never uses
    it.

    Never raises: a malformed crop yields None rather than taking down a frame.
    """
    try:
        import cv2

        t = np.asarray(thermal_crop, dtype=np.float64)
        if t.ndim != 2 or t.size == 0:
            return None
        base = float(baseline_c) if baseline_c is not None else float(np.nanmedian(t))
        if not np.isfinite(base):
            return None

        hot = (t >= base + _HOT_DELTA_K)
        mask = cv2.morphologyEx(
            hot.astype(np.uint8), cv2.MORPH_OPEN,
            np.ones((_OPEN_KERNEL, _OPEN_KERNEL), np.uint8),
        ).astype(bool)
        if not mask.any():
            return None

        # 🔴 PROJECT ALONG THE MODULE'S LENGTH, then find the widest contiguous
        # run. 2-D connected components were the wrong instrument for a fault
        # that is constant down the module: at +5 K the band fragments, and the
        # blob's AREA fraction lands near 0.10 against a 0.28 floor.
        #
        # Measured 2026-08-25 on 42 operator-labelled diode faults, against 118
        # rejected adjudications from the same site as controls:
        #
        #   | estimator                        | labels      | controls   | enrich |
        #   |----------------------------------|-------------|------------|--------|
        #   | 2-D connected components (PR-1)  | 2/42  4.8%  | 0/118 0.0% |    --  |
        #   | column projection (this)         | 22/42 52.4% | 2/118 1.7% |  30.9x |
        #
        # ⚠️ 52.4% is RECALL AGAINST OPERATOR LABELS, not against ground truth,
        # and the labels themselves came from one queue tier at one site. It is
        # not a claim that the rule finds half the diode faults on any site.
        profile = t.mean(axis=0)
        on = profile >= (base + _HOT_DELTA_K)
        run = lo = 0
        best_run = best_lo = 0
        for j, v in enumerate(on):
            if v:
                if run == 0:
                    lo = j
                run += 1
                if run > best_run:
                    best_run, best_lo = run, lo
            else:
                run = 0
        if best_run == 0:
            return None

        width_frac = best_run / float(t.shape[1])
        band_cols = mask[:, best_lo:best_lo + best_run]
        fill = float(band_cols.mean()) if band_cols.size else 0.0
        return SubmoduleGeometry(
            band_width_frac=width_frac,
            length_fill=fill,
            hot_fraction=float(mask.mean()),
            band=_band_for(width_frac, fill),
        )
    except Exception:  # noqa: BLE001 — never break a frame over one crop
        return None


def _band_for(width_frac: float, length_fill: float) -> Optional[str]:
    """Which sub-string band this column run falls in, if any.

    🔴 The LENGTH-FILL test is not decoration, and it is what replaced the old
    contiguity check. A sub-string fault runs the module's full length; a
    single-cell hotspot's halo can be as wide but is not as long. Without this a
    module speckled with hot cells across a third of its width reads as a dead
    string. Measured, it is the discriminator carrying most of the separation:
    dropping it from 0.75 to 0.60 doubles the false positives at identical
    recall (see MIN_LENGTH_FILL).
    """
    in_third = ONE_THIRD_BAND[0] <= width_frac < ONE_THIRD_BAND[1]
    in_two_thirds = TWO_THIRDS_BAND[0] <= width_frac < TWO_THIRDS_BAND[1]
    if not (in_third or in_two_thirds):
        return None
    if length_fill >= MIN_LENGTH_FILL:
        return "one_third" if in_third else "two_thirds"
    # A half-cut module puts two strings in parallel halves, so one half of one
    # string can fault alone: right width, about half the length.
    if HALF_LENGTH_FILL_BAND[0] <= length_fill < HALF_LENGTH_FILL_BAND[1]:
        return "half_cut"
    return None
