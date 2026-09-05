from __future__ import annotations

"""The run record keeps the ABSOLUTE temperatures the extractor produced.

🔴 THE GAP. `detect_summary.json` retained `delta_t_c` and counts, and nothing
else. Every absolute temperature was discarded at the end of the extraction
loop — including the percentiles `check_scene_plausibility` had just computed to
decide the scene flag.

That is circular. The rjpeg extractor is pinned at `-candidate` **because its
absolute temperatures are unverified** (thermography/extract/solar/rjpeg.py:87-90),
and the evidence needed to settle it was being computed and thrown away, frame
by frame, by the very check that computed it. With a field reference reading now
capturable (#571), the comparison would still have had nothing on the other side.

The retained values come from ONE implementation shared with the gate, so a
recorded p01 can never disagree with the p01 that decided the flag.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from thermography.extract.solar.quality import (
    ABSOLUTE_TEMPERATURE_UNCERTAINTY_K,
    SCENE_P01_MAX_ABOVE_AMBIENT_K,
    check_scene_plausibility,
    scene_temperature_stats,
)
from tnv.detect import _summarize_scene_temperatures


# --------------------------------------------------------------------------- #
# The stats themselves                                                         #
# --------------------------------------------------------------------------- #


def test_it_reports_the_distribution_not_just_a_mean():
    """A whole-run radiometric offset moves the entire distribution. Both real
    failures this platform has had were exactly that — a Trefl of 0.0 put block
    85 15-23 K too hot — so the percentiles are the point."""
    arr = np.linspace(20.0, 60.0, 10_000)

    stats = scene_temperature_stats(arr)

    assert stats["min"] == pytest.approx(20.0)
    assert stats["max"] == pytest.approx(60.0)
    assert stats["p50"] == pytest.approx(40.0, abs=0.1)
    assert stats["p01"] == pytest.approx(20.4, abs=0.2)
    assert stats["p99"] == pytest.approx(59.6, abs=0.2)
    assert stats["n_finite"] == 10_000


def test_non_finite_pixels_are_excluded_not_counted():
    """NaN is how a dead pixel or a masked region arrives. Including it would
    poison every percentile; counting it would overstate the sample."""
    arr = np.array([20.0, 30.0, np.nan, 40.0, np.inf])

    stats = scene_temperature_stats(arr)

    assert stats["n_finite"] == 3
    assert stats["max"] == pytest.approx(40.0)


@pytest.mark.parametrize("empty", [None, np.array([]), np.array([np.nan, np.nan])])
def test_no_distribution_is_none_not_zeros(empty):
    """🔑 Zeros would be a fabricated measurement — and 0 °C is a value the
    plausibility gate treats as meaningful, so inventing it is worse than
    absent."""
    assert scene_temperature_stats(empty) is None


def test_the_gate_and_the_record_cannot_disagree():
    """🔑 ONE implementation. If the gate re-derived its own p01, a run could
    report a p01 that is not the p01 the flag was decided on — and the whole
    point of retaining these is to be able to audit that decision."""
    arr = np.full((64, 64), 80.0)          # far above any plausible ambient
    ambient = 20.0

    stats = scene_temperature_stats(arr)
    flag = check_scene_plausibility(arr, ambient)

    assert flag == "scene_temps_implausible"
    assert stats["p01"] - ambient > SCENE_P01_MAX_ABOVE_AMBIENT_K


def test_the_gate_still_abstains_without_ambient():
    """Unchanged behaviour: with no reference the check cannot judge, and an
    absolute band would re-introduce the site-specific constant it exists to
    avoid. The stats are still computable — they need no ambient."""
    arr = np.full((8, 8), 80.0)

    assert check_scene_plausibility(arr, None) is None
    assert scene_temperature_stats(arr) is not None


# --------------------------------------------------------------------------- #
# The run-level block                                                          #
# --------------------------------------------------------------------------- #


def _rows(*p50s: float, flagged: int = 0) -> list[dict]:
    return [
        {"p01": p - 5, "p50": p, "p99": p + 10, "min": p - 8, "max": p + 15,
         "n_finite": 100, "scene_flagged": i < flagged,
         "frame": f"DJI_{i:04d}.JPG", "captured_utc": None,
         "ambient_air_temp_c": 33.9}
        for i, p in enumerate(p50s)
    ]


def test_the_run_block_shows_the_spread_across_frames():
    """A mean alone hides whether the run sat at one wrong level or drifted;
    the min/max of the frame medians is what distinguishes them."""
    summary = _summarize_scene_temperatures(_rows(30.0, 34.0, 38.0))

    assert summary["frames"] == 3
    assert summary["median_of_frame_medians_c"] == 34.0
    assert summary["min_frame_median_c"] == 30.0
    assert summary["max_frame_median_c"] == 38.0
    assert summary["min_c"] == 22.0
    assert summary["max_c"] == 53.0


def test_it_carries_the_flagged_frame_count():
    """The number that qualifies every other number beside it: a median of
    34 °C means something different when half the frames were implausible."""
    assert _summarize_scene_temperatures(
        _rows(30.0, 34.0, 38.0, flagged=2))["frames_scene_flagged"] == 2


def test_a_run_with_no_distribution_says_so():
    """`frames: 0` rather than a missing key — an absent block leaves a reader
    guessing whether the run predates this or produced nothing."""
    assert _summarize_scene_temperatures([]) == {"frames": 0}


def test_the_block_points_at_the_per_frame_detail():
    """The run block is a summary; the comparison against a contact reading
    needs the individual frame, so the summary has to say where it lives."""
    assert _summarize_scene_temperatures(_rows(30.0))["detail"] == (
        "analysis/scene_temperatures.json")


# --------------------------------------------------------------------------- #
# What a reader of the artifact is told                                        #
# --------------------------------------------------------------------------- #


def _run_detect(monkeypatch, site_dir: Path, temps: list[float]):
    """A real `detect.run()` over synthetic frames at the given temperatures.

    🔑 Everything above tests that the numbers can be COMPUTED. This is the only
    thing that shows they ARRIVE — computed-and-dropped looks exactly like
    never-built from the outside, and dropping absolute temperatures on the
    floor is the precise bug being fixed.
    """
    from datetime import datetime, timedelta, timezone

    import tnv.detect as detect_mod
    from thermography.extract.solar import (
        SolarAmbient,
        SolarCalibration,
        SolarCapturePose,
        SolarThermalExtraction,
    )

    t0 = datetime(2026, 8, 8, 18, 40, tzinfo=timezone.utc)
    frames_dir = site_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    # #766: an empty frames_dir now aborts the run before any write. The
    # extractor is stubbed, so these placeholders are never READ -- but one
    # must EXIST, including in the yields-nothing case below, where the point
    # is that the EXTRACTION produced no frames, not that the card was empty.
    for i in range(max(len(temps), 1)):
        (frames_dir / f"DJI_{i:04d}_T.JPG").write_bytes(b"placeholder")
    (site_dir / "site.toml").write_text(
        '[detect]\nsource_type = "rjpeg_frame"\ntenant_id = "tnt"\n'
        'site_id = "ste"\nmission_id = "msn"\ncamera_model = "M3T"\n'
        '[detect.rjpeg_frame]\nframes_dir = "frames"\n'
        '[acquisition]\nambient_c_takeoff = 22.0\nirradiance_w_per_m2 = 900.0\n'
        'rh_percent = 55.0\nemissivity = 0.88\nreflected_temp_c = 15.0\n',
        encoding="utf-8")

    def _fake_extract(**_kw):
        for i, temp in enumerate(temps):
            yield SolarThermalExtraction(
                source_type="rjpeg_frame",
                data=np.full((8, 8), temp, dtype=np.float32),
                crs=None, geotransform=None, tile_bounds=None,
                gsd_m_per_px=0.033,
                capture_timestamp_utc=t0 + timedelta(seconds=i),
                capture_pose=SolarCapturePose(
                    lat_deg=32.1, lon_deg=-102.0, alt_m_wgs84=1100.0,
                    yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0,
                    rtk_fix=False, gimbal_pitch_deg=-90.0),
                ambient=SolarAmbient(air_temp_c=22.0, irradiance_w_per_m2=900.0,
                                     rh_percent=55.0),
                calibration=SolarCalibration(
                    emissivity=0.88, reflected_apparent_temp_c=15.0,
                    sensor_calibration_id="M3T-2025-01",
                    calibration_date_utc=datetime(2025, 1, 1, tzinfo=timezone.utc),
                    camera_model="M3T"),
                quality_flags=[],
                provenance={
                    "raw_paths": [f"DJI_{i:04d}.JPG"],
                    "raw_sha256": {f"DJI_{i:04d}.JPG": "abc"},
                    "extractor_version": "thermography.extract.solar.rjpeg-1.0.0-prod",
                    "extractor_params": {},
                    "tenant_id": "tnt", "site_id": "ste", "mission_id": "msn",
                })

    monkeypatch.setattr(detect_mod, "extract_rjpeg", _fake_extract)
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kw: [])
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kw: None)
    detect_mod.run(site_dir, force=True)
    return json.loads(
        (site_dir / "analysis" / "detect_summary.json").read_text(encoding="utf-8"))


def test_a_real_run_writes_the_per_frame_file(monkeypatch, tmp_path):
    """🔴 THE ARRIVAL ASSERTION. Every other test here would pass on a version
    that computes the stats perfectly and never records them — which is exactly
    what the codebase did before this change."""
    summary = _run_detect(monkeypatch, tmp_path, [30.0, 34.0, 38.0])

    path = tmp_path / "analysis" / "scene_temperatures.json"
    assert path.is_file(), "the per-frame absolute temperatures were not written"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert len(doc["frames"]) == 3
    assert doc["units"] == "celsius"

    first = doc["frames"][0]
    assert first["frame"] == "DJI_0000.JPG"
    assert first["captured_utc"].startswith("2026-08-08T18:40")
    assert first["p50"] == pytest.approx(30.0)
    assert first["ambient_air_temp_c"] == 22.0, (
        "a row must carry the ambient it was judged against, or it is not "
        "self-contained")

    assert summary["scene_temperature"]["frames"] == 3
    assert summary["scene_temperature"]["median_of_frame_medians_c"] == pytest.approx(34.0)


def test_a_run_that_yields_no_frames_writes_no_file(monkeypatch, tmp_path):
    """No distribution, no artifact — an empty file would read as "we measured
    and found nothing"."""
    summary = _run_detect(monkeypatch, tmp_path, [])

    assert not (tmp_path / "analysis" / "scene_temperatures.json").exists()
    assert summary["scene_temperature"] == {"frames": 0}


def test_stats_failure_does_not_sink_the_run(monkeypatch, tmp_path):
    """Evidence collection, not a gate. A run that produced good detections must
    not fail because a note could not be taken about it."""
    import tnv.detect as detect_mod

    monkeypatch.setattr(
        detect_mod, "scene_temperature_stats",
        lambda arr: (_ for _ in ()).throw(RuntimeError("synthetic")))

    summary = _run_detect(monkeypatch, tmp_path, [30.0, 34.0])

    assert summary["scene_temperature"] == {"frames": 0}
    assert summary["total_extractions"] == 2, "the run itself completed"


def test_the_written_file_warns_about_the_timezone_mismatch(tmp_path):
    """🔑 Frames are stamped UTC; a reference reading is recorded in LOCAL clock
    time (the operator reads a wristwatch). Silently matching the two would
    compare the wrong frame and produce a confident, wrong verdict on absolute
    temperature. The artifact says so rather than leaving it to be rediscovered.

    ⚠️ REWRITTEN 2026-08-22. This used to assert the text "UTC offset is NOT
    stored" — which was FALSE, and this test was holding it in place. Every
    R-JPEG carries `drone-dji:UTCAtExposure` in its XMP packet (0 of 126 sampled
    frames across three block-087 sorties were missing it), so the camera IS
    anchorable to UTC; see tnv.frame_clock. What is genuinely unstored is the
    PROBE's zone, and the warning now says that instead.

    Asserts against the SOURCE so the warning cannot be dropped without this
    failing — the file itself is only written by a real detect run.
    """
    src = (Path(__file__).resolve().parent.parent / "tnv" / "detect.py").read_text(
        encoding="utf-8")

    block = src[src.index('"units": "celsius"'):]
    block = block[:block.index("frames\": scene_temp_rows")]
    assert "LOCAL clock time" in block
    assert "UTCAtExposure" in block, "must point at where the offset IS stored"
    assert "PROBE" in block, "must name what is still unknown"
    # 🔴 The NEGATIVE assertion is the one that matters. Asserting the new words
    # are PRESENT does not stop the old claim coming back — a mutation that
    # restored "the flight's UTC offset is NOT stored" left both assertions
    # above satisfied, because those words also appear further down the block.
    assert "flight's UTC offset is NOT" not in block, (
        "the false claim is back: the offset IS stored, in "
        "drone-dji:UTCAtExposure — see tnv.frame_clock"
    )
    assert "ground_truth_" in block, "does not point at the reading to compare with"


# ---------------------------------------------------------------------------
# What one of those absolute numbers is actually worth (2026-08-11, block 087)
# ---------------------------------------------------------------------------

#: The measurement the tolerance is derived from: full-frame median across a
#: two-minute hover, drone stationary and gimbal fixed, on a scene that could
#: not itself change. See docs/scoping/absolute-temperature-stability-2026-08-11.md
BLOCK_087_HOVER_MIN_C = 44.95
BLOCK_087_HOVER_MAX_C = 50.37

#: 🔴 The SAME airframe on a much better control, 2026-08-12: 166 frames over
#: 119 s at 1.6° off-nadir, 20 m AGL, max speed 0.10 m/s — against the above,
#: which was 81 frames at 65.5° off-nadir at 5 m. Two single-frame NUC drops of
#: -12.73 K and -8.75 K.
#:
#: Kept ALONGSIDE the 2026-08-11 pair rather than replacing it, because the point
#: of the test below is that the constant covers the WORST static-scene swing
#: ever observed. Overwriting the older fixture would quietly narrow what the
#: guard protects against.
HOVER_2026_08_12_MIN_C = 54.70
HOVER_2026_08_12_MAX_C = 67.45

#: Every static-scene control measured to date, as (label, min, max).
STATIC_SCENE_CONTROLS = (
    ("2026-08-11 block 087, 81 frames @ 65.5° off-nadir",
     BLOCK_087_HOVER_MIN_C, BLOCK_087_HOVER_MAX_C),
    ("2026-08-12 block 087, 166 frames @ 1.6° off-nadir",
     HOVER_2026_08_12_MIN_C, HOVER_2026_08_12_MAX_C),
)


def test_the_tolerance_covers_the_drift_that_was_actually_measured():
    """⭐ PINNED BY INVARIANCE, NOT BY THE NUMBER 3.0.

    Asserting `== 3.0` would let someone halve the constant and edit the test
    in the same commit, and the suite would agree. What must hold is the
    RELATIONSHIP: the stated uncertainty has to cover the swing the camera was
    actually observed to have on a static scene, or it is claiming a precision
    the instrument does not have.

    If a future camera measures worse, this test fails and the constant must
    rise — which is the correct direction for it to fail in. That is exactly what
    happened on 2026-08-12: a cleaner control on the same airframe measured
    12.74 K peak-to-peak against the first one's 5.4 K, and the constant went
    3.0 -> 6.5.

    ⚠️ Checked against EVERY control, not the latest one. The amplitude is not a
    fixed property (5.4 K then 12.74 K), so a future quieter hover must not be
    able to license narrowing the constant just by being the most recent
    measurement.
    """
    for label, lo, hi in STATIC_SCENE_CONTROLS:
        half = (hi - lo) / 2
        assert ABSOLUTE_TEMPERATURE_UNCERTAINTY_K >= half, (
            f"the extractor claims +/-{ABSOLUTE_TEMPERATURE_UNCERTAINTY_K} K but "
            f"was measured swinging +/-{half:.2f} K on a scene that could not "
            f"change ({label})"
        )


def test_the_enumeration_of_controls_is_not_empty():
    """Anti-vacuity for the loop above — an empty tuple would pass it silently.

    This repo has had three guards die exactly that way.
    """
    assert len(STATIC_SCENE_CONTROLS) >= 2
    assert all(hi > lo for _, lo, hi in STATIC_SCENE_CONTROLS)


def test_the_worst_control_is_what_binds():
    """The constant must be justified by the WORST swing, not an average of them
    — an average would let one quiet hover dilute a bad one."""
    worst = max((hi - lo) / 2 for _, lo, hi in STATIC_SCENE_CONTROLS)

    assert worst >= 6.0, "the 2026-08-12 control should be the binding one"
    assert ABSOLUTE_TEMPERATURE_UNCERTAINTY_K >= worst


def test_the_run_block_says_what_its_own_numbers_are_worth():
    """A retained absolute temperature prints to 0.1 K and looks that good.

    The uncertainty travels IN the block rather than being left to each reader,
    because a reader who has to go and find it is a reader who will quote the
    bare figure.
    """
    summary = _summarize_scene_temperatures(_rows(30.0, 34.0, 38.0))

    assert summary["uncertainty_k"] == ABSOLUTE_TEMPERATURE_UNCERTAINTY_K


def test_the_per_frame_file_carries_the_uncertainty_too(monkeypatch, tmp_path):
    """The per-frame file is the one a comparison against a contact reading
    actually opens, so it is the one that must not hand over bare numbers."""
    _run_detect(monkeypatch, tmp_path, [30.0, 34.0, 38.0])

    doc = json.loads(
        (tmp_path / "analysis" / "scene_temperatures.json").read_text(encoding="utf-8"))

    assert doc["uncertainty_k"] == ABSOLUTE_TEMPERATURE_UNCERTAINTY_K
    # Case-insensitive on purpose: the claim under test is that the note SAYS
    # the drift was measured on an unchanging scene, not how it capitalises it.
    assert "static" in doc["note"].lower(), (
        "the note must say the drift was measured on a scene that could not "
        "change, or the number reads as an ordinary error bar")


# ---------------------------------------------------------------------------
# Why the 2026-08-12 swing is the INSTRUMENT and not the weather
# ---------------------------------------------------------------------------

#: Measured at each single-frame step of the 2026-08-12 hovers, as
#: (label, panel_delta_K, ground_delta_K). Panel laminate and bare desert soil
#: have very different thermal mass, so shading cools them at different rates and
#: the gap between them opens. A shift in the camera's own reference moves every
#: pixel by the same amount and leaves the gap alone.
#:
#: The operator reported cloud during this flight, which is exactly why this is
#: recorded as data rather than as an assumption.
NUC_STEP_OBSERVATIONS = (
    ("hover 004 frame 68", -12.85, -12.77),
    ("hover 004 frame 155", -8.32, -8.13),
    ("hover 003 frame 61", -11.50, -10.99),
)

#: How far the panel-ground gap may move at a step and still be called
#: instrumental. Generous next to the 8-13 K steps themselves; a cloud would move
#: it by several K.
GAP_INVARIANCE_TOLERANCE_K = 1.0


def test_the_steps_move_panels_and_ground_together():
    """🔴 THE CLOUD DISCRIMINATOR. If this ever fails, the swing is thermal and
    the uncertainty constant is measuring the weather, not the camera."""
    for label, panel, ground in NUC_STEP_OBSERVATIONS:
        gap_shift = abs(panel - ground)
        assert gap_shift <= GAP_INVARIANCE_TOLERANCE_K, (
            f"{label}: panel moved {panel:+.2f} K and ground {ground:+.2f} K, a "
            f"gap shift of {gap_shift:.2f} K — two materials with different "
            "thermal mass moving differently is a THERMAL event, not a reference "
            "shift, and the uncertainty constant must not be derived from it"
        )


def test_the_step_observations_are_not_empty_and_are_real_steps():
    """Anti-vacuity: an empty tuple would pass the loop above silently, and a
    tuple of tiny deltas would pass it while describing nothing."""
    assert len(NUC_STEP_OBSERVATIONS) >= 3
    for label, panel, ground in NUC_STEP_OBSERVATIONS:
        assert abs(panel) >= 3.0, f"{label} is not a step"
        assert abs(ground) >= 3.0, f"{label} ground barely moved"


def test_the_constant_is_justified_by_the_step_not_the_raw_swing():
    """The cloud IS in the data as a slow drift, so raw peak-to-peak could be
    inflated by real reheating. The defensible basis is the single-frame step,
    which the gap test attributes to the instrument."""
    worst_step = max(abs(p) for _, p, _ in NUC_STEP_OBSERVATIONS)

    assert ABSOLUTE_TEMPERATURE_UNCERTAINTY_K >= worst_step / 2, (
        f"a single-frame instrumental step of {worst_step:.2f} K means a reading "
        f"can be off by half that from one moments earlier"
    )
