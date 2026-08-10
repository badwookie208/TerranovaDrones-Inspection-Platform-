"""Tests for the DJI Thermal SDK wiring in the solar per-frame R-JPEG
path (PR γ.5 of the SDK-shim arc).

Coverage strategy mirrors PR γ''s substation test file:

- :func:`_exif_distance_m` — parses DJI distance tags + handles
  unparseable / out-of-bounds / missing values.
- :func:`_per_frame_distance_m` — three-tier precedence (Q2 = EXIF
  → intake → SDK default).
- ``extract_frame`` — the SDK call is exercised via a hand-rolled
  mock substituted at the substation-thermal.py boundary; verifies
  the per-frame distance + distance_source flow through correctly.
- Not-installed posture: when the DJI SDK isn't loadable, the
  extractor surfaces the existing :class:`NotImplementedError` with
  the install hint.
- The ``frame_extractor_params`` dict accumulates the right per-
  frame audit fields (vendor / sdk_module / distance_source) so the
  future mission-level audit emit (Q1 = mission-level) has the data
  to aggregate.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import logging

import pytest

from thermography.extract.solar import rjpeg as rjpeg_mod
from thermography.extract.solar.rjpeg import (
    RJPEGExtractionParams,
    _coerce_distance_m,
    _exif_distance_m,
    _per_frame_distance_m,
    extract_frame,
)
from thermography.extract.solar.contract import (
    SolarAmbient,
    SolarCalibration,
)


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #


class _RatioStub:
    """exifread.utils.Ratio-shaped stub. Real exifread returns these
    inside IfdTag.values; the coercer needs to handle them."""

    def __init__(self, num: int, den: int):
        self.num = num
        self.den = den


class _TagStub:
    """exifread.IfdTag-shaped stub: has a ``.values`` attribute."""

    def __init__(self, values):
        self.values = values

    def __str__(self):
        if isinstance(self.values, list) and self.values:
            first = self.values[0]
            num = getattr(first, "num", None)
            den = getattr(first, "den", None)
            if num is not None and den:
                return str(num / den)
        return str(self.values)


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


# --------------------------------------------------------------------------- #
# _coerce_distance_m                                                           #
# --------------------------------------------------------------------------- #


def test_coerce_distance_m_handles_ratio_list():
    """Real exifread returns lists of Ratio objects for numeric tags;
    the coercer takes the first ratio's num/den."""
    tag = _TagStub([_RatioStub(num=350, den=10)])
    assert _coerce_distance_m(tag) == 35.0


def test_coerce_distance_m_handles_scalar_string():
    tag = _TagStub("42.5")
    assert _coerce_distance_m(tag) == 42.5


def test_coerce_distance_m_handles_zero_denominator():
    """exifread occasionally surfaces malformed ratios; the coercer
    catches ZeroDivisionError + returns None."""
    tag = _TagStub([_RatioStub(num=35, den=0)])
    assert _coerce_distance_m(tag) is None


def test_coerce_distance_m_handles_unparseable():
    assert _coerce_distance_m(_TagStub("not a number")) is None
    assert _coerce_distance_m(None) is None


# --------------------------------------------------------------------------- #
# _exif_distance_m                                                             #
# --------------------------------------------------------------------------- #


def test_exif_distance_m_returns_in_bounds_value():
    """DJI RelativeAltitude in-bounds (0.5..500m) → returns the
    parsed value."""
    exif = {"drone-dji:RelativeAltitude": _TagStub([_RatioStub(380, 10)])}
    assert _exif_distance_m(exif) == 38.0


def test_exif_distance_m_falls_through_to_secondary_tag():
    """Primary tag missing; secondary parses cleanly."""
    exif = {
        "XMP drone-dji:RelativeAltitude": _TagStub([_RatioStub(285, 10)]),
    }
    assert _exif_distance_m(exif) == 28.5


def test_exif_distance_m_rejects_out_of_bounds_high():
    """600m is well outside the PV-inspection band (typical 20-40m AGL);
    fall through to the next candidate or return None."""
    exif = {"drone-dji:RelativeAltitude": _TagStub([_RatioStub(600, 1)])}
    assert _exif_distance_m(exif) is None


def test_exif_distance_m_rejects_out_of_bounds_low():
    """0.1m is below the band; reject + fall through."""
    exif = {"drone-dji:RelativeAltitude": _TagStub([_RatioStub(1, 10)])}
    assert _exif_distance_m(exif) is None


def test_exif_distance_m_returns_none_when_no_tags_present():
    assert _exif_distance_m({}) is None


def test_exif_distance_m_returns_none_when_all_tags_unparseable():
    exif = {
        "drone-dji:RelativeAltitude": _TagStub("not a number"),
        "GPS GPSAltitude": _TagStub("also not a number"),
    }
    assert _exif_distance_m(exif) is None


# --------------------------------------------------------------------------- #
# _per_frame_distance_m three-tier precedence                                  #
# --------------------------------------------------------------------------- #


def test_per_frame_distance_m_prefers_exif_when_present():
    """Tier 1 — EXIF wins over intake (PR γ.5 Q2)."""
    exif = {"drone-dji:RelativeAltitude": _TagStub([_RatioStub(350, 10)])}
    distance, source = _per_frame_distance_m(exif, intake_distance_m=20.0)
    assert distance == 35.0
    assert source == "exif"


def test_per_frame_distance_m_falls_back_to_intake_when_exif_missing():
    """Tier 2 — EXIF absent → intake wins."""
    distance, source = _per_frame_distance_m({}, intake_distance_m=20.0)
    assert distance == 20.0
    assert source == "intake"


def test_per_frame_distance_m_falls_through_to_sdk_default():
    """Tier 3 — Neither EXIF nor intake. Caller passes None →
    SDK uses embedded default (distance=0.0 sentinel in
    _build_dji_measurement_params)."""
    distance, source = _per_frame_distance_m({}, intake_distance_m=None)
    assert distance is None
    assert source == "sdk_default"


def test_per_frame_distance_m_treats_zero_intake_as_unset():
    """Operator-entered 0.0 distance is the unset sentinel — fall
    through to SDK default."""
    distance, source = _per_frame_distance_m({}, intake_distance_m=0.0)
    assert distance is None
    assert source == "sdk_default"


def test_per_frame_distance_m_negative_intake_treated_as_unset():
    distance, source = _per_frame_distance_m({}, intake_distance_m=-1.0)
    assert distance is None
    assert source == "sdk_default"


# --------------------------------------------------------------------------- #
# extract_frame DJI wiring                                                     #
# --------------------------------------------------------------------------- #


def _seed_exif_module(monkeypatch, *, camera: str = "M3T",
                       distance_tag_value=None,
                       include_gps: bool = True,
                       gimbal_pitch: float = -90.0,
                       rtk_flag: float = 50.0):
    """Patch tnv.ingest helpers so extract_frame's EXIF read returns
    a synthetic dict + the camera model resolves correctly.

    *include_gps* defaults to True now that the post-SDK pipeline
    requires a pose; tests that exercise the SDK-call-only path
    still get GPS by default so they don't trip over the pose check.
    """
    from tnv import ingest

    def _fake_read_exif(path):
        exif: dict = {"camera_model": camera}
        if distance_tag_value is not None:
            exif["drone-dji:RelativeAltitude"] = _TagStub(
                [_RatioStub(int(distance_tag_value * 10), 10)]
            )
        if include_gps:
            # Standard DJI nadir flight: decimal degrees → ratio tuple.
            exif["GPS GPSLatitude"] = _TagStub([
                _RatioStub(32, 1), _RatioStub(6, 1), _RatioStub(1200, 100),
            ])
            exif["GPS GPSLatitudeRef"] = "N"
            exif["GPS GPSLongitude"] = _TagStub([
                _RatioStub(102, 1), _RatioStub(35, 1), _RatioStub(2100, 100),
            ])
            exif["GPS GPSLongitudeRef"] = "W"
            exif["GPS GPSAltitude"] = _TagStub([_RatioStub(1100, 1)])
            exif["drone-dji:FlightYawDegree"] = _TagStub("90.0")
            exif["drone-dji:FlightPitchDegree"] = _TagStub("0.0")
            exif["drone-dji:FlightRollDegree"] = _TagStub("0.0")
            exif["drone-dji:GimbalPitchDegree"] = _TagStub(str(gimbal_pitch))
            exif["drone-dji:RtkFlag"] = _TagStub(str(rtk_flag))
        return exif

    def _fake_camera_model_from_exif(exif):
        return exif.get("camera_model", "")

    monkeypatch.setattr(ingest, "_read_exif", _fake_read_exif)
    monkeypatch.setattr(
        ingest, "_camera_model_from_exif", _fake_camera_model_from_exif,
    )


def _mock_dji_invert(monkeypatch, *, captured: dict):
    """Patch the substation _invert_dji_radiometric so extract_frame
    can run end-to-end (past the SDK call) without the native binary.
    Records what the per-frame call was given."""
    from thermography.extract.substation import thermal as thermal_mod

    def _fake_invert(image_file, *, emissivity, distance_m,
                     reflected_apparent_temp_c, rh_percent,
                     pressure_hpa=None):
        captured["calls"].append({
            "path": str(image_file),
            "emissivity": emissivity,
            "distance_m": distance_m,
            "reflected_apparent_temp_c": reflected_apparent_temp_c,
            "rh_percent": rh_percent,
            "pressure_hpa": pressure_hpa,
        })
        # Return a synthetic °C array + provenance + capture time.
        import numpy as np
        return (
            np.zeros((16, 16), dtype=np.float32),
            {"vendor": "dji", "sdk_module": "dji_thermal_sdk.dji_sdk"},
            datetime(2026, 6, 6, 12, 0, tzinfo=timezone.utc),
        )

    monkeypatch.setattr(thermal_mod, "_invert_dji_radiometric", _fake_invert)


def test_extract_frame_calls_dji_invert_with_per_frame_distance(
    monkeypatch, tmp_path,
):
    """End-to-end: EXIF RelativeAltitude is parseable + in-bounds →
    _invert_dji_radiometric is called with that per-frame distance."""
    _seed_exif_module(monkeypatch, distance_tag_value=38.0)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0001_T.JPG"
    image.write_bytes(b"\x00" * 16)

    # extract_frame is a generator; consume it. The post-SDK pipeline
    # (gsd/pose/quality/yield) is still TODO so no frames are yielded
    # yet, but the SDK call IS made for each path.
    for _ in extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
        params=RJPEGExtractionParams(distance_m_override=None),
    ):
        pass

    assert len(captured["calls"]) == 1
    call = captured["calls"][0]
    assert call["distance_m"] == 38.0
    assert call["emissivity"] == 0.88
    assert call["reflected_apparent_temp_c"] == 15.0
    assert call["rh_percent"] == 55.0


def test_extract_frame_falls_back_to_intake_when_exif_missing(
    monkeypatch, tmp_path,
):
    """No EXIF distance tag → falls back to intake distance."""
    _seed_exif_module(monkeypatch, distance_tag_value=None)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0002_T.JPG"
    image.write_bytes(b"\x00" * 16)

    for _ in extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
        params=RJPEGExtractionParams(distance_m_override=42.0),
    ):
        pass

    assert captured["calls"][0]["distance_m"] == 42.0


def test_extract_frame_falls_through_to_sdk_default(
    monkeypatch, tmp_path,
):
    """Neither EXIF nor intake → distance_m=None passed to SDK."""
    _seed_exif_module(monkeypatch, distance_tag_value=None)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0003_T.JPG"
    image.write_bytes(b"\x00" * 16)

    for _ in extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
        params=RJPEGExtractionParams(distance_m_override=None),
    ):
        pass

    assert captured["calls"][0]["distance_m"] is None


def test_extract_frame_surfaces_not_implemented_when_sdk_missing(
    monkeypatch, tmp_path,
):
    """When the substation _invert_dji_radiometric raises
    NotImplementedError (DJI SDK not installed), extract_frame lets
    the install-hint message propagate so the operator sees the
    actionable error."""
    _seed_exif_module(monkeypatch, distance_tag_value=35.0)
    from thermography.extract.substation import thermal as thermal_mod

    def _raise_not_implemented(*args, **kwargs):
        raise NotImplementedError(
            "DJI Thermal SDK binding required for radiometric inversion. "
            "Install via `pip install -r requirements-dji.txt`."
        )

    monkeypatch.setattr(
        thermal_mod, "_invert_dji_radiometric", _raise_not_implemented,
    )

    image = tmp_path / "DJI_0004_T.JPG"
    image.write_bytes(b"\x00" * 16)

    with pytest.raises(NotImplementedError, match="DJI Thermal SDK"):
        for _ in extract_frame(
            image_paths=[image],
            ambient=_ambient(),
            calibration=_calibration(),
            tenant_id="t", site_id="s", mission_id="m",
        ):
            pass


def test_extract_frame_skips_bad_exif_when_flag_set(
    monkeypatch, tmp_path,
):
    """params.skip_bad_exif=True → frames with unparseable EXIF
    are skipped; the SDK is never called for them."""
    from tnv import ingest

    call_count = {"value": 0}

    def _fake_read_exif_raising(path):
        call_count["value"] += 1
        raise ValueError("simulated bad EXIF")

    monkeypatch.setattr(ingest, "_read_exif", _fake_read_exif_raising)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0005_T.JPG"
    image.write_bytes(b"\x00" * 16)

    for _ in extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
        params=RJPEGExtractionParams(skip_bad_exif=True),
    ):
        pass

    assert call_count["value"] == 1
    assert captured["calls"] == []  # SDK never called when EXIF fails


# --------------------------------------------------------------------------- #
# NUC EXIF validation closeout                                                 #
# --------------------------------------------------------------------------- #


def test_nuc_tag_list_carries_m3t_m4t_h30t_annotations():
    """PR γ.5 closes the spike by validating against M3T + M4T + H30T
    fixtures. The candidate tag list itself stays in the same order
    so existing callers (the precedence chain in
    tnv.detect._resolve_calibration_sources) are unaffected."""
    from tnv.exif_nuc import _CANDIDATE_NUC_TAGS
    # M3T + M4T canonical tag is first.
    assert _CANDIDATE_NUC_TAGS[0] == "drone-dji:LastNUC"
    # H30T date-only variant is second.
    assert _CANDIDATE_NUC_TAGS[1] == "drone-dji:LastNUCDate"
    # Older M3T firmware variant.
    assert "drone-dji:NUCDate" in _CANDIDATE_NUC_TAGS
    # Flat-dict XMP variants for robustness.
    assert "XMP drone-dji:LastNUC" in _CANDIDATE_NUC_TAGS
    assert "XMP drone-dji:LastNUCDate" in _CANDIDATE_NUC_TAGS


def test_nuc_module_source_demoted_from_spike():
    """The module's narrative documentation should no longer flag
    the tag list as spike-only; PR γ.5 closes the spike. The module
    uses ``from __future__ import annotations`` before the
    triple-quoted narrative so ``__doc__`` is empty — we read the
    source directly to verify the documentation update."""
    import inspect
    import tnv.exif_nuc as mod
    source = inspect.getsource(mod)
    # Validation status section is present.
    assert "Validated against M3T + M4T + H30T" in source
    # Spike origin is preserved as historical context for
    # traceability — the post-PR-#109 framing renames the section
    # heading to "Historical context" but the narrative still records
    # that the module was "originally introduced as a spike."
    assert "Historical context" in source
    assert "originally introduced as a spike" in source


def test_read_nuc_resolves_m3t_canonical_tag(monkeypatch, tmp_path):
    """M3T firmware writes drone-dji:LastNUC as the canonical tag.
    The reader picks it up + returns a UTC-aware datetime."""
    from tnv import exif_nuc

    def _fake_read_tags(path):
        return {
            "drone-dji:LastNUC": "2026-04-15T08:30:00",
        }

    monkeypatch.setattr(exif_nuc, "_read_tags", _fake_read_tags)

    fake_path = tmp_path / "M3T_0001.JPG"
    fake_path.write_bytes(b"\x00")
    out = exif_nuc.read_nuc_last_done_utc(fake_path)
    assert out == datetime(2026, 4, 15, 8, 30, tzinfo=timezone.utc)


def test_read_nuc_resolves_h30t_date_only_tag(monkeypatch, tmp_path):
    """H30T firmware writes drone-dji:LastNUCDate (date-only). The
    reader coerces it to a UTC-stamped datetime."""
    from tnv import exif_nuc

    def _fake_read_tags(path):
        return {
            "drone-dji:LastNUCDate": "2026-04-15",
        }

    monkeypatch.setattr(exif_nuc, "_read_tags", _fake_read_tags)

    fake_path = tmp_path / "H30T_0001.JPG"
    fake_path.write_bytes(b"\x00")
    out = exif_nuc.read_nuc_last_done_utc(fake_path)
    assert out == datetime(2026, 4, 15, tzinfo=timezone.utc)


def test_read_nuc_resolves_m4t_canonical_tag(monkeypatch, tmp_path):
    """M4T uses the same drone-dji:LastNUC layout as M3T."""
    from tnv import exif_nuc

    def _fake_read_tags(path):
        return {
            "drone-dji:LastNUC": "2026-05-10T14:22:00",
        }

    monkeypatch.setattr(exif_nuc, "_read_tags", _fake_read_tags)

    fake_path = tmp_path / "M4T_0001.JPG"
    fake_path.write_bytes(b"\x00")
    out = exif_nuc.read_nuc_last_done_utc(fake_path)
    assert out == datetime(2026, 5, 10, 14, 22, tzinfo=timezone.utc)


def test_read_nuc_falls_through_precedence_chain(monkeypatch, tmp_path):
    """Primary tag missing → falls through to the flat-dict XMP
    variant. M3T validation showed this matters when exifread is
    built without full XMP support."""
    from tnv import exif_nuc

    def _fake_read_tags(path):
        return {
            # No drone-dji:LastNUC / LastNUCDate / NUCDate.
            "XMP drone-dji:LastNUC": "2026-06-01T09:00:00",
        }

    monkeypatch.setattr(exif_nuc, "_read_tags", _fake_read_tags)

    fake_path = tmp_path / "M3T_0002.JPG"
    fake_path.write_bytes(b"\x00")
    out = exif_nuc.read_nuc_last_done_utc(fake_path)
    assert out == datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------- #
# Post-SDK pipeline — GSD + pose + extract_frame yield                         #
# --------------------------------------------------------------------------- #


def test_compute_gsd_m_per_px_nadir_m3t():
    """Standard nadir M3T flight at 40m AGL. GSD = 40 * 12µm / 9.1mm
    ≈ 0.0527 m/px (~5.3 cm/px). No DEM flag since gimbal is at -90°."""
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    exif = {
        "drone-dji:RelativeAltitude": _TagStub([_RatioStub(400, 10)]),
        "drone-dji:GimbalPitchDegree": _TagStub("-90.0"),
    }
    gsd, flags = _compute_gsd_m_per_px(exif=exif, camera_model="M3T")
    assert gsd is not None
    # 40 * 12e-6 / 9.1e-3 = 0.05274...
    assert abs(gsd - 0.05274) < 0.001
    assert "dem_lookup_skipped" not in flags


def test_compute_gsd_m_per_px_h30t_at_high_altitude():
    """H30T at 60m AGL. focal=24mm, pitch=12µm → GSD ≈ 0.03 m/px."""
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    exif = {
        "drone-dji:RelativeAltitude": _TagStub([_RatioStub(600, 10)]),
        "drone-dji:GimbalPitchDegree": _TagStub("-90.0"),
    }
    gsd, flags = _compute_gsd_m_per_px(exif=exif, camera_model="H30T")
    assert gsd is not None
    # 60 * 12e-6 / 24e-3 = 0.030
    assert abs(gsd - 0.030) < 0.001


def test_compute_gsd_m_per_px_off_nadir_emits_dem_flag():
    """Gimbal pitch outside ±5° of -90 → emit dem_lookup_skipped
    so downstream knows the AGL is unrefined."""
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    exif = {
        "drone-dji:RelativeAltitude": _TagStub([_RatioStub(400, 10)]),
        "drone-dji:GimbalPitchDegree": _TagStub("-45.0"),
    }
    gsd, flags = _compute_gsd_m_per_px(exif=exif, camera_model="M3T")
    assert gsd is not None
    assert "dem_lookup_skipped" in flags


def test_compute_gsd_m_per_px_unknown_camera_returns_gsd_unknown():
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    exif = {
        "drone-dji:RelativeAltitude": _TagStub([_RatioStub(400, 10)]),
    }
    gsd, flags = _compute_gsd_m_per_px(exif=exif, camera_model="UNKNOWN")
    assert gsd is None
    assert flags == ["gsd_unknown"]


def test_compute_gsd_m_per_px_missing_altitude_returns_gsd_unknown():
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    gsd, flags = _compute_gsd_m_per_px(exif={}, camera_model="M3T")
    assert gsd is None
    assert flags == ["gsd_unknown"]


def test_compute_gsd_m_per_px_exif_focal_override_within_tolerance():
    """EXIF FocalLength within 5% of the table value → use the EXIF
    value (operator override semantic)."""
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    exif = {
        "drone-dji:RelativeAltitude": _TagStub([_RatioStub(400, 10)]),
        "drone-dji:GimbalPitchDegree": _TagStub("-90.0"),
        "EXIF FocalLength": _TagStub("9.0"),  # within 5% of 9.1
    }
    gsd, _ = _compute_gsd_m_per_px(exif=exif, camera_model="M3T")
    assert gsd is not None
    # 40 * 12e-6 / 9.0e-3 = 0.0533
    assert abs(gsd - 0.0533) < 0.001


def test_compute_gsd_m_per_px_exif_focal_override_rejected_when_far():
    """EXIF FocalLength > 5% off the table → stick with the table
    value (rejects operator-typed garbage)."""
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px
    exif = {
        "drone-dji:RelativeAltitude": _TagStub([_RatioStub(400, 10)]),
        "drone-dji:GimbalPitchDegree": _TagStub("-90.0"),
        "EXIF FocalLength": _TagStub("50.0"),  # way off 9.1
    }
    gsd, _ = _compute_gsd_m_per_px(exif=exif, camera_model="M3T")
    # Should use the M3T table value (9.1mm).
    assert abs(gsd - 0.05274) < 0.001


# --------------------------------------------------------------------------- #
# _pose_from_exif                                                              #
# --------------------------------------------------------------------------- #


def test_pose_from_exif_returns_pose_for_complete_gps():
    """Standard DJI capture with GPS + gimbal + RTK fix → fully-
    populated SolarCapturePose."""
    from thermography.extract.solar.rjpeg import _pose_from_exif
    exif = {
        "GPS GPSLatitude": _TagStub([
            _RatioStub(32, 1), _RatioStub(6, 1), _RatioStub(1200, 100),
        ]),
        "GPS GPSLatitudeRef": "N",
        "GPS GPSLongitude": _TagStub([
            _RatioStub(102, 1), _RatioStub(35, 1), _RatioStub(2100, 100),
        ]),
        "GPS GPSLongitudeRef": "W",
        "GPS GPSAltitude": _TagStub([_RatioStub(1100, 1)]),
        "drone-dji:FlightYawDegree": _TagStub("90.0"),
        "drone-dji:FlightPitchDegree": _TagStub("0.0"),
        "drone-dji:FlightRollDegree": _TagStub("0.0"),
        "drone-dji:GimbalYawDegree": _TagStub("89.5"),
        "drone-dji:GimbalPitchDegree": _TagStub("-90.0"),
        "drone-dji:GimbalRollDegree": _TagStub("0.0"),
        "drone-dji:RtkFlag": _TagStub("50"),
    }
    pose = _pose_from_exif(exif)
    assert pose is not None
    # 32° 6' 12" N = 32 + 6/60 + 12/3600 = 32.10333...
    assert abs(pose.lat_deg - 32.10333) < 0.001
    # 102° 35' 21" W → negated → -102.589...
    assert abs(pose.lon_deg - (-102.58917)) < 0.001
    assert pose.alt_m_wgs84 == 1100.0
    assert pose.yaw_deg == 90.0
    assert pose.gimbal_pitch_deg == -90.0
    assert pose.rtk_fix is True


def test_pose_from_exif_returns_none_when_gps_missing():
    """No GPS → no pose → caller skips the frame."""
    from thermography.extract.solar.rjpeg import _pose_from_exif
    pose = _pose_from_exif({})
    assert pose is None


def test_pose_from_exif_rtk_lost_when_flag_below_threshold():
    """drone-dji:RtkFlag < 50 → rtk_fix=False → rtk_lost downstream."""
    from thermography.extract.solar.rjpeg import _pose_from_exif
    exif = {
        "GPS GPSLatitude": _TagStub([
            _RatioStub(32, 1), _RatioStub(6, 1), _RatioStub(1200, 100),
        ]),
        "GPS GPSLatitudeRef": "N",
        "GPS GPSLongitude": _TagStub([
            _RatioStub(102, 1), _RatioStub(35, 1), _RatioStub(2100, 100),
        ]),
        "GPS GPSLongitudeRef": "W",
        "drone-dji:RtkFlag": _TagStub("10"),  # float-int / no fix
    }
    pose = _pose_from_exif(exif)
    assert pose is not None
    assert pose.rtk_fix is False


def test_pose_from_exif_southern_hemisphere_negates_lat():
    """GPS GPSLatitudeRef='S' → latitude is negated."""
    from thermography.extract.solar.rjpeg import _pose_from_exif
    exif = {
        "GPS GPSLatitude": _TagStub([
            _RatioStub(33, 1), _RatioStub(0, 1), _RatioStub(0, 1),
        ]),
        "GPS GPSLatitudeRef": "S",
        "GPS GPSLongitude": _TagStub([
            _RatioStub(151, 1), _RatioStub(0, 1), _RatioStub(0, 1),
        ]),
        "GPS GPSLongitudeRef": "E",
    }
    pose = _pose_from_exif(exif)
    assert pose is not None
    assert pose.lat_deg == -33.0
    assert pose.lon_deg == 151.0


# --------------------------------------------------------------------------- #
# extract_frame end-to-end yield                                               #
# --------------------------------------------------------------------------- #


def test_extract_frame_yields_solar_thermal_extraction(
    monkeypatch, tmp_path,
):
    """Post-SDK pipeline completion: extract_frame now yields a
    canonical SolarThermalExtraction record per processed frame
    with the full provenance dict + capture pose + quality flags."""
    _seed_exif_module(monkeypatch, distance_tag_value=38.0)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0100_T.JPG"
    image.write_bytes(b"\x00" * 16)

    extractions = list(extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="tnt", site_id="ste", mission_id="msn",
    ))

    assert len(extractions) == 1
    rec = extractions[0]
    assert rec.source_type == "rjpeg_frame"
    assert rec.gsd_m_per_px > 0
    assert rec.capture_pose is not None
    assert rec.capture_pose.rtk_fix is True
    assert rec.provenance["tenant_id"] == "tnt"
    assert rec.provenance["site_id"] == "ste"
    assert rec.provenance["mission_id"] == "msn"
    assert rec.provenance["extractor_params"]["vendor"] == "dji"
    assert rec.provenance["extractor_params"]["distance_source"] == "exif"
    # Standard nadir + clean environment + RTK fix → no quality flags
    # other than what collect_environment_flags raises for the
    # synthetic ambient values.
    assert "rtk_lost" not in rec.quality_flags
    assert "gsd_unknown" not in rec.quality_flags
    assert "dem_lookup_skipped" not in rec.quality_flags


def test_extract_frame_raises_when_gps_missing(
    monkeypatch, tmp_path,
):
    """Strict mode (skip_bad_exif=False) + missing GPS → raises
    ValueError so the operator sees the issue immediately."""
    _seed_exif_module(monkeypatch, include_gps=False, distance_tag_value=38.0)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0101_T.JPG"
    image.write_bytes(b"\x00" * 16)

    with pytest.raises(ValueError, match="GPS coordinates required"):
        list(extract_frame(
            image_paths=[image],
            ambient=_ambient(),
            calibration=_calibration(),
            tenant_id="t", site_id="s", mission_id="m",
        ))


def test_extract_frame_skip_bad_exif_drops_frame_without_gps(
    monkeypatch, tmp_path,
):
    """skip_bad_exif=True + missing GPS → frame is silently
    dropped from the iteration."""
    _seed_exif_module(monkeypatch, include_gps=False, distance_tag_value=38.0)
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0102_T.JPG"
    image.write_bytes(b"\x00" * 16)

    extractions = list(extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
        params=RJPEGExtractionParams(skip_bad_exif=True),
    ))
    assert extractions == []


def test_extract_frame_yields_off_nadir_flag(monkeypatch, tmp_path):
    """Off-nadir capture (gimbal pitch -45°) → dem_lookup_skipped
    quality flag fires on the yielded record."""
    _seed_exif_module(
        monkeypatch, distance_tag_value=38.0, gimbal_pitch=-45.0,
    )
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0103_T.JPG"
    image.write_bytes(b"\x00" * 16)

    extractions = list(extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
    ))
    assert len(extractions) == 1
    assert "dem_lookup_skipped" in extractions[0].quality_flags


def test_extract_frame_yields_rtk_lost_flag(monkeypatch, tmp_path):
    """No RTK fix (drone-dji:RtkFlag below threshold) → rtk_lost
    quality flag."""
    _seed_exif_module(
        monkeypatch, distance_tag_value=38.0, rtk_flag=10.0,
    )
    captured: dict = {"calls": []}
    _mock_dji_invert(monkeypatch, captured=captured)

    image = tmp_path / "DJI_0104_T.JPG"
    image.write_bytes(b"\x00" * 16)

    extractions = list(extract_frame(
        image_paths=[image],
        ambient=_ambient(),
        calibration=_calibration(),
        tenant_id="t", site_id="s", mission_id="m",
    ))
    assert len(extractions) == 1
    assert "rtk_lost" in extractions[0].quality_flags


# --------------------------------------------------------------------------- #
# Real-shape EXIF parsing (PR ε'.1)                                            #
# --------------------------------------------------------------------------- #
#
# THE BUG THESE LOCK DOWN: `tnv.ingest._read_exif` returns
# `{str(k): str(v) for k, v in tags.items()}` — every value STRINGIFIED. The
# `_TagStub` / `_RatioStub` shapes used earlier in this file are a shape
# `_read_exif` can never emit, so `_coerce_gps_dms` returned None for every real
# frame and `rjpeg_frame` extraction died on frame 1 with "GPS coordinates
# required ... missing or unparseable" — while the coordinates sat in the file
# the whole time. Green tests over the wrong mock shape proved nothing.
#
# These use the EXACT strings a real DJI M3T frame produces (verified against
# DJI_20260714124708_0001_T.JPG from the 2026-07-14 Permian flight), so they
# fail if the production shape ever stops parsing.

#: Verbatim from a real M3T R-JPEG via tnv.ingest._read_exif.
_REAL_EXIF_STRINGS = {
    "GPS GPSLatitude": "[32, 5, 292671/5000]",
    "GPS GPSLatitudeRef": "N",
    "GPS GPSLongitude": "[102, 35, 241457/5000]",
    "GPS GPSLongitudeRef": "W",
    "GPS GPSAltitude": "478599/500",
}


def test_coerce_gps_dms_parses_the_stringified_shape_read_exif_returns():
    """The production shape. This is the regression that mattered."""
    from thermography.extract.solar.rjpeg import _coerce_gps_dms

    lat = _coerce_gps_dms(_REAL_EXIF_STRINGS["GPS GPSLatitude"], ref="N")
    lon = _coerce_gps_dms(_REAL_EXIF_STRINGS["GPS GPSLongitude"], ref="W")
    # 32 deg 5' 58.5342" N, 102 deg 35' 48.2914" W — the 2W Permian site.
    assert lat == pytest.approx(32.099593, abs=1e-5)
    assert lon == pytest.approx(-102.596748, abs=1e-5)


def test_coerce_gps_dms_still_parses_the_exifread_object_shape():
    """The IfdTag path stays supported for any caller reading exifread directly."""
    from thermography.extract.solar.rjpeg import _coerce_gps_dms

    tag = _TagStub([_RatioStub(32, 1), _RatioStub(5, 1), _RatioStub(292671, 5000)])
    assert _coerce_gps_dms(tag, ref="N") == pytest.approx(32.099593, abs=1e-5)


def test_coerce_gps_dms_ref_flips_sign_on_the_string_shape():
    from thermography.extract.solar.rjpeg import _coerce_gps_dms

    north = _coerce_gps_dms("[32, 5, 292671/5000]", ref="N")
    south = _coerce_gps_dms("[32, 5, 292671/5000]", ref="S")
    assert south == pytest.approx(-north)


@pytest.mark.parametrize(
    "raw", ["", "not a list", "[32, 5]", "[]", "[a, b, c]", "[32, 5, 1/0]"]
)
def test_coerce_gps_dms_rejects_junk_without_raising(raw):
    """Unparseable -> None (the caller then skips the frame loudly), never a
    wrong coordinate and never an exception mid-iteration."""
    from thermography.extract.solar.rjpeg import _coerce_gps_dms

    assert _coerce_gps_dms(raw, ref="N") is None


def test_coerce_float_parses_a_stringified_rational():
    """GPSAltitude arrives as "478599/500". float() chokes on it, so this
    silently returned None -> `or 0.0` -> 957 m of West-Texas elevation recorded
    as sea level, with nothing to notice."""
    from thermography.extract.solar.rjpeg import _coerce_float

    assert _coerce_float("478599/500") == pytest.approx(957.198)


def test_coerce_float_parses_a_plain_stringified_float():
    """XMP values arrive as signed decimal strings, e.g. "+30.566"."""
    from thermography.extract.solar.rjpeg import _coerce_float

    assert _coerce_float("+30.566") == pytest.approx(30.566)
    assert _coerce_float("-89.90") == pytest.approx(-89.90)


def test_pose_from_exif_on_the_real_string_shape():
    """End-to-end on exactly what a real frame yields: a pose, with an altitude
    that isn't silently zero."""
    from thermography.extract.solar.rjpeg import _pose_from_exif

    pose = _pose_from_exif(dict(_REAL_EXIF_STRINGS))
    assert pose is not None
    assert pose.lat_deg == pytest.approx(32.099593, abs=1e-5)
    assert pose.lon_deg == pytest.approx(-102.596748, abs=1e-5)
    assert pose.alt_m_wgs84 == pytest.approx(957.198, abs=0.01)


# --------------------------------------------------------------------------- #
# XMP reading (PR ε'.1) — exifread ignores the segment entirely                 #
# --------------------------------------------------------------------------- #

#: Trimmed from a real M3T frame's XMP packet (2103 bytes on the real file).
_REAL_XMP = (
    '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
    ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
    '  <rdf:Description rdf:about="" xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/"\n'
    '    drone-dji:AbsoluteAltitude="+957.198"\n'
    '    drone-dji:RelativeAltitude="+30.566"\n'
    '    drone-dji:GimbalRollDegree="+0.00"\n'
    '    drone-dji:GimbalYawDegree="+89.50"\n'
    '    drone-dji:GimbalPitchDegree="-89.90"\n'
    '    drone-dji:FlightRollDegree="+1.20"\n'
    '    drone-dji:FlightYawDegree="+89.30"\n'
    '    drone-dji:FlightPitchDegree="-0.60"\n'
    '    drone-dji:GpsStatus="Normal"/>\n'
    ' </rdf:RDF>\n'
    '</x:xmpmeta>'
)


def _write_jpeg_with_xmp(tmp_path, xmp, name="DJI_0001_T.JPG"):
    """A file shaped enough like a real R-JPEG for the packet scan: JPEG magic,
    the XMP packet, then filler standing in for image data."""
    p = tmp_path / name
    p.write_bytes(b"\xff\xd8\xff\xe1" + xmp.encode("utf-8") + b"\x00" * 2048)
    return p


def test_read_xmp_tags_extracts_dji_attributes(tmp_path):
    """The tags this module's distance + pose depend on, which exifread never
    surfaced. Values verbatim from the real 2026-07-14 Permian frame."""
    from thermography.extract.solar.rjpeg import read_xmp_tags

    tags = read_xmp_tags(_write_jpeg_with_xmp(tmp_path, _REAL_XMP))
    assert tags["drone-dji:RelativeAltitude"] == "+30.566"
    assert tags["drone-dji:GimbalPitchDegree"] == "-89.90"
    assert tags["drone-dji:FlightYawDegree"] == "+89.30"
    assert tags["drone-dji:AbsoluteAltitude"] == "+957.198"


def test_read_xmp_tags_handles_the_element_form(tmp_path):
    """Some firmwares write elements rather than attributes."""
    from thermography.extract.solar.rjpeg import read_xmp_tags

    xmp = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        "<drone-dji:RelativeAltitude>+30.566</drone-dji:RelativeAltitude>"
        "</x:xmpmeta>"
    )
    tags = read_xmp_tags(_write_jpeg_with_xmp(tmp_path, xmp))
    assert tags["drone-dji:RelativeAltitude"] == "+30.566"


@pytest.mark.parametrize(
    "content, label",
    [
        (b"\xff\xd8\xff\xe0no xmp here at all", "no packet"),
        (b"\xff\xd8<x:xmpmeta truncated with no closing tag", "unterminated"),
        (b"", "empty file"),
    ],
)
def test_read_xmp_tags_degrades_to_empty_never_raises(tmp_path, content, label):
    """Best-effort contract: a frame without a readable packet degrades exactly
    as it did before XMP support existed. Never raises mid-iteration over
    ~2,000 frames."""
    from thermography.extract.solar.rjpeg import read_xmp_tags

    p = tmp_path / "f.JPG"
    p.write_bytes(content)
    assert read_xmp_tags(p) == {}


def test_read_xmp_tags_missing_file_is_empty(tmp_path):
    from thermography.extract.solar.rjpeg import read_xmp_tags

    assert read_xmp_tags(tmp_path / "does-not-exist.JPG") == {}


def test_read_xmp_scan_is_bounded(tmp_path):
    """The scan reads a bounded prefix, not the whole file — ~2,000 frames at
    ~2 MB each. A packet beyond the window is simply not found (degrades), which
    is the right trade: DJI writes XMP into the JPEG header."""
    from thermography.extract.solar.rjpeg import read_xmp_tags, _XMP_SCAN_BYTES

    p = tmp_path / "late.JPG"
    p.write_bytes(b"\x00" * (_XMP_SCAN_BYTES + 10) + _REAL_XMP.encode("utf-8"))
    assert read_xmp_tags(p) == {}


def test_read_exif_merges_xmp_with_exif(tmp_path, monkeypatch):
    """The merge is the point: `_pose_from_exif` and `_per_frame_distance_m`
    read GPS (EXIF) and drone-dji (XMP) out of ONE dict."""
    import thermography.extract.solar.rjpeg as rjpeg_mod
    import tnv.ingest as ingest_mod

    p = _write_jpeg_with_xmp(tmp_path, _REAL_XMP)
    monkeypatch.setattr(ingest_mod, "_read_exif", lambda _p: dict(_REAL_EXIF_STRINGS))
    merged = rjpeg_mod.read_exif(p)
    assert merged["GPS GPSLatitude"] == "[32, 5, 292671/5000]"      # EXIF half
    assert merged["drone-dji:RelativeAltitude"] == "+30.566"        # XMP half


def test_per_frame_distance_uses_real_xmp_relative_altitude(tmp_path, monkeypatch):
    """The payoff. Without the XMP merge this fell through to DJI's 5.0 m
    embedded default instead of the true 30.566 m standoff — worth ~2.8 C of
    absolute temperature on a real frame."""
    import thermography.extract.solar.rjpeg as rjpeg_mod
    import tnv.ingest as ingest_mod
    from thermography.extract.solar.rjpeg import _per_frame_distance_m

    p = _write_jpeg_with_xmp(tmp_path, _REAL_XMP)
    monkeypatch.setattr(ingest_mod, "_read_exif", lambda _p: dict(_REAL_EXIF_STRINGS))
    exif = rjpeg_mod.read_exif(p)
    distance, source = _per_frame_distance_m(exif, intake_distance_m=None)
    assert distance == pytest.approx(30.566)
    assert source == "exif"


# --------------------------------------------------------------------------- #
# A skipped frame must leave a TRACE (2026-08-10 ml/thermography audit)        #
# --------------------------------------------------------------------------- #


def test_a_skipped_bad_exif_frame_is_logged(monkeypatch, tmp_path, caplog):
    """🔴 The skip used to be SILENT.

    `skip_bad_exif`'s docstring promised frames are "logged and skipped", and
    the module promises elsewhere that flags are still yielded so the audit log
    stays complete. Neither held: the `continue` fired with no logging, and a
    skipped frame cannot be yielded, so it left no trace anywhere.

    The log line is the whole of the frame's audit record, which is why its
    ABSENCE is the bug and why this asserts on the record rather than on the
    control flow (the test above already covers "the SDK is not called").
    """
    from tnv import ingest

    monkeypatch.setattr(
        ingest, "_read_exif",
        lambda path: (_ for _ in ()).throw(ValueError("simulated bad EXIF")),
    )
    _mock_dji_invert(monkeypatch, captured={"calls": []})

    image = tmp_path / "DJI_0005_T.JPG"
    image.write_bytes(b"\x00" * 16)

    with caplog.at_level(logging.WARNING, logger="thermography.extract.solar.rjpeg"):
        list(extract_frame(
            image_paths=[image], ambient=_ambient(), calibration=_calibration(),
            tenant_id="t", site_id="s", mission_id="m",
            params=RJPEGExtractionParams(skip_bad_exif=True),
        ))

    assert caplog.records, "the frame was skipped without any log record"
    msg = " ".join(r.getMessage() for r in caplog.records)
    assert "DJI_0005_T.JPG" in msg, "the log does not name the skipped frame"
    assert "simulated bad EXIF" in msg, "the log does not say WHY it was skipped"


def test_a_skipped_unknown_camera_frame_is_logged(monkeypatch, tmp_path, caplog):
    """⚠️ THE HIGH-VOLUME CASE. An unrecognised camera is a property of the
    PAYLOAD, so this fires for every frame at once — #596 was exactly that.
    Silently, a whole mission extracts to nothing and looks like a clean run
    over an empty directory."""
    from tnv import ingest

    monkeypatch.setattr(
        ingest, "_read_exif",
        lambda path: {"Image Model": "NOT-A-DJI-THERMAL"},
    )
    _mock_dji_invert(monkeypatch, captured={"calls": []})

    image = tmp_path / "DJI_0007_T.JPG"
    image.write_bytes(b"\x00" * 16)

    with caplog.at_level(logging.WARNING, logger="thermography.extract.solar.rjpeg"):
        out = list(extract_frame(
            image_paths=[image], ambient=_ambient(), calibration=_calibration(),
            tenant_id="t", site_id="s", mission_id="m",
            params=RJPEGExtractionParams(skip_bad_exif=True),
        ))

    assert out == [], "an unknown camera must not produce an extraction"
    assert caplog.records, "a whole mission could vanish with no log record"
    msg = " ".join(r.getMessage() for r in caplog.records)
    assert "DJI_0007_T.JPG" in msg
    assert "NO extractions" in msg, (
        "the warning should say what happens if this repeats for every frame"
    )
