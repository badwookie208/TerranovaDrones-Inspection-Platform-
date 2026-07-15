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

import ctypes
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
    """PR α's "operator didn't enter a distance" None is normalised to the 0.0
    UNSET sentinel. 0.0 never reaches the SDK — verified against the real binary
    at PR ε', it rejects 0.0 with DIRP_ERROR_INVALID_PARAMS — so
    `_resolve_dji_measurement` substitutes the R-JPEG's embedded distance."""
    out = _build_dji_measurement_params(
        emissivity=0.88,
        distance_m=None,
        rh_percent=42.0,
        reflected_apparent_temp_c=24.0,
    )
    assert out["distance"] == 0.0


def test_dji_measurement_params_distance_zero_becomes_zero():
    """0.0 and negative distances normalise to the same 0.0 UNSET sentinel —
    neither is a real standoff."""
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
        return fake_celsius, {"measurement_applied": dict(measurement)}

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


def test_dji_run_inversion_without_native_binary_raises(tmp_path, monkeypatch):
    """`_run_dji_inversion` raises NotImplementedError when no native libdirp
    can be found — the posture for an operator who pip-installed
    dji_thermal_sdk but has neither DTAT nor a configured path.

    The no-binary posture is forced explicitly rather than relying on the test
    machine not having DTAT installed: PR ε' auto-discovers a DTAT-bundled
    libdirp, so a machine WITH DTAT would otherwise sail past the guard and fail
    somewhere else entirely. An environment-dependent test is worse than none.
    """
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(thermal_mod, "_configured_libdirp_path", lambda: None)
    monkeypatch.setattr(thermal_mod, "_discover_libdirp_path", lambda: None)

    with pytest.raises(NotImplementedError, match="native binary"):
        thermal_mod._run_dji_inversion(
            object(),  # sdk never gets used — we fail resolving the binary first
            fake,
            {"distance": 30.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
        )


# --------------------------------------------------------------------------- #
# libdirp resolution (PR ε')                                                    #
# --------------------------------------------------------------------------- #


def test_configured_libdirp_path_reads_toml(tmp_path, monkeypatch):
    """`~/.tnv/dji_sdk.toml`'s `libdirp_path` is the operator's override."""
    cfg = tmp_path / "dji_sdk.toml"
    cfg.write_text('libdirp_path = "C:/somewhere/libdirp.dll"\n', encoding="utf-8")
    monkeypatch.setattr(thermal_mod, "_dji_sdk_config_path", lambda: cfg)
    assert thermal_mod._configured_libdirp_path() == Path("C:/somewhere/libdirp.dll")


@pytest.mark.parametrize("content", ["", "other_key = 1", "libdirp_path = 42"])
def test_configured_libdirp_path_valid_toml_without_setting_is_none(
    tmp_path, monkeypatch, content
):
    """A file that parses but doesn't set a usable `libdirp_path` means 'not
    configured' — fall through to auto-discovery."""
    cfg = tmp_path / "dji_sdk.toml"
    cfg.write_text(content, encoding="utf-8")
    monkeypatch.setattr(thermal_mod, "_dji_sdk_config_path", lambda: cfg)
    assert thermal_mod._configured_libdirp_path() is None


@pytest.mark.parametrize(
    "content, encoding, label",
    [
        ("not: valid: toml: [", "utf-8", "syntax garbage"),
        # The natural Windows paste: TOML basic strings take backslash escapes,
        # so \U and \d are invalid. An operator will hit this on their first try.
        (r'libdirp_path = "C:\Users\me\libdirp.dll"', "utf-8", "windows paste"),
        # Notepad's "Unicode" save option is UTF-16 — tomllib decodes internally
        # and raises UnicodeDecodeError, which is NOT a TOMLDecodeError.
        ('libdirp_path = "C:/x/libdirp.dll"', "utf-16", "utf-16 file"),
    ],
)
def test_configured_libdirp_path_unparseable_raises(
    tmp_path, monkeypatch, content, encoding, label
):
    """A file we can't parse means 'configured wrong', NOT 'not configured'.

    Silently falling through to auto-discovery would hand the operator
    temperatures from a binary they didn't choose — they only wrote this file to
    pin a specific SDK build. A typo they can't see must not become a number
    they trust. (`test_..._valid_toml_without_setting_is_none` covers the
    genuinely-not-configured case that SHOULD fall through.)
    """
    cfg = tmp_path / "dji_sdk.toml"
    cfg.write_text(content, encoding=encoding)
    monkeypatch.setattr(thermal_mod, "_dji_sdk_config_path", lambda: cfg)
    with pytest.raises(NotImplementedError, match="dji_sdk.toml"):
        thermal_mod._configured_libdirp_path()


def test_configured_libdirp_path_missing_file_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(
        thermal_mod, "_dji_sdk_config_path", lambda: tmp_path / "nope.toml"
    )
    assert thermal_mod._configured_libdirp_path() is None


def test_resolve_libdirp_prefers_config_over_discovery(tmp_path, monkeypatch):
    """An explicit override wins over an installed DTAT — an operator who
    configured a specific SDK build meant it."""
    real = tmp_path / "libdirp.dll"
    real.write_bytes(b"\x00")
    discovered = tmp_path / "dtat" / "libdirp.dll"

    monkeypatch.setattr(thermal_mod, "_configured_libdirp_path", lambda: real)
    monkeypatch.setattr(thermal_mod, "_discover_libdirp_path", lambda: discovered)
    assert thermal_mod._resolve_libdirp_path() == real


def test_resolve_libdirp_configured_but_missing_raises_naming_the_path(
    tmp_path, monkeypatch
):
    """A configured path that doesn't exist is an operator typo — say so, and
    name the file we read it from. Silently falling back to auto-discovery would
    hide the typo and use a binary they didn't ask for."""
    ghost = tmp_path / "typo" / "libdirp.dll"
    monkeypatch.setattr(thermal_mod, "_configured_libdirp_path", lambda: ghost)
    monkeypatch.setattr(
        thermal_mod, "_discover_libdirp_path", lambda: tmp_path / "other.dll"
    )
    with pytest.raises(NotImplementedError, match="typo"):
        thermal_mod._resolve_libdirp_path()


def test_resolve_libdirp_falls_back_to_discovery(tmp_path, monkeypatch):
    found = tmp_path / "libdirp.dll"
    found.write_bytes(b"\x00")
    monkeypatch.setattr(thermal_mod, "_configured_libdirp_path", lambda: None)
    monkeypatch.setattr(thermal_mod, "_discover_libdirp_path", lambda: found)
    assert thermal_mod._resolve_libdirp_path() == found


def test_resolve_libdirp_nothing_found_hints_both_routes(monkeypatch):
    """The error must give a fresh-hire operator both ways out: install DTAT
    (zero setup) or configure a path. Strategic priority #2 — no env vars, no
    'go read the source'."""
    monkeypatch.setattr(thermal_mod, "_configured_libdirp_path", lambda: None)
    monkeypatch.setattr(thermal_mod, "_discover_libdirp_path", lambda: None)
    with pytest.raises(NotImplementedError) as exc:
        thermal_mod._resolve_libdirp_path()
    msg = str(exc.value)
    assert "Thermal Analysis Tool" in msg
    assert "dji_sdk.toml" in msg
    assert "libdirp_path" in msg


def test_discover_libdirp_finds_dtat_bundle(tmp_path, monkeypatch):
    """The DTAT layout we actually observed: DJI ships libdirp inside the
    Thermal Analysis Tool, so the common operator case needs zero setup."""
    dll = (
        tmp_path
        / "AppData/Local/DJI Thermal Analysis Tool 3/resources/app/dist"
        / "electron/renderer/dll_lib/x64-release/libdirp.dll"
    )
    dll.parent.mkdir(parents=True)
    dll.write_bytes(b"\x00")

    monkeypatch.setattr(thermal_mod.sys, "platform", "win32")
    monkeypatch.setattr(thermal_mod.Path, "home", staticmethod(lambda: tmp_path))
    assert thermal_mod._discover_libdirp_path() == dll


@pytest.mark.parametrize(
    "installed, expected",
    [
        (("3", "4"), "Tool 4"),
        # The one a lexicographic sort gets backwards: "Tool 10" < "Tool 3" as
        # strings. Loading the OLDER libdirp can mean a build predating
        # dirp_measure_ex, whose missing symbol surfaces as an opaque TypeError.
        (("3", "10"), "Tool 10"),
        (("3", "4", "10"), "Tool 10"),
        (("5.1", "5.10"), "Tool 5.10"),
    ],
)
def test_discover_libdirp_picks_highest_dtat_version(
    tmp_path, monkeypatch, installed, expected
):
    """Several DTAT versions installed → deterministic choice of the HIGHEST,
    by numeric version, not whatever sorts last as a string."""
    for version in installed:
        dll = (
            tmp_path
            / f"AppData/Local/DJI Thermal Analysis Tool {version}/resources/app"
            / "dist/electron/renderer/dll_lib/x64-release/libdirp.dll"
        )
        dll.parent.mkdir(parents=True)
        dll.write_bytes(b"\x00")

    monkeypatch.setattr(thermal_mod.sys, "platform", "win32")
    monkeypatch.setattr(thermal_mod.Path, "home", staticmethod(lambda: tmp_path))
    assert expected in str(thermal_mod._discover_libdirp_path())


def test_discover_libdirp_none_when_no_dtat(tmp_path, monkeypatch):
    monkeypatch.setattr(thermal_mod.sys, "platform", "win32")
    monkeypatch.setattr(thermal_mod.Path, "home", staticmethod(lambda: tmp_path))
    assert thermal_mod._discover_libdirp_path() is None


def test_discover_libdirp_is_windows_only(tmp_path, monkeypatch):
    """We only glob layouts we've actually seen. On Linux/macOS discovery finds
    nothing and the operator configures a path — an honest 'we don't know' beats
    probing invented paths."""
    monkeypatch.setattr(thermal_mod.sys, "platform", "linux")
    monkeypatch.setattr(thermal_mod.Path, "home", staticmethod(lambda: tmp_path))
    assert thermal_mod._discover_libdirp_path() is None


def test_ensure_dirp_dll_loaded_is_noop_when_already_loaded(monkeypatch):
    """The wrapper's `_libdirp` global is the loaded-or-not sentinel. Reloading
    the DLL for every one of ~2,000 frames would be pure waste."""

    class _Sdk:
        _libdirp = object()

        def set_dirp_dll(self, lib):  # pragma: no cover — must not be called
            raise AssertionError("should not reload an already-loaded binary")

    monkeypatch.setattr(
        thermal_mod, "_resolve_libdirp_path",
        lambda: (_ for _ in ()).throw(AssertionError("should not resolve")),
    )
    thermal_mod._ensure_dirp_dll_loaded(_Sdk())


def test_load_native_libdirp_oserror_becomes_actionable(tmp_path):
    """A file existing isn't a file loading — wrong arch (WinError 193) or a
    quarantined helper DLL (WinError 126) raises OSError from deep in ctypes.
    The operator must get this module's error surface, not a bare loader code."""
    not_a_dll = tmp_path / "libdirp.dll"
    not_a_dll.write_bytes(b"definitely not a shared library")
    with pytest.raises(NotImplementedError, match="could not"):
        thermal_mod._load_native_libdirp(not_a_dll)


def test_ensure_dirp_dll_loaded_loads_and_registers(tmp_path, monkeypatch):
    """The wrapper initialises `_libdirp` to "" — falsy — and resolves every
    dirp_* call off it, so we must hand it the LOADED object, not the path."""
    sentinel = object()
    registered = []

    class _Sdk:
        _libdirp = ""  # the wrapper's real initial value

        def set_dirp_dll(self, lib):
            registered.append(lib)

    dll = tmp_path / "libdirp.dll"
    monkeypatch.setattr(thermal_mod, "_resolve_libdirp_path", lambda: dll)
    monkeypatch.setattr(thermal_mod, "_load_native_libdirp", lambda p: sentinel)

    thermal_mod._ensure_dirp_dll_loaded(_Sdk())
    assert registered == [sentinel]


# --------------------------------------------------------------------------- #
# _run_dji_inversion — real ctypes call sequence against a faithful mock SDK    #
# --------------------------------------------------------------------------- #


class _Resolution(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int32), ("height", ctypes.c_int32)]


class _MeasurementParams(ctypes.Structure):
    """Mirrors the real `dirp_measurement_params_t` — four c_float fields."""

    _fields_ = [
        ("distance", ctypes.c_float),
        ("humidity", ctypes.c_float),
        ("emissivity", ctypes.c_float),
        ("reflection", ctypes.c_float),
    ]


class _Range(ctypes.Structure):
    _fields_ = [("min", ctypes.c_float), ("max", ctypes.c_float)]


class _ParamsRange(ctypes.Structure):
    """Mirrors `dirp_measurement_params_range_t` — a min/max pair per field."""

    _fields_ = [
        ("distance", _Range),
        ("humidity", _Range),
        ("emissivity", _Range),
        ("reflection", _Range),
    ]


#: The ranges + embedded values the REAL installed libdirp reports for a real
#: 2026-07-14 Permian M3T frame, measured 2026-07-15. Using the true numbers
#: keeps the fake honest about the constraint that actually bit: distance is
#: capped at 25 m and 0.0 is rejected.
_REAL_RANGES = {
    "distance": (1.0, 25.0),
    "humidity": (1.0, 100.0),
    "emissivity": (0.1, 1.0),
    "reflection": (-40.0, 100.0),
}
_REAL_EMBEDDED = {
    "distance": 5.0, "humidity": 50.0, "emissivity": 0.95, "reflection": 25.0,
}

#: Distinguishes "caller didn't override" from an explicit None meaning "the SDK
#: refuses to report this".
_USE_REAL = object()


class _FakeDjiSdk:
    """Stand-in for `dji_thermal_sdk.dji_sdk` using the REAL ctypes structs.

    Faithful enough to catch the mistakes that actually bit: byref vs direct
    handle, struct field order, buffer sizing, and dtype. `_libdirp` is preset
    truthy so `_ensure_dirp_dll_loaded` treats the binary as registered.
    """

    DIRP_SUCCESS = 0
    dirp_resolution_t = _Resolution
    dirp_measurement_params_t = _MeasurementParams
    dirp_measurement_params_range_t = _ParamsRange

    #: Value the fake "SDK" writes into the out-param handle, mimicking the real
    #: native call. Tests assert this exact value reaches dirp_destroy, which is
    #: what makes the byref-on-create contract observable.
    HANDLE_VALUE = 0xDEADBEEF

    def __init__(
        self, *, width, height, temps, fail_on=None,
        ranges=_USE_REAL, embedded=_USE_REAL,
    ):
        # `_USE_REAL` (not None) is the "use the real measured defaults" default,
        # so an explicit `embedded=None` unambiguously means "the SDK refuses to
        # report". Overloading None made the refusal test silently exercise the
        # happy path instead.
        self._libdirp = object()
        self.width, self.height, self.temps = width, height, temps
        self.fail_on = fail_on
        self.ranges = _REAL_RANGES if ranges is _USE_REAL else ranges
        self.embedded = _REAL_EMBEDDED if embedded is _USE_REAL else embedded
        self.calls: list[str] = []
        self.captured_params: dict | None = None
        self.measure_buffer_bytes: int | None = None
        self.destroyed_with = []

    def _ret(self, name: str) -> int:
        self.calls.append(name)
        return -7 if self.fail_on == name else self.DIRP_SUCCESS

    def dirp_create_from_rjpeg(self, data, size, ph):
        self.created_bytes = bytes(data)[:size]
        # The real SDK writes the handle through the pointer — so `ph` MUST be a
        # byref/pointer, not a bare c_void_p. Dereferencing it here is what makes
        # a dropped `byref()` fail loudly in tests instead of silently handing
        # native code a NULL to write through.
        ph._obj.value = self.HANDLE_VALUE
        return self._ret("dirp_create_from_rjpeg")

    def dirp_get_rjpeg_resolution(self, h, pres):
        pres._obj.width, pres._obj.height = self.width, self.height
        return self._ret("dirp_get_rjpeg_resolution")

    def dirp_get_measurement_params(self, h, pparams):
        if self.embedded is None or self.fail_on == "dirp_get_measurement_params":
            return -1
        p = pparams._obj
        for field, value in self.embedded.items():
            setattr(p, field, value)
        return self._ret("dirp_get_measurement_params")

    def dirp_get_measurement_params_range(self, h, pranges):
        if self.ranges is None or self.fail_on == "dirp_get_measurement_params_range":
            return -1
        r = pranges._obj
        for field, (lo, hi) in self.ranges.items():
            sub = getattr(r, field)
            sub.min, sub.max = lo, hi
        return self._ret("dirp_get_measurement_params_range")

    def dirp_set_measurement_params(self, h, pparams):
        p = pparams._obj
        self.captured_params = {
            "distance": p.distance, "humidity": p.humidity,
            "emissivity": p.emissivity, "reflection": p.reflection,
        }
        # The real SDK rejects out-of-range values with DIRP_ERROR_INVALID_PARAMS
        # (-3) — verified against the real binary: distance=0.0 and distance=30.0
        # both fail. Enforcing it here means a test that stops resolving params
        # correctly fails loudly instead of quietly passing bad values through.
        if self.ranges:
            for field, (lo, hi) in self.ranges.items():
                if not (lo <= self.captured_params[field] <= hi):
                    return -3
        return self._ret("dirp_set_measurement_params")

    def dirp_measure_ex(self, h, temps, size):
        self.measure_buffer_bytes = size
        for i, v in enumerate(self.temps):
            temps[i] = v
        return self._ret("dirp_measure_ex")

    def dirp_destroy(self, h):
        self.destroyed_with.append(h)
        self.calls.append("dirp_destroy")
        return self.DIRP_SUCCESS


def _frame(tmp_path) -> Path:
    f = tmp_path / "DJI_0001_T.JPG"
    f.write_bytes(b"\xff\xd8fake-rjpeg-bytes")
    return f


def test_run_dji_inversion_returns_float32_celsius(tmp_path):
    """The payoff: float32 °C straight out of `dirp_measure_ex`, shaped (H, W).

    Values chosen to look like the real validated frame (22.46–53.59 °C on a
    2026-07-14 Permian panel) — and to be catastrophically wrong if anyone
    reintroduces the old outline's `- 273.15`."""
    sdk = _FakeDjiSdk(width=3, height=2, temps=[22.46, 30.0, 40.5, 47.25, 53.59, 25.0])
    out, _ = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
    )
    assert out.dtype == np.float32
    assert out.shape == (2, 3)
    np.testing.assert_allclose(
        out, np.array([[22.46, 30.0, 40.5], [47.25, 53.59, 25.0]], dtype=np.float32),
        rtol=1e-6,
    )
    # No Kelvin term anywhere: a real panel reads tens of °C, not ~-236.
    assert out.min() > 0


def test_run_dji_inversion_call_sequence_and_cleanup(tmp_path):
    """Order matters: params must be set BEFORE measuring or the SDK measures
    with defaults, and the handle must always be destroyed."""
    sdk = _FakeDjiSdk(width=2, height=2, temps=[20.0, 21.0, 22.0, 23.0])
    thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
    )
    assert sdk.calls == [
        "dirp_create_from_rjpeg",
        "dirp_get_rjpeg_resolution",
        # Read the frame's embedded params + the SDK's valid ranges before
        # deciding what to set — that's what makes the embedded fallback real.
        "dirp_get_measurement_params",
        "dirp_get_measurement_params_range",
        "dirp_set_measurement_params",
        "dirp_measure_ex",
        "dirp_destroy",
    ]


def test_run_dji_inversion_creates_handle_via_byref(tmp_path):
    """`dirp_create_from_rjpeg` writes the handle THROUGH its third argument, so
    that argument must be a `byref` pointer. Passing the bare `c_void_p` would
    hand native code a NULL to write through — an access violation or silent
    heap corruption on real frames. The fake dereferences `ph`, so dropping the
    `byref()` raises here rather than passing quietly."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 5.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    # The handle the SDK populated is the one that came back to us.
    assert sdk.destroyed_with[0].value == _FakeDjiSdk.HANDLE_VALUE


def test_run_dji_inversion_destroys_handle_directly_not_byref(tmp_path):
    """The wrapper's `dirp_destroy(ph)` takes the handle ITSELF, unlike create.
    An earlier outline passed `byref(h)` here, which the SDK would read as a
    bogus handle — leaking the real one every frame, ~2,000 per flight."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 5.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert len(sdk.destroyed_with) == 1
    destroyed = sdk.destroyed_with[0]
    assert isinstance(destroyed, ctypes.c_void_p)  # not a CArgObject from byref
    assert destroyed.value == _FakeDjiSdk.HANDLE_VALUE


def test_run_dji_inversion_measurement_params_plumbed_as_floats(tmp_path):
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
    )
    assert sdk.captured_params == pytest.approx(
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
        rel=1e-6,
    )


def test_run_dji_inversion_sizes_buffer_as_float32(tmp_path):
    """Buffer must be w*h*4 bytes. Undersizing it is how you get a truncated
    read or a buffer overrun in native code."""
    sdk = _FakeDjiSdk(width=4, height=3, temps=[20.0] * 12)
    thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert sdk.measure_buffer_bytes == 4 * 3 * 4


def test_run_dji_inversion_passes_full_file_bytes(tmp_path):
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    frame = _frame(tmp_path)
    thermal_mod._run_dji_inversion(
        sdk, frame,
        {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert sdk.created_bytes == frame.read_bytes()


def test_run_dji_inversion_result_survives_buffer_release(tmp_path):
    """`np.frombuffer` is a VIEW onto the ctypes buffer, which dies with the
    call frame. Without the .copy() this array is a use-after-free that reads
    as garbage (or a segfault) once memory is reused."""
    sdk = _FakeDjiSdk(width=2, height=2, temps=[41.0, 42.0, 43.0, 44.0])
    out, _ = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert out.flags.owndata
    for _ in range(50):  # churn the allocator
        bytearray(4096)
    np.testing.assert_allclose(out.ravel(), [41.0, 42.0, 43.0, 44.0], rtol=1e-6)


@pytest.mark.parametrize(
    "failing_call",
    [
        "dirp_create_from_rjpeg",
        "dirp_get_rjpeg_resolution",
        "dirp_set_measurement_params",
        "dirp_measure_ex",
    ],
)
def test_run_dji_inversion_raises_on_any_sdk_error(tmp_path, failing_call):
    """Every SDK return code is checked. A silently-ignored failure means a
    zero-filled or stale temperature array flowing into severity classification
    and out to a customer report — wrong numbers are worse than no numbers."""
    sdk = _FakeDjiSdk(width=2, height=2, temps=[20.0] * 4, fail_on=failing_call)
    with pytest.raises(RuntimeError, match=failing_call):
        thermal_mod._run_dji_inversion(
            sdk, _frame(tmp_path),
            {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
        )


def test_run_dji_inversion_destroys_handle_even_when_measure_fails(tmp_path):
    """The try/finally must hold — a raise after create still frees the handle."""
    sdk = _FakeDjiSdk(width=2, height=2, temps=[20.0] * 4, fail_on="dirp_measure_ex")
    with pytest.raises(RuntimeError):
        thermal_mod._run_dji_inversion(
            sdk, _frame(tmp_path),
            {"distance": 5.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
        )
    assert len(sdk.destroyed_with) == 1


def test_run_dji_inversion_warns_but_does_not_raise_on_destroy_failure(
    tmp_path, caplog
):
    """A failing dirp_destroy leaks a native handle — ~2,000 frames a flight, so
    it must not be invisible. But it runs in a `finally`, so raising would mask
    the real error that sent us there. Warn, don't raise."""

    class _BadDestroy(_FakeDjiSdk):
        def dirp_destroy(self, h):
            super().dirp_destroy(h)
            return -1

    sdk = _BadDestroy(width=1, height=1, temps=[30.0])
    out, _ = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 5.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert out[0, 0] == pytest.approx(30.0)  # the good result still comes back
    assert "dirp_destroy failed" in caplog.text


def test_run_dji_inversion_destroy_failure_does_not_mask_real_error(tmp_path):
    """When measure fails AND destroy fails, the operator must see the measure
    error — the one that explains why there's no data."""

    class _BadDestroy(_FakeDjiSdk):
        def dirp_destroy(self, h):
            super().dirp_destroy(h)
            return -1

    sdk = _BadDestroy(width=1, height=1, temps=[30.0], fail_on="dirp_measure_ex")
    with pytest.raises(RuntimeError, match="dirp_measure_ex"):
        thermal_mod._run_dji_inversion(
            sdk, _frame(tmp_path),
            {"distance": 5.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
        )


def test_run_dji_inversion_rejects_nonsense_resolution(tmp_path):
    """A 0-pixel resolution would make a 0-byte buffer and reshape into an empty
    array — an empty 'valid' result is worse than a raise."""
    sdk = _FakeDjiSdk(width=0, height=0, temps=[])
    with pytest.raises(RuntimeError, match="resolution"):
        thermal_mod._run_dji_inversion(
            sdk, _frame(tmp_path),
            {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
        )


# --------------------------------------------------------------------------- #
# ctypes struct sizing — the pip wrapper's layouts are WRONG                    #
# --------------------------------------------------------------------------- #
#
# Measured against the real libdirp (DTAT 3) on 2026-07-15 by poisoning an
# over-allocated buffer and seeing how far the SDK wrote:
#   dirp_measurement_params_t        wrapper 16 B → SDK writes 20 B
#   dirp_measurement_params_range_t  wrapper 32 B → SDK writes 40 B
# The range overflow reliably segfaults the NEXT SDK call, while the offending
# call itself returns DIRP_SUCCESS with plausible values.

#: Bytes the real SDK writes. Anything smaller is a stack smash.
_SDK_PARAMS_BYTES = 20
_SDK_RANGE_BYTES = 40


def test_params_struct_is_large_enough_for_the_real_sdk():
    """Guard against 'simplifying' back to the wrapper's 16-byte struct."""
    size = ctypes.sizeof(thermal_mod._dji_params_struct_cls())
    assert size >= _SDK_PARAMS_BYTES


def test_range_struct_is_large_enough_for_the_real_sdk():
    """The wrapper's 32-byte range struct is what actually crashed us."""
    size = ctypes.sizeof(thermal_mod._dji_range_struct_cls())
    assert size >= _SDK_RANGE_BYTES


def test_structs_are_padded_beyond_the_known_sdk_layout():
    """Padding is the only defence against a future SDK growing a field: the
    native code writes its full struct regardless of what we allocated, and we
    find out via a segfault two calls later. Slack is cheap; a stack smash in a
    2,000-frame batch is not."""
    assert ctypes.sizeof(thermal_mod._dji_params_struct_cls()) > _SDK_PARAMS_BYTES
    assert ctypes.sizeof(thermal_mod._dji_range_struct_cls()) > _SDK_RANGE_BYTES


def test_we_do_not_use_the_wrappers_undersized_structs():
    """Drift guard with teeth: if someone swaps our layout back for
    `dji_sdk.dirp_measurement_params_t`, this catches it without needing the
    native binary installed. The wrapper's own sizes are the bug."""
    pytest.importorskip("dji_thermal_sdk")
    from dji_thermal_sdk import dji_sdk

    # The wrapper really is too small — if this ever fails, upstream fixed it
    # and we can reconsider using their types.
    assert ctypes.sizeof(dji_sdk.dirp_measurement_params_t) < _SDK_PARAMS_BYTES
    assert ctypes.sizeof(dji_sdk.dirp_measurement_params_range_t) < _SDK_RANGE_BYTES


# --------------------------------------------------------------------------- #
# _resolve_dji_measurement — operator → embedded → clamp                        #
# --------------------------------------------------------------------------- #


def test_resolve_measurement_unset_distance_uses_embedded(tmp_path):
    """THE bug PR ε' found against real hardware: `distance=0.0` (our documented
    "operator entered nothing" sentinel) is REJECTED by the real SDK with
    DIRP_ERROR_INVALID_PARAMS — every frame of a no-distance flight would have
    failed. The old docstring claimed the SDK falls back to the embedded default;
    it does not. We do it, so the claim is finally true."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    _, prov = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    # The frame's own embedded distance, not the rejected 0.0.
    assert sdk.captured_params["distance"] == pytest.approx(_REAL_EMBEDDED["distance"])
    assert prov["measurement_sources"]["distance"] == "embedded"


def test_resolve_measurement_operator_distance_wins_over_embedded(tmp_path):
    """A real operator-supplied standoff must beat the frame's embedded default —
    the embedded value is DJI's guess, not a measurement."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    _, prov = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
    )
    assert sdk.captured_params["distance"] == pytest.approx(23.0)
    assert prov["measurement_sources"]["distance"] == "operator"


@pytest.mark.parametrize(
    "field, value, expected",
    [
        # DJI caps distance at 25 m — a switchyard standoff can exceed it.
        ("distance", 40.0, 25.0),
        ("humidity", 0.0, 1.0),
        ("emissivity", 0.05, 0.1),
        ("reflection", 150.0, 100.0),
    ],
)
def test_resolve_measurement_clamps_out_of_range(tmp_path, field, value, expected):
    """Out-of-range values clamp to the SDK's advertised limit rather than
    hard-failing the frame. DJI's 25 m distance cap is a model limit, not a
    physical one; failing every frame would mean no inspection at all."""
    measurement = {
        "distance": 10.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0,
    }
    measurement[field] = value
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    _, prov = thermal_mod._run_dji_inversion(sdk, _frame(tmp_path), measurement)

    assert sdk.captured_params[field] == pytest.approx(expected)
    assert "clamped" in prov["measurement_sources"][field]


def test_resolve_measurement_clamping_is_logged_not_silent(tmp_path, caplog):
    """Clamping changes the physics the temperatures were derived under. It's the
    right call over failing the flight, but it must never be invisible."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 40.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert "clamping" in caplog.text.lower()
    assert "DJI_0001_T.JPG" in caplog.text  # names the frame


def test_resolve_measurement_in_range_values_untouched(tmp_path):
    """No clamping, no substitution, no provenance noise for a normal flight."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    _, prov = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
    )
    assert sdk.captured_params == pytest.approx(
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
        rel=1e-6,
    )
    assert set(prov["measurement_sources"].values()) == {"operator"}


def test_resolve_measurement_survives_sdk_refusing_to_report(tmp_path):
    """If the SDK won't report embedded params or ranges, fall back to the
    operator's values and let `dirp_set_measurement_params` reject anything bad
    — degrade to the loud path, never to a guess."""
    sdk = _FakeDjiSdk(
        width=1, height=1, temps=[30.0], ranges=None, embedded=None,
    )
    _, prov = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 23.0, "humidity": 30.0, "emissivity": 0.85, "reflection": 35.0},
    )
    assert sdk.captured_params["distance"] == pytest.approx(23.0)
    assert prov["measurement_sources"]["distance"] == "operator"


def test_resolve_measurement_unset_distance_with_no_embedded_is_recorded(tmp_path):
    """Worst case — operator gave nothing AND the SDK won't report embedded
    params. The range clamp lifts 0.0 to the 1 m floor, and provenance says the
    distance was never really known rather than implying someone chose 1 m."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0], embedded=None)
    _, prov = thermal_mod._run_dji_inversion(
        sdk, _frame(tmp_path),
        {"distance": 0.0, "humidity": 50.0, "emissivity": 0.88, "reflection": 25.0},
    )
    assert sdk.captured_params["distance"] == pytest.approx(1.0)
    assert prov["measurement_sources"]["distance"] == "unset+clamped"


def test_applied_measurement_reaches_provenance(tmp_path, monkeypatch):
    """The report's IEC TS 62446-3 provenance should record what the measurement
    was ACTUALLY made with, not what the operator asked for — they differ
    whenever a value was substituted or clamped."""
    sdk = _FakeDjiSdk(width=1, height=1, temps=[30.0])
    monkeypatch.setattr(thermal_mod, "_load_dji_sdk_handle", lambda: sdk)

    _, provenance, _ = _invert_dji_radiometric(
        _frame(tmp_path),
        emissivity=0.88,
        distance_m=None,          # operator entered nothing
        reflected_apparent_temp_c=25.0,
        rh_percent=50.0,
    )
    assert provenance["measurement_applied"]["distance"] == pytest.approx(
        _REAL_EMBEDDED["distance"]
    )
    assert provenance["measurement_sources"]["distance"] == "embedded"
    assert provenance["vendor"] == "dji"


def test_dji_invert_end_to_end_through_real_run_inversion(tmp_path, monkeypatch):
    """`_invert_dji_radiometric` → `_run_dji_inversion` with only the SDK module
    swapped: the params helper's output reaches the C struct unmangled, and °C
    comes back out. Covers the seam the older test mocked away."""
    sdk = _FakeDjiSdk(width=2, height=1, temps=[33.3, 44.4])
    monkeypatch.setattr(thermal_mod, "_load_dji_sdk_handle", lambda: sdk)

    data, provenance, capture_t = _invert_dji_radiometric(
        _frame(tmp_path),
        emissivity=0.85,
        distance_m=23.0,
        reflected_apparent_temp_c=35.0,
        rh_percent=30.0,
    )
    np.testing.assert_allclose(data.ravel(), [33.3, 44.4], rtol=1e-6)
    assert provenance["vendor"] == "dji"
    assert capture_t.tzinfo == timezone.utc
    assert sdk.captured_params["emissivity"] == pytest.approx(0.85)
    assert sdk.captured_params["distance"] == pytest.approx(23.0)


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
