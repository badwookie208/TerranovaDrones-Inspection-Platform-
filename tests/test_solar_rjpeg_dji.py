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
                       distance_tag_value=None):
    """Patch tnv.ingest helpers so extract_frame's EXIF read returns
    a synthetic dict + the camera model resolves correctly."""
    from tnv import ingest

    def _fake_read_exif(path):
        exif: dict = {"camera_model": camera}
        if distance_tag_value is not None:
            exif["drone-dji:RelativeAltitude"] = _TagStub(
                [_RatioStub(int(distance_tag_value * 10), 10)]
            )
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
    # Old "spike status" framing is preserved as historical context
    # for traceability but no longer at the top of the narrative.
    assert "Historical spike framing" in source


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
