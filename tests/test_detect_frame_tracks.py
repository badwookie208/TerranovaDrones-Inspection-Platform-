"""Frame-to-frame association is REPORTED by tnv.detect, never APPLIED (PR-4).

Owner decision 2026-07-29 (memo decision 5): measured on real block-85 frames,
matching collapses the count by only 1.26x, and the dominant inflation is
detector false positives, which matching does not touch. So the association is
recorded as diagnostics and the customer-facing count is left alone.

That makes the load-bearing tests NEGATIVE ones: `raw_anomaly_count` must not
move, and `module_id` must not be rewritten. A future change that quietly starts
applying the association would alter numbers a customer has already been shown,
and would do it silently — hence these are pinned rather than left to the
docstring.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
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

T0 = datetime(2026, 7, 29, 14, 0, 0, tzinfo=timezone.utc)
M_PER_DEG = 111_320.0
LAT0, LON0 = 32.1, -102.5


def _extraction() -> SolarThermalExtraction:
    return SolarThermalExtraction(
        source_type="rjpeg_frame",
        data=np.full((8, 8), 30.0, dtype=np.float32),
        crs=None, geotransform=None, tile_bounds=None,
        gsd_m_per_px=0.033,
        capture_timestamp_utc=T0,
        capture_pose=SolarCapturePose(
            lat_deg=LAT0, lon_deg=LON0, alt_m_wgs84=1100.0,
            yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0,
            rtk_fix=False, gimbal_pitch_deg=-90.0,
        ),
        ambient=SolarAmbient(air_temp_c=22.0, irradiance_w_per_m2=900.0,
                             rh_percent=55.0),
        calibration=SolarCalibration(
            emissivity=0.88, reflected_apparent_temp_c=15.0,
            sensor_calibration_id="M3T-2025-01",
            calibration_date_utc=datetime(2025, 1, 1, tzinfo=timezone.utc),
            camera_model="M3T",
        ),
        quality_flags=[],
        provenance={
            "raw_paths": ["frame.JPG"],
            "raw_sha256": {"frame.JPG": "deadbeefcafe"},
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
        """
[detect]
source_type = "rjpeg_frame"
tenant_id = "tnt"
site_id = "ste"
mission_id = "msn"
camera_model = "M3T"

[detect.rjpeg_frame]
frames_dir = "frames"

[acquisition]
ambient_c_takeoff = 22.0
irradiance_w_per_m2 = 900.0
rh_percent = 55.0
emissivity = 0.88
reflected_temp_c = 15.0
""".strip() + "\n",
        encoding="utf-8",
    )


def _det(frame: str, t_s: float, east_m: float, module: str) -> SolarDetection:
    lat = LAT0
    lon = LON0 + east_m / (M_PER_DEG * 0.848)   # cos(32.1 deg)
    return SolarDetection(
        tenant_id="tnt", mission_id="msn", site_id="ste",
        source_type="rjpeg_frame", geometry=Point(lon, lat),
        delta_t_c=14.0, confidence=0.4, pattern_hint="single_cell",
        model_version="hotspot_unet-0.4.0-candidate", head_key="hotspot",
        extraction_provenance={"raw_sha256": {"f.JPG": "abc"}},
        frame_id=frame, frame_timestamp_utc=T0 + timedelta(seconds=t_s),
        module_id=module,
    )


#: One physical module seen in 3 frames, plus a distinct module 1.13 m away.
#: Correct association => 2 tracks from 4 detections.
def _detections() -> list[SolarDetection]:
    return [
        _det("f0", 0.0, 0.00, "f0:r0m0"),
        _det("f1", 0.7, 0.15, "f1:r0m0"),
        _det("f2", 1.4, 0.10, "f2:r0m0"),
        _det("f0", 0.0, 1.13, "f0:r0m1"),
    ]


def _run(monkeypatch, site_dir: Path, dets=None):
    _write_site_toml(site_dir)
    if dets is None:
        dets = _detections()

    def _fake_extract(**_kw):
        yield _extraction()

    monkeypatch.setattr(detect_mod, "extract_rjpeg", _fake_extract)
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kw: list(dets))
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kw: None)
    return detect_mod.run(site_dir, force=True)


def _load(site_dir: Path, name: str) -> dict:
    return json.loads((site_dir / "analysis" / name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# THE load-bearing negatives: nothing customer-facing may move                 #
# --------------------------------------------------------------------------- #


def test_anomaly_count_is_NOT_reduced_by_matching(monkeypatch, tmp_path):
    """The whole point of reporting-only. 4 detections collapse to 2 modules, and
    the anomaly count must still say 4.

    If this ever fails, a customer-facing number changed — and every previously
    delivered report built on the old count silently disagrees."""
    result = _run(monkeypatch, tmp_path)
    assert result["raw_anomaly_count"] == 4
    assert result["detection_count"] == 4

    summary = _load(tmp_path, "detect_summary.json")
    assert summary["raw_anomaly_count"] == 4
    assert summary["detection_count"] == 4
    assert len(_load(tmp_path, "raw_anomalies.json")) == 4

    # ...while the association DID find the 2 modules, so this is not passing
    # merely because matching failed to run.
    assert summary["frame_matching"]["n_tracks"] == 2


def test_module_id_is_NOT_rewritten(monkeypatch, tmp_path):
    """`stamp_track_ids` exists but must not be called here: module_id flows into
    reports and the portal display.

    Asserts on **solar_detections.json**, not just raw_anomalies.json. That
    distinction is load-bearing and was found by mutation-testing this very test:
    `raw_anomalies` is snapshotted via `to_raw_anomaly()` during the frame loop,
    *before* the association block runs, so a late `stamp_track_ids` call cannot
    reach that file and a raw_anomalies-only assertion passes even when stamping
    was added. `solar_detections.json` is serialised from the live records AFTER
    the block, so it is the file that actually detects the change.
    """
    _run(monkeypatch, tmp_path)
    expected = {"f0:r0m0", "f1:r0m0", "f2:r0m0", "f0:r0m1"}

    rich_ids = {d["module_id"] for d in _load(tmp_path, "solar_detections.json")}
    assert rich_ids == expected, "the live records were re-stamped"
    assert not any(str(i).startswith("trk:") for i in rich_ids)

    raw_ids = {a["module_id"] for a in _load(tmp_path, "raw_anomalies.json")}
    assert raw_ids == expected
    assert not any(str(i).startswith("trk:") for i in raw_ids)


# --------------------------------------------------------------------------- #
# What it DOES report                                                          #
# --------------------------------------------------------------------------- #


def test_frame_tracks_artifact_is_written(monkeypatch, tmp_path):
    _run(monkeypatch, tmp_path)
    doc = _load(tmp_path, "frame_tracks.json")
    assert doc["summary"]["n_tracks"] == 2
    assert len(doc["tracks"]) == 2
    sizes = sorted(t["n_observations"] for t in doc["tracks"])
    assert sizes == [1, 3]
    for t in doc["tracks"]:
        assert t["track_id"].startswith("trk:")
        assert t["detection_ids"]
        assert t["peak_delta_t_c"] == pytest.approx(14.0)


def test_tracks_reference_detections_by_id_only(monkeypatch, tmp_path):
    """Full records live in solar_detections.json; duplicating them here would
    let the two files drift apart."""
    _run(monkeypatch, tmp_path)
    doc = _load(tmp_path, "frame_tracks.json")
    known = {d["detection_id"] for d in _load(tmp_path, "solar_detections.json")}
    referenced = {i for t in doc["tracks"] for i in t["detection_ids"]}
    assert referenced == known, "track ids do not line up with the rich records"
    for t in doc["tracks"]:
        assert "geometry" not in t and "delta_t_c" not in t


def test_summary_carries_the_label_free_consistency_metric(monkeypatch, tmp_path):
    """Observations per track. A real defect is visible from several consecutive
    viewpoints, a false positive usually is not — so this is a detector-quality
    signal needing NO ground truth, unlike the gold set."""
    _run(monkeypatch, tmp_path)
    fm = _load(tmp_path, "detect_summary.json")["frame_matching"]
    assert fm["frame_to_frame_consistency"] == pytest.approx(4 / 2)
    # The tolerance must ride along: a count is not interpretable without it.
    assert fm["params"]["max_distance_m"] > 0
    assert fm["params"]["max_time_gap_s"] > 0


def test_estimated_module_count_is_returned_alongside_not_instead(monkeypatch, tmp_path):
    result = _run(monkeypatch, tmp_path)
    assert result["frame_track_count"] == 2
    assert result["raw_anomaly_count"] == 4


# --------------------------------------------------------------------------- #
# Diagnostics must never take a run down                                       #
# --------------------------------------------------------------------------- #


def test_matcher_failure_does_not_fail_the_detect_run(monkeypatch, tmp_path, caplog):
    """Reporting is a bonus. If it raises, the counts and artifacts a customer
    depends on must still be produced."""
    import ml.inference.solar.thermal.frame_match as fm_mod

    def _boom(*a, **kw):
        raise RuntimeError("synthetic matcher explosion")

    monkeypatch.setattr(fm_mod, "match_across_frames", _boom)
    with caplog.at_level("ERROR"):
        result = _run(monkeypatch, tmp_path)

    assert result["raw_anomaly_count"] == 4, "a diagnostic took the run down"
    assert result["frame_track_count"] is None
    assert len(_load(tmp_path, "raw_anomalies.json")) == 4
    assert _load(tmp_path, "detect_summary.json")["frame_matching"] is None
    assert "frame-to-frame matching failed" in caplog.text


def test_zero_detections_is_not_an_error(monkeypatch, tmp_path):
    result = _run(monkeypatch, tmp_path, dets=[])
    assert result["raw_anomaly_count"] == 0
    fm = _load(tmp_path, "detect_summary.json")["frame_matching"]
    assert fm["n_tracks"] == 0
    assert fm["frame_to_frame_consistency"] is None
