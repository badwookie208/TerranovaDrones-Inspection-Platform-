"""Uniform-warm detection: whole-module, string and LBD outages.

The fault class this exists for was measured INVISIBLE to the shipped detector on
block 072, against four faults the operator located before any analysis: two dead
LBDs and two dead strings, each +5.3 to +8.7 K above a 2,274-module control while
their INTRA-module ΔT stayed at 2.75-3.19 K against a 2.48 K control. The
radiometry captured every one; ``delta_t = peak - baseline`` inside a crop threw
them all away.

So the tests are built around that geometry with the real measured numbers, and
the load-bearing ones are the two failure modes that would silently return the
platform to where it was:

  - a baseline that CANCELS a fault larger than its own window
  - reporting isolated warm modules, whose precision caps near 65%
"""
from __future__ import annotations

import math

import pytest

from ml.inference.solar.thermal.uniform_anomaly import (
    DEFAULT_EXCESS_K,
    DEFAULT_MIN_MODULES,
    MULTI_MODULE_RUN,
    ModuleObservation,
    UniformAnomaly,
    find_uniform_anomalies,
    rolling_baseline,
)

M_PER_DEG = 111_320.0
LAT0, LON0 = 32.1131, -102.5570
MODULE_PITCH_M = 1.13
#: measured on block 072: control modules sit at this level
CONTROL_C = 58.9
#: measured: the marked outages ran this much hotter
FAULT_EXCESS_K = 5.4


#: How many of a run's modules land in each frame.
#:
#: Must exceed DEFAULT_MIN_MODULES, because that gate counts DISTINCT modules and
#: a frame is where distinctness is established. A frame covers ~21 x 17 m, so
#: ~18 modules at 1.13 m pitch fit along a row; 9 is a conservative partial view
#: that still clears the gate.
MODULES_PER_FRAME = 9


def _at(east_m=0.0, north_m=0.0):
    return (LAT0 + north_m / M_PER_DEG,
            LON0 + east_m / (M_PER_DEG * math.cos(math.radians(LAT0))))


def _obs(lat, lon, temp_c, frame_order):
    """One observation, with frame identity ALWAYS set.

    Production sets frame_id on every module it sinks (tnv.detect via
    _sink_module_observation). Fixtures that leave it None silently take the
    fallback path in n_distinct_modules, so the whole suite would exercise a
    branch production never reaches -- and would be blind to the distinct-module
    gate entirely.
    """
    return ModuleObservation(lat=lat, lon=lon, median_temp_c=temp_c,
                             frame_order=frame_order,
                             frame_id=f"f{frame_order}")


def _string(n=26, *, excess=FAULT_EXCESS_K, east0=0.0, north=0.0, order=0):
    """A run of `n` adjacent modules along a row — the dead-string geometry."""
    out = []
    for i in range(n):
        lat, lon = _at(east0 + i * MODULE_PITCH_M, north)
        out.append(_obs(lat, lon, CONTROL_C + excess,
                        order + i // MODULES_PER_FRAME))
    return out


def _healthy(n=200, *, order=0):
    """Scattered healthy modules across several rows."""
    out = []
    for i in range(n):
        lat, lon = _at((i % 20) * MODULE_PITCH_M, (i // 20) * 6.0)
        out.append(_obs(lat, lon, CONTROL_C, order + i // 25))
    return out


def _medians(n_frames, value=CONTROL_C):
    return [value] * n_frames


# --------------------------------------------------------------------------- #
# The core capability                                                          #
# --------------------------------------------------------------------------- #


def test_finds_a_dead_string():
    """THE point. 26 adjacent modules at +5.4 K — invisible to intra-module ΔT."""
    obs = _healthy() + _string(26)
    found, summary = find_uniform_anomalies(obs, _medians(40))
    assert len(found) == 1
    a = found[0]
    assert a.n_modules == 26
    assert a.mean_excess_k == pytest.approx(FAULT_EXCESS_K, abs=0.2)
    assert a.pattern_hint == "full_module"


def test_never_sub_string_because_it_routes_to_replace_module():
    """`sub_string` means "1/3 of ONE module hot" and maps to bypass_diode, whose
    action is "Replace module; check for shorted diode". For a 30-module
    open-circuit run that is the wrong work order by two orders of magnitude."""
    from ml.inference.solar.thermal.record import _PATTERN_HINT_TO_TNV
    from tnv.classify import PATTERN_TO_CLASS

    for n in (8, 15, 30, 60):
        found, _ = find_uniform_anomalies(_healthy() + _string(n), _medians(60))
        assert found, n
        assert found[0].pattern_hint != "sub_string"
        routed = PATTERN_TO_CLASS[_PATTERN_HINT_TO_TNV[found[0].pattern_hint]]
        assert routed != "bypass_diode", (
            f"a {n}-module run routed to bypass_diode -> 'replace module'"
        )
        assert routed == "module_outage"


def test_multi_module_run_is_sub_string_never_full_string():
    """⛔ full_string is a claim about TOPOLOGY the platform cannot make.

    string_id is never populated and PANEL_GRID_SUPPLIED is False, so run length
    cannot tell a whole string from part of one. Confirmed the hard way: the two
    block-072 outages were first labelled full_string on run length alone and are
    actually PARTIAL string failures.
    """
    found, _ = find_uniform_anomalies(_healthy() + _string(MULTI_MODULE_RUN),
                                      _medians(40))
    assert found
    assert found[0].pattern_hint != "full_string"


def test_no_run_length_ever_yields_full_string():
    """Guards the rule directly: not even a very long run may claim full_string,
    because the length of a string here is unknown."""
    for n in (16, 30, 60, 120):
        found, _ = find_uniform_anomalies(_healthy() + _string(n), _medians(60))
        assert found, n
        assert found[0].pattern_hint != "full_string", (
            f"a {n}-module run claimed full_string without topology"
        )


def test_short_run_is_full_module_not_a_string_claim():
    """A handful of warm modules is a module-scale event, not a string outage."""
    n = DEFAULT_MIN_MODULES + 1
    assert n < MULTI_MODULE_RUN
    found, _ = find_uniform_anomalies(_healthy() + _string(n), _medians(40))
    assert found and found[0].pattern_hint == "full_module"


def test_two_separate_outages_stay_separate():
    """Two strings 40 m apart are two findings, not one."""
    obs = _healthy() + _string(26, north=0.0) + _string(26, north=40.0, order=20)
    found, _ = find_uniform_anomalies(obs, _medians(60))
    assert len(found) == 2
    assert all(a.n_modules == 26 for a in found)


def test_healthy_array_reports_nothing():
    found, summary = find_uniform_anomalies(_healthy(300), _medians(40))
    assert found == []
    assert summary.n_flagged == 0


# --------------------------------------------------------------------------- #
# Failure mode 1: a baseline that cancels the fault                            #
# --------------------------------------------------------------------------- #


def test_fault_survives_when_it_fills_whole_frames():
    """The masking trap, and the reason the baseline is a ROLLING one.

    A dead string is ~34 m; a frame footprint is 21x17 m. If the baseline were
    each frame's OWN median, a frame sitting on the outage would have its median
    lifted by the outage and the anomaly would cancel to zero. The rolling
    baseline takes neighbouring frames in capture order, so it stays at the
    healthy level.

    Simulated here by making the faulted frames' medians themselves elevated.

    ⚠️ The lift is DAMPED by the panel fraction, and that matters since the
    frame-step guard (2026-08-31) segments the baseline on this series.
    Measured on a real block-072 frame: panels are 33.7% of the pixels, so
    lifting EVERY panel by 5.4 K moves the whole-frame median by only +1.17 K.
    The fixture previously lifted it by the full 5.4 K, which is not what a
    fault does -- it is what a NUC step does, and the guard correctly split on
    it. Separation is clean: a fault moves this series ~1.2 K, the measured
    instrument step moved it 10.7 K.
    """
    n_frames = 40
    meds = _medians(n_frames)
    # 0.337 = measured panel fraction; see the note above.
    for i in range(18, 23):                       # frames sitting on the outage
        meds[i] = CONTROL_C + FAULT_EXCESS_K * 0.337
    obs = _healthy(200) + [
        _obs(_at(i * MODULE_PITCH_M, 12.0)[0],
             _at(i * MODULE_PITCH_M, 12.0)[1],
             CONTROL_C + FAULT_EXCESS_K,
             18 + i // MODULES_PER_FRAME)
        for i in range(26)
    ]
    found, _ = find_uniform_anomalies(obs, meds)
    assert found, "the fault cancelled against its own frames' medians"
    assert found[0].n_modules == 26


def test_rolling_baseline_tracks_drift_but_not_a_local_spike():
    """Sun drift is smooth in time and must be removed; a run of faulted frames
    is local and must NOT drag the baseline up to meet it."""
    drift = [50.0 + 0.05 * i for i in range(100)]     # ~5 K over the flight
    base = rolling_baseline(drift, window=20)
    assert base[0] == pytest.approx(50.5, abs=0.6)
    assert base[-1] == pytest.approx(54.5, abs=0.6)

    spiked = list(drift)
    for i in range(48, 53):
        spiked[i] += 8.0
    base2 = rolling_baseline(spiked, window=20)
    # A median over 41 frames is unmoved by 5 outliers.
    assert base2[50] == pytest.approx(base[50], abs=0.3)


# --------------------------------------------------------------------------- #
# Failure mode 2: reporting isolated modules                                   #
# --------------------------------------------------------------------------- #


def test_isolated_warm_modules_are_not_reported():
    """Per-module precision caps near 65% whatever the signal — view angle, row
    position and pose jitter all move a single module. Clustering is where the
    precision comes from, so scattered warm modules must not be emitted."""
    obs = _healthy(200)
    for i in range(12):                    # 12 warm modules, far apart
        lat, lon = _at(i * 25.0, i * 25.0)
        obs.append(_obs(lat, lon, CONTROL_C + 7.0, i))
    found, summary = find_uniform_anomalies(obs, _medians(40))
    assert summary.n_flagged == 12, "the modules should still be FLAGGED"
    assert found == [], "...but not REPORTED: no group reaches min_modules"


def test_baseline_ignores_the_ground_temperature():
    """THE bug. The baseline was a rolling median of FRAME temperatures, and a
    frame is mostly hot desert while its modules are the coolest things on it.

    Subtracting one population from the other made the "excess" track how hot the
    GROUND was. On block 072 the offset between the two swings 22.4 K across a
    single flight against a 4 K threshold; in one operator-checked frame it
    flagged 51 of 58 modules whose median sat +0.1 K from that frame's own module
    median.

    Here the ground swings 25 K and every module stays healthy. Nothing may be
    reported.
    """
    obs = []
    for order in range(30):
        obs += [_obs(*_at(i * MODULE_PITCH_M, 6.0), CONTROL_C, order)
                for i in range(20)]
    # frame medians run away from the modules entirely -- morning to midday desert
    ground = [40.0 + 25.0 * (o / 29.0) for o in range(30)]

    found, summary = find_uniform_anomalies(obs, ground)
    assert summary.n_flagged == 0, (
        f"{summary.n_flagged} healthy modules flagged because the GROUND warmed "
        f"{ground[-1] - ground[0]:.0f} K"
    )
    assert found == []


def test_a_real_fault_still_reads_through_a_moving_ground_temperature():
    """The other direction: removing the ground from the baseline must not remove
    the signal. Same 25 K ground swing, one genuine outage."""
    obs = []
    for order in range(30):
        obs += [_obs(*_at(i * MODULE_PITCH_M, 6.0), CONTROL_C, order)
                for i in range(20)]
        if 10 <= order < 20:
            obs += [_obs(*_at(i * MODULE_PITCH_M, 40.0),
                         CONTROL_C + FAULT_EXCESS_K, order)
                    for i in range(MODULES_PER_FRAME)]
    ground = [40.0 + 25.0 * (o / 29.0) for o in range(30)]

    found, _ = find_uniform_anomalies(obs, ground)
    assert len(found) == 1
    assert found[0].n_distinct_modules == MODULES_PER_FRAME
    assert found[0].mean_excess_k == pytest.approx(FAULT_EXCESS_K, abs=0.5)


def test_baseline_is_not_the_frames_own_module_median():
    """Why the rolling window stays, despite a better-looking flag rate.

    Comparing a module against its OWN frame's modules scored 4.9% on block 072
    versus 14.4% -- and lost one of the four operator-confirmed faults, because a
    fault larger than one 21x17 m footprint lifts the median it is measured
    against and erases itself. That is the failure this module exists to avoid.

    Here a fault fills EVERY module of the frames it appears in.
    """
    obs = []
    for order in range(30):
        if 12 <= order < 18:
            # these frames see nothing but faulted modules
            obs += [_obs(*_at(i * MODULE_PITCH_M, 40.0),
                         CONTROL_C + FAULT_EXCESS_K, order)
                    for i in range(MODULES_PER_FRAME)]
        else:
            obs += [_obs(*_at(i * MODULE_PITCH_M, 6.0), CONTROL_C, order)
                    for i in range(20)]

    found, _ = find_uniform_anomalies(obs, _medians(30))
    assert found, (
        "a fault that fills its own frames cancelled against itself -- the "
        "baseline is being taken from the same frame"
    )


def test_min_modules_boundary_is_enforced():
    below, _ = find_uniform_anomalies(
        _healthy() + _string(DEFAULT_MIN_MODULES - 1), _medians(40))
    at, _ = find_uniform_anomalies(
        _healthy() + _string(DEFAULT_MIN_MODULES), _medians(40))
    assert below == []
    assert len(at) == 1


def _repeat_views(n_modules, n_frames, *, north=40.0):
    """`n_modules` real modules, each seen in `n_frames` frames."""
    out = []
    for f in range(n_frames):
        for i in range(n_modules):
            lat, lon = _at(i * MODULE_PITCH_M, north)
            out.append(_obs(lat, lon, CONTROL_C + FAULT_EXCESS_K, 100 + f))
    return out


def test_the_gate_counts_MODULES_not_sightings():
    """The gate said "8 modules" and meant "8 observations".

    Overflying 3 modules 5 times produced 15 members and sailed through a gate
    labelled ">=8 modules". On block 072 that admitted 27 of 84 findings (32%)
    with fewer than 8 real modules -- two of them with only 3.
    """
    obs = _healthy() + _repeat_views(3, 5)
    found, summary = find_uniform_anomalies(obs, _medians(140))

    assert summary.n_flagged == 15, "precondition: 15 observations were flagged"
    assert found == [], (
        "3 modules seen 5 times each was reported as a string-scale event"
    )


def test_a_genuine_run_still_passes_when_every_module_repeats():
    """The other direction, so the fix is not just 'report less'. Repeat views
    must not COST a real outage its place either."""
    found, _ = find_uniform_anomalies(
        _healthy() + _repeat_views(DEFAULT_MIN_MODULES, 5), _medians(140))
    assert len(found) == 1
    assert found[0].n_distinct_modules == DEFAULT_MIN_MODULES
    assert found[0].n_modules == DEFAULT_MIN_MODULES * 5


def test_confidence_does_not_rise_with_overflight_count():
    """Confidence must describe the HARDWARE, not the mission plan.

    Run length fed on `n_modules`, an observation count, so flying the same block
    a second time raised the platform's stated confidence without a single new
    observation of the panels. On block 072 a finding covering 9 real modules,
    seen 34 times, scored 0.890 -- near the 0.95 cap, level with a genuine
    27-module run.
    """
    from ml.inference.solar.thermal.uniform_anomaly import _confidence

    def _mk(mods):
        return UniformAnomaly(modules=mods, mean_excess_k=FAULT_EXCESS_K)

    one_pass = _mk(_repeat_views(9, 1))
    five_passes = _mk(_repeat_views(9, 5))

    assert five_passes.n_modules == 5 * one_pass.n_modules, "precondition"
    assert _confidence(five_passes) == _confidence(one_pass)


def test_confidence_still_rises_with_a_genuinely_longer_run():
    """The other direction: the length term must still do its job, or the fix is
    just 'make every number smaller'."""
    from ml.inference.solar.thermal.uniform_anomaly import _confidence

    def _mk(mods):
        return UniformAnomaly(modules=mods, mean_excess_k=FAULT_EXCESS_K)

    short = _mk(_repeat_views(DEFAULT_MIN_MODULES, 4))       # 8 modules, 32 obs
    long_ = _mk(_repeat_views(DEFAULT_MIN_MODULES * 3, 1))   # 24 modules, 24 obs
    assert long_.n_modules < short.n_modules, (
        "precondition: the LONGER run has FEWER observations, so a count-based "
        "score would rank it lower"
    )
    assert _confidence(long_) > _confidence(short)


def test_summary_reports_the_quantity_the_gate_actually_uses():
    """A summary showing only observations cannot explain why a cluster was
    dropped -- the reader would compare 15 against a threshold of 8 and see a
    contradiction."""
    _, summary = find_uniform_anomalies(
        _healthy() + _repeat_views(3, 5), _medians(140))
    assert summary.largest_cluster == 15          # observations, as before
    assert summary.largest_cluster_modules == 3   # what the gate compared
    assert summary.to_dict()["largest_cluster_modules"] == 3


def test_findings_are_ordered_by_real_size_not_by_overflight_count():
    """A small run that happened to be overflown often must not outrank a
    genuinely larger outage in the punch list."""
    obs = (_healthy()
           + _repeat_views(9, 6, north=40.0)      # 9 modules, 54 observations
           + _repeat_views(20, 1, north=90.0))    # 20 modules, 20 observations
    found, _ = find_uniform_anomalies(obs, _medians(140))

    assert len(found) == 2
    assert found[0].n_distinct_modules == 20, "the bigger OUTAGE must lead"
    assert found[0].n_modules < found[1].n_modules, (
        "precondition: the leader has FEWER observations, so ordering by "
        "n_modules would have put it second"
    )


# --------------------------------------------------------------------------- #
# The threshold must not be the IEC single-cell floor                          #
# --------------------------------------------------------------------------- #


def test_threshold_is_well_below_the_iec_single_cell_floor():
    """A category error would silently disable this whole detector.

    SINGLE_CELL_DELTA_T_MIN_C (10 C) is IEC's criterion for a SINGLE-CELL
    hotspot. Every fault measured on block 072 sat at +5.3 to +8.7 K at module
    level — all below it. Inheriting that floor here would reject every one and
    return the platform to exactly the blind spot this module was written to fix.
    """
    from ml.inference.solar.thermal.config import (
        HOTSPOT_DELTA_T_MIN_C, SINGLE_CELL_DELTA_T_MIN_C,
    )

    # 10 C: the single-cell criterion. Every block-072 fault was below it.
    assert SINGLE_CELL_DELTA_T_MIN_C == 10.0
    assert DEFAULT_EXCESS_K < SINGLE_CELL_DELTA_T_MIN_C
    # ...and above the generic 2 C signal-noise floor, so this detector is not
    # merely re-reporting thermal texture.
    assert DEFAULT_EXCESS_K > HOTSPOT_DELTA_T_MIN_C
    assert DEFAULT_EXCESS_K <= 5.3, (
        "must sit below the weakest measured real fault (+5.31 K on block 072)"
    )


def test_measured_block072_fault_levels_are_all_detected():
    """Regression against the real numbers: every marked fault must be found."""
    for excess in (5.31, 5.38, 5.39, 8.74):        # regions 2, 1, 3, 4
        found, _ = find_uniform_anomalies(
            _healthy() + _string(26, excess=excess), _medians(40))
        assert found, f"missed a real fault at +{excess} K"
        assert found[0].mean_excess_k == pytest.approx(excess, abs=0.2)


# --------------------------------------------------------------------------- #
# Housekeeping                                                                 #
# --------------------------------------------------------------------------- #


def test_inputs_are_not_mutated():
    obs = _healthy() + _string(26)
    before = [(o.lat, o.lon, o.median_temp_c) for o in obs]
    find_uniform_anomalies(obs, _medians(40))
    assert [(o.lat, o.lon, o.median_temp_c) for o in obs] == before


def test_ordering_of_input_does_not_change_the_result():
    obs = _healthy() + _string(26, north=0.0) + _string(20, north=40.0, order=20)
    a, _ = find_uniform_anomalies(obs, _medians(60))
    b, _ = find_uniform_anomalies(list(reversed(obs)), _medians(60))
    assert [x.n_modules for x in a] == [x.n_modules for x in b]


def test_empty_input_is_not_an_error():
    found, summary = find_uniform_anomalies([], [])
    assert found == []
    assert summary.n_observations == 0


def test_summary_records_the_parameters_used():
    _, summary = find_uniform_anomalies(_healthy() + _string(26), _medians(40),
                                        excess_k=3.5, link_m=2.5, min_modules=6)
    d = summary.to_dict()
    assert d["params"] == {"excess_k": 3.5, "link_m": 2.5, "min_modules": 6}
    assert d["n_reported"] == 1


def test_extent_matches_a_real_string_length():
    """A ~30-module string at 1.13 m pitch is ~34 m — the two marked strings on
    block 072 measured 34 m and 39 m, which is how the ray-cast geometry was
    independently corroborated. Those are PARTIAL string outages, so a full
    string on that site is longer still."""
    found, _ = find_uniform_anomalies(_healthy() + _string(30), _medians(40))
    assert found
    assert 30.0 <= found[0].extent_m <= 36.0
