"""A multi-module outage must cost what a multi-module outage costs.

`_module_count_for` returned 1 for everything except `string_outage`. The
uniform-warm detector emits `full_module` -> `module_outage`, so a dead LBD
covering ~30 modules was priced as ONE module: a ~30x under-count on the most
expensive fault class the platform detects, in the number a customer makes a
repair decision on.

The counter-trap, and the reason this file exists rather than a one-line change:
`UniformAnomaly.n_modules` counts OBSERVATIONS, one per (module, frame) pair, so
a module overflown twice is billed twice. Wiring `n_modules` to dollars would
have swapped a 30x under-count for a ~2.3x OVER-count -- an error in our favour,
which is the one a customer is entitled to be angry about.

The FIRST attempt at deduplicating merged observations landing within half a
module pitch of each other. Measured on block 072 it deduplicated nothing at all
(ratio 1.00): module positions are projected with absolute per-frame GPS, 1-3 m
without RTK, against a 1.13 m module pitch -- repeat views of one module scatter
wider than the gap between different modules, so no distance threshold can
separate them. Those tests passed only because the synthetic fixtures placed
repeat views closer together than real GPS ever does.

What replaced it uses the one exact quantity available: a single frame resolves
each module at most once, so the largest per-frame count is a GPS-free,
overlap-independent floor. On block 072 it agrees to 1.4% with `extent_m /
pitch`, an independent physical estimate.
"""
from __future__ import annotations

import math

import pytest

from tnv.classify import ClassifiedAnomaly, RawAnomaly, classify
from tnv.production_loss import LossModel, _module_count_for, compute_per_anomaly_loss

pytest.importorskip("torch")

from ml.inference.solar.thermal.uniform_anomaly import (  # noqa: E402
    ModuleObservation, UniformAnomaly,
)

M_PER_DEG = 111_320.0
LAT0, LON0 = 32.1131, -102.5570
MODULE_PITCH_M = 1.13
POSE_P90_M = 0.46          # measured relative-pose error at delta=1 (PR-0)

MODEL = LossModel(module_w_dc=550.0, specific_yield_kwh_per_kw=1850.0,
                  tariff_usd_per_kwh=0.045, default_string_size=28)


def _obs(index: int, frame: str, *, jitter_m: float = 0.0) -> ModuleObservation:
    """Module `index` along an east-west row, as seen in frame `frame`."""
    east = index * MODULE_PITCH_M + jitter_m
    return ModuleObservation(
        lat=LAT0, lon=LON0 + east / (M_PER_DEG * math.cos(math.radians(LAT0))),
        median_temp_c=64.0, frame_order=int(frame[1:]), frame_id=frame)


def _anomaly(obs) -> UniformAnomaly:
    return UniformAnomaly(modules=list(obs), mean_excess_k=5.4)


# --------------------------------------------------------------------------- #
# Distinct modules, not observations                                           #
# --------------------------------------------------------------------------- #


def test_the_same_module_seen_in_many_frames_counts_once():
    """THE over-count trap. A 10-module run overflown repeatedly produces dozens
    of observations; the loss model must be told 10.

    Coverage is deliberately UNEVEN -- only the middle frames catch the whole
    run, the way a real pass clips it entering and leaving. The answer is the
    best-covered frame, so a rule that took the typical or the smallest frame
    would under-bill.
    """
    obs = ([_obs(i, "f0") for i in range(4)]        # entering: partial
           + [_obs(i, "f1") for i in range(7)]
           + [_obs(i, "f2") for i in range(10)]     # the whole run
           + [_obs(i, "f3") for i in range(10)]
           + [_obs(i, "f4") for i in range(6, 10)])  # leaving: partial
    a = _anomaly(obs)
    assert a.n_modules == 35, "precondition: n_modules is an observation count"
    assert a.n_distinct_modules == 10


def test_gps_scatter_cannot_inflate_the_count():
    """THE lesson from block 072, pinned.

    Absolute per-frame GPS is 1-3 m without RTK, well beyond the 1.13 m module
    pitch, so repeat views of ONE module land further apart than two DIFFERENT
    modules do. Any position-threshold dedup silently degrades to counting
    observations. The count must not depend on position at all.
    """
    gps_error_m = 3.0
    assert gps_error_m > MODULE_PITCH_M, "premise: GPS error exceeds module pitch"
    # Ten modules, each seen in six frames, every view thrown 3 m off at random.
    obs = [_obs(i, f"f{k}", jitter_m=gps_error_m * ((i * 7 + k * 13) % 11 - 5) / 5.0)
           for k in range(6) for i in range(10)]
    assert _anomaly(obs).n_distinct_modules == 10


def test_the_count_is_independent_of_how_many_times_the_block_was_overflown():
    """Block 072 was flown as three separate passes, so overlap is a property of
    the mission, not the hardware. Billing must not move when it changes."""
    counts = {
        passes: _anomaly([_obs(i, f"f{k}") for k in range(passes)
                          for i in range(12)]).n_distinct_modules
        for passes in (1, 2, 5, 11)
    }
    assert set(counts.values()) == {12}, counts


def test_adjacent_modules_are_not_merged():
    """The other direction: 1.13 m apart is two modules, not one. A merge here
    would under-count -- the exact bug this whole file is about."""
    obs = [_obs(i, "f0") for i in range(10)]
    assert _anomaly(obs).n_distinct_modules == 10


def test_two_observations_in_ONE_frame_are_always_two_modules():
    """The rule the whole estimate rests on.

    A single frame resolves each module at most once, so two observations
    sharing a frame_id are two DIFFERENT modules however close they measure --
    even at 1 cm apart, which no position rule would ever separate.
    """
    obs = [_obs(0, "f0"), _obs(0, "f0", jitter_m=0.01)]
    assert _anomaly(obs).n_distinct_modules == 2


def test_agrees_with_the_independent_geometric_estimate():
    """The cross-check that validated this on real data, in miniature.

    `extent_m / MODULE_PITCH_M` estimates the same quantity from physical
    spacing and shares no machinery with the per-frame count. On block 072 the
    two agreed to 0.2% across the 52 findings inside operator-marked fault
    regions (476 modules counted vs 475 geometric); the raw observation count
    ran +91.6% against the same yardstick.

    Two independent methods agreeing is the evidence. One method looking
    plausible is not -- which is how the position-threshold version got as far
    as a green test suite.
    """
    n = 24
    obs = [_obs(i, f"f{k}", jitter_m=1.7 * ((i + k) % 5 - 2) / 2.0)
           for k in range(4) for i in range(n)]
    a = _anomaly(obs)
    geometric = a.extent_m / MODULE_PITCH_M

    assert a.n_distinct_modules == n
    assert abs(a.n_distinct_modules / geometric - 1.0) < 0.20, (
        f"counted {a.n_distinct_modules} but geometry says {geometric:.1f}"
    )
    assert a.n_modules / geometric > 1.5, "precondition: observations over-count"


def test_a_long_run_floors_out_rather_than_guessing():
    """Documented limitation, pinned so it is not mistaken for a bug later.

    A run longer than one frame footprint cannot be resolved in a single frame,
    so the count floors at whatever the best-covered frame saw. Under-stating a
    loss estimate is the safe direction; inflating it needs the frame ORDERING
    the matching arc has not built yet.
    """
    # 40 modules, but no frame catches more than 14 of them, and the frames
    # differ in how much they catch -- so the floor is the BEST frame, not the
    # worst and not the average.
    obs = ([_obs(i, "f0") for i in range(14)]
           + [_obs(i, "f1") for i in range(13, 22)]
           + [_obs(i, "f2") for i in range(21, 40)][:6]
           + [_obs(i, "f3") for i in range(28, 40)])
    a = _anomaly(obs)
    assert a.n_distinct_modules == 14
    assert a.n_distinct_modules < 40, "floors low, never high"


def test_missing_frame_identity_falls_back_to_the_observation_count():
    """Over-stating loss is the wrong direction to fail -- but inventing a
    smaller number from positions alone is worse, because with no frame
    constraint single-link merging eats genuinely adjacent modules."""
    obs = [ModuleObservation(lat=LAT0, lon=LON0, median_temp_c=64.0,
                             frame_order=k, frame_id=None) for k in range(4)]
    a = _anomaly(obs)
    assert a.n_distinct_modules == a.n_modules == 4


# --------------------------------------------------------------------------- #
# The count reaches the money                                                  #
# --------------------------------------------------------------------------- #


def _classified(n_modules: int | None, slug_hint: str = "module_uniform"):
    raw = RawAnomaly(id="x", lat=LAT0, lon=LON0, delta_t_c=5.4,
                     pattern_hints=[slug_hint], affected_module_count=n_modules)
    return classify([raw])[0]


def test_classify_carries_the_count_through():
    """classify() stamps it once for all three _classify_one return sites."""
    assert _classified(30).affected_module_count == 30


def test_a_thirty_module_outage_costs_thirty_times_one():
    """The headline. Same anomaly, same delta_T, same class -- only the measured
    module count differs, and the report has to say so."""
    one = compute_per_anomaly_loss([_classified(None)], MODEL)[0]
    thirty = compute_per_anomaly_loss([_classified(30)], MODEL)[0]

    # kW is the exact statement of the claim — no rounding anywhere in it.
    assert thirty.kw_affected == pytest.approx(one.kw_affected * 30)

    # ⚠️ The DOLLAR comparison cannot be exact, and the tolerance has to say why.
    # `annual_loss_usd` is rounded to the dollar per anomaly, so multiplying the
    # single-module figure by 30 also multiplies its rounding error by 30 — a
    # bound of 30 * $0.50 = $15, whatever the model.
    #
    # This previously read `rel=1e-3` and passed only by luck: the old chain's
    # extra performance-ratio factor happened to land the single-module figure
    # (45.8 * 0.83 = 38.01) next to an integer. Removing that factor moved it to
    # 45.8, the rounding error grew to 0.2, and 30x it broke a tolerance that had
    # never been derived from anything.
    assert thirty.annual_loss_usd == pytest.approx(one.annual_loss_usd * 30, abs=15)
    assert thirty.annual_loss_usd > 0


def test_measured_count_beats_the_assumed_string_size():
    """default_string_size is a site ASSUMPTION. Block 072's marked full string
    is materially longer than the 28 default, so a real count must win."""
    a = ClassifiedAnomaly(
        id="s", lat=LAT0, lon=LON0, delta_t_c=6.0, class_slug="string_outage",
        class_name="String outage", severity="High", confidence=0.95,
        recommended_action="check", production_derate=1.0, address="-",
        affected_module_count=41)
    assert _module_count_for(a, MODEL) == 41


def test_string_outage_without_a_count_still_uses_the_default():
    a = ClassifiedAnomaly(
        id="s", lat=LAT0, lon=LON0, delta_t_c=6.0, class_slug="string_outage",
        class_name="String outage", severity="High", confidence=0.95,
        recommended_action="check", production_derate=1.0, address="-")
    assert _module_count_for(a, MODEL) == MODEL.default_string_size


@pytest.mark.parametrize("bad", [0, -3])
def test_a_nonsense_count_falls_back_rather_than_zeroing_the_loss(bad):
    """A zero count would silently price a real outage at $0 -- the failure mode
    with no symptom. Fall back to the per-class rule instead."""
    a = _classified(bad)
    assert _module_count_for(a, MODEL) == 1
    assert compute_per_anomaly_loss([a], MODEL)[0].annual_loss_usd > 0


def test_a_single_cell_hotspot_is_unaffected():
    """Every per-frame head emits one detection per module crop, so this whole
    change must be a no-op for them."""
    h = classify([RawAnomaly(id="h", lat=LAT0, lon=LON0, delta_t_c=22.0,
                             pattern_hints=["single_cell"])])[0]
    assert h.affected_module_count is None
    assert _module_count_for(h, MODEL) == 1


# --------------------------------------------------------------------------- #
# End to end from the detector                                                 #
# --------------------------------------------------------------------------- #


def test_detector_emits_a_distinct_count_and_it_survives_to_raw_anomaly():
    """The full chain in one assertion: 6 frames x 12 modules -> 12, not 72."""
    from ml.inference.solar.thermal.uniform_anomaly import to_detections

    obs = [_obs(i, f"f{k}") for k in range(6) for i in range(12)]
    det = to_detections(
        [_anomaly(obs)], tenant_id="t", mission_id="m", site_id="s",
        source_type="rjpeg_frame", model_version="uniform_anomaly-0.1.0-candidate",
    )[0]
    assert det.affected_module_count == 12
    assert det.to_raw_anomaly().affected_module_count == 12
    assert det.to_dict()["affected_module_count"] == 12
