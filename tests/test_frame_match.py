"""Frame-to-frame module association (PR-3 of the frame-to-frame matching arc).

The thing being tested is a COUNT, and both directions of error are bad in
different ways:

  under-merge -> a module counted 5 times -> inflated anomaly_count, inflated
                 high_severity_count, inflated $-loss. This is today's bug
                 (block 85: 0 of 4,127 merged).
  over-merge  -> distinct modules collapsed -> a real defect silently vanishes
                 from the punch list. Worse, because it is invisible.

So the tests are built around geometry with REAL numbers: module pitch 1.13 m,
relative pose error p90 0.46 m at Δ=1, frames ~0.7 s apart.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import pytest
from shapely.geometry import Point

from ml.inference.solar.thermal.frame_match import (
    DEFAULT_MAX_DISTANCE_M,
    ModuleTrack,
    DEFAULT_MAX_TIME_GAP_S,
    SUSPICIOUS_TRACK_DIAMETER_M,
    match_across_frames,
    stamp_track_ids,
)
from ml.inference.solar.thermal.record import SolarDetection

M_PER_DEG = 111_320.0
LAT0, LON0 = 31.9, -102.3
T0 = datetime(2026, 7, 29, 14, 0, 0, tzinfo=timezone.utc)

MODULE_PITCH_M = 1.13
FRAME_INTERVAL_S = 0.7


def _at(east_m=0.0, north_m=0.0):
    """A WGS84 point offset from the site origin by metres."""
    lat = LAT0 + north_m / M_PER_DEG
    lon = LON0 + east_m / (M_PER_DEG * math.cos(math.radians(LAT0)))
    return Point(lon, lat)


def _det(
    *,
    frame="f0",
    t_s=0.0,
    east_m=0.0,
    north_m=0.0,
    head="hotspot",
    dt=12.0,
    conf=0.4,
    module=None,
):
    return SolarDetection(
        tenant_id="t1",
        mission_id="m1",
        site_id="s1",
        source_type="rjpeg_frame",
        geometry=_at(east_m, north_m),
        delta_t_c=dt,
        confidence=conf,
        pattern_hint="single_cell",
        model_version="hotspot_unet-0.4.0-candidate",
        head_key=head,
        extraction_provenance={},
        frame_id=frame,
        frame_timestamp_utc=T0 + timedelta(seconds=t_s),
        module_id=module if module is not None else f"{frame}:r0m0",
    )


def _module_observed_in(n_frames, *, east_m=0.0, jitter_m=0.0, start=0):
    """One module seen across `n_frames` consecutive frames, with pose jitter."""
    out = []
    for k in range(n_frames):
        i = start + k
        # Alternating jitter, so the worst pairwise separation is 2*jitter_m —
        # the realistic shape of relative pose error, not a monotonic drift.
        offset = jitter_m if k % 2 else -jitter_m
        out.append(_det(
            frame=f"f{i}",
            t_s=i * FRAME_INTERVAL_S,
            east_m=east_m + offset,
            module=f"f{i}:r0m{int(east_m / MODULE_PITCH_M)}",
        ))
    return out


# --------------------------------------------------------------------------- #
# The core behaviour                                                           #
# --------------------------------------------------------------------------- #


def test_one_module_across_six_frames_becomes_one_track():
    """THE point of the arc. Six observations of one module = one module."""
    dets = _module_observed_in(6, jitter_m=0.20)
    tracks, summary = match_across_frames(dets)
    assert len(tracks) == 1, [t.n_observations for t in tracks]
    assert tracks[0].n_observations == 6
    assert summary.n_tracks == 1
    assert summary.n_suspicious_tracks == 0


def test_neighbouring_modules_stay_separate():
    """The other failure direction. Two adjacent modules, each seen 5 times, at
    the real 1.13 m pitch — must stay 2 modules, not become 1 or 10."""
    a = _module_observed_in(5, east_m=0.0, jitter_m=0.20)
    b = _module_observed_in(5, east_m=MODULE_PITCH_M, jitter_m=0.20)
    tracks, summary = match_across_frames(a + b)
    assert summary.n_tracks == 2, [
        (t.track_id, t.n_observations, round(t.diameter_m, 2)) for t in tracks
    ]
    assert sorted(t.n_observations for t in tracks) == [5, 5]


def test_a_whole_row_of_modules_does_not_chain_into_one_track():
    """Single-link union-find CAN chain: A~B, B~C, C~D transitively merges an
    entire row even though A and D are metres apart. With modules at a real 1.13 m
    pitch no link ever forms, but this is the failure mode that would silently
    delete most of a punch list, so it is tested explicitly rather than assumed.
    """
    dets = []
    for m in range(12):
        dets += _module_observed_in(4, east_m=m * MODULE_PITCH_M, jitter_m=0.2)
    tracks, summary = match_across_frames(dets)
    assert summary.n_tracks == 12, (
        f"{summary.n_tracks} tracks for 12 modules — widest "
        f"{summary.max_track_diameter_m:.2f} m; the row chained"
    )
    assert summary.max_track_diameter_m < MODULE_PITCH_M


def test_two_defects_in_the_SAME_frame_are_never_merged():
    """One detection per defective module per frame is emitted by construction,
    so two detections in one frame are two modules however close they are.
    Merging them would under-count a frame's real defects."""
    close = 0.05  # far closer than the distance gate
    dets = [
        _det(frame="f0", t_s=0.0, east_m=0.0, module="f0:r0m0"),
        _det(frame="f0", t_s=0.0, east_m=close, module="f0:r0m1"),
    ]
    tracks, summary = match_across_frames(dets)
    assert summary.n_tracks == 2


def test_same_frame_rule_survives_transitively():
    """The subtle version: f0a and f0b are in the same frame so must not merge,
    but both are within range of a detection in f1. Union-find would join all
    three through f1, re-merging what rule 1 forbade."""
    dets = [
        _det(frame="f0", t_s=0.0, east_m=0.00, module="f0:r0m0"),
        _det(frame="f0", t_s=0.0, east_m=0.10, module="f0:r0m1"),
        _det(frame="f1", t_s=0.7, east_m=0.05, module="f1:r0m0"),
    ]
    tracks, summary = match_across_frames(dets)
    # A track containing BOTH f0 detections is the bug.
    for t in tracks:
        frames = [d.frame_id for d in t.detections]
        assert len(frames) == len(set(frames)), (
            f"track {t.track_id} contains two detections from one frame: {frames}"
        )


def test_different_heads_are_not_merged():
    """A hotspot and a soiling region at one spot are distinct findings —
    mirrors tnv.cluster's deliberate by-class rule."""
    dets = [
        _det(frame="f0", t_s=0.0, head="hotspot"),
        _det(frame="f1", t_s=0.7, head="soiling"),
    ]
    _, summary = match_across_frames(dets)
    assert summary.n_tracks == 2


# --------------------------------------------------------------------------- #
# The gates                                                                    #
# --------------------------------------------------------------------------- #


def test_temporally_distant_frames_do_not_merge_even_when_co_located():
    """Adjacent PASSES are spatially close but temporally far, and their relative
    pose error is 1.38 m not 0.24 m (measured). The time gate is what keeps the
    small-error assumption honest."""
    dets = [
        _det(frame="f0", t_s=0.0, east_m=0.0),
        _det(frame="f900", t_s=600.0, east_m=0.1),   # ten minutes later
    ]
    _, summary = match_across_frames(dets)
    assert summary.n_tracks == 2


def test_battery_swap_gap_separates_segments():
    """Block 85 came in three folders from battery swaps. Frames either side of a
    swap can be metres apart in space but minutes apart in time; the timestamp
    separates them without needing to know about folders at all."""
    a = _module_observed_in(4, jitter_m=0.1, start=0)
    b = _module_observed_in(4, jitter_m=0.1, start=500)
    for d in b:
        d.frame_timestamp_utc = d.frame_timestamp_utc + timedelta(minutes=20)
    _, summary = match_across_frames(a + b)
    assert summary.n_tracks == 2


@pytest.mark.parametrize("sep,should_merge", [
    (0.20, True),    # typical relative error at delta=1
    (0.46, True),    # measured p90 at delta=1 — MUST still merge
    (0.67, False),   # worst-case apparent separation of NEIGHBOURING modules
    (1.13, False),   # actual module pitch
])
def test_distance_gate_sits_between_the_two_measured_bounds(sep, should_merge):
    """The gate must be above the relative pose error (or repeats never merge)
    and below the closest a different module can appear (or neighbours merge).
    Both bounds are measurements, so this pins the window rather than the value.
    """
    dets = [
        _det(frame="f0", t_s=0.0, east_m=0.0, module="f0:r0m0"),
        _det(frame="f1", t_s=0.7, east_m=sep, module="f1:r0m0"),
    ]
    _, summary = match_across_frames(dets)
    assert (summary.n_tracks == 1) is should_merge, (
        f"separation {sep} m: expected merge={should_merge}, got "
        f"{summary.n_tracks} tracks with gate {DEFAULT_MAX_DISTANCE_M} m"
    )


def test_default_gate_is_inside_the_measured_window():
    """Guards the constant itself: if someone widens it past the neighbour bound
    the matcher starts deleting real defects, which no behavioural test on
    well-separated fixtures would notice."""
    assert 0.46 <= DEFAULT_MAX_DISTANCE_M <= 0.67
    assert DEFAULT_MAX_TIME_GAP_S >= 1.0, (
        "must exceed DJI's 1-second EXIF resolution or delta=1 pairs are missed"
    )


def test_one_second_timestamp_resolution_does_not_break_matching():
    """Measured reality: DJI writes EXIF time to the second, so consecutive
    frames often share a timestamp (Δt = 0). Different frame ids must still link,
    and the same frame id still must not."""
    dets = [
        _det(frame="f0", t_s=0.0, east_m=0.0, module="f0:r0m0"),
        _det(frame="f1", t_s=0.0, east_m=0.2, module="f1:r0m0"),   # same second
    ]
    _, summary = match_across_frames(dets)
    assert summary.n_tracks == 1


# --------------------------------------------------------------------------- #
# Honest reporting                                                             #
# --------------------------------------------------------------------------- #


def test_unmatchable_records_become_singletons_not_dropped():
    """No frame identity means no evidence of a repeat. Dropping them would lose
    real defects; merging them would invent an association. Singletons + a
    reported count is the only honest option."""
    ok = _module_observed_in(3, jitter_m=0.1)
    orphan = _det(frame="fx", t_s=0.7)
    orphan.frame_id = None
    tracks, summary = match_across_frames(ok + [orphan])
    assert summary.n_skipped_unmatchable == 1
    assert summary.n_matchable == 3
    assert summary.n_tracks == 2
    assert sum(t.n_observations for t in tracks) == 4, "a detection vanished"


def test_no_detection_is_ever_lost_or_duplicated():
    """The invariant that makes the count trustworthy at all."""
    dets = []
    for m in range(5):
        dets += _module_observed_in(4, east_m=m * MODULE_PITCH_M, jitter_m=0.2)
    dets.append(_det(frame="fz", t_s=99.0, east_m=50.0))
    tracks, summary = match_across_frames(dets)
    seen = [d.detection_id for t in tracks for d in t.detections]
    assert len(seen) == len(dets) == summary.n_input
    assert len(set(seen)) == len(dets), "a detection appears in two tracks"


def test_a_drifting_chain_over_merges_and_IS_REPORTED():
    """The one over-merge shape that survives every other guard, at the DEFAULT
    gate.

    Detections 0.4 m apart in a chain, each in a distinct frame: every
    consecutive pair is inside the 0.5 m gate, all frames differ so the
    frame-disjoint invariant permits it, and single-link closure fuses the whole
    chain into one 4.4 m "module".

    Real module geometry does not produce this (neighbours are 1.13 m apart with
    nothing in between — see the row test), so it is not a live bug. But it is
    reachable in principle, so it must be REPORTED rather than presented as a
    confident count. Deliberately not auto-split: a wrong split is as damaging as
    a wrong merge, and only the operator can tell which happened.
    """
    dets = [
        _det(frame=f"f{i}", t_s=i * 0.12, east_m=i * 0.4, module=f"f{i}:r0m{i}")
        for i in range(12)
    ]
    _, summary = match_across_frames(dets)
    assert summary.n_tracks == 1, "fixture did not actually chain"
    assert summary.max_track_diameter_m > SUSPICIOUS_TRACK_DIAMETER_M
    assert summary.n_suspicious_tracks == 1
    assert summary.suspicious_track_ids


def test_frame_disjointness_bounds_the_damage_from_a_bad_gate():
    """A useful property worth pinning: because a track can hold at most one
    detection per frame, modules that share the same frames cannot collapse into
    each other however wrong the tolerance is.

    Measured here with a 10x-too-wide gate: 8 modules each seen in the same 3
    frames stay 8 tracks, and nearest-first ordering still composes each one
    correctly (diameter stays sub-module). That is what makes this matcher's
    failure mode far gentler than the global-tolerance clustering it replaces,
    where a too-wide value merges neighbours outright.
    """
    dets = []
    for m in range(8):
        dets += _module_observed_in(3, east_m=m * MODULE_PITCH_M, jitter_m=0.1)
    _, summary = match_across_frames(dets, max_distance_m=5.0)
    assert summary.n_tracks == 8
    assert summary.max_track_diameter_m < MODULE_PITCH_M
    assert summary.n_rejected_merges > 0, (
        "the invariant should have had to refuse merges at this gate"
    )


def test_summary_records_the_parameters_used():
    """A count is not interpretable without the tolerance that produced it —
    that is the whole lesson of the 15x C5 swing."""
    _, summary = match_across_frames(
        _module_observed_in(3, jitter_m=0.1),
        max_distance_m=0.4, max_time_gap_s=1.5,
    )
    d = summary.to_dict()
    assert d["params"] == {"max_distance_m": 0.4, "max_time_gap_s": 1.5}


def test_empty_input_is_not_an_error():
    tracks, summary = match_across_frames([])
    assert tracks == []
    assert summary.n_tracks == 0


# --------------------------------------------------------------------------- #
# Track properties                                                             #
# --------------------------------------------------------------------------- #


def test_primary_is_the_worst_observation_not_an_average():
    """IEC severity keys off ΔT. Averaging across observations would dilute the
    peak reading a technician is dispatched against."""
    dets = _module_observed_in(4, jitter_m=0.1)
    dets[2].delta_t_c = 31.5
    tracks, _ = match_across_frames(dets)
    assert len(tracks) == 1
    assert tracks[0].primary.delta_t_c == 31.5
    assert tracks[0].peak_delta_t_c == 31.5


def test_track_ids_are_stable_across_runs_when_module_ids_exist():
    """module_id is content-addressed (frame sha + row/module), so a re-run must
    produce the same track id. detection_id is a fresh uuid4 and would not."""
    dets = _module_observed_in(4, jitter_m=0.1)
    first, _ = match_across_frames(dets)
    again, _ = match_across_frames(list(reversed(dets)))
    assert [t.track_id for t in first] == [t.track_id for t in again]


def test_ordering_of_input_does_not_change_the_result():
    dets = []
    for m in range(6):
        dets += _module_observed_in(4, east_m=m * MODULE_PITCH_M, jitter_m=0.2)
    a, _ = match_across_frames(dets)
    b, _ = match_across_frames(list(reversed(dets)))
    assert [(t.track_id, t.n_observations) for t in a] == \
           [(t.track_id, t.n_observations) for t in b]


def test_matcher_does_not_mutate_its_input():
    """It must be safe to run for comparison alongside the live pipeline —
    that is the entire point of PR-3 being flag-gated and side-effect-free."""
    dets = _module_observed_in(4, jitter_m=0.1)
    before = [d.module_id for d in dets]
    match_across_frames(dets)
    assert [d.module_id for d in dets] == before


def test_stamp_track_ids_is_opt_in_and_rewrites_module_id():
    """The separate, explicit step PR-4 switches on. module_id already means
    'which physical module' and already rides through to_raw_anomaly, so nothing
    in the locked schema has to change."""
    dets = _module_observed_in(4, jitter_m=0.1)
    tracks, _ = match_across_frames(dets)
    stamp_track_ids(tracks)
    stamped = {d.module_id for d in dets}
    assert len(stamped) == 1, "all observations of one module share one id"
    assert stamped == {tracks[0].track_id}
    # And it now survives the projection the legacy pipeline reads.
    assert dets[0].to_raw_anomaly().module_id == tracks[0].track_id


# --------------------------------------------------------------------------- #
# `primary` must survive a nullable confidence — D-SM1, 2026-08-25
#
# `SolarDetection.confidence` became nullable so a RULE-based component can
# report that it has none. `primary` breaks ties on that field, so a track
# mixing a rule candidate with a head detection now reaches
# `None < float`. Two things have to hold, and only the first is obvious.
# --------------------------------------------------------------------------- #

def _track(*dets) -> ModuleTrack:
    return ModuleTrack(track_id="tr-1", detections=list(dets))


def test_primary_does_not_raise_on_a_mixed_scored_and_unscored_track():
    """🔴 The TypeError. Equal ΔT forces the tie-break to actually run — with
    distinct ΔT values `max` never reaches the confidence element, and the test
    would pass against the broken comparison."""
    scored = _det(frame="f0", dt=12.0, conf=0.4)
    unscored = _det(frame="f1", dt=12.0, conf=None)

    assert _track(scored, unscored).primary is scored


def test_an_UNSCORED_observation_sorts_last_not_first():
    """Absent is 'never scored', never 'certainly real' — the same rule
    `artifact_score` and `tnv/screening.py` use. Order-independent, because a
    max() that happened to return the first element would pass one ordering."""
    scored = _det(frame="f0", dt=9.0, conf=0.1)
    unscored = _det(frame="f1", dt=9.0, conf=None)

    assert _track(scored, unscored).primary is scored
    assert _track(unscored, scored).primary is scored


def test_a_zero_confidence_observation_still_outranks_an_unscored_one():
    """🔑 Why `d.confidence or 0.0` alone would not do. Coercing None to 0.0
    makes an unscored observation tie with a genuinely 0.0-confidence one, and
    the winner then falls to the detection_id — an arbitrary choice between two
    records that are not equivalent."""
    zero = _det(frame="f0", dt=9.0, conf=0.0)
    unscored = _det(frame="f1", dt=9.0, conf=None)

    assert _track(zero, unscored).primary is zero
    assert _track(unscored, zero).primary is zero


def test_worst_delta_t_STILL_wins_over_any_confidence():
    """The ordering that matters clinically is unchanged: a technician
    dispatches against the most severe reading."""
    mild_but_scored = _det(frame="f0", dt=6.0, conf=0.99)
    severe_unscored = _det(frame="f1", dt=21.0, conf=None)

    assert _track(mild_but_scored, severe_unscored).primary is severe_unscored

