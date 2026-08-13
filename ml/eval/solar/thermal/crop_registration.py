from __future__ import annotations

"""Measure the thermal→visible mapping error from array PITCH (crop-registration PR-1).

``crop_thumbnails.warp_visible_to_crop`` claims its output is "pixel-aligned to
the thermal crop". ``docs/scoping/crop-registration-2026-08-12.md`` measured that
claim false and left the *magnitude* open. This module measures it, and PR-2 is
supposed to act on what it says — so it is written to be trustworthy about its
own limits rather than to produce a number.

**Why pitch.** Three earlier approaches failed, each for a different reason, and
all three are recorded here so they are not retried:

1. *Cross-correlating column profiles* searched for a TRANSLATION and found no
   reliable peak (median +2 px, sd 109).
2. *Comparing the saved thermal PNG to RGB* is invalid: ``save_thermal_crop``
   applies a per-crop p2–p98 stretch, which destroys cross-crop comparability
   by construction.
3. *Finding the module edge inside the mapped crop* goes BLIND wherever the
   thing beyond the crop edge is another module rather than ground — and a
   blind run returns "the module fills the crop", which is exactly what a
   CORRECT mapping looks like. Measured: on one 20 m flight, 55 of 55 crops
   were blind on both axes while the naive form of the test reported
   ``k = 1.004`` — a confident "no error" from zero evidence.

Pitch avoids all three. It reads the array's PERIODIC structure, so it needs no
crop boundary, is unaffected by any offset, and does not care that the thermal
mask covers only part of what the visible frame shows.

**The measurement**, per frame:

1. Thermal: segmenter mask → ``ModuleCrop``s. Adjacent row centroids give the
   across-row displacement vector in thermal pixels. Pure geometry.
2. Map that vector through the production mapping
   (``_map_thermal_pt_to_visible``) to get the visible-pixel displacement the
   code BELIEVES it corresponds to.
3. Visible: measure the actual period along the mapped direction by
   autocorrelating a directional projection.
4. ``k = measured / mapped``. ``k = 1`` ⇒ the mapping is right on that axis.

**The control is the point.** The same autocorrelation estimator is run on the
THERMAL mask, where the geometric answer is already known from the crop
centroids. If it cannot reproduce a known answer in the channel where both are
available, its answer in the channel where only one is available means nothing.
On block 087 the control reads **1.013 (n=16)**; that is what licenses the
across-row figure, and its absence is what disqualifies the along-row one.

⚠️ **This measures SCALE only.** Pitch is offset-blind by construction. A
mapping with correct scale and a large, variable translation would read
``k = 1`` here and still be badly wrong. See ``ALONG_ROW_IS_UNCONTROLLED``.
"""

import logging
import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

logger = logging.getLogger(__name__)

#: An autocorrelation peak flatter than this is not a period. A flat
#: autocorrelation must return None, never the window's argmax — otherwise the
#: no-signal path produces a confident number.
MIN_PROMINENCE: float = 0.12

#: Search ±this fraction around the predicted period.
SEARCH_TOLERANCE: float = 0.45

#: Autocorrelation needs a couple of full periods to be meaningful.
MIN_PROFILE_PERIODS: float = 2.2

#: 🔴 Along-row pitch is NOT independently measurable in the thermal channel.
#: ``ModuleSegmenter`` emits ROW-level connected components; ``module_crops_from_mask``
#: then subdivides each row using an ESTIMATED pitch. So the along-row spacing of
#: the crop centres is a modelled quantity, not an observed one, and the thermal
#: autocorrelation along a row has measured prominence 0.000 — there is no
#: periodic signal there to control against. Any along-row k this module reports
#: is INDICATIVE ONLY and must not be used to change the mapping.
ALONG_ROW_IS_UNCONTROLLED = True


@dataclass(frozen=True)
class AxisMeasurement:
    """One axis of one frame. ``k`` is None when nothing could be measured."""

    k: Optional[float]
    measured_px: Optional[float]
    mapped_px: float
    controlled: bool


@dataclass(frozen=True)
class FrameMeasurement:
    across_row: Optional[AxisMeasurement]
    along_row: Optional[AxisMeasurement]
    #: autocorrelation ÷ geometry on the THERMAL mask; must be ~1.0 to trust k.
    control_across: Optional[float]
    control_along: Optional[float]


def directional_profile(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Mean intensity collapsed perpendicular to *angle_deg*.

    The returned profile therefore VARIES along *angle_deg*, which is what makes
    its autocorrelation a period in that direction. Rotation sign verified
    against synthetic stripes of known period and angle (see the tests): the
    opposite sign recovers 37.6 where the truth is 37.0.
    """
    import cv2

    h, w = image.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)
    rot = cv2.warpAffine(image.astype(np.float32), m, (w, h),
                         flags=cv2.INTER_LINEAR, borderValue=float("nan"))
    # Columns that fall entirely outside the rotated frame are all-NaN; that is
    # expected, not a problem, and they are dropped below.
    import warnings

    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        prof = np.nanmean(rot, axis=0)
    return prof[~np.isnan(prof)]


def period_from_profile(profile: Sequence[float], lo: float, hi: float) -> Optional[float]:
    """Dominant period within ``[lo, hi]`` px, or ``None``.

    ``None`` on: too short a profile, a constant profile, an empty search window,
    or a peak with prominence below ``MIN_PROMINENCE``. Every one of those is a
    "cannot measure", and none of them may be reported as a period.
    """
    p = np.asarray(profile, dtype=np.float64)
    if p.size < MIN_PROFILE_PERIODS * hi:
        return None
    p = p - p.mean()
    if not np.any(p):
        return None
    ac = np.correlate(p, p, mode="full")[p.size - 1:]
    if ac[0] == 0:
        return None
    ac = ac / ac[0]
    lo_i, hi_i = int(max(2, lo)), int(min(hi, ac.size - 2))
    if hi_i <= lo_i:
        return None
    seg = ac[lo_i:hi_i]
    i = int(np.argmax(seg))
    left = seg[:i].min() if i else seg[0]
    right = seg[i + 1:].min() if i + 1 < seg.size else seg[-1]
    if seg[i] - max(left, right) < MIN_PROMINENCE:
        return None
    lag = float(lo_i + i)
    if 0 < lag < ac.size - 1:                      # parabolic refinement
        a, b, c = ac[int(lag) - 1], ac[int(lag)], ac[int(lag) + 1]
        d = a - 2 * b + c
        if d != 0:
            lag += 0.5 * (a - c) / d
    return lag


def period_along(image: np.ndarray, vector: tuple[float, float]) -> Optional[float]:
    """Period along *vector*'s direction, searched around ``|vector|``."""
    n = math.hypot(*vector)
    if n < 4:
        return None
    ang = math.degrees(math.atan2(vector[1], vector[0]))
    return period_from_profile(directional_profile(image, ang),
                               n * (1 - SEARCH_TOLERANCE), n * (1 + SEARCH_TOLERANCE))


def row_vectors(crops) -> tuple[Optional[tuple[float, float]], Optional[tuple[float, float]]]:
    """``(along_row, across_row)`` displacement vectors in THERMAL px.

    across-row comes from row CENTROIDS, which are observed structure. along-row
    comes from crop centres within a row, which are a subdivision of an observed
    row by a modelled pitch — see ``ALONG_ROW_IS_UNCONTROLLED``.
    """
    rows: dict[int, list] = {}
    for c in crops:
        rows.setdefault(c.row_index, []).append(c)

    along: list[tuple[float, float]] = []
    for cs in rows.values():
        cs = sorted(cs, key=lambda c: c.index_in_row)
        for a, b in zip(cs, cs[1:]):
            if b.index_in_row - a.index_in_row == 1:
                along.append((b.cx - a.cx, b.cy - a.cy))

    cents = {r: (float(np.mean([c.cx for c in cs])), float(np.mean([c.cy for c in cs])))
             for r, cs in rows.items() if len(cs) >= 2}
    across: list[tuple[float, float]] = []
    for r in sorted(cents):
        if r + 1 in cents:
            across.append((cents[r + 1][0] - cents[r][0], cents[r + 1][1] - cents[r][1]))

    def med(vs):
        if not vs:
            return None
        return (float(np.median([v[0] for v in vs])), float(np.median([v[1] for v in vs])))

    return med(along), med(across)


def map_vector(vector: tuple[float, float], origin: tuple[float, float],
               thermal_hw: tuple[int, int], visible_hw: tuple[int, int]) -> tuple[float, float]:
    """*vector* in thermal px expressed in visible px by the PRODUCTION mapping.

    Taken as a difference of two mapped points rather than by re-deriving the
    scale, so this tracks ``_map_thermal_pt_to_visible`` even if its internals
    change — which is the whole point of measuring the shipped mapping.
    """
    from ml.inference.solar.thermal.crop_thumbnails import _map_thermal_pt_to_visible

    x0, y0 = origin
    a = _map_thermal_pt_to_visible(x0, y0, thermal_hw, visible_hw)
    b = _map_thermal_pt_to_visible(x0 + vector[0], y0 + vector[1], thermal_hw, visible_hw)
    return (b[0] - a[0], b[1] - a[1])


def measure_frame(thermal_mask: np.ndarray, visible_gray: np.ndarray, crops
                  ) -> FrameMeasurement:
    """Measure one frame. Any axis that cannot be measured comes back ``None``."""
    along_v, across_v = row_vectors(crops)
    th, tw = thermal_mask.shape[:2]
    vh, vw = visible_gray.shape[:2]
    origin = (tw / 2.0, th / 2.0)

    def axis(vec) -> tuple[Optional[AxisMeasurement], Optional[float]]:
        if vec is None:
            return None, None
        geom = math.hypot(*vec)
        ctrl_px = period_along(thermal_mask, vec)
        control = (ctrl_px / geom) if (ctrl_px and geom) else None
        mapped = map_vector(vec, origin, (th, tw), (vh, vw))
        mapped_n = math.hypot(*mapped)
        got = period_along(visible_gray, mapped)
        k = (got / mapped_n) if (got and mapped_n) else None
        return AxisMeasurement(k=k, measured_px=got, mapped_px=mapped_n,
                               controlled=control is not None), control

    across, ctrl_ac = axis(across_v)
    along, ctrl_al = axis(along_v)
    return FrameMeasurement(across_row=across, along_row=along,
                            control_across=ctrl_ac, control_along=ctrl_al)


def summarize(frames: Sequence[FrameMeasurement]) -> dict:
    """Medians and counts. Reports n for every figure, because a median of two
    is not a measurement and the reader must be able to see that."""
    def med(vals):
        vals = sorted(v for v in vals if v is not None)
        return (vals[len(vals) // 2] if vals else None), len(vals)

    k_ac, n_ac = med([f.across_row.k if f.across_row else None for f in frames])
    k_al, n_al = med([f.along_row.k if f.along_row else None for f in frames])
    c_ac, nc_ac = med([f.control_across for f in frames])
    c_al, nc_al = med([f.control_along for f in frames])
    return {
        "across_row_k": k_ac, "across_row_n": n_ac,
        "across_row_control": c_ac, "across_row_control_n": nc_ac,
        "along_row_k": k_al, "along_row_n": n_al,
        "along_row_control": c_al, "along_row_control_n": nc_al,
        "along_row_is_uncontrolled": ALONG_ROW_IS_UNCONTROLLED,
        "measures": "scale only — pitch is offset-blind by construction",
    }


__all__ = [
    "ALONG_ROW_IS_UNCONTROLLED",
    "MIN_PROMINENCE",
    "AxisMeasurement",
    "FrameMeasurement",
    "directional_profile",
    "map_vector",
    "measure_frame",
    "period_along",
    "period_from_profile",
    "row_vectors",
    "summarize",
]
