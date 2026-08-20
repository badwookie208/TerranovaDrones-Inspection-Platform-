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

## 🔴 THESE CONSTANTS ARE PROVISIONAL AND THE CLASS DEFINITION DEPENDS ON THEM

`_HOT_DELTA_K` and the area band were chosen by PR-1 **to make a measurement,
not to ship**. PR-2c re-derives them against adjudicated labels. Two specific
hazards are already known:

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

#: Kelvin above the crop's own median that counts as "hot". PROVISIONAL (PR-1).
_HOT_DELTA_K: float = 5.0

#: Area bands, as a fraction of the module, that a bypass-diode fault occupies.
#: A module has three cell strings, so one dead string is ~1/3 and two are ~2/3.
#: Bands are wide because the crop includes frame and the hot region blurs.
#: PROVISIONAL (PR-1) — PR-2c re-derives them from labels.
ONE_THIRD_BAND: tuple[float, float] = (0.28, 0.42)
TWO_THIRDS_BAND: tuple[float, float] = (0.58, 0.75)

#: The hot pixels must be ONE region, not scattered cells that happen to sum to a
#: third of the module. A diode fault is contiguous by construction.
_MIN_LARGEST_SHARE: float = 0.70

#: Morphological opening kernel, to drop single-pixel noise before measuring.
_OPEN_KERNEL: int = 3


@dataclass(frozen=True)
class SubmoduleGeometry:
    """What the largest hot region on one module looks like."""

    hot_fraction: float          # largest region / module area
    largest_share: float         # largest region / all hot pixels
    elongation: float            # long side / short side of its bbox
    band: Optional[str]          # "one_third" | "two_thirds" | None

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

        mask = (t >= base + _HOT_DELTA_K).astype(np.uint8)
        mask = cv2.morphologyEx(
            mask, cv2.MORPH_OPEN, np.ones((_OPEN_KERNEL, _OPEN_KERNEL), np.uint8)
        )
        hot_total = int(mask.sum())
        if hot_total == 0:
            return None

        count, _labels, stats, _cent = cv2.connectedComponentsWithStats(mask)
        if count < 2:  # background only
            return None
        biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        area = float(stats[biggest, cv2.CC_STAT_AREA])
        x, y, w, hgt, _ = stats[biggest]

        frac = area / float(t.size)
        share = area / float(hot_total)
        elong = max(w, hgt) / max(1.0, float(min(w, hgt)))
        return SubmoduleGeometry(
            hot_fraction=frac,
            largest_share=share,
            elongation=elong,
            band=_band_for(frac, share),
        )
    except Exception:  # noqa: BLE001 — never break a frame over one crop
        return None


def _band_for(frac: float, largest_share: float) -> Optional[str]:
    """Which sub-string band this region falls in, if any.

    🔴 The contiguity test is not decoration. Without it, a module speckled with
    single-cell hotspots summing to a third of its area reads as a dead string —
    the geometry that DEFINES this class is that the hot area is ONE block.
    """
    if largest_share < _MIN_LARGEST_SHARE:
        return None
    if ONE_THIRD_BAND[0] <= frac < ONE_THIRD_BAND[1]:
        return "one_third"
    if TWO_THIRDS_BAND[0] <= frac < TWO_THIRDS_BAND[1]:
        return "two_thirds"
    return None
