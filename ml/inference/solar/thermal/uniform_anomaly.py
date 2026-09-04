from __future__ import annotations

"""Detect UNIFORMLY warm modules — whole-module, string and LBD outages.

Why this exists
---------------
``HotspotUNet`` normalises each module crop (median + MAD) and then **segments
hot regions WITHIN it**, reporting ``delta_t = peak - baseline`` where the
baseline is a ring around the hot region *inside the same crop*. An open-circuit
module is uniformly hot, so there is no internal structure to segment: either no
component is found at all, or one whose ΔT against its own surroundings is ~0.

The fault is therefore **invisible upstream of any threshold** — it is not that
the number is too small, it is that no number is produced. (Two thresholds do sit
downstream and would also reject it: the generic 2 °C
``HOTSPOT_DELTA_T_MIN_C``, and ``SINGLE_CELL_DELTA_T_MIN_C`` = 10 °C for
``single_cell`` hints. But the measurement fails first.)

Measured on block 072 (2026-07-31), against four faults whose locations the
operator marked *before* any analysis — two dead LBDs and two dead strings:

| region | type | modules | vs control | intra-module ΔT | detections emitted |
|---|---|---|---|---|---|
| 1 | dead LBD | 632 | **+5.38 K** | 3.19 K | 49 |
| 2 | dead LBD | 990 | **+5.31 K** | 3.04 K | 34 |
| 3 | partial string | 53 | **+5.39 K** | 2.75 K | 2 |
| 4 | partial string | 66 | **+8.74 K** | 2.98 K | 4 |
| control | — | 2,274 | — | 2.48 K | — |

The radiometry captured every one of them. The detector discarded them all.

⚠️ Inheriting ``SINGLE_CELL_DELTA_T_MIN_C`` (10 °C) here would be a **category
error**: that is IEC's criterion for a *single-cell hotspot*. A uniformly warm
open-circuit string is actionable regardless of internal contrast, and every
fault measured on block 072 sat at +5.3 to +8.7 K — all below it. This module
therefore carries its own threshold and must never inherit either hotspot floor.

Two design choices that were measured, not assumed
--------------------------------------------------
**1. The signal is module temperature minus a ROLLING-TIME baseline — not raw
absolute temperature.** Raw temperature actually scored *better* on this block
(F1 0.713 vs ~0.65). It was rejected anyway: absolute temperature depends on time
of day, ambient, irradiance, season, site and the reflected-temperature
calibration — and that calibration is exactly what was mis-measured on this very
flight. The segmenter already normalises per frame for this reason
(``module_segmenter``: an absolute-°C input teaches "warm = panel", true in July
and inverted in January). Choosing raw temperature would buy one block and lose
every other site.

Nor is *per-frame* median subtraction usable: a fault larger than one 21×17 m
footprint lifts the frame's own median and cancels itself. A dead string is ~34 m.
**Any fault larger than your normalisation window is invisible to that
normalisation** — a rolling baseline over neighbouring frames in capture order
removes sun drift (smooth in time) while preserving a fault (localised in space).

**2. Precision comes from the RUN, not the module.** Per-module discrimination
caps at ~65% precision whatever the signal — view angle, row position and pose
jitter all move a single module. But a dead string is ~30 *adjacent* modules, and
consecutive false positives do not line up. Clustering first and deciding second
took region-level recall to **4/4 known faults at every threshold tested**. This
is the same lesson as frame-to-frame persistence: a lone observation is
ambiguous, a coherent group is not.
"""

import logging
import math
import statistics
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

from ml.inference.solar.thermal.record import SolarDetection

logger = logging.getLogger(__name__)

_METRES_PER_DEG_LAT: float = 111_320.0
"""Matches ``geo.transform`` on purpose — these coordinates were produced by its
flat-earth per-frame projection, so measuring them with the same constant keeps
this module consistent with its own input."""

DEFAULT_EXCESS_K: float = 4.0
"""Kelvin above the rolling baseline for a module to count as uniformly warm.

Measured sweep on block 072 against 4 known faults: 3.0 K → 107 clusters,
4.0 K → 84, 5.0 K → 57, and **all four faults were found at every value**. 4.0 K
sits mid-range: comfortably above the control population (p50 ≈ 0.0 K, p90 ≈
+5.0 K per module) while still finding every known outage.

⚠️ NOT ``SINGLE_CELL_DELTA_T_MIN_C`` (10 °C) and never to be set from it — that
is the single-cell hotspot criterion, and every real fault measured here was
below it. See the module docstring's category-error note.
"""

DEFAULT_LINK_M: float = 3.0
"""Two module-pitches (1.13 m each). Links genuine neighbours in a row without
bridging to a separate row ~6 m away."""

DEFAULT_MIN_MODULES: int = 8
"""Below this a cluster is not a string-scale event. A dead string is ~26-30
modules; the two marked (PARTIAL) string outages on block 072 measured 34 m and
39 m long. 8 keeps
partial captures at a frame edge while rejecting the isolated warm modules that
drive the ~65% per-module precision ceiling.

Counted in DISTINCT modules — see :attr:`UniformAnomaly.n_distinct_modules`. It
was originally applied to OBSERVATIONS, which is a different and much weaker
quantity: a module overflown five times satisfies "8 modules" with fewer than two
real ones. On block 072 that let 27 of 84 findings (32%) through a gate labelled
"≥8 modules" with fewer than 8, two of them with only 3. Re-gating on distinct
modules at the SAME threshold dropped exactly those 27 and kept all four
operator-marked faults; a region only starts falling out at 12, so 8 has
headroom."""

#: A run of at least this many modules is a multi-module event rather than one
#: warm module. NOT a claim about strings — see ``UniformAnomaly.pattern_hint``.
MULTI_MODULE_RUN: int = 15

#: Half-width of the rolling baseline, in frames. 🔴 THIS WINDOW IS THE
#: DRIFT CORRECTION. There is no separate subtraction stage and there should not
#: be one -- measured 2026-09-01 on two STATIC HOVERS at block 087, where the
#: aircraft held station over an unchanging scene so every kelvin of frame-median
#: movement is the instrument by construction:
#:
#:                          007 (574 fr, 7m06s)   005 (143 fr, 1m39s)
#:     frame-median span         10.76 K               8.44 K
#:     sd of frame median         2.24 K               2.52 K
#:     steps > 5 K                     2                    2
#:     step amplitude         6.03 / 6.66 K        7.19 / 8.36 K
#:     frame-to-frame p50         0.01 K               0.01 K
#:
#: ⛔ A step+ramp MODEL WAS TRIED AND REFUTED. The steps are not pure offsets
#: (p25..p90 spread 3.13 K and 2.52 K -- a gain change, cooler pixels moving
#: further), and the within-segment wander is not linear (linear fit R2 = 0.009
#: and 0.010, residual sd 2.06 K and 1.13 K). Nothing there can be subtracted.
#:
#: What CAN be done is what this constant does: the wander is SLOW (0.01 K
#: frame-to-frame), so a local median tracks it. The window must therefore be
#: short enough to follow a non-linear wander, and #765's segmentation keeps it
#: from spanning a step.
#:
#: ⚠️ THE NUC INTERVAL IS NOT A STABLE CAMERA PROPERTY. 314 frames on 007
#: and 48 on 005, flown six minutes apart, same camera, same site; ~32 on the
#: block-087 sortie. An earlier reading of this -- that 314 was normal and 087's
#: 32 was an unusual state -- is RETRACTED; it was one capture. Do not derive a
#: window from an assumed interval; segment on the steps actually present.
#:
#: 🔑 FOR THE PRODUCT: a real outage at Permian produces ~3.5 K and this
#: camera moves 8-11 K looking at the same thing. The signal is a third of the
#: instrument's own range. That is the measured reason a cross-frame census is
#: not yet sellable, and it is why the same-frame comparison -- drift-immune by
#: construction -- is the one that carries weight.
DEFAULT_BASELINE_WINDOW: int = 20

#: A candidate must ALSO stand above the other modules in ITS OWN FRAME by this
#: much. 🔴 Without it the rolling baseline reports every per-frame
#: radiometric offset as a fault.
#:
#: Measured on block 072, 2026-08-31, over 11 operator-adjudicated findings:
#:
#:     corr(rolling excess_k, frame module median)  = +0.907  R2 = 0.823
#:     corr(rolling excess_k, same-frame contrast)  = -0.023
#:
#: i.e. 82% of the emitted number was WHICH FRAME YOU WERE IN, and its relation
#: to how hot the modules are against their own neighbours was zero. The
#: mechanism is an uncooled-microbolometer NUC step: between two frames 0.7 s
#: apart, p25/p50/p75/p90 ALL fell by 10.7 K -- a rigid shift of the whole
#: distribution, with altitude, gimbal, zoom and LRF constant. A scene change
#: moves a distribution's SHAPE; only an instrument event moves all of it.
#:
#: ⭐⭐ TWO-SIDED VALIDATION, measured 2026-09-01. This is the only gate on
#: the head with confirmed positives AND confirmed negatives on the same scale:
#:
#:     block 072, in an operator-marked region  (7)   3.78 .. 7.66 K
#:     block 072, NOT in a marked region        (4)   6.47 .. 8.47 K
#:     block 087, the three delivered artifacts (3)  -1.05 .. +1.64 K
#:                                            gap:    1.64 -> 3.78 K
#:
#: 3.0 K sits INSIDE that gap with margin both ways (0.78 K below the lowest
#: block-072 finding, 1.36 K above the loosest artifact). All 11 block-072
#: findings pass, including 7 of 7 in the regions a crew marked BEFORE any
#: analysis on 2026-07-30.
#:
#: ⚠️ READ THE MIDDLE ROW. An earlier version of this table gave BOTH block-072
#: rows as "3.78 .. 8.47" -- the marked range with the whole set's maximum. The 8.47
#: belongs to an UNMARKED finding, and the unmarked group runs HOTTER than the
#: marked one (means 7.61 vs 5.60). So this quantity SEPARATES BLOCK 087's
#: ARTIFACTS FROM BLOCK 072's FINDINGS, and does NOT separate marked from
#: unmarked within block 072. It is a false-positive filter, which is all it
#: claims to be -- but do not read the 7 as a validated positive class against
#: the 4 as negatives. The 4 are simply unadjudicated.
#:
#: ⚠️ AN EARLIER VERSION OF THIS COMMENT SAID THE OPPOSITE -- that the 11
#: block-072 findings "measured +0.3 to +2.8 K, so this gate rejects every one of
#: them". That was measured against the FIRST cut of the reference population,
#: which excluded only the candidate's own members; the shipped code excludes
#: every flagged observation, so the reference is the healthy population and the
#: excess is correspondingly higher. The stale number made this gate look like it
#: destroyed the head's only confirmed detections, and it was quoted as a blocker
#: for a full day before anyone re-ran it. 🔑 A THRESHOLD'S JUSTIFYING
#: MEASUREMENT MUST BE RE-RUN WHEN THE QUANTITY IT MEASURES CHANGES.
#:
#: 🔴 IT IS STILL SITE-BLIND, AND THAT IS THE REAL RESIDUAL RISK. A real
#: outage produces `eta*G/U` with Faiman `U = 25.0 + 6.84*v`, so the signal this
#: gate must stay under SHRINKS AS WIND RISES:
#:
#:     block 072  G=1012  v=3.10 m/s   ->  3.90 K   (gate is 77% of it)
#:     block 087  G= 982  v=3.58 m/s   ->  3.46 K   (gate is 87% of it)
#:                       v=5.00 m/s    ->  2.89 K   (gate EXCEEDS it)
#:
#: Above roughly 5 m/s a genuine 100% outage falls UNDER this constant and is
#: rejected. `expected_outage_excess_k` computes the site's own figure and
#: `same_frame_gate_for` applies the margin, so the gate travels with the
#: physics instead of the constant travelling alone -- the failure mode
#: `docs/scoping/multi-site-generalisation-2026-07-30.md` warns about.
#:
#: ⚠️ It does NOT replace `DEFAULT_EXCESS_K`. Both must hold. The rolling
#: baseline still does the job it was built for -- stopping a fault from setting
#: its own reference -- and this stops the frame from setting it instead.
#:
#: ⛔ WHAT IT DOES NOT CATCH. It only applies where the candidate's frames
#: contain OTHER modules to compare against. A candidate covering every segmented
#: module in each of its frames gets no opinion and passes on the rolling
#: baseline alone -- because that shape is ALSO what a real outage larger than
#: the 21x17 m frame footprint looks like. The frame-filling "70-module outage"
#: on block 072 is NOT rejected by this gate; the baseline discontinuity split
#: (`DEFAULT_FRAME_STEP_K`) is what removed it, taking that location from 55
#: distinct modules to 2.
DEFAULT_SAME_FRAME_EXCESS_K: float = 3.0

#: Fraction of the site's OWN expected outage excess that the gate sits at.
#:
#: Anchored on block 072, the only site with confirmed positives: 3.0 / 3.90 K.
#: Chosen there rather than fitted here -- at 087 the same fraction gives 2.66 K,
#: which still clears the loosest artifact (+1.64 K) by 1.0 K. It is a
#: FALSE-POSITIVE filter, deliberately looser than the physics.
SAME_FRAME_FRACTION_OF_EXPECTED: float = 0.77

#: A jump this large in the per-frame module median between CONSECUTIVE frames
#: is an instrument event, not the array changing. The rolling baseline is
#: SPLIT there rather than smoothed across it.
#:
#: 🔴 Measured on block 072, frames 0024 -> 0025, 0.7 s apart:
#:
#:     p25 59.3 -> 48.4   p50 65.3 -> 54.4   p75 70.0 -> 59.3   p90 72.3 -> 61.7
#:            -10.8              -10.8              -10.7              -10.6
#:
#: Every percentile moved by the same amount -- spread 0.3 K across p25..p90.
#:
#: ⚠️ BUT RIGIDITY IS NOT A RELIABLE DISCRIMINATOR, and the sentence that
#: used to stand here ("only a radiometric event shifts all of it rigidly") is
#: REFUTED. Measured 2026-09-01 on a 574-frame STATIC HOVER (aircraft held
#: station to 0.5 m for 7 minutes, scene identical in every frame, so every
#: kelvin is by construction the instrument):
#:
#:     step @57    p25 +6.25  p50 +6.66  p75 +5.49  p90 +3.54   spread 3.13 K
#:     step @371   p25 +5.72  p50 +5.39  p75 +3.72  p90 +3.20   spread 2.52 K
#:
#: Two unambiguous instrument events that moved the distribution NON-rigidly,
#: cooler pixels further than hotter -- the signature of a gain change, not a
#: pure offset. So a rigid shift implies an instrument event, but an instrument
#: event does NOT imply a rigid shift. The step DETECTION here is unaffected
#: (it keys on the median jumping, which both do); what fails is using rigidity
#: to CLASSIFY an event, which nothing in this module does and nothing should
#: start doing on the strength of the block-072 pair alone. Altitude, gimbal, zoom and
#: LRF were all constant across the pair.
#:
#: Smoothing across such a step puts the baseline BETWEEN the two levels, so
#: every module on the hot side reads several K excess and every module on the
#: cool side is suppressed. 5.0 K is well above real sun drift over the +/-14 s
#: the window spans (measured: ~0.05 K/frame) and well below the 10.7 K step.
#:
#: 🔴 IT MUST BE MEASURED ON THE WHOLE-FRAME MEDIAN, NOT THE MODULE
#: MEDIAN. At the module level a large fault and an instrument step are the same
#: shape -- both are rigid jumps -- so segmenting on the module median makes a
#: frame-filling fault cancel against itself, which is precisely the masking
#: trap the rolling baseline exists to avoid. Measured first cut: it broke nine
#: tests, two of which say so by name.
#:
#: The whole-frame median separates them. A NUC step moves EVERY pixel, ground
#: included -- on block 072 p25/p50/p75/p90 all fell ~10.7 K together. A fault
#: moves only the modules, which are a minority of the frame (panel fraction
#: ~0.32), so it barely shifts the frame median at all.
DEFAULT_FRAME_STEP_K: float = 5.0
"""Frames either side used for the rolling baseline.

Wide enough that a fault cannot set its own reference — a 34 m outage spans a
handful of frames, this spans ~41 — and narrow enough to track conditions, which
move: over 40 frames the flight covers ~120 m and a couple of minutes of sun.
Measured on block 072 against the four operator-confirmed faults, all of which
survive at either width: w=20 flags 14.4% of modules, w=40 flags 15.3%."""


@dataclass
class ModuleObservation:
    """One module seen in one frame. The unit this detector consumes.

    ``median_temp_c`` is the module's MEDIAN, deliberately — a uniformly warm
    module is characterised by its level, not by any internal peak. Using a peak
    here would reintroduce the intra-module thinking this module exists to escape.
    """

    lat: float
    lon: float
    median_temp_c: float
    frame_order: int
    frame_id: Optional[str] = None

    #: ``"{frame_key}:{module_key}"`` — the SAME join key the hotspot head emits,
    #: and the only re-run-survivable one the platform has. It was declared here
    #: from the start and the producer hard-coded ``None`` into it, so every
    #: uniform detection reached the deliverable with no way back to the glass it
    #: describes, no way to re-key after a detect run, and no way into the review
    #: queue (which joins on it).
    module_id: Optional[str] = None

    #: The R-JPEG this observation came from. Recorded for the same reason
    #: ``module_id`` is: on 2026-08-30 the three findings carrying 100% of the
    #: run's delivered value were the ONLY three detections in 5,837 with no
    #: source frame, and tracing them back needed a hand-built index.
    source_frame_name: Optional[str] = None
    #: The module's crop box in the SOURCE FRAME's pixel space, and that frame's
    #: (h, w). Carried so a uniform detection can be scored against a pixel-space
    #: gold set WITHOUT projecting the ground truth into lat/lon — projecting the
    #: labels rather than staying in the frame the marks were drawn in is exactly
    #: the mistake that produced a spurious 1.66 m offset on 2026-08-02.
    #: ``None`` on any path with no pixel geometry to give (e.g. the ortho source),
    #: which simply leaves ``pixel_polygon`` unset on the detection.
    pixel_box: Optional[tuple] = None
    frame_hw: Optional[tuple] = None


@dataclass
class UniformAnomaly:
    """A contiguous group of uniformly-warm modules: a string or LBD outage."""

    modules: list[ModuleObservation]
    mean_excess_k: float

    #: Excess over the OTHER modules in this candidate's own frames
    #: (leave-one-cluster-out). ⚠️ `None` means no in-frame reference existed —
    #: it is NOT zero and NOT a pass. See `same_frame_excess_k`.
    same_frame_excess_k: Optional[float] = None

    @property
    def n_modules(self) -> int:
        return len(self.modules)

    @property
    def centroid_lat_lon(self) -> tuple[float, float]:
        n = len(self.modules)
        return (sum(m.lat for m in self.modules) / n,
                sum(m.lon for m in self.modules) / n)

    @property
    def extent_m(self) -> float:
        """Greatest separation between any two modules in the group."""
        pts = [(m.lat, m.lon) for m in self.modules]
        worst = 0.0
        for i, a in enumerate(pts):
            for b in pts[i + 1:]:
                worst = max(worst, _distance_m(a[0], a[1], b[0], b[1]))
        return worst

    @property
    def n_distinct_modules(self) -> int:
        """How many PHYSICAL modules this group covers — the largest number of
        them resolved in any ONE frame.

        ``n_modules`` is an OBSERVATION count, one entry per (module, frame)
        pair, so a module overflown twice appears twice. Anything scaling with
        "how much hardware is down" must use THIS instead: production loss,
        module counts on a punch list, parts to order.

        **Why one frame rather than matching across frames.** A single frame
        resolves each module at most once — the segmenter emits one crop per
        module — and pixel positions inside that frame involve no GPS at all.
        So the per-frame count is exact by construction, and immune to both
        flight overlap and position error.

        The obvious alternative, merging observations that land within half a
        module pitch of each other, was built first and measured against block
        072: it deduplicated NOTHING (ratio 1.00). Module positions are
        projected with ABSOLUTE per-frame GPS, which is 1-3 m without RTK,
        while the module pitch is 1.13 m — repeat views of one module scatter
        wider than the spacing between different modules, so no position
        threshold can separate them. That is the same 1-3 m error that already
        makes the anomaly COUNT dedup-tolerance-determined elsewhere.

        Validated on block 072: against ``extent_m / MODULE_PITCH_M``, a fully
        independent physical estimate, this agrees to 1.4% in aggregate over the
        25 largest groups (365 vs 360) while the raw observation count runs 2.3x
        higher than both.

        ⚠️ It is a LOWER BOUND, deliberately. A run longer than one frame
        footprint (~21 x 17 m) cannot fit in a single frame, so its count floors
        out; under-stating a loss estimate is the safe direction, and inflating
        it would need the frame-to-frame ordering the matching arc is still
        building. Falls back to the observation count when frame identity is
        missing, which is the only case where nothing better is knowable.
        """
        mods = self.modules
        if not mods:
            return 0
        if not any(m.frame_id is None for m in mods):
            return max(Counter(m.frame_id for m in mods).values())

        # 🔴 FRAME IDENTITY MISSING — do NOT fall back to the OBSERVATION count.
        #
        # That is what this used to do (`return len(mods)`), and the measurement
        # a few lines above says the observation count runs **2.3x higher** than
        # the distinct one. It multiplies `module_outage` at production_derate
        # 1.0, so the fallback over-billed the most expensive class the platform
        # detects — in the opposite direction to this docstring's own rule that
        # "under-stating a loss estimate is the safe direction".
        #
        # `n_modules_from_extent` is the INDEPENDENT physical estimate that
        # already agrees with the distinct count to 1.4% in aggregate, and it
        # errs by UNDER-counting (it is linear along one axis, so it misses a
        # fault wider than one row). Prefer it, and keep the observation count
        # only for the case where extent is unknown too.
        #
        # ⚠️ `any()` makes this all-or-nothing: ONE observation missing its
        # frame_id degrades the whole group. That is deliberate — a partial
        # frame map cannot be trusted to dedupe — but it is why the emitter
        # brackets a degraded count instead of quoting it as a point estimate.
        extent = self.n_modules_from_extent
        return extent if extent > 0 else len(mods)

    @property
    def count_basis(self) -> str:
        """How :attr:`n_distinct_modules` was derived — the count's PROVENANCE.

        ``"distinct"``   — one frame resolved them; exact by construction.
        ``"extent"``     — frame identity missing, so the independent physical
                           estimate stood in. Under-counts a wide fault.
        ``"observation"``— neither available. Runs ~2.3x high; the emitter
                           brackets it rather than quoting it.
        ``"empty"``      — no modules.

        Exists so a consumer can tell a MEASUREMENT from a STAND-IN. The count
        alone cannot: all four return a bare int.
        """
        mods = self.modules
        if not mods:
            return "empty"
        if not any(m.frame_id is None for m in mods):
            return "distinct"
        return "extent" if self.n_modules_from_extent > 0 else "observation"

    @property
    def n_modules_from_extent(self) -> int:
        """Modules along the outage's LONGEST axis: ``extent_m / MODULE_SHORT_M``.

        The independent second opinion on :attr:`n_distinct_modules`, and it fails in
        the OPPOSITE direction — which is exactly why both are reported.

        * ``n_distinct_modules`` is capped by what one frame can see (~21 x 17 m), so
          it under-counts a fault LONGER than a frame.
        * this is a LINEAR measure along one axis, so it under-counts a fault that is
          WIDER than one row.

        Measured on block 072's 11 reported outages, the pair spans **0.33x to 1.54x**
        per cluster while agreeing to **1%** in aggregate (334 vs 339). That aggregate
        agreement — which this module's own docstring has cited since it was written —
        is CANCELLATION, not accuracy: outage 1 is multi-row inside a single frame
        (70 vs 23) and outage 3 is long and thin (62 vs 89). A single number cannot
        represent both shapes, so neither is promoted to "the" count.

        ⚠️ Assumes modules sit at ``MODULE_SHORT_M`` pitch along the axis measured.
        Mounting geometry is UNVERIFIED at this site (2-up tables, or a string
        snaking across tiers, break it) — the same caveat that made "~86 modules"
        untrustworthy when it was derived by dividing a 97.7 m string by the pitch.
        The LENGTH is measured; the module count from it is an assumption.
        """
        from ml.inference.solar.thermal.module_crops import MODULE_SHORT_M

        return int(round(self.extent_m / MODULE_SHORT_M)) if self.extent_m else 0

    @property
    def footprint_m(self) -> tuple[float, float]:
        """(north-south, east-west) span of this anomaly's modules, in metres."""
        if not self.modules:
            return 0.0, 0.0
        lats = [m.lat for m in self.modules]
        lons = [m.lon for m in self.modules]
        mean_lat = math.radians((min(lats) + max(lats)) / 2.0)
        return ((max(lats) - min(lats)) * _METRES_PER_DEG_LAT,
                (max(lons) - min(lons)) * _METRES_PER_DEG_LAT * math.cos(mean_lat))

    @property
    def n_modules_from_area(self) -> int:
        """Footprint AREA / module footprint — the estimator a 2-D outage needs.

        ✅ **Validated against the operator's own marks on block 072**, the only two
        faults on this site whose true module count is known independently:

        | marked fault | footprint | ``n_distinct_modules`` | **truth** | this |
        |---|---|---|---|---|
        | region 2 (dead LBD) | 92 x 45 m | 62 | **~990** | 1,602 |
        | region 1 (dead LBD) | 88 x 32 m | 67 | **~632** | 1,079 |

        **The truth sits between the two on both, independently.** A dead LBD is
        ~20 rows wide, so ``n_distinct_modules`` — capped by a 21 x 17 m frame —
        under-counts it 10-16x, and this over-counts ~1.6x because the bounding box
        includes the healthy gaps inside it. Neither is "the" number; quoted as a
        pair they bracket the answer, and quoted alone either one misleads by an
        order of magnitude.

        ⚠️ An ASSUMPTION, not a measurement: it treats the box as fully populated at
        ``MODULE_LONG_M x MODULE_SHORT_M``, inheriting both module dimensions (wrong
        at a site with different hardware) and 1-up mounting (a 2-up site halves it).

        🔎 It generalises the linear :attr:`n_modules_from_extent`: a single-row
        fault has a footprint one module deep, so area/footprint reduces to
        length/pitch. Pinned by a test.
        """
        from ml.inference.solar.thermal.module_crops import (
            MODULE_LONG_M, MODULE_SHORT_M,
        )

        ns, ew = self.footprint_m
        # A single-row fault measures ~0 across; give it one module of depth so the
        # area does not collapse to zero and report a count of nothing.
        area = max(ns, MODULE_SHORT_M) * max(ew, MODULE_LONG_M)
        return int(round(area / (MODULE_LONG_M * MODULE_SHORT_M)))

    @property
    def exceeds_frame_capture(self) -> bool:
        """Is this outage bigger than one frame can resolve?

        When it is, ``n_distinct_modules`` — the largest count in any ONE frame — is
        a floor rather than a measurement, and the loss must be quoted as a RANGE.
        When it is not, the frame contained the whole fault and the floor IS the
        count, so a range would invent uncertainty that was measured away.

        Detected from the two counts disagreeing rather than from a frame footprint
        in metres: the footprint depends on AGL and lens, both of which vary per
        flight, while the disagreement is exactly the symptom. Measured on block
        072: both dead LBDs (92 x 45 m, 88 x 32 m) trip it at 26x and 16x, while
        every string-scale outage that fits in a frame stays below the threshold.
        """
        return self.n_modules_from_area > 1.5 * max(self.n_distinct_modules, 1)

    @property
    def module_count_is_ambiguous(self) -> bool:
        """Do the two independent counts disagree enough to matter?

        True when they differ by more than 1.5x either way — the signal that this
        outage's SHAPE (long and thin, or wide and multi-row) is defeating one of the
        two measures. On block 072 this fires on 2 of 11: the 3x multi-row case and
        the 1.54x long-thin one.

        It exists so a consumer can say "between 62 and 89 modules" instead of
        picking one and sounding certain.
        """
        a, b = self.n_distinct_modules, self.n_modules_from_extent
        if not a or not b:
            return False
        return max(a, b) / min(a, b) > 1.5

    @property
    def pattern_hint(self) -> str:
        """``sub_string`` for a multi-module run, else ``full_module``.

        ⛔ **Deliberately never ``full_string``.** "Full" vs "partial" is a claim
        about STRING TOPOLOGY — how many modules a string contains and where it
        starts and ends — and this platform has none: ``string_id`` is never
        populated and ``config.PANEL_GRID_SUPPLIED`` is ``False``. Run LENGTH
        cannot settle it.

        This was got wrong once and corrected by the operator: the two block-072
        outages were first reported as ``full_string`` because their runs exceeded
        15 modules, and are in fact **PARTIAL** string failures — part of a string
        inoperable, the rest still producing. A 30-module / 34 m run there is a
        *portion* of a string, so strings on that site are materially longer than
        the ~26-30 assumed.

        ⛔ **And never ``sub_string`` either**, though an earlier version used it
        for long runs. In the cv-ml vocabulary ``sub_string`` means "1/3 or 2/3 of
        ONE MODULE hot" — the bypass-diode signature — and it maps through to the
        ``bypass_diode`` class, whose recommended action is *"Replace module;
        check for shorted diode and substring damage"*. Telling a technician to
        replace a module when 30 of them are open-circuit is the wrong work
        order by two orders of magnitude.

        ``full_module`` is what is actually measured: each affected module is
        uniformly hot. It claims no topology, and routes to ``module_outage``
        ("check MC4 connectors and module junction box"), which is a circuit
        check rather than a module swap.

        The loss it implies is no longer wrong: ``module_outage`` carries
        ``production_derate = 1.0`` (one module fully down), and the COUNT it is
        multiplied by now rides on the detection as ``affected_module_count``
        from :attr:`n_distinct_modules`. So a 30-module run costs 30 modules
        without needing a class that claims string topology. It stays an
        estimate — each affected module is assumed fully down, which is what
        "uniformly hot at open-circuit" means.
        """
        return "full_module"


@dataclass
class UniformSummary:
    n_observations: int = 0
    n_flagged: int = 0
    n_clusters: int = 0
    n_reported: int = 0
    excess_k: float = DEFAULT_EXCESS_K
    link_m: float = DEFAULT_LINK_M
    min_modules: int = DEFAULT_MIN_MODULES
    #: Largest cluster in OBSERVATIONS. Kept as-is so the field does not change
    #: meaning under readers of older summaries; it is not what the gate uses.
    largest_cluster: int = 0
    #: Largest cluster in DISTINCT modules — the quantity ``min_modules`` gates
    #: on, so this is the one to compare the threshold against.
    largest_cluster_modules: int = 0
    baseline_span_c: tuple[float, float] = (0.0, 0.0)
    #: Radiometric discontinuities found in the per-frame module median. A
    #: flight with these cannot have its absolute temperatures compared across
    #: them; the baseline is split at each. 0 is a real measurement here, not an
    #: absence -- the field is always computed.
    n_frame_steps: int = 0
    #: Candidates that cleared min_modules but stood less than
    #: `same_frame_excess` above the other modules in their own frames.
    n_below_same_frame: int = 0
    #: Candidates with NO in-frame reference at all - they covered every
    #: segmented module in each of their frames.
    #:
    #: ⚠️ THESE PASSED. They are COUNTED, not refused -- owner decision
    #: 2026-08-31, "gate only when a reference exists". A dead string is ~34 m
    #: against a 21x17 m footprint, so a REAL outage fills whole frames too and
    #: has no reference either; refusing on that shape would drop the faults the
    #: detector exists to find (`test_fault_survives_when_it_fills_whole_frames`
    #: defends exactly this). They fall through to the rolling baseline's
    #: verdict and are counted here so the blind spot stays visible.
    #:
    #: 🔴 So READ THIS AS "n passed ungated", NEVER as "n were refused".
    #: This comment said "Refused, never passed" until 2026-09-01 -- it described
    #: the FIRST cut of the gate, which broke five tests and was replaced. A
    #: reader who believes the old wording has the sign backwards.
    n_no_same_frame_reference: int = 0

    def to_dict(self) -> dict:
        return {
            "n_observations": self.n_observations,
            "n_flagged": self.n_flagged,
            "n_clusters": self.n_clusters,
            "n_reported": self.n_reported,
            "largest_cluster": self.largest_cluster,
            "largest_cluster_modules": self.largest_cluster_modules,
            "baseline_span_c": [round(self.baseline_span_c[0], 2),
                                round(self.baseline_span_c[1], 2)],
            "n_frame_steps": self.n_frame_steps,
            "n_below_same_frame": self.n_below_same_frame,
            "n_no_same_frame_reference": self.n_no_same_frame_reference,
            "params": {"excess_k": self.excess_k, "link_m": self.link_m,
                       "min_modules": self.min_modules},
        }


def _distance_m(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    mean_lat = math.radians((lat_a + lat_b) / 2.0)
    dn = (lat_b - lat_a) * _METRES_PER_DEG_LAT
    de = (lon_b - lon_a) * _METRES_PER_DEG_LAT * math.cos(mean_lat)
    return math.hypot(de, dn)


def expected_outage_excess_k(
    irradiance_w_per_m2: float,
    wind_avg_m_per_s: float,
    module_efficiency: float,
) -> float:
    """How much hotter a FULLY open-circuited module runs, at these conditions.

    A module converts a fraction of the incident irradiance to electricity. Open
    the circuit and that power has nowhere to go, so it becomes heat: the excess
    is ``eta * G / U``, with ``U`` the Faiman convective coefficient
    ``25.0 + 6.84 * v``. See IEC TS 62446-3.

    🔴 WIND DOMINATES, and it moves the answer the DANGEROUS way -- more
    wind means better cooling means a SMALLER signal for the same fault:

        eta=0.1781 (block 072, derated)   eta=0.1747 (block 087, derated)

        G=1012  v=3.10  ->  3.90 K      (block 072)
        G= 982  v=3.58  ->  3.47 K      (block 087)
        G= 982  v=5.00  ->  2.90 K
        G= 982  v=8.00  ->  2.14 K

    ⚠️ THE TABLE ABOVE IS AT THE DERATED eta. At STC eta (0.2013 for
    these modules) block 072 reads 4.41 K, not 3.90. An unstated eta is how the
    two wrong figures above got into circulation -- always say which one a
    number came from, because the choice moves the answer ~13%.

    ⚠️ Two figures previously quoted on this platform were wrong and both
    erred the same way -- too HIGH, which makes a real fault look refutable:
    "10-20 K" (relayed twice, 2026-08-31) and "+6 to +10 K" (the 2026-08-30
    machine adjudication, which used a still-air h of 20-30 W/m2K at a site
    recording 3.58 m/s). Neither came from this formula. Use this function.

    ``module_efficiency`` is nameplate over area; pass the temperature-derated
    value for a tighter figure (~-11% at 63 C with gamma -0.35%/K).
    """
    u = 25.0 + 6.84 * max(0.0, float(wind_avg_m_per_s))
    return float(module_efficiency) * float(irradiance_w_per_m2) / u


#: Cell temperature the derated efficiency is quoted at, and the module power
#: coefficient. Both from the block-087 arithmetic in
#: `docs/scoping/uniform-head-ground-finding-2026-08-31.md`:
#:
#:     eta_STC = 405 W / (2.008 x 1.002 m2) / 1000        = 0.2013
#:     eta @ 62.8 C, gamma -0.35%/K                       = 0.1747
#:
#: 🔴 THE DIRECTION MATTERS. STC eta is ~13% HIGHER, so passing it to
#: `expected_outage_excess_k` overstates the signal a real outage produces --
#: which makes the flat gate look SAFELY BELOW physics when it is not. At
#: G=982 the two disagree about whether the 3.0 K constant is safe across the
#: whole 5.0-5.9 m/s wind band: STC says 3.34-3.02 K (gate below physics),
#: derated says 2.90-2.62 K (gate ABOVE physics, real outages rejected). An
#: unstated eta is how two wrong figures got into circulation before.
DERATE_CELL_TEMP_C: float = 62.8
DERATE_GAMMA_PER_K: float = -0.0035


def derated_efficiency(
    eta_stc: float,
    cell_temp_c: float = DERATE_CELL_TEMP_C,
    gamma_per_k: float = DERATE_GAMMA_PER_K,
) -> float:
    """Nameplate efficiency corrected to operating cell temperature.

    ``eta_stc * (1 + gamma * (T_cell - 25))``. The default ``T_cell`` is an
    ASSUMPTION, not a measurement -- 62.8 C is what block 087 ran at, and a
    site running cooler has a larger real signal than this returns. Erring that
    way is deliberate: it makes :func:`same_frame_gate_for` warn sooner rather
    than later.
    """
    return float(eta_stc) * (1.0 + float(gamma_per_k) * (float(cell_temp_c) - 25.0))


def same_frame_gate_for(
    irradiance_w_per_m2: "Optional[float]" = None,
    wind_avg_m_per_s: "Optional[float]" = None,
    module_efficiency: "Optional[float]" = None,
) -> "tuple[float, Optional[str]]":
    """The same-frame gate for THIS site, and a warning when it is not safe.

    Returns ``(threshold_k, warning_or_None)``.

    ⚠️ Falls back to the flat :data:`DEFAULT_SAME_FRAME_EXCESS_K` when any
    input is missing -- which is the pre-2026-09-01 behaviour, and is why the
    fallback is REPORTED rather than silent. An unmeasured wind is exactly the
    case where the constant is most likely to be wrong, so returning it without
    saying so would be the failure path producing the value that means "fine".

    🔴 The gate is never raised above the flat default, only lowered. A
    site whose physics permits a LARGER signal does not license a stricter
    filter -- this is a false-positive filter, not a detection threshold, and
    tightening it on a windless day would start rejecting real faults for the
    opposite reason.
    """
    if (irradiance_w_per_m2 is None or wind_avg_m_per_s is None
            or module_efficiency is None):
        return DEFAULT_SAME_FRAME_EXCESS_K, (
            "same-frame gate: falling back to the flat "
            f"{DEFAULT_SAME_FRAME_EXCESS_K} K -- irradiance, wind or module "
            "efficiency was not supplied, so the site's own expected outage "
            "excess could not be computed. That constant was derived at block "
            "072 (wind 3.10 m/s); at higher wind a REAL outage can fall under "
            "it.")
    expected = expected_outage_excess_k(
        irradiance_w_per_m2, wind_avg_m_per_s, module_efficiency)
    gate = min(DEFAULT_SAME_FRAME_EXCESS_K,
               SAME_FRAME_FRACTION_OF_EXPECTED * expected)
    warn = None
    if DEFAULT_SAME_FRAME_EXCESS_K > expected:
        warn = (
            f"same-frame gate: the flat {DEFAULT_SAME_FRAME_EXCESS_K} K EXCEEDS "
            f"the {expected:.2f} K a full outage produces at this site "
            f"(G={irradiance_w_per_m2:.0f} W/m2, wind={wind_avg_m_per_s:.2f} "
            f"m/s). Gate lowered to {gate:.2f} K. A real outage would have been "
            "rejected by the constant.")
    return gate, warn


def frame_step_indices(
    medians: Sequence[float], *, step_k: float = DEFAULT_FRAME_STEP_K
) -> "list[int]":
    """Indices where the per-frame level jumps by more than ``step_k``.

    Index ``i`` means "a discontinuity sits BETWEEN i-1 and i", so it is the
    first frame of a new segment. See :data:`DEFAULT_FRAME_STEP_K`.
    """
    return [i for i in range(1, len(medians))
            if abs(medians[i] - medians[i - 1]) > step_k]


def rolling_baseline(
    frame_medians: Sequence[float], *, window: int = 40,
    segment_at: "Optional[Sequence[int]]" = None,
) -> list[float]:
    """Median of each frame's neighbours in CAPTURE ORDER, ±``window`` frames.

    Removes sun drift, which is smooth in time, without removing a fault, which
    is localised in space. Using each frame's OWN median instead would cancel any
    fault larger than a single footprint — the failure this module exists to
    avoid. Uses a median, not a mean, so a run of faulted frames inside the window
    cannot drag the baseline up to meet them.
    """
    n = len(frame_medians)
    # \U0001f534 The window never spans a radiometric discontinuity. Smoothing
    # across a NUC step puts the baseline BETWEEN the two levels and turns every
    # module on the hot side into a finding -- the block-072 failure.
    #
    # \u26a0\ufe0f `segment_at` MUST come from the WHOLE-FRAME median, never from
    # the module median -- see DEFAULT_FRAME_STEP_K. Empty or None restores the
    # flat window exactly.
    bounds = [0] + sorted(set(segment_at or ())) + [n]
    out = [0.0] * n
    for a, b in zip(bounds, bounds[1:]):
        for i in range(a, b):
            lo = max(a, i - window)
            hi = min(b, i + window + 1)
            out[i] = statistics.median(frame_medians[lo:hi])
    return out


def same_frame_excess_k(
    members: Sequence["ModuleObservation"],
    by_frame: "dict",
    excluded_ids: "Optional[set]" = None,
) -> "Optional[float]":
    """How far a candidate stands above the OTHER modules in its own frames.

    ``by_frame`` maps ``frame_order`` -> list of ``(id(obs), median_temp_c)`` for
    every observation in that frame. The reference is built from the modules in
    that frame that were NOT FLAGGED -- i.e. the healthy population.

    🔴 ``excluded_ids`` must be EVERY flagged observation, not just this
    candidate's own members. Two outages visible in one frame otherwise become
    each other's reference and cancel to zero: caught by
    `test_findings_are_ordered_by_real_size_not_by_overflight_count`, whose
    fixture puts a 9-module and a 20-module run in the same frame and got 0
    findings instead of 2. Defaults to the candidate's own members only, which
    is correct for a single-candidate call but never for the detector loop.

    Returns the MEDIAN over members of ``member - median(other modules in that
    member's frame)``, or ``None`` when no member has a reference at all.

    ⚠️ ``None`` MEANS "NO OPINION" -- the caller lets it through and
    counts it in ``n_no_same_frame_reference``. It is NOT zero and NOT a
    rejection, and this docstring asserted the opposite ("MEANS REFUSE, NEVER
    PASS") until 2026-09-01.

    The first cut did refuse, and it was wrong: a candidate covering every
    segmented module in its frames is ALSO what a real outage larger than the
    21x17 m frame footprint looks like, so refusing on that shape drops genuine
    dead strings. Five tests said so immediately. What separates a real fault
    from a frame-wide offset is not the absence of a reference -- it is
    PERSISTENCE, and that is measured elsewhere (#763/#765), not here.
    """
    excluded = set(excluded_ids) if excluded_ids is not None else {
        id(m) for m in members}
    deltas = []
    for m in members:
        others = [t for oid, t in by_frame.get(m.frame_order, ())
                  if oid not in excluded]
        if others:
            deltas.append(m.median_temp_c - statistics.median(others))
    return statistics.median(deltas) if deltas else None


def find_uniform_anomalies(
    observations: Iterable[ModuleObservation],
    frame_medians: Sequence[float],
    *,
    excess_k: float = DEFAULT_EXCESS_K,
    link_m: float = DEFAULT_LINK_M,
    min_modules: int = DEFAULT_MIN_MODULES,
    baseline_window: int = DEFAULT_BASELINE_WINDOW,
    same_frame_excess: float = DEFAULT_SAME_FRAME_EXCESS_K,
    frame_step_k: "Optional[float]" = DEFAULT_FRAME_STEP_K,
) -> tuple[list[UniformAnomaly], UniformSummary]:
    """Find contiguous groups of uniformly-warm modules.

    ``frame_medians`` is the median temperature of each frame, indexed by
    ``ModuleObservation.frame_order``. It no longer sets the baseline — that now
    comes from the MODULE population, see below — and is kept because it defines
    how many frames the flight had and supplies a value for frames on which
    nothing was segmented.

    Returns ``(anomalies, summary)``. Never mutates the input. Groups covering
    fewer than ``min_modules`` DISTINCT modules are counted in the summary but
    not returned: a lone warm module is not a string outage, and reporting it
    would reintroduce the ~65% per-module precision that clustering exists to
    escape.

    "Distinct" is load-bearing. Gating on the raw member count instead counts a
    module once per frame it appears in, which is a different and much weaker
    test — see :data:`DEFAULT_MIN_MODULES`.
    """
    obs = list(observations)
    summary = UniformSummary(
        n_observations=len(obs), excess_k=excess_k, link_m=link_m,
        min_modules=min_modules,
    )
    if not obs or not frame_medians:
        return [], summary

    # Baseline from the MODULE population, not the frame.
    #
    # This subtracted a rolling median of FRAME temperatures from MODULE
    # temperatures — two different populations. A frame is mostly hot desert;
    # the modules on it are the coolest things in the scene. Measured on block
    # 072, the offset between the two swings 22.4 K across a single flight
    # against a 4 K threshold, so the "excess" was tracking how hot the GROUND
    # was rather than how hot a module was. In one operator-checked frame it
    # flagged 51 of 58 modules whose median sat +0.1 K from that frame's own
    # module median.
    #
    # Not the frame's OWN module median either, tempting as the rate looks
    # (4.9% vs 14.4%): a fault larger than one 21x17 m footprint lifts the
    # median it is measured against and erases itself. Tried on block 072 it
    # lost one of the four operator-confirmed faults outright. The rolling
    # window keeps a fault from setting its own reference.
    by_order: dict[int, list[float]] = {}
    for m in obs:
        by_order.setdefault(m.frame_order, []).append(m.median_temp_c)
    if by_order:
        overall = statistics.median(
            [v for vals in by_order.values() for v in vals])
        module_medians = [
            statistics.median(by_order[i]) if i in by_order else overall
            for i in range(len(frame_medians))
        ]
    else:                       # nothing segmented anywhere; nothing to report
        module_medians = list(frame_medians)
    # Segment on the WHOLE-FRAME median (ground included), which a NUC step
    # moves and a fault does not. Never on module_medians -- that is the same
    # quantity the baseline is built from, and splitting it makes a
    # frame-filling fault its own reference.
    steps = (frame_step_indices(frame_medians, step_k=frame_step_k)
             if frame_step_k is not None else [])
    summary.n_frame_steps = len(steps)
    base = rolling_baseline(module_medians, window=baseline_window,
                            segment_at=steps)
    summary.baseline_span_c = (min(base), max(base))
    if steps:
        # Loud: a flight with radiometric discontinuities is a flight whose
        # absolute temperatures cannot be compared across them, and that is
        # worth knowing whether or not anything was reported.
        logger.warning(
            "uniform-anomaly: %d radiometric discontinuit(ies) in the per-frame "
            "module median (>%.1f K between consecutive frames). The baseline "
            "was SPLIT at each rather than smoothed across it. This is an "
            "instrument event (NUC / flat-field step), not the array changing.",
            len(steps), frame_step_k)

    flagged: list[tuple[ModuleObservation, float]] = []
    for m in obs:
        idx = min(max(m.frame_order, 0), len(base) - 1)
        exc = m.median_temp_c - base[idx]
        if exc >= excess_k:
            flagged.append((m, exc))
    summary.n_flagged = len(flagged)
    if not flagged:
        return [], summary

    # Single-link clustering over the flagged modules. Single-link is the right
    # model here: a string is a CHAIN of neighbours, not a blob, so demanding
    # mutual closeness would split it at every gap in coverage.
    lat0 = statistics.median(m.lat for m, _ in flagged)
    coslat = math.cos(math.radians(lat0))
    xy = [((m.lon) * _METRES_PER_DEG_LAT * coslat,
           (m.lat) * _METRES_PER_DEG_LAT) for m, _ in flagged]

    unvisited = set(range(len(xy)))
    clusters: list[list[int]] = []
    while unvisited:
        seed = unvisited.pop()
        comp = [seed]
        stack = [seed]
        while stack:
            i = stack.pop()
            xi, yi = xy[i]
            near = [
                j for j in list(unvisited)
                if abs(xy[j][0] - xi) <= link_m and abs(xy[j][1] - yi) <= link_m
                and math.hypot(xy[j][0] - xi, xy[j][1] - yi) <= link_m
            ]
            for j in near:
                unvisited.discard(j)
                comp.append(j)
                stack.append(j)
        clusters.append(comp)

    summary.n_clusters = len(clusters)
    summary.largest_cluster = max((len(c) for c in clusters), default=0)

    # Every observation in each frame, tagged by identity so a candidate can be
    # excluded from its own reference.
    by_frame: dict = {}
    for m in obs:
        by_frame.setdefault(m.frame_order, []).append((id(m), m.median_temp_c))
    # EVERY flagged observation, so a second outage in the same frame cannot
    # become the first one's reference.
    flagged_ids = {id(m) for m, _ in flagged}

    out: list[UniformAnomaly] = []
    largest_modules = 0
    n_no_reference = 0
    n_below_same_frame = 0
    for comp in clusters:
        members = [flagged[i][0] for i in comp]
        mean_exc = sum(flagged[i][1] for i in comp) / len(comp)
        candidate = UniformAnomaly(modules=members, mean_excess_k=mean_exc)
        # Gate on DISTINCT modules, not on len(comp). len(comp) counts
        # OBSERVATIONS, so a module overflown five times satisfies "8 modules"
        # with under two real ones — on block 072 that admitted 27 of 84
        # findings (32%) with fewer than 8 actual modules, two with only 3.
        n = candidate.n_distinct_modules
        largest_modules = max(largest_modules, n)
        if n < min_modules:
            continue
        # \U0001f534 SAME-FRAME GATE. See DEFAULT_SAME_FRAME_EXCESS_K: the rolling
        # baseline alone reports a per-frame radiometric offset as a fault.
        sfe = same_frame_excess_k(members, by_frame, flagged_ids)
        candidate.same_frame_excess_k = sfe
        if sfe is None:
            # ⚠️ NO IN-FRAME REFERENCE, SO NO OPINION -- falls through to the
            # rolling baseline's verdict, and is COUNTED so the blind spot is
            # visible rather than silent.
            #
            # Owner decision 2026-08-31. "Covers every segmented module in its
            # frames" does NOT separate a real fault from a frame offset: a dead
            # string is ~34 m against a 21x17 m footprint, so a genuine outage
            # fills whole frames too. `test_fault_survives_when_it_fills_whole_
            # frames` defends that and is right to.
            #
            # ⛔ SO THIS GATE DOES NOT CATCH THE "70-MODULE OUTAGE" -- that
            # candidate covered whole frames and lands here. What separates the
            # two is PERSISTENCE: a real fault is bounded in SPACE and holds its
            # extent as the aircraft moves; an instrument offset is bounded in
            # TIME and does not (measured: 6 -> 17 -> 32 -> 42 -> 52 -> 70 -> 68
            # -> 2 -> 2 across seven seconds). That is a separate bite and it is
            # not built.
            n_no_reference += 1
        elif sfe < same_frame_excess:
            n_below_same_frame += 1
            continue
        out.append(candidate)
    summary.n_reported = len(out)
    summary.largest_cluster_modules = largest_modules
    summary.n_below_same_frame = n_below_same_frame
    summary.n_no_same_frame_reference = n_no_reference
    if n_below_same_frame or n_no_reference:
        logger.info(
            "uniform-anomaly: same-frame gate rejected %d candidate(s) below "
            "+%.1f K against their own frame, and %d with no in-frame reference "
            "at all (the candidate covered every segmented module). Those are "
            "frame-level radiometric offsets, not outages.",
            n_below_same_frame, same_frame_excess, n_no_reference)

    # Deterministic order regardless of input ordering. Sorted by DISTINCT
    # modules so the biggest real outage leads, not the most-overflown one.
    out.sort(key=lambda a: (-a.n_distinct_modules, -a.n_modules,
                            a.centroid_lat_lon))

    if summary.n_clusters and not out:
        logger.info(
            "uniform-anomaly: %d observation(s) exceeded +%.1f K but no group "
            "covered >=%d distinct modules (largest: %d) — reporting nothing. "
            "Isolated warm modules are not a string-scale event.",
            summary.n_flagged, excess_k, min_modules,
            summary.largest_cluster_modules,
        )
    return out, summary


def to_detections(
    anomalies: Sequence["UniformAnomaly"],
    *,
    tenant_id: str,
    mission_id: str,
    site_id: str,
    source_type: str,
    model_version: str,
    extraction_provenance: Optional[dict] = None,
    crop_grid_version: Optional[str] = None,
    provenance_by_frame: Optional[dict] = None,
) -> list:
    """Project anomalies to ``SolarDetection`` records — ONE per anomaly.

    One record per outage, not per warm module. A technician dispatches against
    "this section of string is down", and emitting 30 module-level rows would
    both bury that and inflate every count the platform reports.

    ``delta_t_c`` carries the MODULE-LEVEL excess over the rolling baseline, which
    is what this detector measures — never inflated to buy a severity tier.

    ``affected_module_count`` carries :attr:`UniformAnomaly.n_distinct_modules`,
    NOT ``n_modules``: the loss model multiplies by it, and ``n_modules`` counts
    observations, so a module seen in 5 frames would bill 5 times.

    Geometry is the run's bounding box, so the record shows the outage's EXTENT
    rather than a single point.

    ``provenance_by_frame`` maps ``frame_id`` -> that frame's extraction
    provenance. 🔴 Each record gets the provenance of ITS OWN primary
    frame -- the same frame ``frame_id``, ``pixel_polygon`` and ``frame_hw``
    already describe. ``extraction_provenance`` is the fallback for a frame the
    map does not carry, and ONLY that; passing it alone reproduces the
    2026-09-01 defect in which every uniform record in a run claimed the first
    frame's ``raw_paths``.
    """
    from shapely.geometry import Polygon

    out = []
    for a in anomalies:
        lats = [m.lat for m in a.modules]
        lons = [m.lon for m in a.modules]
        pad_lat = 0.5 / _METRES_PER_DEG_LAT
        pad_lon = 0.5 / (_METRES_PER_DEG_LAT *
                         math.cos(math.radians(sum(lats) / len(lats))))
        box = Polygon([
            (min(lons) - pad_lon, min(lats) - pad_lat),
            (max(lons) + pad_lon, min(lats) - pad_lat),
            (max(lons) + pad_lon, max(lats) + pad_lat),
            (min(lons) - pad_lon, max(lats) + pad_lat),
        ])
        primary = max(a.modules, key=lambda m: m.median_temp_c)
        # Pixel extent of THIS anomaly's modules as seen in the primary frame —
        # the same frame `frame_id` names, so the two agree. An anomaly spans many
        # frames; emitting one frame's geometry keeps the record honest about which
        # frame it describes rather than blending several into a meaningless box.
        same_frame = [m for m in a.modules
                      if m.frame_id == primary.frame_id and m.pixel_box]
        pixel_polygon = None
        frame_hw = primary.frame_hw
        if same_frame:
            xs = [x for m in same_frame for x, _ in m.pixel_box]
            ys = [y for m in same_frame for _, y in m.pixel_box]
            pixel_polygon = [(min(xs), min(ys)), (max(xs), min(ys)),
                             (max(xs), max(ys)), (min(xs), max(ys))]
        out.append(SolarDetection(
            tenant_id=tenant_id, mission_id=mission_id, site_id=site_id,
            source_type=source_type, geometry=box,
            delta_t_c=float(a.mean_excess_k),
            confidence=_confidence(a),
            pattern_hint=a.pattern_hint,
            model_version=model_version,
            head_key="uniform",
            # Its OWN frame's provenance, keyed by the same `primary.frame_id`
            # stamped on the line below, so the two can never disagree.
            extraction_provenance=_provenance_for(
                primary.frame_id, provenance_by_frame, extraction_provenance),
            frame_id=primary.frame_id,
            # ⚠️ The PRIMARY module -- the warmest of the group -- not the group's
            # extent. An anomaly spans 9-11 modules; this names the one the record
            # is anchored to, exactly as `frame_id` names one frame rather than
            # blending several. Without it a uniform finding could not be re-keyed
            # after a detect run, could not carry an operator verdict, and sorted
            # out of the review queue, which joins on it.
            module_id=primary.module_id,
            source_frame_name=primary.source_frame_name,
            # Stamped for the same reason the hotspot path stamps it: `module_id`
            # is a POSITION IN A GRID and means nothing without the grid that
            # produced it. Omitting it here while emitting a module_id would let
            # `tnv.verdicts` join a verdict across grid versions -- the exact
            # failure the stamp exists to refuse.
            crop_grid_version=crop_grid_version,
            pixel_polygon=pixel_polygon,
            frame_hw=frame_hw,
            affected_module_count=a.n_distinct_modules,
            # The upper end of the bracket, set ONLY when the outage outgrew what a
            # frame can resolve. On a fault that fits, the floor is the measurement
            # and a range would manufacture uncertainty; on an LBD the floor
            # understates 10-16x and quoting it alone under-bills the most expensive
            # class the platform detects.
            # ⭐ ALSO BRACKET A DEGRADED COUNT, not just an oversized fault.
            # When `count_basis` is not "distinct" the number is a stand-in
            # rather than a measurement, and a point estimate would present it
            # with the confidence of one. `_module_count_max_for` already
            # refuses a max that is not strictly greater than the floor, so a
            # bracket that would run backwards is dropped rather than printed.
            affected_module_count_max=(
                a.n_modules_from_area
                if (a.exceeds_frame_capture or a.count_basis != "distinct")
                else None
            ),
            # Diagnostic, not a decision. The gate already ran; this records
            # WHAT IT SAW so a reader of the artifact can tell a finding that
            # cleared +3.0 K from one that fell through on `None`.
            same_frame_excess_k=a.same_frame_excess_k,
        ))
    return out


def _provenance_for(frame_id, by_frame, fallback) -> dict:
    """This frame's provenance, falling back to the run-level dict.

    ⚠️ The fallback keeps `model_version`, which the caller merges in and which
    is genuinely run-level -- but it is otherwise a LAST RESORT. A record built
    from it names a frame it may not describe; that is the whole defect this
    function exists to close, and it is preferable only to emitting nothing.
    """
    base = dict(fallback or {})
    own = (by_frame or {}).get(frame_id)
    if own:
        # `model_version` is merged into the fallback by the caller and is not
        # part of a frame's own provenance, so carry it across.
        mv = base.get("model_version")
        base = dict(own)
        if mv is not None:
            base["model_version"] = mv
    return base


def _confidence(a: "UniformAnomaly") -> float:
    """Confidence from RUN LENGTH and excess — the two things actually measured.

    Deliberately not a model score: nothing here is learned. Longer runs and
    larger excesses are more certainly real, because per-module discrimination
    caps near 65% while consecutive false positives do not line up. Capped at
    0.95 — a rule-based detector should never claim certainty.

    Run length is counted in DISTINCT modules. Using ``n_modules`` made
    confidence a function of how often the block was overflown: on block 072 a
    finding covering 9 real modules, seen 34 times, scored 0.890 — near the cap,
    and level with a genuine 27-module run. Flying the same site twice would have
    raised the platform's stated confidence without a single new observation of
    the hardware.
    """
    by_len = min(1.0, a.n_distinct_modules / float(2 * MULTI_MODULE_RUN))
    by_exc = min(1.0, max(0.0, (a.mean_excess_k - DEFAULT_EXCESS_K) / 6.0))
    return round(min(0.95, 0.35 + 0.4 * by_len + 0.25 * by_exc), 3)


__all__ = [
    "ModuleObservation",
    "UniformAnomaly",
    "UniformSummary",
    "find_uniform_anomalies",
    "rolling_baseline",
    "to_detections",
    "DEFAULT_EXCESS_K",
    "DEFAULT_LINK_M",
    "DEFAULT_MIN_MODULES",
    "MULTI_MODULE_RUN",
]
