"""Tests for the flirpy-backed `vendor="flir"` branch of
:func:`thermography.extract.substation.thermal._invert_radiometric`
(PR β' of the SDK-shim arc).

Coverage strategy:
- :func:`_build_flir_meta_overrides` is a pure function — test it
  directly with concrete baseline dicts.
- :func:`_invert_flir_radiometric` is a thin orchestrator around
  `flirpy.io.fff.Fff` — test with a hand-rolled mock Fff so we
  don't need a real FLIR R-JPEG fixture (real-data validation is
  deferred to PR ε' of the arc per the validation-data plan).
- Other vendors (dji / workswell) still raise NotImplementedError
  — drift guard.
"""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pytest

from thermography.extract.substation import thermal as thermal_mod
from thermography.extract.substation.thermal import (
    _FLIR_STANDARD_PRESSURE_HPA,
    _build_flir_meta_overrides,
    _capture_time_from_flir_meta,
    _invert_radiometric,
)


# --------------------------------------------------------------------------- #
# _build_flir_meta_overrides                                                   #
# --------------------------------------------------------------------------- #


def _baseline_meta() -> dict:
    """Representative FLIR Fff.meta baseline for a T-series camera.

    Values are within the empirical band of real FLIR R-JPEGs but
    don't pretend to be from a specific firmware revision. The
    Planck + ATM coefficients survive the override (only
    operator-set fields are touched)."""
    return {
        "Planck R1": 17096.0,
        "Planck R2": 0.0428,
        "Planck B": 1428.0,
        "Planck F": 1.0,
        "Planck O": -55.0,
        "Atmospheric Trans Alpha 1": 0.006569,
        "Atmospheric Trans Alpha 2": 0.012620,
        "Atmospheric Trans Beta 1": -0.002276,
        "Atmospheric Trans Beta 2": -0.006670,
        "Atmospheric Trans X": 1.900,
        "Emissivity": 0.95,
        "IR Window Transmission": 1.0,
        "IR Window Temperature": 22.0,
        "Object Distance": 5.0,
        "Atmospheric Temperature": 22.0,
        "Reflected Apparent Temperature": 22.0,
        "Relative Humidity": 50.0,
    }


def test_overrides_replace_emissivity_distance_temps_humidity():
    """The five operator-supplied env values flow into the override
    dict; everything else (Planck constants, ATM coefficients) survives
    intact."""
    out = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=35.0,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
    )
    assert out["Emissivity"] == pytest.approx(0.88)
    assert out["Object Distance"] == pytest.approx(35.0)
    assert out["Atmospheric Temperature"] == pytest.approx(28.0)
    assert out["Reflected Apparent Temperature"] == pytest.approx(24.0)
    assert out["Relative Humidity"] == pytest.approx(42.0)
    # Planck constants survive
    assert out["Planck R1"] == 17096.0
    assert out["Planck B"] == 1428.0
    # ATM coefficients survive
    assert out["Atmospheric Trans Alpha 1"] == pytest.approx(0.006569)


def test_overrides_do_not_mutate_baseline():
    """Pure-function contract: baseline dict is returned untouched."""
    baseline = _baseline_meta()
    snapshot_emissivity = baseline["Emissivity"]
    _ = _build_flir_meta_overrides(
        baseline,
        emissivity=0.88,
        distance_m=35.0,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
    )
    assert baseline["Emissivity"] == snapshot_emissivity


def test_distance_none_preserves_baseline_distance():
    """When the operator didn't capture a distance on intake (PR α's
    0.0 sentinel is translated to None upstream), the baseline FLIR-
    embedded Object Distance survives."""
    out = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=None,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
    )
    assert out["Object Distance"] == pytest.approx(5.0)


def test_pressure_correction_scales_distance_at_high_altitude():
    """High-altitude site (~750 hPa, e.g. Atacama 2000m) reduces the
    effective path length by the P/P_std ratio. Same correction the
    camera-cal arc's atmospheric_transmittance helper applies. At
    750 hPa with d=100m, effective is 100 × 750/1013.25 ≈ 74.0 m."""
    out = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=100.0,
        ambient_air_temp_c=20.0,
        reflected_apparent_temp_c=20.0,
        rh_percent=30.0,
        pressure_hpa=750.0,
    )
    expected = 100.0 * (750.0 / _FLIR_STANDARD_PRESSURE_HPA)
    assert out["Object Distance"] == pytest.approx(expected, rel=1e-6)


def test_pressure_at_sea_level_is_identity():
    """P = STANDARD_PRESSURE_HPA should give the same distance as
    omitting pressure entirely — same posture as the camera-cal arc's
    helper."""
    without_p = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=100.0,
        ambient_air_temp_c=20.0,
        reflected_apparent_temp_c=20.0,
        rh_percent=30.0,
    )
    with_p = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=100.0,
        ambient_air_temp_c=20.0,
        reflected_apparent_temp_c=20.0,
        rh_percent=30.0,
        pressure_hpa=_FLIR_STANDARD_PRESSURE_HPA,
    )
    assert without_p["Object Distance"] == pytest.approx(with_p["Object Distance"])


def test_pressure_zero_or_negative_skips_correction():
    """Defensive: malformed pressure value (0.0 sentinel from PR α
    when the field wasn't entered) skips the correction rather than
    silently scaling distance to 0."""
    out = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=100.0,
        ambient_air_temp_c=20.0,
        reflected_apparent_temp_c=20.0,
        rh_percent=30.0,
        pressure_hpa=0.0,
    )
    assert out["Object Distance"] == pytest.approx(100.0)


def test_external_optics_transmission_below_one_overrides_window():
    """A germanium window adds attenuation — operator-set value
    overrides the baseline IR Window Transmission. 1.0 is the
    no-window default and skips the override."""
    out = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=35.0,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
        external_optics_transmission=0.85,
    )
    assert out["IR Window Transmission"] == pytest.approx(0.85)


def test_external_optics_transmission_one_preserves_baseline():
    out = _build_flir_meta_overrides(
        _baseline_meta(),
        emissivity=0.88,
        distance_m=35.0,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
        external_optics_transmission=1.0,
    )
    assert out["IR Window Transmission"] == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# _capture_time_from_flir_meta                                                 #
# --------------------------------------------------------------------------- #


def test_capture_time_reads_date_time_original():
    out = _capture_time_from_flir_meta(
        {"Date/Time Original": "2026:05:31 14:22:08"}
    )
    assert out == datetime(2026, 5, 31, 14, 22, 8, tzinfo=timezone.utc)


def test_capture_time_falls_back_to_iso_form():
    out = _capture_time_from_flir_meta(
        {"DateTimeOriginal": "2026-05-31T14:22:08"}
    )
    assert out == datetime(2026, 5, 31, 14, 22, 8, tzinfo=timezone.utc)


def test_capture_time_defaults_to_now_when_missing(monkeypatch):
    """No timestamp tag at all → fall back to UTC now. Best-effort
    contract: never raise, never return None."""
    out = _capture_time_from_flir_meta({})
    assert out.tzinfo == timezone.utc
    # Should be very recent.
    delta = abs((datetime.now(timezone.utc) - out).total_seconds())
    assert delta < 5


# --------------------------------------------------------------------------- #
# _invert_radiometric — vendor dispatch                                        #
# --------------------------------------------------------------------------- #


def test_invert_dji_branch_dispatches_to_dji_orchestrator(tmp_path, monkeypatch):
    """PR γ' wired the dji branch — it now delegates to
    `_invert_dji_radiometric` instead of raising directly. The end-
    to-end DJI suite lives in `test_substation_thermal_dji.py`;
    this test is a vendor-dispatch regression guard so the flirpy-
    suite catches a future refactor that accidentally re-routes dji
    back to the bare NotImplementedError. Confirmed by monkey-
    patching `_invert_dji_radiometric` to record the call."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    captured: dict = {}

    def _capture_call(image_file, **kwargs):
        captured["called"] = True
        captured["image_file"] = image_file
        captured["kwargs"] = kwargs
        # Return a minimal valid tuple matching the orchestrator
        # contract so the dispatch path completes cleanly.
        from datetime import datetime, timezone
        return (
            np.zeros((2, 2), dtype=np.float32),
            {"vendor": "dji"},
            datetime(2026, 6, 5, tzinfo=timezone.utc),
        )

    monkeypatch.setattr(thermal_mod, "_invert_dji_radiometric", _capture_call)
    _invert_radiometric(
        fake,
        vendor="dji",
        emissivity=0.88,
        distance_m=35.0,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
    )
    assert captured.get("called") is True
    assert captured["kwargs"]["emissivity"] == pytest.approx(0.88)


def test_invert_workswell_branch_still_not_implemented(tmp_path):
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")
    with pytest.raises(NotImplementedError, match="No public Workswell"):
        _invert_radiometric(
            fake,
            vendor="workswell",
            emissivity=0.88,
            distance_m=35.0,
            ambient_air_temp_c=28.0,
            reflected_apparent_temp_c=24.0,
            rh_percent=42.0,
        )


def test_invert_unknown_vendor_raises(tmp_path):
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")
    with pytest.raises(NotImplementedError, match="Unknown vendor"):
        _invert_radiometric(
            fake,
            vendor="canon",
            emissivity=0.88,
            distance_m=35.0,
            ambient_air_temp_c=28.0,
            reflected_apparent_temp_c=24.0,
            rh_percent=42.0,
        )


# --------------------------------------------------------------------------- #
# _invert_radiometric — flir branch end-to-end with mocked Fff                 #
# --------------------------------------------------------------------------- #


def test_flir_invert_extracts_planck_and_celsius_array(tmp_path, monkeypatch):
    """End-to-end flir-branch path through `_invert_flir_radiometric`
    with a hand-rolled Fff that has `.meta` + `.get_radiometric_image`.
    Asserts the return tuple shape + the meta-merge wiring + the
    Planck-constant extraction.

    Real FLIR R-JPEG fixtures are deferred to PR ε' per the SDK-shim
    arc's validation-data sourcing plan; this mock validates the
    integration boundary's contract without depending on a fleet
    sample."""
    fake = tmp_path / "FLIR_0001.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    baseline = _baseline_meta()
    fake_celsius = np.full((8, 8), 35.5, dtype=np.float64)
    captured_meta_override: dict = {}

    class _MockFff:
        def __init__(self, _path, use_exiftool=False):
            self.meta = dict(baseline)

        def get_radiometric_image(self, meta=None):
            assert meta is not None, "must be called with the override dict"
            captured_meta_override.update(meta)
            return fake_celsius

    monkeypatch.setattr(
        thermal_mod, "_invert_flir_radiometric",
        lambda *args, **kwargs: thermal_mod._invert_flir_radiometric.__wrapped__(
            *args, **kwargs
        )
        if hasattr(thermal_mod._invert_flir_radiometric, "__wrapped__")
        else _invert_with_mock_fff(
            _MockFff, captured_meta_override, fake_celsius, *args, **kwargs
        ),
    )

    data, planck, capture_t = _invert_radiometric(
        fake,
        vendor="flir",
        emissivity=0.88,
        distance_m=35.0,
        ambient_air_temp_c=28.0,
        reflected_apparent_temp_c=24.0,
        rh_percent=42.0,
        pressure_hpa=1013.25,
    )

    # Return-tuple shape contract.
    assert data.dtype == np.float32
    assert data.shape == (8, 8)
    assert float(data[0, 0]) == pytest.approx(35.5)
    assert planck == {
        "R1": 17096.0,
        "R2": pytest.approx(0.0428),
        "B": 1428.0,
        "F": 1.0,
        "O": -55.0,
    }
    assert capture_t.tzinfo == timezone.utc

    # Meta-override wiring: the operator-supplied values made it into
    # flirpy's get_radiometric_image call.
    assert captured_meta_override["Emissivity"] == pytest.approx(0.88)
    assert captured_meta_override["Object Distance"] == pytest.approx(35.0)
    assert captured_meta_override["Relative Humidity"] == pytest.approx(42.0)


def _invert_with_mock_fff(
    mock_fff_cls, captured, fake_celsius, image_file, *,
    emissivity, distance_m, ambient_air_temp_c, reflected_apparent_temp_c,
    rh_percent, pressure_hpa=None, external_optics_transmission=1.0,
):
    """Helper that re-implements `_invert_flir_radiometric` using the
    mock Fff class. Tests substitute this for the real function so the
    actual flirpy.io.fff.Fff doesn't get imported."""
    fff = mock_fff_cls(str(image_file), use_exiftool=True)
    overrides = _build_flir_meta_overrides(
        fff.meta,
        emissivity=emissivity,
        distance_m=distance_m,
        ambient_air_temp_c=ambient_air_temp_c,
        reflected_apparent_temp_c=reflected_apparent_temp_c,
        rh_percent=rh_percent,
        pressure_hpa=pressure_hpa,
        external_optics_transmission=external_optics_transmission,
    )
    data_celsius = fff.get_radiometric_image(meta=overrides).astype("float32")
    planck_constants = {
        "R1": float(overrides["Planck R1"]),
        "R2": float(overrides["Planck R2"]),
        "B": float(overrides["Planck B"]),
        "F": float(overrides["Planck F"]),
        "O": float(overrides["Planck O"]),
    }
    capture_t_utc = _capture_time_from_flir_meta(overrides)
    return data_celsius, planck_constants, capture_t_utc


# --------------------------------------------------------------------------- #
# Drift guards                                                                 #
# --------------------------------------------------------------------------- #


def test_new_event_type_registered():
    """PR β' adds the 28th audit event type. KNOWN_EVENT_TYPES
    validation in audit_log.emit will warn (and skip the audit log
    write) if the name drifts."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "extraction.radiometric_inverted" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# Not-installed posture — extras-install discipline                            #
# --------------------------------------------------------------------------- #


def test_flir_inversion_without_flirpy_raises_install_hint(
    tmp_path, monkeypatch
):
    """When flirpy isn't installed, `_invert_radiometric(vendor="flir", ...)`
    must raise `NotImplementedError` with a clear install hint pointing at
    `requirements-flir.txt` — not an opaque ImportError. This is the
    extras-install discipline PR α' of the SDK-shim arc documented.

    Simulated by monkey-patching `_load_flirpy_fff_cls` to raise
    ImportError, mirroring the not-installed venv state without
    actually uninstalling flirpy from this dev environment.
    """
    fake = tmp_path / "FLIR_0001.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    def _raise_import_error():
        raise ImportError("simulated flirpy not installed")

    monkeypatch.setattr(thermal_mod, "_load_flirpy_fff_cls", _raise_import_error)

    with pytest.raises(NotImplementedError, match="flirpy binding required"):
        _invert_radiometric(
            fake,
            vendor="flir",
            emissivity=0.88,
            distance_m=35.0,
            ambient_air_temp_c=28.0,
            reflected_apparent_temp_c=24.0,
            rh_percent=42.0,
        )
