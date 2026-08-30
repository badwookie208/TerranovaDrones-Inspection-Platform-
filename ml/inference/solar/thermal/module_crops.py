from __future__ import annotations

"""
Row mask -> individual module crops (crop-to-module arc, Phase 3b).

Turns ``ModuleSegmenter``'s panel-row mask into per-module crops that match
HotspotUNet's *training* distribution: one module filling the input.

Why this exists
---------------
HotspotUNet was trained on IRSAD single-module chips resized **24×40 -> 256×256**
— one module fills the whole input. Production fed it 640×512 frames where a
module is ~26×52 px: a **content** mismatch (mostly desert) *and* a **~10× scale**
mismatch. The result, measured on the real 2026-07-14 Permian flight: 100% of
24,462 detections on hot ground, not one on a panel. Masking the ground fixes
only the first half. Cropping to modules fixes both, because a cropped module
resized to 256×256 **is** the training distribution.

The pitch is derived, not hardcoded
-----------------------------------
Measured across all 189 hand-labelled row polygons: the row's **short axis** is
54 px ≈ **2.38 m** at 4.4 cm/px, against a 400 W module's 2.28 m long side. So a
row is **one module deep, portrait** — the module's long axis runs across the row,
and the pitch *along* the row is the module's short side (~1.13 m).

That gives a **scale-invariant** pitch:

    pitch_px = row_depth_px * (MODULE_SHORT_M / MODULE_LONG_M)

The row measures its own scale. This matters concretely: the July flight was at
30.566 m AGL and January at 32.071 m, so their GSDs differ — a hardcoded pixel
pitch would be wrong for one of them, and would be silently wrong for every
future flight at a new altitude.

Known limits (recorded, not solved)
-----------------------------------
* **Uniform pitch is assumed.** Real rows have gaps, end-of-row hardware, and the
  site plan's interior O&G pads. Subdivision will mis-slice there.
* **Row depth is taken as one module.** A 2-in-portrait tracker would double it
  and halve every derived pitch. The measurement says 1-up for THIS site; a new
  site must be re-measured, not assumed.
* **A clipped row lies about its own depth.** A row running off the frame edge
  has a short axis smaller than a module, so the pitch is derived from the
  **median row depth across the frame**, not per-row.
"""

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

from thermography.extract.solar.contract import normalised_gsd_calibration

logger = logging.getLogger(__name__)

#: Physical module dimensions (m). 400 W JA/Jinko-class 144-half-cell module,
#: matching the 2W Permian site plan's module_wp=400. The RATIO is what matters
#: — it converts a measured row depth into a pitch without needing the GSD.
MODULE_LONG_M = 2.28

#: Air gap between two adjacent module FRAMES along a row, in metres. The module
#: PITCH is ``short_m + this``, and ``derive_pitch_px`` needs the pitch, not the
#: module -- ``MODULE_SHORT_M`` has been standing in for a pitch since the file
#: was written (recorded 2026-08-28, fixed 2026-08-30).
#:
#: Defaults to 0.0 so a site that does not declare a gap behaves EXACTLY as it
#: did: the old value absorbed the gap into an over-large module width, and
#: correcting the width without restoring the gap makes the grid worse, not
#: better (measured on block 087: -0.43% -> -1.24% against the real lattice,
#: back to -0.25% with the gap). 0.0 is not a claim that the gap is zero; it is
#: a claim that this site has not measured one.
MODULE_GAP_M = 0.0


def _gap(module_gap_m: "Optional[float]") -> float:
    """Resolved inter-module gap (m). Negative or unusable -> the constant."""
    if isinstance(module_gap_m, bool) or not isinstance(module_gap_m, (int, float)):
        return MODULE_GAP_M
    g = float(module_gap_m)
    if not np.isfinite(g) or g < 0.0 or g > 0.25:
        logger.warning("module_gap_m=%r is not a plausible inter-module gap; "
                       "using %.3f m", module_gap_m, MODULE_GAP_M)
        return MODULE_GAP_M
    return g


def _dims(module_dims: "Optional[tuple[float, float]]") -> tuple[float, float]:
    """``(short_m, long_m)`` for this site, or the platform constants.

    🔴 The RATIO drives the pitch that subdivides a row into modules, and
    ``ModuleCrop.module_key`` — hence ``module_id``, hence the review queue's
    adjudication re-key — is an INDEX produced by that subdivision. Measured
    2026-08-18: a 0.088% ratio change (2.278 vs 2.28) re-indexed modules on 1 of
    60 block-087 frames. Changing these for an existing site silently re-points
    its labels; it is not a cosmetic config knob.
    """
    if not module_dims:
        return MODULE_SHORT_M, MODULE_LONG_M
    short_m, long_m = module_dims
    if not (short_m and long_m) or short_m <= 0 or long_m <= 0:
        return MODULE_SHORT_M, MODULE_LONG_M
    return float(short_m), float(long_m)
MODULE_SHORT_M = 1.13

#: Ignore mask blobs smaller than this (px). Below it we are slicing speckle.
MIN_ROW_AREA_PX = 400

#: A row whose depth is below this fraction of the frame's median row depth is
#: clipped or spurious; it still gets cropped, but never votes on the pitch.
_PITCH_VOTE_MIN_FRAC = 0.6

#: How far a blob's depth may stray from ONE MODULE (as predicted by the GSD)
#: before it is not a panel row. This is the only *absolute* anchor in the file
#: and it exists because a purely self-referential derivation cannot tell a real
#: row from a sliver: measured on frame DJI_20260120153858_1157_T, the segmenter
#: emitted three slivers 8.9-12.2 px deep against a real row's ~54 px. Every one
#: passed MIN_ROW_AREA_PX, and because they were the ONLY blobs in frame they set
#: the median themselves — pitch collapsed to 5.6 px and a 190 px sliver was
#: sliced into 34 "modules". Speckle became inventory.
#:
#: Real rows measure 0.99-1.29x expected across both flights, so 0.5-1.6 is wide
#: enough for GSD error and clipped rows, and tight enough to reject slivers
#: (0.21x). It also rejects a 2-up portrait tracker (~2.0x) — deliberately: this
#: site is 1-up (measured over 189 hand-labelled polygons), and on a 2-up site
#: the honest outcome is "no crops, loudly" rather than every module silently
#: sliced at twice its true width.
_ROW_DEPTH_MIN_FRAC = 0.5
_ROW_DEPTH_MAX_FRAC = 1.6

#: Fraction trimmed from EACH end of the module box along the row DEPTH (short
#: axis). CORRECTED 2026-07-25: the -candidate segmenter's labels AND predictions
#: are actually TIGHT (val IoU 0.90, P 0.95; verified by overlaying masks on frames
#: and running the model over the corpus) — the box does NOT run "loose" and a
#: relabel retrain would NOT help. The real residual is a 1-2 px boundary sliver
#: along the row long-edge (small-U-Net upsampling jitter), now handled PRIMARILY by
#: raising the segmenter decision threshold 0.5 -> 0.6 (ModuleSegmenter.segment).
#: This depth inset is a modest secondary trim of that sliver — kept small so real
#: edge/bottom-row and PID (edge-of-module) defects survive; the PITCH (long axis)
#: is NOT inset (it borders adjacent modules, not ground). With the 0.6 threshold
#: doing the primary work this could likely be reduced/removed — confirm on a
#: re-detect before touching it.
#:
#: 🔴 **0.12 -> 0.06, measured 2026-08-26.** The paragraph above says the 0.6
#: segmenter threshold does "the primary work" and this is a "modest secondary
#: trim", and asks for exactly this change: *"could likely be reduced/removed —
#: confirm on a re-detect before touching it."* Confirmed, three ways:
#:
#: * **There is no sliver to trim.** A ruler built from the VISIBLE imagery —
#:   glass is unambiguous in RGB, and the along-row module pitch in the same
#:   image calibrates it, so no registration and no intrinsics — puts the glass
#:   at 2.20 m across the row. The 0.6 thermal mask sits at 1.735 m, i.e. **23 cm
#:   INSIDE the glass on each side**. The mask under-runs the module at every
#:   threshold >= 0.20; it never runs loose.
#: * **So the inset was compounding an under-run, not correcting an over-run.**
#:   At 0.12 the crop kept **1.60 m of a ~2.20 m module — a third of every
#:   module's depth discarded**. At 0.06 it keeps 1.85 m.
#: * **The recovered pixels are module, not shadow.** Paired on `module_key`
#:   (identical across insets, see below) over 1,553 modules: 22 new keeps, 9
#:   lost. Re-measuring dT against a PANEL-ONLY baseline — pixels within +-5 K of
#:   the frame panel median, excluding inter-row shadow and sunlit ground — the
#:   new keeps do not move (12.8 -> 12.9 K, shrink 0.0) and **22 of 22 stay above
#:   the IEC 10 K floor.** A shadow-baseline artifact shrinks under that test;
#:   these do not.
#:
#: 🔑 **Why this layer and not the segmenter threshold.** The 13% pitch error is
#: mask erosion, and the obvious fix is to lower the 0.6 threshold — but that was
#: measured and REFUSED. It moves the mask, so on the 21 verified bare-desert
#: tiles in `permian_modules_v1` a 0.30 threshold grows a phantom panel row where
#: 0.60 grows none; it re-keys `module_id` for 22% of crops and with it 1,275
#: adjudications; and its apparent recall gain was a denominator move (conditional
#: on the head firing, the keep rate FELL 11.73% -> 10.99%). This constant moves
#: the CROP: **module count and `module_key` are bit-identical at 0.12 / 0.06 /
#: 0.00 (1,553 each)**, so it cannot invent a row on bare ground and cannot
#: re-point a single label.
#:
#: ⚠️ It is not free. Ground rejections rise 110 -> 184 and crops over the #692
#: fabricated-fraction gate rise 13.8% -> 15.1%, because a module's true edge IS
#: ground-coupled and a deeper crop reaches further off-frame. Those are caught
#: by gates that exist; the 9 lost keeps are the real cost and are unexplained.
#: ⛔ Do NOT continue to 0.00 on this evidence — ground rejections triple (391)
#: and the conditional keep rate finally moves, which is the shape of a gate
#: being overwhelmed rather than a detector improving.
#:
#: ⭐ **0.06 -> 0.09, 2026-08-30, on a measured TRADE.** #728's reasoning above
#: is about recovering module depth and stands; what it never measured is what
#: the recovered depth lets IN. Measured on 90 frames / 257 rows, non-panel area
#: inside a crop by position:
#:
#:     top 0.2983 · bottom 0.3987  => across-row edges 0.3485  (this constant)
#:     left 0.1254 · right 0.1477  => along-row edges  0.1366  (the phase arc)
#:     middle 0.0496                  ratio 2.55x
#:
#: Ground enters from the depth edges at **2.55x** the rate it enters from the
#: along-row edges — the axis the whole crop-registration arc was working, and
#: which an ORACLE grid was measured to improve by only -2.2% (#750).
#:
#: The trade, against 488 confirmed and 767 rejected adjudicated crops, using
#: each defect's recorded `defect_bbox_crop_px` centre on the depth axis:
#:
#:     inset   mean ground   REAL lost   ARTIFACT lost   ratio
#:     0.06        0.1318        0.0%           0.0%       —
#:     0.09        0.1004        7.8%          18.0%    2.31x   <- here
#:     0.12        0.0787       15.0%          31.7%    2.11x
#:     0.22        0.0494       33.0%          61.9%    1.87x
#:
#: 🔑 The ratio is BEST at the smallest trim and decays, so this is not "trim
#: further is better". 0.09 keeps real-defect loss at **7.8%**, inside the
#: owner's recorded 5-10% acceptance, for 18% artifact removal and a 24% cut in
#: ground content. 0.12 costs 15% — outside that band — for a WORSE ratio.
#:
#: ⛔ An ASYMMETRIC inset was tested and REFUTED: artifacts sit at BOTH depth
#: edges (16% in the lowest octile, 34% in the highest), so trimming one end
#: scores 2.01-2.14x against symmetric's 2.12-2.16x.
#:
#: ⚠️ "Centre lost" is an UPPER BOUND on real-defect loss — a partly trimmed
#: defect may still be detected, and this does not simulate re-detection. The
#: corpus is the adjudicated one, self-selected, one site, one flight.
#: ⚠️ **42.8% of confirmed defects already touch the crop's depth edge at 0.06**,
#: so defects genuinely live at the module's depth extremes. That is also why
#: the numbers here are a bound and not a simulation.
MODULE_CROP_DEPTH_INSET_FRAC = 0.09

#: Bump when the CROP GRID's geometry changes. Not a model version: the grid
#: gates nothing, and folding it into ``_combine_model_versions`` would make
#: ``_is_publishable_model_version`` parse a component that has no ``-prod``
#: stage.
#:
#: 🔴 **Bump this for a change to ANY of:** the pitch source
#: (:func:`derive_pitch_px`), ``step`` in :func:`module_crops_from_mask`, the
#: grid anchor (``start = -long_side/2 + step/2``), or
#: ``MODULE_CROP_DEPTH_INSET_FRAC``.
#:
#: The first three move which physical module gets ``index_in_row``, and
#: ``module_id`` is the join key for 1,425 adjudications and 1,274 D-BD3 verdict
#: stamps — a shift re-points labels at different glass WITHOUT ERRORING.
#:
#: ⚠️ **The inset is here for a DIFFERENT reason, and this comment used to state
#: the wrong one.** #728 measured module count and ``module_key`` as
#: **bit-identical at 0.12 / 0.06 / 0.00** (1,553 each), so the inset cannot
#: re-point a label. What it changes is the crop's CONTENT: measured 2026-08-30,
#: moving 0.06 -> 0.09 trims **7.8% of confirmed defects' centres** out of the
#: crop. A verdict recorded against the deeper crop no longer describes what the
#: trimmed one shows, so the join must still refuse — for content, not identity.
#:
#: 🔴 **"1.0.0" IS TAKEN. It denotes the grid BEFORE #728**, which is the grid
#: every existing adjudication was recorded against — `solar_detections.json`
#: on block 087 was written 2026-08-23 and #728 landed 2026-08-26. #728 changed
#: `derive_pitch_px` from the row-depth form to `short_m / gsd` while arguing
#: only the crop inset in its message: a **+14.7%** pitch move (32.63 -> 37.42 px
#: measured off the shipped boxes) that re-keys **3,885 of 5,834 module ids
#: (66.6%)** and drops modules from 2,275 of 3,078 rows.
#:
#: So the running grid MUST NOT be 1.0.0, or `tnv.verdicts._same_crop_grid`
#: reads an unstamped verdict as matching it and applies it to different glass.
#: Pinned by `test_an_unstamped_verdict_does_not_join_to_a_CURRENT_grid_detection`.
#: 🔴 **1.2.0 (2026-08-30):** ``MODULE_CROP_DEPTH_INSET_FRAC`` 0.06 -> 0.09.
#: Not an identity change — ``module_key`` is unaffected — but 7.8% of confirmed
#: defects lose their centre, so every existing verdict must be re-stamped
#: rather than joined across.
CROP_GRID_VERSION = "1.2.0"


@dataclass(frozen=True)
class ModuleCrop:
    """One module's oriented box in frame pixel space."""

    cx: float
    cy: float
    w: float
    h: float
    angle_deg: float
    row_index: int
    index_in_row: int

    @property
    def module_key(self) -> str:
        """Stable within a frame. NOT a site-wide module_id — that needs an asset
        tree or a georeferenced grid, and this site has neither (and no RTK, so a
        grid could not be aligned to 1.1 m modules anyway)."""
        return f"r{self.row_index}m{self.index_in_row}"


def crop_grid_version(module_dims: "Optional[tuple[float, float]]",
                      gsd_calibration: "Optional[float]" = None,
                      module_gap_m: "Optional[float]" = None) -> str:
    """Identity of the grid that produced a ``module_key``.

    ``"cropgrid-<semver>+dims:<short>x<long>"``, e.g.
    ``"cropgrid-1.0.0+dims:1.130x2.280"``, with ``+gsd:<factor>`` appended when
    the site carries a GSD calibration.

    THREE components because three independent things move the grid, and each
    covers the others' blind spot:

    * the **semver** (:data:`CROP_GRID_VERSION`) — hand-bumped for an ALGORITHM
      change, which no hash of the parameters could see;
    * the **dims** — per-site ``[array]`` values, which move the grid with no
      code change at all. Measured 2026-08-18: a 0.088% ratio change (2.278 vs
      2.28) re-indexed modules on 1 of 60 block-087 frames;
    * the **gsd** — a per-sortie GSD calibration. ``derive_pitch_px`` prefers
      ``short_m / gsd``, so scaling the GSD scales the pitch and re-keys every
      ``module_key`` just as surely as changing ``short_m`` does.

    🔑 **The component is OMITTED when there is no calibration, rather than
    written as ``1.000``.** An uncalibrated site's string is therefore
    byte-identical to what it was before this component existed, so adding it
    re-stamps nothing and invalidates no adjudication. It also keeps
    "uncalibrated" distinguishable from "calibrated, and the answer was 1.000" —
    the same distinction ``_PRE_VERSIONING_ALGORITHM`` exists to preserve, and
    for the same reason: absent must not silently read as *fine*.

    ``None`` module_dims resolve through :func:`_dims` to the platform constants
    rather than returning a null. A null would compare equal to every other null,
    which is the one behaviour this identity exists to prevent.
    """
    short_m, long_m = _dims(module_dims)
    base = f"cropgrid-{CROP_GRID_VERSION}+dims:{short_m:.3f}x{long_m:.3f}"
    cal = normalised_gsd_calibration(gsd_calibration)
    if cal is not None:
        base = f"{base}+gsd:{cal:.4f}"
    gap = _gap(module_gap_m)
    # Omitted at the 0.0 default, for the same reason the gsd component is:
    # an undeclared site's identity must not change.
    return base if gap == 0.0 else f"{base}+gap:{gap:.4f}"


def _row_rects(mask: np.ndarray) -> list[tuple]:
    """Connected components of the row mask -> ``cv2.minAreaRect`` per row."""
    import cv2

    m = (np.asarray(mask) > 0).astype(np.uint8)
    n, lab = cv2.connectedComponents(m)
    out = []
    for i in range(1, n):
        comp = (lab == i).astype(np.uint8)
        if int(comp.sum()) < MIN_ROW_AREA_PX:
            continue
        pts = cv2.findNonZero(comp)
        if pts is None:
            continue
        out.append(cv2.minAreaRect(pts))
    return out


def plausible_rows(rects: list[tuple],
                   gsd_m_per_px: Optional[float]) -> list[tuple]:
    """Drop blobs that cannot be a one-module-deep panel row at this GSD.

    Without this, ``derive_pitch_px`` is purely self-referential: it asks the
    blobs how deep a row is, and the blobs answer. That works while *most* of them
    are rows and fails completely when *none* are — which is the common case,
    because a frame of bare desert is where the segmenter's speckle is the only
    thing to measure. See ``_ROW_DEPTH_MIN_FRAC`` for the measured incident.

    ``gsd_m_per_px is None`` disables the check and is honest about it: no GSD
    means no absolute anchor, so the self-referential derivation is all there is.
    """
    if not rects:
        return []
    if not gsd_m_per_px or gsd_m_per_px <= 0:
        logger.warning(
            "no GSD for this frame, so panel rows cannot be sanity-checked "
            "against a module's physical size; module pitch will be derived "
            "from the mask alone and speckle can masquerade as a row",
        )
        return list(rects)
    expected = MODULE_LONG_M / float(gsd_m_per_px)
    lo, hi = _ROW_DEPTH_MIN_FRAC * expected, _ROW_DEPTH_MAX_FRAC * expected
    keep = [r for r in rects if lo <= min(r[1]) <= hi]
    if len(keep) != len(rects):
        logger.info(
            "rejected %d/%d mask blob(s) as not-a-row: depth outside "
            "[%.1f, %.1f] px, the plausible range for a %.2f m module at "
            "%.4f m/px",
            len(rects) - len(keep), len(rects), lo, hi, MODULE_LONG_M,
            gsd_m_per_px,
        )
    return keep


#: Minimum autocorrelation-peak confidence for a measured period/phase to be trusted.
#: Measured 2026-08-02 over 27 real rows: real rows score 0.169-0.836 (median 0.413),
#: pure white noise 0.08-0.16 (its expectation is 1/sqrt(N)). 0.25 keeps 25 of 27 real
#: rows and excludes noise. Below it the row is subdivided exactly as before — a
#: confidently WRONG phase would move crops that are currently right.
ROW_PERIOD_CONFIDENCE_MIN = 0.25


def sample_row_profile(
    image: "np.ndarray",
    centre: "tuple[float, float]",
    long_px: float,
    short_px: float,
    angle_deg: float,
    *,
    depth_frac: float = 0.3,
    n_depth: int = 5,
) -> "np.ndarray":
    """The row's intensity averaged across its depth, sampled along its long axis.

    Index 0 is the row's START (the ``-long/2`` end), which is the same origin
    subdivision measures its offsets from — so a shift computed here applies directly.

    Only the middle ``depth_frac`` of the row is sampled: the row's long edges are
    where the mask is least certain and where inter-row ground bleeds in, and either
    would blur the very gaps this profile exists to find.
    """
    img = np.asarray(image, dtype=float)
    h, w = img.shape[:2]
    th = np.deg2rad(angle_deg)
    ux, uy = np.cos(th), np.sin(th)
    cx, cy = centre
    ts = np.arange(-long_px / 2.0, long_px / 2.0)
    ds = np.linspace(-depth_frac * short_px, depth_frac * short_px, max(1, n_depth))
    xs = cx + ts[:, None] * ux - ds[None, :] * uy
    ys = cy + ts[:, None] * uy + ds[None, :] * ux
    xi = np.clip(np.rint(xs).astype(int), 0, w - 1)
    yi = np.clip(np.rint(ys).astype(int), 0, h - 1)
    return img[yi, xi].mean(axis=1)


def estimate_row_phase_px(
    profile: "np.ndarray", period_px: float
) -> "Optional[float]":
    """Where the module boundaries actually fall, as a shift in px.

    Subdivision currently places the first module centre half a step from the row's
    end, which assumes the mask stops exactly at a module boundary. It does not — the
    mask stops wherever the segmenter stopped — so every crop in the row inherits that
    error, bounded by half a pitch.

    Takes the phase of the profile's FUNDAMENTAL Fourier component at ``period_px``:
    the inter-module gap is the darkest phase, and module centres sit half a period from
    it. Returns the shift to ADD to the current ``start``, wrapped into
    ``[-period/2, +period/2)``, or ``None`` if it cannot be measured.

    ⚠️ Written first as "fold modulo the period and take the darkest bin", which fails
    whenever the gap STRADDLES THE WRAP: with a 6 px gap in a 34 px period, a row rolled
    by -5 px put half the gap at bin 29 and half at bin 0, ``argmin`` picked bin 0, and
    the estimator reported a shift of 0 for a row that was 5 px out. The Fourier phase
    is a circular statistic and has no wrap seam.

    Deliberately independent of ``estimate_row_period_px``: that one answers "how far
    apart", this one "starting where". They fail differently and are gated together on
    the period confidence, which is the quantity actually validated against real rows.
    """
    p = np.asarray(profile, dtype=float).ravel()
    if p.size < 8 or period_px < 2 or not np.isfinite(p).all():
        return None
    if p.size < 2 * period_px:
        return None
    p = p - p.mean()
    if p.std() < 1e-9:
        return None
    k = np.arange(p.size)
    comp = np.sum(p * np.exp(-2j * np.pi * k / period_px))
    if not np.isfinite(comp) or abs(comp) < 1e-9:
        return None
    # `-comp` because the gap is a MINIMUM of the profile; its phase gives the gap's
    # position within one period. The sign is NEGATED because shifting a signal right
    # by r multiplies its transform by exp(-2*pi*i*r/P), i.e. the phase runs backwards
    # against position — getting this wrong reported a shift of exactly -r for a row
    # that was +r out, which is worse than not correcting at all.
    gap = (-np.angle(-comp) / (2.0 * np.pi)) * period_px % period_px
    first_centre = (gap + period_px / 2.0) % period_px
    shift = first_centre - period_px / 2.0
    # wrap into [-p/2, +p/2): a shift of +0.9p is really -0.1p, and leaving it
    # unwrapped would push the first crop most of a module off the row's end.
    half = period_px / 2.0
    return float((shift + half) % period_px - half)


def estimate_row_period_px(
    profile: "np.ndarray",
    expected_px: float,
    *,
    lo_frac: float = 0.6,
    hi_frac: float = 1.6,
) -> "tuple[Optional[float], float]":
    """Module period along a row, measured from the row's own intensity profile.

    ``profile`` is the row's depth-averaged °C sampled along its long axis. Modules
    are separated by darker inter-module gaps, so that profile is periodic and its
    autocorrelation peaks at the true period.

    Returns ``(period_px, confidence)``. ``period_px`` is ``None`` when no peak
    stands out, and the caller MUST fall back rather than invent one — a confidently
    wrong period mis-slices every module in the row, which is the failure this
    function exists to fix.

    ``confidence`` is the **normalised autocorrelation peak height** (``ac[0] == 1``).
    ⚠️ It was first written as peak-over-mean-in-window, which does NOT work: pure
    white noise scores 2.2-3.9 on that metric and real rows score 3.4-3.7, so it
    accepted noise as a confident period. Absolute peak height separates cleanly —
    **noise 0.08-0.16 (white-noise expectation is 1/sqrt(N) ≈ 0.05), real rows
    0.169-0.836 with median 0.413** over 27 measured rows. A caller wanting a
    fallback threshold should use ~0.25, which retains 25 of 27 real rows.

    **NOT WIRED IN YET** (2026-08-02). Landed with the measurement harness so the
    estimator is under test before it moves any crop. See
    ``docs/scoping/module-crop-phase-alignment-2026-08-02.md``.

    Why this exists: ``derive_pitch_px`` infers the pitch from the row's measured
    DEPTH times the module aspect ratio, so it inherits any error in the mask's extent.
    Measured against the period actually present in the imagery over 27 real rows, it
    is **typically close — median ratio 0.958 — but with a long tail (p90 1.673)**.
    A row whose depth the mask got wrong gets a pitch wrong by the same factor, and
    that error ACCUMULATES along the row, so the tail is what matters, not the median.
    Measuring the period directly is robust to every candidate cause (wrong module
    width, wrong aspect ratio, mask over- or under-run) and travels to a site with
    different modules.

    ``lo_frac``/``hi_frac`` bound the search around ``expected_px`` so the estimator
    cannot lock onto a harmonic; they mirror ``_ROW_DEPTH_MIN_FRAC``/``MAX_FRAC``'s
    role of letting the GSD bound a mask-derived quantity without replacing it.
    """
    p = np.asarray(profile, dtype=float).ravel()
    if p.size < 8 or not np.isfinite(p).all():
        return None, 0.0
    p = p - p.mean()
    if p.std() < 1e-6:
        return None, 0.0          # a flat row carries no period
    ac = np.correlate(p, p, mode="full")[p.size - 1:]
    if ac[0] <= 0:
        return None, 0.0
    ac = ac / ac[0]
    lo = max(2, int(lo_frac * expected_px))
    hi = min(ac.size, int(hi_frac * expected_px) + 1)
    if hi - lo < 2:
        return None, 0.0
    window = ac[lo:hi]
    k = int(np.argmax(window))
    return float(k + lo), float(window[k])


def measure_row_periods(mask: "np.ndarray",
                        image: "np.ndarray",
                        gsd_m_per_px: Optional[float],
                        module_dims: Optional[tuple[float, float]] = None,
                        module_gap_m: Optional[float] = None,
                        ) -> "list[tuple[float, float]]":
    """``(measured_period_px, expected_period_px)`` per plausible row.

    The raw material for the lattice self-check (:mod:`tnv.lattice_check`): the
    along-row module pitch is a fact about the hardware, so measuring it and
    dividing by what the declared module predicts audits the GSD on every
    flight, for free, from frames already in memory.

    ``expected`` is returned PER ROW rather than once per flight because it
    depends on the frame's GSD, which moves with altitude — a single scalar
    would average across a climb.

    Returns ``[]`` when there is no GSD (nothing to compare against), no
    plausible row, or no period stands out. 🔑 Empty is "nothing measured", and
    the caller must not read it as agreement.

    ⚠️ ``estimate_row_period_px`` reads ~1.4% below two independent methods on
    the same frames; the offset is roughly constant and documented in
    :mod:`tnv.lattice_check`, whose floor absorbs it.
    """
    if not gsd_m_per_px or gsd_m_per_px <= 0:
        return []
    rects = plausible_rows(_row_rects(mask), gsd_m_per_px)
    expected = derive_pitch_px(rects, module_dims, gsd_m_per_px, module_gap_m)
    if not rects or not expected or expected <= 0:
        return []
    out: list[tuple[float, float]] = []
    for (cx, cy), (w, h), ang in rects:
        long_px, short_px = (w, h) if w >= h else (h, w)
        angle = ang if w >= h else ang + 90.0
        try:
            profile = sample_row_profile(image, (cx, cy), long_px, short_px, angle)
            period, _confidence = estimate_row_period_px(profile, expected)
        except Exception:  # pragma: no cover - a diagnostic must never sink a run
            logger.debug("row period measurement failed", exc_info=True)
            continue
        # ⛔ The confidence is deliberately NOT used as a gate: this module
        # records that it detects low-frequency power rather than periodicity
        # (a plain +2 K gradient scores 0.925). The self-check's own statistics
        # do the filtering instead.
        if period and period > 0:
            out.append((float(period), float(expected)))
    return out


def derive_pitch_px(rects: list[tuple],
                    module_dims: Optional[tuple[float, float]] = None,
                    gsd_m_per_px: Optional[float] = None,
                    module_gap_m: Optional[float] = None,
                    ) -> Optional[float]:
    """Module pitch along a row, in px.

    🔴 **PREFERS THE GSD, because the along-row pitch is not foreshortened and the
    row's depth is.** A module is ``short_m`` wide along the row and the ground
    sample distance converts that to pixels directly: ``short_m / gsd``. That is
    a fact about the hardware and the altitude, and a tracker rotating underneath
    the aircraft cannot change it.

    The depth-derived form below — ``row_depth x (short_m / long_m)`` — is what
    this function used to do unconditionally, and it is the FALLBACK now. It
    scales the row's measured DEPTH by the module aspect ratio, so on a
    single-axis tracker it inherits the ``cos(tilt)`` foreshortening of an axis
    the answer does not lie on. It derives an un-foreshortened quantity from a
    foreshortened one, which is the bug.

    Measured 2026-08-26 over 193 block-087 rows (a tracker site, ~21 deg
    off-nadir), against the period independently present in each row's own
    thermal profile:

    | pitch source                | p50 px | ratio to the measured period |
    |-----------------------------|--------|------------------------------|
    | ``row_depth`` (the old form) | 32.1   | **0.867**                    |
    | ``short_m / gsd`` (this)     | 37.5   | **0.987**                    |

    ⚠️ The residual is not fully explained: derived/GSD is 0.855, implying ~31 deg
    off-nadir where `site.toml` records ~21. Mask under-run is the likely
    remainder (`measured_over_expected` 0.646), so treat cos(tilt) as the
    dominant term rather than the whole story.

    ⛔ **The measured period is NOT used as the pitch**, deliberately.
    `estimate_row_period_px`'s confidence detects low-frequency power rather than
    periodicity: measured 2026-08-26, a plain linear **+2 K gradient across a row
    with no module gaps at all scores 0.925** and inflates the module count 74%.
    A thermal gradient along a panel row — sun angle, soiling, one hot end — is
    the ordinary case, so that gate cannot be trusted to slice a row.

    ``gsd_m_per_px`` may be ``None`` on the hand-crafted and Terra paths; the
    depth-derived fallback keeps those working exactly as before.

    Returns ``None`` when there is nothing to measure — the caller must not
    invent a default. A wrong pitch silently mis-slices every module in the frame.
    """
    short_m, long_m = _dims(module_dims)
    # 🔑 The PITCH is the module plus the air gap between two frames. Using
    # short_m alone under-runs the real lattice by the gap -- measured on block
    # 087 at 1.0% once the module width and the GSD were both made true.
    pitch_m = short_m + _gap(module_gap_m)
    if gsd_m_per_px and gsd_m_per_px > 0:
        pitch = pitch_m / float(gsd_m_per_px)
        if np.isfinite(pitch) and pitch >= 2.0:
            return float(pitch)
        # An implausible GSD is a broken frame, not a reason to invent a pitch;
        # fall through to the row's own geometry rather than returning nonsense.
        logger.warning(
            "gsd_m_per_px=%s gives a module pitch of %.2f px, which cannot be a "
            "module; falling back to the row-depth derivation",
            gsd_m_per_px, pitch,
        )
    if not rects:
        return None
    depths = np.array([min(r[1]) for r in rects], dtype=float)
    depths = depths[depths > 0]
    if depths.size == 0:
        return None
    row_depth = float(np.median(depths))
    return row_depth * (short_m / long_m)


def module_crops_from_mask(mask: np.ndarray,
                           *, gsd_m_per_px: Optional[float] = None,
                           module_dims: Optional[tuple[float, float]] = None,
                           module_gap_m: Optional[float] = None,
                           ) -> list[ModuleCrop]:
    """Panel-row mask -> per-module oriented boxes.

    ``gsd_m_per_px`` is the frame's ground sample distance.

    🔴 **This paragraph said the GSD is "not used to compute the pitch". #728
    (2026-08-26) made that false** — :func:`derive_pitch_px` now PREFERS
    ``short_m / gsd`` and keeps the row-depth form only as a fallback, because
    the along-row pitch is not foreshortened and the row's depth is. The change
    moved the pitch +14.7% (32.63 -> 37.42 px on block 087) and this docstring
    went on describing the behaviour it replaced.

    The GSD is ALSO still used to *bound* the derivation, rejecting blobs that
    cannot be a module at this altitude. Pass it whenever it is known; omitting
    it leaves speckle able to masquerade as a row (see :func:`plausible_rows`)
    AND drops the pitch onto the foreshortened fallback.

    Empty list when the mask is empty or no pitch can be derived — the honest
    answer for a frame with no panels in it (21 of our 61 labelled frames are
    exactly that).
    """
    rects = plausible_rows(_row_rects(mask), gsd_m_per_px)
    pitch = derive_pitch_px(rects, module_dims, gsd_m_per_px, module_gap_m)
    if pitch is None or pitch < 2.0:
        if rects:
            logger.warning(
                "could not derive a usable module pitch from %d row(s) "
                "(pitch=%s px); emitting no module crops rather than guessing",
                len(rects), pitch,
            )
        return []

    median_depth = float(np.median([min(r[1]) for r in rects]))
    crops: list[ModuleCrop] = []
    for ri, ((cx, cy), (w, h), ang) in enumerate(rects):
        long_side, short_side = (w, h) if w >= h else (h, w)
        # minAreaRect's angle is relative to whichever side OpenCV called width.
        # Normalise so `angle` always describes the LONG axis, or every row whose
        # w/h happen to swap gets sliced across instead of along.
        angle = ang if w >= h else ang + 90.0

        if short_side < _PITCH_VOTE_MIN_FRAC * median_depth:
            # Clipped row: still crop it, but it did not vote on the pitch.
            logger.debug("row %d is clipped (depth %.1f vs median %.1f)",
                         ri, short_side, median_depth)

        n = int(round(long_side / pitch))
        if n < 1:
            continue
        step = long_side / n
        # Inset the DEPTH (short axis) to hug the glass and drop the ground-coupled
        # bottom edge / inter-row strip; keep the pitch (step) full.
        crop_depth = short_side * (1.0 - 2.0 * MODULE_CROP_DEPTH_INSET_FRAC)
        th = np.deg2rad(angle)
        ux, uy = np.cos(th), np.sin(th)   # unit vector along the row's long axis
        start = -long_side / 2.0 + step / 2.0
        for k in range(n):
            off = start + k * step
            crops.append(ModuleCrop(
                cx=cx + ux * off, cy=cy + uy * off,
                w=step, h=crop_depth, angle_deg=angle,
                row_index=ri, index_in_row=k,
            ))
    return crops


def crop_box_px(crop: ModuleCrop) -> list[tuple[float, float]]:
    """The module's four corners as ``(col, row)`` in **frame** pixel space.

    This is what gets projected to WGS84 — the module box, in frame coordinates,
    through the frame's own pose. Not the crop's internal coordinates, which are
    a 256×256 grid with no position in the world.
    """
    import cv2

    box = cv2.boxPoints(((crop.cx, crop.cy), (crop.w, crop.h), crop.angle_deg))
    return [(float(x), float(y)) for x, y in box]


def crop_gsd_m_per_px(out_hw: tuple[int, int] = (256, 256),
                      module_dims: Optional[tuple[float, float]] = None,
                      ) -> float:
    """Effective GSD of a module crop, for area computations only.

    ``crop_to_array`` warps a MODULE_LONG_M × MODULE_SHORT_M module onto a
    *square* output, so the scale is **anisotropic** and no single GSD is "the"
    GSD of a crop. The only thing the hotspot head uses GSD for on this path is
    area (``area_m2 = region_area_px * gsd**2``), and area scales as the
    **product** of the two axes — so the geometric mean is *exactly* right for
    that purpose even though it is wrong for either axis alone.

    Do not reuse this for a distance, a length, or a projection.
    """
    short_m, long_m = _dims(module_dims)
    return float(np.sqrt(long_m * short_m / (out_hw[0] * out_hw[1])))


def crop_to_array(temp_array: np.ndarray, crop: ModuleCrop,
                  *, out_hw: tuple[int, int] = (256, 256)) -> np.ndarray:
    """Extract one module as a ``(256, 256)`` °C array, de-rotated.

    256×256 is not arbitrary: it is exactly what
    ``scripts/adapt_irsad_to_npz.py`` resizes its single-module chips to, so a
    crop through this function lands in HotspotUNet's training distribution
    instead of ~10× off it.

    Returns °C — NOT normalised. HotspotUNet.predict does its own median+MAD
    robust-z, and doing it here as well would double-normalise. Note the useful
    side effect of cropping first: that median+MAD is now computed over ONE
    MODULE, so "hot" means hot *relative to its own module* — which is what a
    hotspot actually is.
    """
    import cv2

    src = np.asarray(temp_array, dtype=np.float32)
    box = cv2.boxPoints(((crop.cx, crop.cy), (crop.w, crop.h), crop.angle_deg))
    dst = np.array([[0, out_hw[0] - 1], [0, 0],
                    [out_hw[1] - 1, 0], [out_hw[1] - 1, out_hw[0] - 1]],
                   dtype=np.float32)
    M = cv2.getPerspectiveTransform(box.astype(np.float32), dst)
    return cv2.warpPerspective(
        src, M, (out_hw[1], out_hw[0]),
        flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
    )



def _shoelace(poly: list[tuple[float, float]]) -> float:
    if len(poly) < 3:
        return 0.0
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2.0


def _clip_to_rect(poly: list[tuple[float, float]], w: int, h: int
                  ) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip against the frame's valid sample domain."""
    x_hi, y_hi = float(w - 1), float(h - 1)
    edges = (
        (lambda p: p[0] >= 0.0, 0, 0.0),
        (lambda p: p[0] <= x_hi, 0, x_hi),
        (lambda p: p[1] >= 0.0, 1, 0.0),
        (lambda p: p[1] <= y_hi, 1, y_hi),
    )
    out = list(poly)
    for inside, axis, bound in edges:
        if not out:
            return []
        pts, out = out, []
        for i in range(len(pts)):
            cur, prev = pts[i], pts[i - 1]
            c_in, p_in = inside(cur), inside(prev)
            if c_in != p_in:
                d = cur[axis] - prev[axis]
                t = 0.0 if d == 0 else (bound - prev[axis]) / d
                out.append((prev[0] + t * (cur[0] - prev[0]),
                            prev[1] + t * (cur[1] - prev[1])))
            if c_in:
                out.append(cur)
    return out


def fabricated_fraction(box_px: list[tuple[float, float]],
                        frame_hw: tuple[int, int]) -> float:
    """Fraction of a module crop that ``crop_to_array`` INVENTS, in [0, 1].

    🔴 The number this exists to expose. ``crop_to_array`` warps with
    ``borderMode=cv2.BORDER_REPLICATE``, so a module box extending past the
    frame does not fail, and does not come back black — the last visible row or
    column is **smeared across the missing part**. The result is a clean-looking
    256x256 module that is partly fabricated, with nothing in the image saying
    so. Measured on block087 sortie 1: 1051/5837 boxes (18.0%) overhang, 47 of
    them by more than half, worst case 83%.

    That matters most for the judgment the sub-module arc rests on. A smeared
    edge band reads as a uniformly hot or cold strip, which is exactly the
    signature of a one-third / two-thirds sub-string fault.

    Exact, not sampled: ``getPerspectiveTransform`` maps a *rectangle* onto the
    square output, so the map is affine and area ratios are preserved. The
    fabricated fraction in crop space therefore equals the fraction of the box's
    area lying outside the frame, which is one polygon clip.

    ``box_px`` is ``crop_box_px``'s output (or any ring in frame pixels);
    ``frame_hw`` is ``(height, width)``. Returns 0.0 for a fully-interior box.
    """
    h, w = int(frame_hw[0]), int(frame_hw[1])
    if h <= 0 or w <= 0:
        raise ValueError(f"frame_hw must be two positive ints, got {frame_hw!r}")
    ring = [(float(x), float(y)) for x, y in box_px]
    total = _shoelace(ring)
    if total <= 0.0:
        return 0.0
    kept = _shoelace(_clip_to_rect(ring, w, h))
    return float(min(1.0, max(0.0, 1.0 - kept / total)))



def fabricated_mask(box_px: list[tuple[float, float]],
                    frame_hw: tuple[int, int],
                    *, out_hw: tuple[int, int] = (256, 256)) -> "np.ndarray":
    """Boolean ``out_hw`` mask: True where ``crop_to_array`` INVENTED the pixel.

    The per-pixel companion to ``fabricated_fraction``. Where the fraction says
    *how much* of a crop the ``BORDER_REPLICATE`` smear made up, this says
    *which parts* — so the false-positive gates can decline to vote on them.

    Computed the honest way, by inverse-mapping every output pixel to its source
    coordinate and testing frame bounds. That is exactly the sampling
    ``warpPerspective`` performs, so the mask cannot disagree with the image it
    describes (the area shortcut is valid for a FRACTION but says nothing about
    WHERE).

    All-False for a fully-interior box.
    """
    import cv2

    h, w = int(frame_hw[0]), int(frame_hw[1])
    if h <= 0 or w <= 0:
        raise ValueError(f"frame_hw must be two positive ints, got {frame_hw!r}")
    oh, ow = int(out_hw[0]), int(out_hw[1])
    box = np.asarray(box_px, dtype=np.float32)
    dst = np.array([[0, oh - 1], [0, 0], [ow - 1, 0], [ow - 1, oh - 1]],
                   dtype=np.float32)
    m_inv = np.linalg.inv(cv2.getPerspectiveTransform(box, dst))
    ys, xs = np.mgrid[0:oh, 0:ow]
    pts = np.stack([xs.ravel(), ys.ravel()], axis=1).astype(np.float32)[None]
    src = cv2.perspectiveTransform(pts, m_inv)[0]
    out = ((src[:, 0] < 0) | (src[:, 0] > w - 1)
           | (src[:, 1] < 0) | (src[:, 1] > h - 1))
    return out.reshape(oh, ow)


__all__ = [
    "CROP_GRID_VERSION",
    "crop_grid_version",
    "normalised_gsd_calibration",
    "ModuleCrop",
    "module_crops_from_mask",
    "MODULE_GAP_M",
    "derive_pitch_px",
    "measure_row_periods",
    "plausible_rows",
    "estimate_row_period_px",
    "estimate_row_phase_px",
    "sample_row_profile",
    "ROW_PERIOD_CONFIDENCE_MIN",
    "crop_to_array",
    "fabricated_fraction",
    "fabricated_mask",
    "crop_box_px",
    "crop_gsd_m_per_px",
    "MODULE_LONG_M",
    "MODULE_SHORT_M",
    "MODULE_CROP_DEPTH_INSET_FRAC",
]
