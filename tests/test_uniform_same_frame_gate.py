"""The uniform head must not report a per-frame radiometric offset as a fault.

🔴 Measured on block 072, 2026-08-31, over 11 operator-adjudicated findings:

    corr(rolling excess_k, frame module median) = +0.907   R2 = 0.823
    corr(rolling excess_k, same-frame contrast) = -0.023

82% of the emitted number was WHICH FRAME YOU WERE IN. The mechanism is a
microbolometer NUC step: between two frames 0.7 s apart, p25/p50/p75/p90 ALL
fell by 10.7 K, with altitude, gimbal, zoom and LRF constant. A scene change
moves a distribution's SHAPE; only an instrument event moves all of it rigidly.

The "70-module outage" that resulted ran 6 -> 17 -> 32 -> 42 -> 52 -> 70 -> 68
-> 2 -> 2 across seven seconds. A 26 m outage cannot exist for seven seconds.
"""

from __future__ import annotations

import pytest

from ml.inference.solar.thermal.uniform_anomaly import (
    DEFAULT_SAME_FRAME_EXCESS_K,
    ModuleObservation,
    find_uniform_anomalies,
    same_frame_excess_k,
)


def _obs(frame, k, temp):
    return ModuleObservation(lat=31.9 + k * 0.00001, lon=-102.1,
                             median_temp_c=temp, frame_order=frame,
                             module_id="f%d:r1m%d" % (frame, k))


def _run(obs, n_frames=20, frame_medians=None, **kw):
    return find_uniform_anomalies(
        obs, frame_medians if frame_medians is not None else [60.0] * n_frames,
        **kw)


def _frame_wide_offset(lift=10.0, hot_frames=range(5, 8), n_mod=12):
    """EVERY module in some frames lifted — the block-072 failure exactly."""
    return [_obs(f, k, 60.0 + (lift if f in hot_frames else 0.0))
            for f in range(20) for k in range(n_mod)]


def _real_outage(lift=5.0, n_hot=10, n_mod=30, hot_frames=range(5, 10)):
    """A run of adjacent modules hot while their neighbours in frame are not."""
    return [_obs(f, k, 60.0 + (lift if (k < n_hot and f in hot_frames) else 0.0))
            for f in range(20) for k in range(n_mod)]


# --------------------------------------------------------------------------- #
# the gate
# --------------------------------------------------------------------------- #

def test_an_offset_that_fills_the_frame_FALLS_THROUGH_but_is_counted():
    """⛔ THE BLIND SPOT, made visible rather than silent.

    When a candidate covers every segmented module in its frames there is no
    reference, so this gate has no opinion and the rolling baseline's verdict
    stands. Owner decision 2026-08-31: that shape is ALSO what a real outage
    larger than the 21x17 m frame footprint looks like, and
    `test_fault_survives_when_it_fills_whole_frames` defends it.

    ⇒ The "70-module outage" is NOT caught by this gate. Separating the two
    needs PERSISTENCE — a real fault holds its extent as the aircraft moves, an
    instrument offset does not (6 -> 17 -> 32 -> 42 -> 52 -> 70 -> 68 -> 2 -> 2
    across seven seconds). Not built.
    """
    # A REAL outage filling whole frames: frames 5-9 contain nothing but the
    # fault, so there is no in-frame reference. The lift is kept under
    # DEFAULT_FRAME_STEP_K so the step guard does not fire -- this test is about
    # the same-frame gate's fall-through, not about discontinuities.
    obs = [_obs(f, k, 60.0) for f in list(range(5)) + list(range(10, 20))
           for k in range(30)]
    obs += [_obs(f, 100 + k, 64.5) for f in range(5, 10) for k in range(12)]
    anomalies, summary = _run(obs)
    assert anomalies, "a frame-filling outage must fall through, not vanish"
    assert summary.n_no_same_frame_reference >= 1, (
        "the blind spot must be COUNTED so it is visible in the summary")
    assert anomalies[0].same_frame_excess_k is None


def test_an_offset_WITH_healthy_modules_in_frame_IS_rejected():
    """The block-072 shape, and what the gate actually buys.

    A radiometric offset lifts every module, but only the warmer ones cross the
    threshold and cluster — the rest stay unflagged and ARE the reference. All
    11 findings adjudicated on 2026-08-01 had a reference like this and measured
    +0.3 to +2.8 K against it.
    """
    # A contiguous run sits 2.5 K above its neighbours -- real, but well under
    # the 3.9 K an open circuit produces. A +3 K frame offset then pushes only
    # that run over the rolling threshold, while the cooler modules stay
    # unflagged and BECOME the reference.
    obs = [_obs(f, k, (60.5 if k < 12 else 58.0) + (3.0 if 5 <= f <= 9 else 0.0))
           for f in range(20) for k in range(30)]
    anomalies, summary = _run(obs, excess_k=4.0)
    assert summary.n_flagged > 0, "the rolling baseline must still flag them"
    assert anomalies == [], "an offset with an in-frame reference must be rejected"
    assert summary.n_below_same_frame >= 1


def test_a_run_genuinely_above_its_neighbours_survives_the_same_fixture():
    """The counter-test: same shape, 3.5 K of real contrast instead of 2.5 K.

    Without this the test above could pass because the gate rejects everything.
    """
    obs = [_obs(f, k, (61.5 if k < 12 else 58.0) + (3.0 if 5 <= f <= 9 else 0.0))
           for f in range(20) for k in range(30)]
    anomalies, _ = _run(obs, excess_k=4.0)
    assert len(anomalies) == 1
    assert anomalies[0].same_frame_excess_k == pytest.approx(3.5, abs=0.01)


def test_a_REAL_outage_still_passes():
    """The gate must not buy its precision by rejecting everything."""
    anomalies, summary = _run(_real_outage())
    assert len(anomalies) == 1
    assert anomalies[0].same_frame_excess_k == pytest.approx(5.0, abs=0.01)
    assert summary.n_below_same_frame == 0
    assert summary.n_no_same_frame_reference == 0


def test_a_candidate_below_the_threshold_is_rejected_and_COUNTED():
    """+1 K against its own neighbours is the block-072 signature: the two
    findings an inspector called 'real' measured +0.6 K and +1.1 K."""
    anomalies, summary = _run(_real_outage(lift=1.0), excess_k=0.5)
    assert anomalies == []
    assert summary.n_below_same_frame >= 1


def test_the_gate_does_not_replace_the_rolling_baseline():
    """Both must hold. The rolling baseline still stops a fault setting its own
    reference; the new gate stops the FRAME setting it."""
    # Same-frame contrast is large, but the rolling excess is below threshold.
    anomalies, _ = _run(_real_outage(lift=5.0), excess_k=99.0)
    assert anomalies == []


def test_min_modules_still_applies():
    anomalies, _ = _run(_real_outage(n_hot=3))
    assert anomalies == []


# --------------------------------------------------------------------------- #
# same_frame_excess_k
# --------------------------------------------------------------------------- #

def test_a_candidate_is_excluded_from_its_OWN_reference():
    """Leave-one-cluster-out. Without the exclusion a real outage lifts the
    median it is measured against and hides itself."""
    members = [_obs(0, k, 70.0) for k in range(5)]
    others = [_obs(0, 10 + k, 60.0) for k in range(5)]
    by_frame = {0: [(id(m), m.median_temp_c) for m in members + others]}
    assert same_frame_excess_k(members, by_frame) == pytest.approx(10.0)


def test_NO_reference_returns_None_not_zero():
    """🔴 None means REFUSE. Zero would read as 'measured, and it is flat',
    which is the failure path emitting the value that means fine."""
    members = [_obs(0, k, 70.0) for k in range(5)]
    by_frame = {0: [(id(m), m.median_temp_c) for m in members]}
    assert same_frame_excess_k(members, by_frame) is None


def test_a_member_whose_frame_has_no_others_is_skipped_not_counted_as_zero():
    """One member with a reference is enough; members without one must not
    dilute the answer toward zero."""
    m0 = _obs(0, 0, 70.0)
    m1 = _obs(1, 0, 70.0)
    by_frame = {0: [(id(m0), 70.0), (id(object()), 60.0)],
                1: [(id(m1), 70.0)]}
    assert same_frame_excess_k([m0, m1], by_frame) == pytest.approx(10.0)


def test_the_default_threshold_sits_below_the_physical_floor():
    """dT = eta*G/U gives 3.9 K for an open circuit at block 072's recorded
    conditions. The gate is a false-positive filter, deliberately looser than
    the physics — it must never exceed it."""
    assert DEFAULT_SAME_FRAME_EXCESS_K < 3.9


def test_the_summary_reports_both_rejection_reasons_separately():
    """'Below the threshold' and 'no reference at all' are different findings
    and must not collapse into one number."""
    _, s = _run(_frame_wide_offset())
    d = s.to_dict()
    assert "n_below_same_frame" in d
    assert "n_no_same_frame_reference" in d


def test_a_LARGE_outage_does_not_hide_itself_in_its_own_reference():
    """🔴 The case the leave-one-out exclusion actually protects.

    An LBD is ~970 modules; a big outage can be the MAJORITY of a frame. Without
    excluding the candidate, its own members dominate the median it is measured
    against, the contrast collapses toward zero, and the gate rejects a real
    fault. This is the exact failure the rolling baseline was built to avoid,
    and the same-frame reference would have reintroduced it.
    """
    obs = [_obs(f, k, 60.0 + (5.0 if (k < 18 and 5 <= f <= 9) else 0.0))
           for f in range(20) for k in range(30)]
    anomalies, summary = _run(obs)
    assert len(anomalies) == 1, "a majority-of-frame outage must still report"
    assert anomalies[0].same_frame_excess_k == pytest.approx(5.0, abs=0.01)


def test_TWO_outages_in_one_frame_do_not_cancel_each_other():
    """🔴 The reference must exclude EVERY flagged module, not just this
    candidate's own.

    Two separate outages visible in the same frame otherwise become each other's
    reference and both collapse to zero contrast. Found by
    `test_findings_are_ordered_by_real_size_not_by_overflight_count`, whose
    fixture puts a 9-module and a 20-module run in frame 100 — it returned 0
    findings instead of 2.
    """
    # Healthy modules live in OTHER frames, so frames 5-9 contain nothing but
    # the two runs -- exactly the shape of the fixture that caught this.
    obs = [_obs(f, k, 60.0) for f in list(range(5)) + list(range(10, 20))
           for k in range(40)]
    for f in range(5, 10):
        obs += [_obs(f, 100 + k, 65.0) for k in range(10)]
        obs += [_obs(f, 200 + k, 65.0) for k in range(10)]
    anomalies, _ = _run(obs)
    assert len(anomalies) == 2, "two outages in one frame cancelled each other"


# --------------------------------------------------------------------------- #
# the frame-step guard
# --------------------------------------------------------------------------- #

from ml.inference.solar.thermal.uniform_anomaly import (  # noqa: E402
    DEFAULT_FRAME_STEP_K, frame_step_indices, rolling_baseline,
)

#: The measured block-072 NUC step: p25/p50/p75/p90 all fell ~10.7 K in 0.7 s.
_NUC = [60.0] * 10 + [49.3] * 10


def test_a_NUC_step_is_detected():
    assert frame_step_indices(_NUC) == [10]


def test_the_baseline_does_NOT_smooth_across_a_step():
    """🔴 The failure, exactly. Smoothed, the baseline lands BETWEEN the two
    levels and every module on the hot side reads phantom excess."""
    b = rolling_baseline(_NUC, window=40, segment_at=frame_step_indices(_NUC))
    assert b[:10] == [60.0] * 10
    assert b[10:] == [49.3] * 10


def test_WITHOUT_the_guard_the_baseline_lands_between_the_levels():
    """The counter-test that proves the guard is what changes it — and shows
    the size of the phantom: 60.0 - 54.65 = +5.35 K, squarely inside the
    4.4-8.9 K band the block-072 findings occupied."""
    b = rolling_baseline(_NUC, window=40, segment_at=None)
    assert b[0] == pytest.approx(54.65, abs=0.1)
    assert 60.0 - b[0] > 5.0


def test_smooth_sun_drift_is_NOT_split():
    """Sun drift is ~0.05 K/frame. Splitting on it would collapse the baseline
    to each frame's own median — the masking trap the rolling window exists to
    avoid."""
    drift = [50.0 + 0.05 * i for i in range(100)]
    assert frame_step_indices(drift) == []


def test_a_step_no_longer_manufactures_findings_end_to_end():
    """The whole point, through `find_uniform_anomalies`."""
    # A NUC step moves EVERY pixel, so it shows in the whole-frame median too.
    obs = [_obs(f, k, 60.0 if f < 10 else 49.3)
           for f in range(20) for k in range(30)]
    anomalies, summary = _run(obs, frame_medians=_NUC)
    assert summary.n_frame_steps == 1
    assert anomalies == [], "a NUC step must not produce an outage"


def test_the_same_run_DOES_report_without_the_guard():
    """Counter-test: the guard is load-bearing, not decorative."""
    obs = [_obs(f, k, 60.0 if f < 10 else 49.3)
           for f in range(20) for k in range(30)]
    anomalies, summary = _run(obs, frame_medians=_NUC, frame_step_k=None)
    assert summary.n_frame_steps == 0
    assert summary.n_flagged > 0, "without the guard the step flags modules"


def test_zero_steps_is_a_measurement_not_an_absence():
    """`n_frame_steps` is always computed, so 0 means 'looked, found none'."""
    obs = [_obs(f, k, 60.0) for f in range(20) for k in range(30)]
    _, summary = _run(obs)
    assert summary.n_frame_steps == 0
    assert "n_frame_steps" in summary.to_dict()


def test_the_threshold_sits_between_drift_and_the_measured_step():
    assert 0.05 * 40 < DEFAULT_FRAME_STEP_K < 10.6


def test_a_fault_does_NOT_trip_the_step_guard_even_filling_the_frame():
    """🔴 The trap my first cut fell into. Segmenting on the MODULE median makes
    a frame-filling fault its own reference — the exact masking bug the rolling
    baseline exists to prevent, and nine existing tests caught it.

    Measured on a real block-072 frame: panels are 33.7% of the pixels, so a
    fault lifting EVERY panel by 5.4 K moves the WHOLE-FRAME median by +1.17 K.
    The measured NUC step moved it 10.7 K. That 9x separation is why the guard
    reads the frame median and never the module median.
    """
    fault_lift = 5.4
    frame_meds = [60.0 + (fault_lift * 0.337 if 5 <= f <= 9 else 0.0)
                  for f in range(20)]
    assert frame_step_indices(frame_meds) == [], (
        "a fault must not look like an instrument step")

    obs = [_obs(f, k, 60.0) for f in list(range(5)) + list(range(10, 20))
           for k in range(30)]
    obs += [_obs(f, 100 + k, 60.0 + fault_lift)
            for f in range(5, 10) for k in range(12)]
    anomalies, summary = _run(obs, frame_medians=frame_meds)
    assert summary.n_frame_steps == 0
    assert anomalies, "the fault cancelled — the guard split on it"
