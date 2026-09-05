"""The uniform-warm post-pass is wired into tnv.detect and REACHES the outputs.

This is the wiring test for the fault class the platform could not see at all.
Measured on block 072 against four operator-marked faults (two dead LBDs, two
partial string outages): each ran +5.3 to +8.7 K above a 2,274-module control
while the shipped heads emitted essentially nothing, because HotspotUNet segments
hot regions WITHIN a module crop and a uniformly hot module has no internal
structure to segment.

So the load-bearing assertions are:

  - a string outage actually lands in raw_anomalies.json (it is a work order, not
    a diagnostic)
  - EVERY module examined is collected, not just defective ones -- the detector's
    baseline IS the healthy population, so collecting only defects would leave it
    with nothing to compare against
  - the post-pass cannot take the run down
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import Point

from tnv import detect as detect_mod
from thermography.extract.solar.contract import (
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
)

pytest.importorskip("torch")

from ml.inference.solar.thermal.record import SolarDetection  # noqa: E402
from ml.inference.solar.thermal.uniform_anomaly import ModuleObservation  # noqa: E402

M_PER_DEG = 111_320.0
LAT0, LON0 = 32.1131, -102.5570
CONTROL_C = 58.9
FAULT_EXCESS_K = 5.4
MODULE_PITCH_M = 1.13
T0 = datetime(2026, 7, 31, 12, 30, tzinfo=timezone.utc)


def _extraction(order: int) -> SolarThermalExtraction:
    return SolarThermalExtraction(
        source_type="rjpeg_frame",
        data=np.full((8, 8), CONTROL_C, dtype=np.float32),
        crs=None, geotransform=None, tile_bounds=None,
        gsd_m_per_px=0.033,
        capture_timestamp_utc=T0,
        capture_pose=SolarCapturePose(
            lat_deg=LAT0, lon_deg=LON0, alt_m_wgs84=1100.0, yaw_deg=0.0,
            pitch_deg=0.0, roll_deg=0.0, rtk_fix=False, gimbal_pitch_deg=-90.0,
        ),
        ambient=SolarAmbient(air_temp_c=33.9, irradiance_w_per_m2=1012.0,
                             rh_percent=25.0),
        calibration=SolarCalibration(
            emissivity=0.88, reflected_apparent_temp_c=33.9,
            sensor_calibration_id="cal", camera_model="M3T",
            calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc),
        ),
        quality_flags=[],
        provenance={
            "raw_paths": [f"f{order}.JPG"],
            "raw_sha256": {f"f{order}.JPG": f"{order:012d}"},
            "extractor_version": "thermography.extract.solar.rjpeg-1.0.0-prod",
            "extractor_params": {},
            "tenant_id": "tnt", "site_id": "ste", "mission_id": "msn",
        },
    )


def _write_site_toml(site_dir: Path) -> None:
    (site_dir / "frames").mkdir(parents=True, exist_ok=True)
    # A placeholder R-JPEG so the run has real INPUT. These tests inject
    # extractions via monkeypatch, so the file's CONTENT is never read --
    # but detect refuses a frames_dir with no frames in it, and rightly:
    # without this, a test asserting "an empty result is fine" would be
    # asserting "a missing input is fine", which is how a stale drive
    # letter silently emptied a live analysis on 2026-09-01.
    (site_dir / "frames" / "DJI_00000000000000_0001_T.JPG").write_bytes(b"")
    (site_dir / "site.toml").write_text(
        '\n'.join([
            "[detect]", 'source_type = "rjpeg_frame"', 'tenant_id = "tnt"',
            'site_id = "ste"', 'mission_id = "msn"', 'camera_model = "M3T"',
            "", "[detect.rjpeg_frame]", 'frames_dir = "frames"',
            "", "[acquisition]", "ambient_c_takeoff = 33.9",
            "irradiance_w_per_m2 = 1012.0", "rh_percent = 25.0",
            "emissivity = 0.88", "reflected_temp_c = 33.9",
        ]) + "\n", encoding="utf-8")


def _run(monkeypatch, site_dir, *, modules_per_frame, n_frames=12, dets=()):
    """Drive tnv.detect with a synthetic module population.

    `modules_per_frame(order)` returns the ModuleObservation list for that frame,
    standing in for what ml.detect would sink.
    """
    _write_site_toml(site_dir)

    def _fake_extract(**_kw):
        for i in range(n_frames):
            yield _extraction(i)

    # Mirrors ml...detect() EXACTLY, including `coverage_sink` (added 2026-08-02
    # for the per-run coverage denominator). Kept explicit rather than **kwargs:
    # a signature change should surface here as a deliberate edit, not be absorbed.
    # **_ so a new detect() keyword does not break every double at once — this
    # signature change broke 11 tests, none of them for a real reason.
    def _fake_detect(extraction, *, thumbnail_dir=None, module_sink=None,
                     coverage_sink=None, **_):
        order = int(extraction.provenance["raw_paths"][0][1:-4])
        if module_sink is not None:
            module_sink.extend(modules_per_frame(order))
        return list(dets)

    monkeypatch.setattr(detect_mod, "extract_rjpeg", _fake_extract)
    monkeypatch.setattr(detect_mod, "detect", _fake_detect)
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kw: None)
    return detect_mod.run(site_dir, force=True)


def _mod(i, excess=0.0, north=0.0, order=0):
    # frame_id must vary BY FRAME: it is what separates "this module again" from
    # "another module", and a constant would make every observation its own
    # module in the affected-module count the loss model bills against.
    return ModuleObservation(
        lat=LAT0 + north / M_PER_DEG,
        lon=LON0 + (i * MODULE_PITCH_M) / (M_PER_DEG * math.cos(math.radians(LAT0))),
        median_temp_c=CONTROL_C + excess, frame_order=order, frame_id=f"f{order}")


#: Faulted modules visible in ONE frame. A 640x512 frame at 0.033 m/px covers
#: ~21 x 17 m, so ~18 modules at 1.13 m pitch fit along a row; a real outage is
#: largely captured within a single frame rather than dribbled across many. This
#: has to exceed DEFAULT_MIN_MODULES, which gates on DISTINCT modules -- an
#: earlier version of this fixture showed 2 per frame, which no real flight
#: produces and which the gate correctly refuses to call a string-scale event.
FAULTED_PER_FRAME = 10


def _healthy_and_string(order):
    """Each frame: a healthy population plus most of one string outage.

    The faulted run slides by one module per frame, so the same physical modules
    recur across frames -- which is what makes the distinct-vs-observation
    distinction load-bearing here rather than incidental.
    """
    out = [_mod(i, 0.0, north=6.0 + order, order=order) for i in range(20)]
    if order < 12:
        out += [_mod(i, FAULT_EXCESS_K, order=order)
                for i in range(order, order + FAULTED_PER_FRAME)]
    return out


def _load(site_dir, name):
    return json.loads((site_dir / "analysis" / name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# THE point: the outage reaches the outputs                                    #
# --------------------------------------------------------------------------- #


def test_string_outage_reaches_raw_anomalies(monkeypatch, tmp_path):
    """A dead-string section is a WORK ORDER — it has to land in the file the
    downstream pipeline actually reads, not only in a diagnostics blob."""
    result = _run(monkeypatch, tmp_path, modules_per_frame=_healthy_and_string)

    raw = _load(tmp_path, "raw_anomalies.json")
    assert raw, "the outage never reached raw_anomalies.json"
    hints = [h for a in raw for h in (a.get("pattern_hints") or [])]
    # module_uniform, NOT substring: substring maps to bypass_diode, whose action
    # is "replace module" -- the wrong work order for an open-circuit run.
    assert "module_uniform" in hints, (
        f"expected a 'module_uniform' anomaly in the IEC vocabulary, got {hints}"
    )
    assert result["uniform_warm_count"] >= 1


def test_emitted_detection_is_attributable_to_the_uniform_source(monkeypatch, tmp_path):
    """It must be obvious WHERE these came from: a new detection source that adds
    to the count needs to be separable in audit."""
    _run(monkeypatch, tmp_path, modules_per_frame=_healthy_and_string)
    rich = _load(tmp_path, "solar_detections.json")
    uni = [d for d in rich if d["head_key"] == "uniform"]
    assert uni, "no detection attributed to the uniform source"
    for d in uni:
        assert d["model_version"].startswith("uniform_anomaly-")
        assert d["pattern_hint"] == "full_module"
        assert d["delta_t_c"] > 0


def test_summary_reports_the_post_pass(monkeypatch, tmp_path):
    _run(monkeypatch, tmp_path, modules_per_frame=_healthy_and_string)
    uw = _load(tmp_path, "detect_summary.json")["uniform_warm"]
    assert uw is not None
    assert uw["n_observations"] > 0
    assert uw["n_detections_emitted"] >= 1
    assert uw["params"]["excess_k"] > 0


def test_counts_include_the_new_source(monkeypatch, tmp_path):
    """These ADD to the count deliberately — the faults were previously missed
    entirely, so a run of the same flight legitimately reports more than before."""
    result = _run(monkeypatch, tmp_path, modules_per_frame=_healthy_and_string)
    summary = _load(tmp_path, "detect_summary.json")
    assert result["detection_count"] == summary["detection_count"]
    assert result["detection_count"] >= result["uniform_warm_count"] >= 1


# --------------------------------------------------------------------------- #
# The baseline requires the HEALTHY modules                                    #
# --------------------------------------------------------------------------- #


def test_healthy_modules_are_collected_not_just_defective_ones(monkeypatch, tmp_path):
    """The detector compares a module against the healthy population, so the sink
    must receive EVERY module examined. Collecting only defective ones would
    leave it with no baseline — and it would then find nothing, silently."""
    _run(monkeypatch, tmp_path, modules_per_frame=_healthy_and_string)
    uw = _load(tmp_path, "detect_summary.json")["uniform_warm"]
    # 12 frames x 20 healthy, plus 12 x FAULTED_PER_FRAME faulted
    assert uw["n_observations"] >= 240, (
        f"only {uw['n_observations']} observations — healthy modules are being "
        "dropped, which removes the baseline"
    )
    assert uw["n_flagged"] < uw["n_observations"], "everything flagged: no baseline"


def test_healthy_only_flight_reports_nothing(monkeypatch, tmp_path):
    def healthy(order):
        return [_mod(i, 0.0, north=6.0 + order, order=order) for i in range(20)]

    result = _run(monkeypatch, tmp_path, modules_per_frame=healthy)
    assert result["uniform_warm_count"] == 0
    assert _load(tmp_path, "raw_anomalies.json") == []


# --------------------------------------------------------------------------- #
# It must never take the run down                                              #
# --------------------------------------------------------------------------- #


def test_post_pass_failure_does_not_fail_the_run(monkeypatch, tmp_path, caplog):
    import ml.inference.solar.thermal.uniform_anomaly as ua

    monkeypatch.setattr(ua, "find_uniform_anomalies",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level("ERROR"):
        result = _run(monkeypatch, tmp_path, modules_per_frame=_healthy_and_string)

    assert result["uniform_warm_count"] is None
    assert _load(tmp_path, "detect_summary.json")["uniform_warm"] is None
    assert "uniform-warm post-pass failed" in caplog.text


def test_no_modules_observed_is_not_an_error(monkeypatch, tmp_path):
    """The ortho path sinks nothing; the run must be unaffected."""
    result = _run(monkeypatch, tmp_path, modules_per_frame=lambda order: [])
    assert result["uniform_warm_count"] is None
    assert result["detection_count"] == 0
