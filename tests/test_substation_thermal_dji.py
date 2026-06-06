"""Tests for the DJI-Thermal-SDK-backed `vendor="dji"` branch of
:func:`thermography.extract.substation.thermal._invert_radiometric`
(PR γ' of the SDK-shim arc).

Coverage strategy mirrors PR β''s flirpy test file:
- :func:`_build_dji_measurement_params` is a pure function — test it
  directly with concrete inputs across the operator scenarios.
- :func:`_invert_dji_radiometric` is a thin orchestrator around the
  DJI SDK; test with a hand-rolled mock dji_sdk module so we don't
  need the native DJI binary or a real R-JPEG fixture (real-data
  validation is deferred to PR ε' per the validation-data plan).
- :func:`_load_dji_sdk_handle` and the not-installed posture get
  explicit coverage so the extras-install discipline is locked.
- :func:`_capture_time_from_image_exif` covers the EXIF-based
  capture-time read used since the DJI SDK doesn't expose
  timestamps the way flirpy's `Fff.meta` does.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from thermography.extract.substation import thermal as thermal_mod
from thermography.extract.substation.thermal import (
    _FLIR_STANDARD_PRESSURE_HPA,
    _build_dji_measurement_params,
    _capture_time_from_image_exif,
    _invert_dji_radiometric,
    _invert_radiometric,
    _load_dji_sdk_handle,
)


# --------------------------------------------------------------------------- #
# _build_dji_measurement_params                                                #
# --------------------------------------------------------------------------- #


def test_dji_measurement_params_has_exactly_four_fields():
    """The DJI SDK's `dirp_measurement_params_t` struct has FOUR
    fields — distance / humidity / emissivity / reflection. Drift
    guard so a future refactor doesn't accidentally inflate the
    payload with FLIR-style atmospheric coefficients (DJI uses a
    different internal model)."""
    out = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=35.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    assert set(out.keys()) == {"distance", "humidity", "emissivity", "reflection"}


def test_dji_measurement_params_field_values():
    out = _build_dji_measurement_params(
        emissivity=0.91,
        distance_m=35.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    assert out["emissivity"] == pytest.approx(0.91)
    assert out["distance"] == pytest.approx(35.0)
    assert out["humidity"] == pytest.approx(42.0)
    assert out["reflection"] == pytest.approx(24.0)


def test_dji_measurement_params_distance_none_becomes_zero():
    """PR α's 0.0-sentinel from intake (operator didn't enter a
    distance) flows through as the explicit 0.0 the SDK uses to
    fall back to its embedded default. We translate the sentinel
    semantically; the SDK does the actual fallback."""
    out = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=None,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    assert out["distance"] == 0.0


def test_dji_measurement_params_distance_zero_becomes_zero():
    """0.0 sentinel from PR α is normalised to the SDK's same 0.0
    fallback; negative defensive-handling too."""
    out_zero = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=0.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    out_neg = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=-1.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    assert out_zero["distance"] == 0.0
    assert out_neg["distance"] == 0.0


def test_dji_measurement_params_pressure_correction_at_high_altitude():
    """Reuses PR β's P/1013.25 distance-scaling correction. At 750 hPa
    (~Atacama 2000m) with d=100m the effective distance ≈ 74.0 m."""
    out = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=100.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
        pressure_hpa=750.0,
    )
    expected = 100.0 * (750.0 / _FLIR_STANDARD_PRESSURE_HPA)
    assert out["distance"] == pytest.approx(expected, rel=1e-6)


def test_dji_measurement_params_pressure_at_sea_level_is_identity():
    without_p = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=100.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    with_p = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=100.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
        pressure_hpa=_FLIR_STANDARD_PRESSURE_HPA,
    )
    assert without_p["distance"] == pytest.approx(with_p["distance"])


def test_dji_measurement_params_pressure_zero_skips_correction():
    """PR α's 0.0 pressure sentinel skips the correction rather than
    silently scaling distance to 0. Same defensive posture as PR β."""
    out = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=100.0,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
        pressure_hpa=0.0,
    )
    assert out["distance"] == pytest.approx(100.0)


# --------------------------------------------------------------------------- #
# _load_dji_sdk_handle / not-installed posture                                 #
# --------------------------------------------------------------------------- #


def test_dji_inversion_without_sdk_raises_install_hint(tmp_path, monkeypatch):
    """When `dji_thermal_sdk` isn't importable, `_invert_radiometric
    (vendor="dji", ...)` must raise NotImplementedError with an install
    hint pointing at `requirements-dji.txt` and the two-step install
    process (pip + native binary). Same posture as PR β's flirpy not-
    installed test.

    Simulated by monkey-patching `_load_dji_sdk_handle` to raise
    ImportError; the actual venv state is unaffected.
    """
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    def _raise_import_error():
        raise ImportError("simulated dji_thermal_sdk not installed")

    monkeypatch.setattr(thermal_mod, "_load_dji_sdk_handle", _raise_import_error)

    with pytest.raises(NotImplementedError, match="DJI Thermal SDK binding"):
        _invert_radiometric(
            fake,
            vendor="dji",
            emissivity=0.88,
            distance_m=35.0,
            ambient_air_temp_c=28.0,
            reflected_apparent_temp_c=24.0,
            rh_percent=42.0,
        )


def test_dji_not_installed_install_hint_mentions_requirements_dji_txt(
    tmp_path, monkeypatch
):
    """The install-hint message must point the operator at the exact
    file they need to run pip against. Drift guard so a future
    rename of requirements-dji.txt updates this hint too."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        thermal_mod, "_load_dji_sdk_handle",
        lambda: (_ for _ in ()).throw(ImportError("simulated")),
    )

    with pytest.raises(NotImplementedError, match="requirements-dji.txt"):
        _invert_radiometric(
            fake,
            vendor="dji",
            emissivity=0.88,
            distance_m=35.0,
            ambient_air_temp_c=28.0,
            reflected_apparent_temp_c=24.0,
            rh_percent=42.0,
        )


def test_dji_not_installed_install_hint_mentions_native_binary(
    tmp_path, monkeypatch
):
    """Two-step install discipline: the hint mentions the DJI
    developer portal so operators don't think `pip install` alone
    activates the SDK. Documents the actual two-step process."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        thermal_mod, "_load_dji_sdk_handle",
        lambda: (_ for _ in ()).throw(ImportError("simulated")),
    )

    with pytest.raises(NotImplementedError, match="developer portal"):
        _invert_radiometric(
            fake,
            vendor="dji",
            emissivity=0.88,
            distance_m=35.0,
            ambient_air_temp_c=28.0,
            reflected_apparent_temp_c=24.0,
            rh_percent=42.0,
        )


# --------------------------------------------------------------------------- #
# _invert_dji_radiometric — end-to-end with mocked SDK + mocked inversion       #
# --------------------------------------------------------------------------- #


def test_dji_invert_end_to_end_with_mocked_sdk(tmp_path, monkeypatch):
    """End-to-end dji-branch path through `_invert_dji_radiometric`
    with both the SDK handle loader and the inner inversion call
    mocked. Asserts the return tuple shape + the measurement-params
    plumbing + that the dji vendor lands in the provenance dict.

    Real DJI R-JPEG fixtures + native binary are deferred to PR ε'
    per the SDK-shim arc's validation-data sourcing plan; this mock
    validates the integration boundary's contract."""
    fake = tmp_path / "DJI_0001_T.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    fake_celsius = np.full((8, 8), 28.7, dtype=np.float32)
    captured_measurement: dict = {}

    class _MockDjiSdk:
        __name__ = "mock_dji_sdk"

    def _mock_load():
        return _MockDjiSdk()

    def _mock_run(sdk, image_file, measurement):
        captured_measurement.update(measurement)
        return fake_celsius

    monkeypatch.setattr(thermal_mod, "_load_dji_sdk_handle", _mock_load)
    monkeypatch.setattr(thermal_mod, "_run_dji_inversion", _mock_run)

    data, provenance, capture_t = _invert_dji_radiometric(
        fake,
        emissivity=0.91,
        distance_m=35.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
        pressure_hpa=1013.25,
    )

    # Return-tuple shape.
    assert data.dtype == np.float32
    assert data.shape == (8, 8)
    assert float(data[0, 0]) == pytest.approx(28.7)
    assert provenance["vendor"] == "dji"
    assert "sdk_module" in provenance
    assert capture_t.tzinfo == timezone.utc

    # Measurement-params plumbing.
    assert captured_measurement["emissivity"] == pytest.approx(0.91)
    assert captured_measurement["distance"] == pytest.approx(35.0)
    assert captured_measurement["humidity"] == pytest.approx(42.0)
    assert captured_measurement["reflection"] == pytest.approx(24.0)
    # Four fields exactly — no FLIR-style atmospheric coefficients.
    assert set(captured_measurement.keys()) == {
        "distance", "humidity", "emissivity", "reflection"
    }


def test_dji_run_inversion_without_native_binary_raises(tmp_path):
    """The default `_run_dji_inversion` (no monkeypatch) raises
    NotImplementedError because the native DJI binary isn't
    configured. This is the actual runtime posture for an operator
    who pip-installed dji_thermal_sdk but skipped the
    `set_dirp_dll(...)` step. Tests assert the message hints at the
    fix."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")
    with pytest.raises(NotImplementedError, match="native binary"):
        thermal_mod._run_dji_inversion(
            object(),  # mock sdk
            fake,
            {"distance": 30.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
        )


# --------------------------------------------------------------------------- #
# _capture_time_from_image_exif                                                #
# --------------------------------------------------------------------------- #


def test_capture_time_from_image_exif_falls_back_to_now_when_no_file(tmp_path):
    """Missing file → can't read EXIF → fall back to UTC now. Best-
    effort contract: never raise."""
    out = _capture_time_from_image_exif(tmp_path / "does-not-exist.JPG")
    assert out.tzinfo == timezone.utc
    delta = abs((datetime.now(timezone.utc) - out).total_seconds())
    assert delta < 5


def test_capture_time_from_image_exif_reads_datetime_original(
    tmp_path, monkeypatch
):
    """Parses EXIF DateTimeOriginal in the canonical colon form."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    def _mock_read_exif(_path):
        return {
            "EXIF DateTimeOriginal": "2026:05:31 14:22:08",
            "Image Model": "M3T",
        }

    import tnv.ingest as ingest_mod
    monkeypatch.setattr(ingest_mod, "_read_exif", _mock_read_exif)
    out = _capture_time_from_image_exif(fake)
    assert out == datetime(2026, 5, 31, 14, 22, 8, tzinfo=timezone.utc)


def test_capture_time_from_image_exif_falls_back_on_garbage_tag(
    tmp_path, monkeypatch
):
    """Unparseable timestamp string → UTC now fallback, not raise."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    def _mock_read_exif(_path):
        return {"EXIF DateTimeOriginal": "definitely not a timestamp"}

    import tnv.ingest as ingest_mod
    monkeypatch.setattr(ingest_mod, "_read_exif", _mock_read_exif)
    out = _capture_time_from_image_exif(fake)
    assert out.tzinfo == timezone.utc
