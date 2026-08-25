"""Tests for tnv.probe_pairing — the desk half of the extractor -prod criterion.

The criterion lives in thermography/extract/solar/rjpeg.py; these tests encode
clause 2 (agreement with the SAWTOOTH MEAN over whole cycles) and clause 2b (the
probe's coupling must be established, not assumed), plus the refusals that stop
a pairing being scored on inputs that cannot answer the question.
"""

from __future__ import annotations

import pytest

from tnv.ground_truth import GroundTruthReading
from tnv.probe_pairing import (
    FAIL,
    INCONCLUSIVE,
    MIN_COUPLING_CORRELATION,
    PASS,
    REFUSED,
    FrameSample,
    ProbeSample,
    MIN_COUPLING_CYCLES,
    _pearson,
    coupling_correlation,
    cycle_means,
    evaluate_pairing,
    find_nuc_events,
    whole_cycle_mean,
)


def _front_glass(temp_c: float = 55.0) -> GroundTruthReading:
    return GroundTruthReading(
        temp_c=temp_c,
        target="marked module",
        time_local="13:45",
        instrument="Fluke 1587FC",
        method="contact",
        surface="front_glass",
    )


#: 10 alternating levels -> 9 NUC events -> 8 whole cycles, the minimum
#: `MIN_COUPLING_CYCLES` accepts. Written out rather than generated so the
#: arithmetic (levels - 2 = cycles) is visible at the call sites.
_COUPLING_LEVELS = [50.0, 60.0] * 5


def _sawtooth(levels, per_cycle=5, t0=0.0, dt=8.0):
    """Frames stepping between levels — a stand-in for the NUC sawtooth."""
    out = []
    t = t0
    for lv in levels:
        for _ in range(per_cycle):
            out.append(FrameSample(t, lv))
            t += dt
    return out


# --------------------------------------------------------------------------- #
# whole-cycle averaging — the heart of clause 2
# --------------------------------------------------------------------------- #

def test_partial_cycles_at_each_end_are_discarded():
    """🔑 The reason clause 2 was rewritten. A hover starting and ending
    mid-ramp contributes two fragments biased toward wherever the sawtooth
    happened to be; averaging them in restores the single-frame luck the clause
    exists to remove."""
    frames = (
        [FrameSample(-40.0 + 8 * i, 60.0) for i in range(4)]   # partial head
        + _sawtooth([50.0, 60.0, 50.0, 60.0])                  # 4 whole cycles
        + [FrameSample(1000.0, 50.0)]                          # partial tail
    )
    mean, events, cycles = whole_cycle_mean(frames)
    naive = sum(f.temp_c for f in frames) / len(frames)

    assert mean == pytest.approx(55.0)     # whole cycles only
    assert naive != pytest.approx(55.0)    # the biased answer
    assert cycles == events - 1


def test_fewer_than_two_events_yields_no_mean():
    mean, events, cycles = whole_cycle_mean(_sawtooth([50.0, 60.0]))
    assert events == 1 and cycles == 0
    assert mean is None, "one event bounds no whole cycle, so there is no mean"


def test_a_settled_scene_produces_no_false_events():
    """~0.9 K frame-to-frame spread on a settled scene must not read as NUC."""
    frames = [FrameSample(8.0 * i, 50.0 + (0.9 if i % 2 else 0.0)) for i in range(20)]
    assert find_nuc_events(frames) == []


# --------------------------------------------------------------------------- #
# refusals
# --------------------------------------------------------------------------- #

def test_refuses_the_real_2026_08_12_backsheet_pairing():
    """The real recorded reading. Fluke 1587FC, contact, 679 readings, 0.89 K
    spread — impeccable, and on the BACK, which the camera does not image. It
    read 13.3 K below the front faces in the same seconds, so scoring it would
    be worse than declining.

    ⚠️ Values are INLINED, not read from
    ``sites/permian-block087-2026-08-11/site.toml``. That path is real but
    untracked — ``sites/`` is gitignored (#557) with only named fixtures
    re-admitted — so reading it passes locally and fails in CI, which is how
    this test first went red. Skipping when absent was the wrong fix: it would
    have made the case silently not run on every machine but mine.
    """
    reading = GroundTruthReading(
        temp_c=49.44,
        target="backsheet of a named module, block 087 hover",
        time_local="15:34",
        instrument="Fluke 1587FC",
        method="contact",
        surface="backsheet",
    )
    assert reading.is_independent is True          # the probe was fine
    assert reading.is_camera_comparable is False   # the SURFACE was not

    v = evaluate_pairing(reading, _sawtooth([50.0, 60.0, 50.0]),
                         probe_clock_offset_s=0.0)
    assert v.verdict == REFUSED
    assert v.passed is False
    assert "front glass" in " ".join(v.reasons).lower()


def test_refuses_an_ir_gun_reading():
    r = GroundTruthReading(temp_c=55.0, method="ir_thermometer", surface="front_glass")
    v = evaluate_pairing(r, _sawtooth([50.0, 60.0, 50.0]), probe_clock_offset_s=0.0)
    assert v.verdict == REFUSED


def test_refuses_when_the_clock_offset_is_missing():
    """The R-JPEG has a bare local timestamp, no OffsetTime and no GPS time, so
    the offset is unrecoverable after the fact and must never be assumed."""
    v = evaluate_pairing(_front_glass(), _sawtooth([50.0, 60.0, 50.0]),
                         probe_clock_offset_s=None)
    assert v.verdict == REFUSED
    assert "guessed" in " ".join(v.reasons)


def test_refuses_when_no_reading_was_recorded():
    v = evaluate_pairing(None, _sawtooth([50.0, 60.0, 50.0]), probe_clock_offset_s=0.0)
    assert v.verdict == REFUSED


# --------------------------------------------------------------------------- #
# clause 2b — coupling is established, never assumed
# --------------------------------------------------------------------------- #

def test_agreement_without_a_probe_trace_is_INCONCLUSIVE_not_PASS():
    """🔴 The absent-vs-zero distinction. Numbers that agree while the probe's
    coupling was never tested must not read as a cleared criterion."""
    frames = _sawtooth([50.0, 60.0, 50.0, 60.0])
    v = evaluate_pairing(_front_glass(55.0), frames, probe_clock_offset_s=0.0)
    assert v.delta_k == pytest.approx(0.0, abs=0.01)   # perfect agreement
    assert v.verdict == INCONCLUSIVE                   # and still not a pass
    assert v.correlation_ran is False
    assert "NOT TESTED" in " ".join(v.reasons)


def test_an_uncoupled_probe_is_INCONCLUSIVE_even_inside_the_band():
    frames = _sawtooth(_COUPLING_LEVELS)
    # Probe drifting opposite to the camera — the 2026-08-12 failure shape.
    probe = [ProbeSample(f.t_s, 55.0 - 0.01 * i) for i, f in enumerate(frames)]
    v = evaluate_pairing(_front_glass(), frames, probe_clock_offset_s=0.0,
                         probe_trace=probe)
    assert v.coupling_correlation is not None
    assert v.coupling_correlation < MIN_COUPLING_CORRELATION
    assert v.verdict == INCONCLUSIVE


def test_a_flat_probe_correlates_to_None_not_to_one():
    """A flat trace is a probe that has stopped responding."""
    frames = _sawtooth([50.0, 60.0, 50.0])
    flat = [ProbeSample(f.t_s, 55.0) for f in frames]
    assert coupling_correlation(frames, flat, probe_clock_offset_s=0.0) is None


def test_a_coupled_probe_that_agrees_PASSES():
    frames = _sawtooth(_COUPLING_LEVELS)
    probe = [ProbeSample(f.t_s, f.temp_c) for f in frames]   # tracks the camera
    v = evaluate_pairing(_front_glass(), frames, probe_clock_offset_s=0.0,
                         probe_trace=probe)
    assert v.coupling_correlation == pytest.approx(1.0)
    assert v.verdict == PASS
    assert v.passed is True
    assert v.reasons == []


def test_the_clock_offset_actually_shifts_the_pairing():
    """An offset that mis-aligns the traces must change the correlation —
    otherwise the argument is decorative and a wrong offset would pass."""
    frames = _sawtooth(_COUPLING_LEVELS, per_cycle=5, dt=8.0)
    probe = [ProbeSample(f.t_s, f.temp_c) for f in frames]
    aligned = coupling_correlation(frames, probe, probe_clock_offset_s=0.0)
    skewed = coupling_correlation(frames, probe, probe_clock_offset_s=40.0)
    assert aligned == pytest.approx(1.0)
    assert skewed is not None and skewed < aligned


# --------------------------------------------------------------------------- #
# the band
# --------------------------------------------------------------------------- #

def test_disagreement_outside_the_band_FAILS():
    frames = _sawtooth([50.0, 60.0, 50.0, 60.0])          # cycle mean 55.0
    probe = [ProbeSample(f.t_s, f.temp_c - 20.0) for f in frames]
    v = evaluate_pairing(_front_glass(), frames, probe_clock_offset_s=0.0,
                         probe_trace=probe)
    assert v.verdict == FAIL
    assert v.delta_k == pytest.approx(20.0)


def test_the_band_comes_from_the_extractor_not_a_local_copy():
    from thermography.extract.solar.quality import ABSOLUTE_TEMPERATURE_UNCERTAINTY_K

    frames = _sawtooth([50.0, 60.0, 50.0, 60.0])
    probe = [ProbeSample(f.t_s, f.temp_c) for f in frames]
    v = evaluate_pairing(_front_glass(), frames, probe_clock_offset_s=0.0,
                         probe_trace=probe)
    assert v.band_k == pytest.approx(ABSOLUTE_TEMPERATURE_UNCERTAINTY_K)


def test_a_single_frame_cannot_pass_on_luck():
    """Block 087's best frame agreed to +0.23 K and that was luck: the step is
    bigger than the band, so no single frame is evidence either way."""
    one = [FrameSample(0.0, 55.0)]
    v = evaluate_pairing(_front_glass(55.0), one, probe_clock_offset_s=0.0,
                         probe_trace=[ProbeSample(0.0, 55.0)])
    assert v.verdict != PASS
    assert v.nuc_events == 0


def test_exactly_two_events_is_enough_to_yield_a_mean():
    """Pins the lower edge: two events bound one whole cycle, which is the
    minimum clause 2 accepts. Raising the requirement would break this."""
    mean, events, cycles = whole_cycle_mean(_sawtooth([50.0, 60.0, 50.0]))
    assert events == 2 and cycles == 1
    assert mean == pytest.approx(60.0)   # the one whole cycle between the events


def test_the_reason_names_the_two_event_requirement():
    """🔴 Without this the MIN_NUC_EVENTS constant is decorative: a single event
    already yields an empty window and so returns no mean regardless of the
    threshold, meaning the constant's only observable effect is what the
    operator is TOLD to do differently next time. That is worth pinning — the
    checklist's whole purpose is telling them before the trip, not after."""
    v = evaluate_pairing(
        _front_glass(), _sawtooth([50.0, 60.0]), probe_clock_offset_s=0.0
    )
    assert v.verdict == INCONCLUSIVE
    assert "needs 2" in " ".join(v.reasons), " ".join(v.reasons)


# --------------------------------------------------------------------------- #
# Coupling is correlated over CYCLE MEANS, not raw traces (2026-08-25)
#
# The first real pairing exposed the flaw: the camera's raw trace spanned 14.47 K
# and the probe's 1.61 K, because almost all the camera's variance is its own NUC
# sawtooth. Correlating raw traces measures the ARTIFACT and reports near-zero
# however well the probe is coupled — +0.073 raw vs +0.430 on cycle means.
# --------------------------------------------------------------------------- #

def _tracking_probe(frames, lag=0.0):
    return [ProbeSample(f.t_s + lag, f.temp_c) for f in frames]


def test_cycle_means_pairs_each_cycle_with_its_own_probe_window():
    frames = _sawtooth(_COUPLING_LEVELS)
    pairs = cycle_means(frames, _tracking_probe(frames), probe_clock_offset_s=0.0)
    assert len(pairs) == len(_COUPLING_LEVELS) - 2      # N levels -> N-2 cycles
    for cam, probe in pairs:
        assert cam == pytest.approx(probe)             # same window, same data


def test_a_cycle_with_no_probe_coverage_is_dropped_not_interpolated():
    """Inventing a probe value to fill a gap is the fabrication this module
    exists to avoid."""
    frames = _sawtooth(_COUPLING_LEVELS)
    # Probe covering only the first half of the hover.
    half = frames[len(frames) // 2].t_s
    probe = [ProbeSample(f.t_s, f.temp_c) for f in frames if f.t_s <= half]
    pairs = cycle_means(frames, probe, probe_clock_offset_s=0.0)
    assert 0 < len(pairs) < len(_COUPLING_LEVELS) - 2


def test_the_sawtooth_no_longer_swamps_the_correlation():
    """🔴 The regression this rewrite exists for. A probe tracking the UNDERLYING
    trend while the camera also carries a large sawtooth must still correlate —
    on the raw traces it did not."""
    # A real NUC cycle is a JUMP followed by a decay back, so a whole cycle's
    # mean sits near the true value. (An earlier version of this test held each
    # cycle flat at an alternating level — then the "cycle mean" IS the sawtooth
    # and averaging removes nothing. The fixture has to model the decay.)
    frames, probe = [], []
    t = 0.0
    PER = 6
    for c in range(10):
        base = 50.0 + 0.15 * c                    # the real surface, rising slowly
        for k in range(PER):
            frames.append(FrameSample(t, base + 10.0 * (1 - k / PER)))  # decay
            probe.append(ProbeSample(t, base))                          # tracks base
            t += 8.0
    # sanity: the raw traces are dominated by the sawtooth, as in real data
    cam_span = max(f.temp_c for f in frames) - min(f.temp_c for f in frames)
    probe_span = max(p.temp_c for p in probe) - min(p.temp_c for p in probe)
    assert cam_span > 5 * probe_span

    r = coupling_correlation(frames, probe, probe_clock_offset_s=0.0)
    assert r is not None and r > MIN_COUPLING_CORRELATION, (
        f"cycle-mean correlation {r} — the sawtooth is still swamping it"
    )


def test_too_few_cycles_returns_None_rather_than_a_number():
    """5 cycles gave r = +0.430 on the real flight — neither passing nor
    meaningful. A number that looks like evidence and is not is worse than
    silence."""
    frames = _sawtooth([50.0, 60.0, 50.0, 60.0])       # 2 whole cycles
    assert coupling_correlation(frames, _tracking_probe(frames),
                                probe_clock_offset_s=0.0) is None


def test_too_few_cycles_reads_as_NOT_TESTED_not_as_a_failed_test():
    """🔴 The absent-vs-zero distinction, in the field that decides whether a
    probe is trusted."""
    frames = _sawtooth([50.0, 60.0, 50.0, 60.0])
    v = evaluate_pairing(_front_glass(), frames, probe_clock_offset_s=0.0,
                         probe_trace=_tracking_probe(frames))
    joined = " ".join(v.reasons)
    assert "COUPLING WAS NOT TESTED" in joined
    assert "is below" not in joined, "reads as a failed correlation, not an untested one"
    assert v.coupling_cycles == 2
    assert v.verdict == INCONCLUSIVE


def test_the_verdict_reports_the_sample_size():
    frames = _sawtooth(_COUPLING_LEVELS)
    v = evaluate_pairing(_front_glass(), frames, probe_clock_offset_s=0.0,
                         probe_trace=_tracking_probe(frames))
    assert v.coupling_cycles == len(_COUPLING_LEVELS) - 2


def test_five_cycles_is_suppressed_even_though_pearson_could_compute_it():
    """🔴 The real 2026-08-25 case, and the one that distinguishes the cycle
    guard from `_pearson`'s own n<3 floor.

    A 2-cycle fixture returns None either way — `_pearson` refuses n<3 — so it
    cannot show the MIN_COUPLING_CYCLES guard is doing anything. Five cycles is
    computable (that flight got r = +0.430) and must still be withheld, because
    a coefficient over five points is not evidence about a probe.
    """
    levels = [50.0, 60.0] * 3 + [50.0]          # 7 levels -> 6 events -> 5 cycles
    frames = _sawtooth(levels)
    probe = _tracking_probe(frames)

    pairs = cycle_means(frames, probe, probe_clock_offset_s=0.0)
    assert len(pairs) == 5, "fixture must land between pearson's floor and the guard"
    assert _pearson([c for c, _ in pairs], [p for _, p in pairs]) is not None, (
        "pearson can compute this — so only the cycle guard can suppress it"
    )
    assert coupling_correlation(frames, probe, probe_clock_offset_s=0.0) is None
