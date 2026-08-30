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
#:
#: ⚠️ **2026-08-28 — "no periodic signal" is about THE MASK, not the imagery, and
#: reads as more than it measured.** Prominence 0.000 was measured on the
#: SEGMENTER MASK, which has no along-row structure by construction (row-level
#: components). The TEMPERATURE ARRAY does: plain
#: `find_peaks(-profile, prominence=1.0)` finds ~3,300 inter-module gaps over 252
#: rows, median spacing 37.00 px and median depth 5.51 K, matching
#: `module_width_m` to 1.2%. The two are different measurements on different
#: objects, so this is a scope correction rather than a contradiction — but the
#: sentence above, read alone, would tell you not to look. Look.
#: The flag stays True: what this module reports is still derived from the mask.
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


# ---------------------------------------------------------------------------
# PR-2: the OFFSET, which pitch cannot see
# ---------------------------------------------------------------------------
#
# Pitch settled scale and is offset-blind by construction, so the translation is
# measured separately — by matching the thermal frame against the visible one.
#
# 🔴 The hard part is that a solar array is PERIODIC, so a translation against it
# is determined only MODULO the row pitch. Without a guard the matcher returns a
# confident answer that hops between rows: over 39 frames it gave |d| clustered
# at 822 px with dx alternating +820 / −820, and a median of +28 px that was two
# opposite-signed clusters cancelling. ``MIN_MATCH_RATIO`` is what refuses that.
#
# 🔑 The template must be the THERMAL IMAGE, not the module mask. With the mask,
# the non-periodic features that break the ambiguity — a vehicle, a road, a
# service track — are in the FRAME but not in the thing being matched, so 86 of
# 87 boundary frames came back ambiguous. With the thermal image they resolve.
#
# Cross-modal, but the polarity agrees on desert PV: cool modules are dark in
# RGB, hot ground is bright, so temperature correlates positively with visible
# brightness and ordinary normalised cross-correlation applies. ⚠️ That is a
# SITE-SPECIFIC premise — see docs/scoping/multi-site-generalisation.

#: Reject a match weaker than this outright.
MIN_MATCH_PEAK: float = 0.30

#: The anti-aliasing guard. Best peak must beat the best peak OUTSIDE a
#: suppressed neighbourhood by this factor. Measured: at 1.15 three of four
#: survivors were still sitting on the lattice value; 1.45 removes them.
MIN_MATCH_RATIO: float = 1.45

#: Suppression radius as a fraction of the row pitch, for the runner-up search.
SUPPRESS_PITCH_FRACTION: float = 0.7

#: 🔴 The method's CEILING, not a tuning knob. An offset of half a row pitch is
#: geometrically indistinguishable from a one-row lattice hop, so beyond this
#: the answer cannot be trusted no matter how confident the correlation looks.
#: Added 2026-08-13 after a 4-frame bin returned dx = -852 px — almost exactly
#: one row pitch — while passing MIN_MATCH_RATIO. The ratio guard tests whether
#: ONE peak dominates; it cannot tell which lattice cell that peak sits in.
#: Anything larger is reported as unmeasurable rather than as a large offset.
MAX_OFFSET_PITCH_FRACTION: float = 0.5


@dataclass(frozen=True)
class OffsetMeasurement:
    """Visible-pixel translation from where the mapping puts the thermal frame."""

    dx: float
    dy: float
    peak: float
    ratio: float

    @property
    def magnitude(self) -> float:
        return math.hypot(self.dx, self.dy)


def thermal_in_visible_grid(temperature: np.ndarray, thermal_hw: tuple[int, int],
                            visible_hw: tuple[int, int], down: int = 4):
    """Resample the thermal frame onto the visible pixel grid via the PRODUCTION
    mapping. Returns ``(image, x0, y0)`` — the patch and its origin in
    downsampled visible pixels — or ``(None, 0, 0)`` when it lands too small.

    Contrast is normalised p2–p98 so the correlation is against structure rather
    than absolute temperature. ⚠️ That makes this unusable as a temperature
    measurement; it is a registration template only.
    """
    import cv2

    from ml.inference.solar.thermal.crop_thumbnails import _map_thermal_pt_to_visible

    th, tw = thermal_hw
    vh, vw = visible_hw
    corners = [_map_thermal_pt_to_visible(x, y, thermal_hw, visible_hw)
               for x, y in ((0, 0), (tw - 1, 0), (tw - 1, th - 1), (0, th - 1))]
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    x0, x1 = int(max(0, min(xs))), int(min(vw, max(xs)))
    y0, y1 = int(max(0, min(ys))), int(min(vh, max(ys)))
    ow, oh = (x1 - x0) // down, (y1 - y0) // down
    if ow < 40 or oh < 40:
        return None, 0, 0
    src = np.array([[0, 0], [tw - 1, 0], [tw - 1, th - 1], [0, th - 1]], np.float32)
    dst = np.array([[(p[0] - x0) / down, (p[1] - y0) / down] for p in corners], np.float32)
    t = np.asarray(temperature, np.float32)
    lo, hi = np.percentile(t, 2), np.percentile(t, 98)
    t = np.clip((t - lo) / max(1e-6, hi - lo), 0, 1) * 255.0
    warped = cv2.warpPerspective(t, cv2.getPerspectiveTransform(src, dst), (ow, oh),
                                 flags=cv2.INTER_LINEAR)
    return warped, x0 // down, y0 // down


def match_with_guard(search: np.ndarray, template: np.ndarray, suppress_px: float
                     ) -> Optional[tuple[int, int, float, float]]:
    """``(x, y, peak, ratio)`` of the best match, or ``None``.

    ``None`` covers a degenerate template, a template that does not fit inside
    the search image, a peak under ``MIN_MATCH_PEAK``, and — the one that
    matters — a runner-up outside the suppressed neighbourhood that is nearly as
    good, which means the periodic scene did not determine the answer.
    """
    import cv2

    if template.size == 0 or float(np.std(template)) < 1e-6:
        return None
    if template.shape[0] >= search.shape[0] or template.shape[1] >= search.shape[1]:
        return None
    res = cv2.matchTemplate(search.astype(np.float32), template.astype(np.float32),
                            cv2.TM_CCOEFF_NORMED)
    _, peak, _, loc = cv2.minMaxLoc(res)
    if peak < MIN_MATCH_PEAK:
        return None
    r = max(3, int(suppress_px))
    masked = res.copy()
    masked[max(0, loc[1] - r): loc[1] + r + 1, max(0, loc[0] - r): loc[0] + r + 1] = -1.0
    second = float(masked.max())
    ratio = float("inf") if second <= 0 else peak / second
    if ratio < MIN_MATCH_RATIO:
        return None
    return loc[0], loc[1], float(peak), float(ratio)


def measure_frame_offset(temperature: np.ndarray, visible_gray: np.ndarray,
                         row_pitch_visible_px: float, down: int = 4,
                         pad: int = 40) -> Optional[OffsetMeasurement]:
    """Translation between where the mapping puts the thermal frame and where the
    visible frame actually shows it. ``None`` when the scene leaves it ambiguous.
    """
    import cv2

    th, tw = temperature.shape[:2]
    vh, vw = visible_gray.shape[:2]
    tmpl, tx, ty = thermal_in_visible_grid(temperature, (th, tw), (vh, vw), down)
    if tmpl is None or tmpl.shape[0] <= 2 * pad or tmpl.shape[1] <= 2 * pad:
        return None
    tmpl = tmpl[pad:-pad, pad:-pad]           # leave search room around it
    search = cv2.resize(visible_gray.astype(np.float32), (vw // down, vh // down),
                        interpolation=cv2.INTER_AREA)
    got = match_with_guard(search, tmpl, SUPPRESS_PITCH_FRACTION * row_pitch_visible_px / down)
    if got is None:
        return None
    x, y, peak, ratio = got
    dx, dy = (x - (tx + pad)) * down, (y - (ty + pad)) * down
    # Past half a row pitch this is indistinguishable from a lattice hop. Refuse
    # rather than report a large offset that is really a one-row error.
    if math.hypot(dx, dy) > MAX_OFFSET_PITCH_FRACTION * row_pitch_visible_px:
        return None
    return OffsetMeasurement(dx=dx, dy=dy, peak=peak, ratio=ratio)


def summarize_offsets(offsets: Sequence[Optional[OffsetMeasurement]]) -> dict:
    """Medians, spread and counts. ``None`` — never 0.0 — when nothing measured:
    a zero offset is a specific claim (the mapping is perfect), not a way of
    saying there was no data."""
    ok = [o for o in offsets if o is not None]
    if not ok:
        return {"n": 0, "n_refused": len(offsets), "dx": None, "dy": None,
                "magnitude": None, "dx_sd": None, "dy_sd": None}
    dx = np.array([o.dx for o in ok], float)
    dy = np.array([o.dy for o in ok], float)
    return {
        "n": len(ok),
        "n_refused": len(offsets) - len(ok),
        "dx": float(np.median(dx)),
        "dy": float(np.median(dy)),
        "dx_sd": float(dx.std()),
        "dy_sd": float(dy.std()),
        "magnitude": float(np.median(np.hypot(dx, dy))),
    }


__all__ = [
    "ALONG_ROW_IS_UNCONTROLLED",
    "MIN_MATCH_PEAK",
    "MIN_MATCH_RATIO",
    "MIN_PROMINENCE",
    "SUPPRESS_PITCH_FRACTION",
    "AxisMeasurement",
    "FrameMeasurement",
    "OffsetMeasurement",
    "directional_profile",
    "map_vector",
    "match_with_guard",
    "measure_frame",
    "measure_frame_offset",
    "period_along",
    "period_from_profile",
    "row_vectors",
    "summarize",
    "summarize_offsets",
    "thermal_in_visible_grid",
]
