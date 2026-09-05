"""Tests for the mission-level ``extraction.radiometric_inverted`` emit
in :func:`tnv.detect._run_detect_body` (γ.5 follow-up of the SDK-shim
arc).

Mirrors substation's emit shape with two solar-specific differences:

- ``distance_source_counts`` payload field aggregated from the per-frame
  plumb-through γ.5 wired into ``extractor_params['distance_source']``.
- ``formula_version`` stamp ``"dji-dirp-via-dji-thermal-sdk-0.0.2"``
  because the solar path is DJI-only today.

Coverage:

- Mission-level cardinality: one emit per detect run regardless of frame
  count (5 frames → 1 audit event).
- Payload shape: frame_count + vendor_counts + distance_source_counts +
  planck_constants_sample + per_pixel_stats + formula_version.
- Ortho runs do not emit (radiometric inversion was baked in by Terra /
  Pix4D at processing time; emitting would mislead).
- Zero-extractions runs do not emit (no frames -> nothing to aggregate).
- Best-effort: an audit-write failure must not abort the detect run.
- Frames-with-stats-zero posture: when extractions carry no usable data
  arrays the stats are emitted as ``None`` (same posture as
  ``calibration.atmospheric_transmittance_resolved``).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from tnv import detect as detect_mod
from thermography.extract.solar.contract import (
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
)


# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #


def _ambient() -> SolarAmbient:
    return SolarAmbient(
        air_temp_c=22.0,
        irradiance_w_per_m2=900.0,
        wind_avg_m_per_s=2.0,
        wind_gust_m_per_s=4.0,
        rh_percent=55.0,
        pressure_hpa=1013.0,
    )


def _calibration() -> SolarCalibration:
    return SolarCalibration(
        emissivity=0.88,
        reflected_apparent_temp_c=15.0,
        sensor_calibration_id="M3T-2025-01",
        calibration_date_utc=datetime(2025, 1, 1, tzinfo=timezone.utc),
        camera_model="M3T",
        nuc_last_done_utc=datetime(2026, 5, 1, tzinfo=timezone.utc),
    )


def _pose() -> SolarCapturePose:
    return SolarCapturePose(
        lat_deg=32.1, lon_deg=-102.5, alt_m_wgs84=1100.0,
        yaw_deg=90.0, pitch_deg=0.0, roll_deg=0.0,
        rtk_fix=True,
        gimbal_pitch_deg=-90.0,
    )


def _extraction(
    *,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    vendor: str = "dji",
    distance_source: str = "exif",
    planck_constants: dict | None = None,
    data: np.ndarray | None = None,
    extractor_version: str = "thermography.extract.solar.rjpeg-1.0.0-prod",
) -> SolarThermalExtraction:
    """Build a minimal SolarThermalExtraction carrying the audit-fields
    the mission-level emit aggregates."""
    if planck_constants is None:
        planck_constants = {"vendor": "dji", "sdk_module": "dji_thermal_sdk.dji_sdk"}
    if data is None:
        # 4x4 frame with a known min/max for the per_pixel_stats assertions.
        data = np.array(
            [[10.0, 11.0, 12.0, 13.0],
             [14.0, 15.0, 16.0, 17.0],
             [18.0, 19.0, 20.0, 21.0],
             [22.0, 23.0, 24.0, 25.0]],
            dtype=np.float32,
        )
    return SolarThermalExtraction(
        source_type="rjpeg_frame",
        data=data,
        crs=None, geotransform=None, tile_bounds=None,
        gsd_m_per_px=0.02,
        capture_timestamp_utc=datetime(2026, 6, 7, 12, 0, tzinfo=timezone.utc),
        capture_pose=_pose(),
        ambient=_ambient(),
        calibration=_calibration(),
        quality_flags=[],
        provenance={
            "raw_paths": ["frame.JPG"],
            "raw_sha256": {"frame.JPG": "deadbeef"},
            "extractor_version": extractor_version,
            "extractor_params": {
                "vendor": vendor,
                "sdk_module": "dji_thermal_sdk.dji_sdk",
                "distance_source": distance_source,
                "per_frame_distance_m": 38.0,
                "planck_constants": dict(planck_constants),
            },
            "tenant_id": tenant_id,
            "site_id": site_id,
            "mission_id": mission_id,
        },
    )


def _write_site_toml(site_dir: Path) -> None:
    """Minimal site.toml for the rjpeg_frame path.

    The extractor itself is monkey-patched, but #766 made ``detect.run()``
    raise ``FramesNotFoundError`` when ``frames_dir`` holds no R-JPEG at all --
    an empty directory now means "the SD card was never copied", not "the
    extractor will supply the frames". So the fixture writes placeholder
    frames: their CONTENT is never read (the extractor is stubbed), their
    EXISTENCE is what the guard checks.
    """
    frames_dir = site_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for i in range(8):
        (frames_dir / f"DJI_{i:04d}_T.JPG").write_bytes(b"placeholder")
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
wind_avg_m_per_s = 2.0
rh_percent = 55.0
pressure_hpa = 1013.0
emissivity = 0.88
distance_to_target_m = 38.0
reflected_temp_c = 15.0
""".strip() + "\n",
        encoding="utf-8",
    )


def _run_detect_with_yields(monkeypatch, site_dir: Path, yields: list):
    """Drive _run_detect_body with the supplied extraction yields, with
    detect() neutralised to return [].

    Patches ``extract_rjpeg`` rather than calling the real per-frame
    extractor — the radiometric emit's aggregation lives in
    _run_detect_body and is independent of how each extraction was
    produced.
    """
    _write_site_toml(site_dir)

    def _fake_extract_rjpeg(**_kwargs):
        for ex in yields:
            yield ex

    monkeypatch.setattr(detect_mod, "extract_rjpeg", _fake_extract_rjpeg)
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kwargs: [])
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kwargs: None)

    import tomllib
    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    dcfg = cfg["detect"]
    audit_common = dict(
        site_dir=site_dir,
        tenant_id="tnt", site_id="ste", mission_id="msn",
        domain="solar", actor="tnv.detect.run",
    )
    return detect_mod._run_detect_body(
        site_dir=site_dir, cfg=cfg, dcfg=dcfg,
        source_type="rjpeg_frame",
        tenant_id="tnt", site_id="ste", mission_id="msn",
        _audit_common=audit_common,
    )


def _read_emits(site_dir: Path, event_type: str) -> list[dict]:
    """Return every event with the given event_type from the audit log."""
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    if not audit_path.is_file():
        return []
    out = []
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("event_type") == event_type:
            out.append(event)
    return out


# --------------------------------------------------------------------------- #
# Mission-level cardinality                                                    #
# --------------------------------------------------------------------------- #


def test_emit_fires_once_per_detect_run(monkeypatch, tmp_path):
    """5 frames → exactly 1 extraction.radiometric_inverted event.
    Mission-level cardinality matches substation; a 50k-frame solar walk
    would otherwise flood the audit log."""
    yields = [
        _extraction(tenant_id="tnt", site_id="ste", mission_id="msn")
        for _ in range(5)
    ]
    _run_detect_with_yields(monkeypatch, tmp_path, yields)

    emits = _read_emits(tmp_path, "extraction.radiometric_inverted")
    assert len(emits) == 1
    assert emits[0]["details"]["frame_count"] == 5


# --------------------------------------------------------------------------- #
# Payload shape                                                                #
# --------------------------------------------------------------------------- #


def test_emit_payload_carries_substation_fields_plus_distance_source_counts(
    monkeypatch, tmp_path,
):
    """Mirror substation's emit shape (frame_count + vendor_counts +
    planck_constants_sample + per_pixel_stats + formula_version) and
    add the solar-specific distance_source_counts aggregated from
    γ.5's per-frame plumb-through."""
    yields = [
        _extraction(
            tenant_id="tnt", site_id="ste", mission_id="msn",
            distance_source="exif",
        ),
        _extraction(
            tenant_id="tnt", site_id="ste", mission_id="msn",
            distance_source="exif",
        ),
        _extraction(
            tenant_id="tnt", site_id="ste", mission_id="msn",
            distance_source="intake",
        ),
        _extraction(
            tenant_id="tnt", site_id="ste", mission_id="msn",
            distance_source="sdk_default",
        ),
    ]
    _run_detect_with_yields(monkeypatch, tmp_path, yields)

    emit = _read_emits(tmp_path, "extraction.radiometric_inverted")[0]
    d = emit["details"]
    assert d["frame_count"] == 4
    assert d["vendor_counts"] == {"dji": 4}
    assert d["distance_source_counts"] == {
        "exif": 2, "intake": 1, "sdk_default": 1,
    }
    # DJI doesn't expose Planck constants; substation's DJI path puts
    # the SDK provenance dict in the same slot — solar mirrors that.
    assert d["planck_constants_sample"] == {
        "vendor": "dji", "sdk_module": "dji_thermal_sdk.dji_sdk",
    }
    # Solar is DJI-only today; substation's literal flirpy stamp would
    # be factually wrong here.
    assert d["formula_version"] == "dji-dirp-via-dji-thermal-sdk-0.0.2"


def test_emit_per_pixel_stats_aggregate_across_frames(
    monkeypatch, tmp_path,
):
    """min/max accumulate across frames; mean is mean-of-frame-means;
    frames_with_stats counts every frame whose data was numeric."""
    cool = np.full((4, 4), 5.0, dtype=np.float32)
    cool[0, 0] = -2.0  # set the min
    hot = np.full((4, 4), 30.0, dtype=np.float32)
    hot[0, 0] = 80.0   # set the max
    yields = [
        _extraction(
            tenant_id="tnt", site_id="ste", mission_id="msn", data=cool,
        ),
        _extraction(
            tenant_id="tnt", site_id="ste", mission_id="msn", data=hot,
        ),
    ]
    _run_detect_with_yields(monkeypatch, tmp_path, yields)

    stats = _read_emits(
        tmp_path, "extraction.radiometric_inverted",
    )[0]["details"]["per_pixel_stats"]
    assert stats["min_c"] == pytest.approx(-2.0)
    assert stats["max_c"] == pytest.approx(80.0)
    # cool mean ≈ (5.0*15 + -2.0)/16 = 4.5625; hot mean ≈ (30.0*15 + 80.0)/16 = 33.125
    # mean-of-frame-means ≈ (4.5625 + 33.125) / 2 = 18.84375
    assert stats["mean_c"] == pytest.approx(18.84375)
    assert stats["frames_with_stats"] == 2


# --------------------------------------------------------------------------- #
# Skip conditions                                                              #
# --------------------------------------------------------------------------- #


def test_emit_skipped_on_ortho_path(monkeypatch, tmp_path):
    """Ortho radiometrics are baked in by Terra / Pix4D; emitting our
    own inversion event would mislead. The gate matches substation's
    ``modality == "thermal_radiometric"`` gate semantically."""
    _write_site_toml(tmp_path)
    # Rewrite site.toml for the ortho path. The actual ortho file
    # doesn't need to exist — extract_ortho is monkey-patched.
    (tmp_path / "site.toml").write_text(
        """
[detect]
source_type = "validated_ortho"
tenant_id = "tnt"
site_id = "ste"
mission_id = "msn"

[detect.validated_ortho]
ortho_path = "ortho.tif"

[acquisition]
ambient_c_takeoff = 22.0
emissivity = 0.88
distance_to_target_m = 38.0
reflected_temp_c = 15.0
""".strip() + "\n",
        encoding="utf-8",
    )

    # Build an ortho-shaped extraction. crs / geotransform / tile_bounds
    # required by SolarThermalExtraction.__post_init__.
    ortho = SolarThermalExtraction(
        source_type="validated_ortho",
        data=np.zeros((8, 8), dtype=np.float32),
        crs="EPSG:32613",
        geotransform=(0.0, 0.05, 0.0, 0.0, 0.0, -0.05),
        tile_bounds=(0.0, 0.0, 0.4, 0.4),
        gsd_m_per_px=0.05,
        capture_timestamp_utc=datetime(2026, 6, 7, 12, 0, tzinfo=timezone.utc),
        capture_pose=None,
        ambient=_ambient(),
        calibration=_calibration(),
        quality_flags=[],
        provenance={
            "raw_paths": ["ortho.tif"],
            "raw_sha256": {"ortho.tif": "cafe"},
            "extractor_version": "thermography.extract.solar.ortho-1.0.0-prod",
            "extractor_params": {"vendor": "n/a"},
            "tenant_id": "tnt", "site_id": "ste", "mission_id": "msn",
        },
    )

    def _fake_extract_ortho(**_kwargs):
        yield ortho

    monkeypatch.setattr(detect_mod, "extract_ortho", _fake_extract_ortho)
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kwargs: [])

    import tomllib
    cfg = tomllib.loads((tmp_path / "site.toml").read_text(encoding="utf-8"))
    detect_mod._run_detect_body(
        site_dir=tmp_path, cfg=cfg, dcfg=cfg["detect"],
        source_type="validated_ortho",
        tenant_id="tnt", site_id="ste", mission_id="msn",
        _audit_common=dict(
            site_dir=tmp_path, tenant_id="tnt", site_id="ste", mission_id="msn",
            domain="solar", actor="tnv.detect.run",
        ),
    )
    assert _read_emits(tmp_path, "extraction.radiometric_inverted") == []


def test_emit_skipped_on_zero_extractions(monkeypatch, tmp_path):
    """0 frames → nothing to aggregate; skip the emit so audit-log
    queries don't have to filter for the empty case."""
    _run_detect_with_yields(monkeypatch, tmp_path, [])
    assert _read_emits(tmp_path, "extraction.radiometric_inverted") == []


# --------------------------------------------------------------------------- #
# Best-effort posture                                                          #
# --------------------------------------------------------------------------- #


def test_emit_is_best_effort(monkeypatch, tmp_path, caplog):
    """An audit-log write failure must NOT break a successful detect
    run. Substation's emit is unwrapped, but solar runs deliverable
    writes after the emit so we'd rather ship those than abort on a
    transient audit-log error.

    Patches the audit_emit symbol that _run_detect_body imported under
    the local name ``_audit_emit``; the wrapper around the emit call
    catches Exception and logs a warning."""
    _write_site_toml(tmp_path)

    def _raising_emit(**_kwargs):
        if _kwargs.get("event_type") == "extraction.radiometric_inverted":
            raise RuntimeError("synthetic audit-write failure")
        # All other events still write to the JSONL so the test can
        # confirm we reached the emit call (e.g. pipeline.run_started
        # would have already fired before this point).

    monkeypatch.setattr(detect_mod, "_audit_emit", _raising_emit)

    yields = [
        _extraction(tenant_id="tnt", site_id="ste", mission_id="msn")
    ]
    monkeypatch.setattr(detect_mod, "extract_rjpeg",
                        lambda **k: iter(yields))
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kwargs: [])
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kwargs: None)

    import tomllib
    cfg = tomllib.loads((tmp_path / "site.toml").read_text(encoding="utf-8"))
    # Should not raise — the wrapper swallows the emit-side failure.
    detect_mod._run_detect_body(
        site_dir=tmp_path, cfg=cfg, dcfg=cfg["detect"],
        source_type="rjpeg_frame",
        tenant_id="tnt", site_id="ste", mission_id="msn",
        _audit_common=dict(
            site_dir=tmp_path, tenant_id="tnt", site_id="ste", mission_id="msn",
            domain="solar", actor="tnv.detect.run",
        ),
    )
    assert any(
        "Best-effort emit" in rec.message for rec in caplog.records
    ), "best-effort path should log a warning when the emit raises"


# --------------------------------------------------------------------------- #
# Drift guards                                                                 #
# --------------------------------------------------------------------------- #


def test_event_type_still_registered():
    """Belt-and-braces: γ.5 follow-up reuses substation's event type so
    KNOWN_EVENT_TYPES does not need a new entry. Drift guard catches a
    future rename."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "extraction.radiometric_inverted" in KNOWN_EVENT_TYPES
