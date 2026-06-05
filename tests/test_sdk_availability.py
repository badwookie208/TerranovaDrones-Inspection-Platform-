"""Tests for thermography.extract._sdk_availability.

Patch `_module_is_importable` directly so the find_spec probe is
swappable without actually installing or uninstalling vendor SDKs.
Same swap-point pattern PR γ of the camera-calibration arc
established (lesson: lazy imports + `patch.object` don't compose;
lift the probe into a swappable helper).
"""
from __future__ import annotations

import pytest

from thermography.extract import _sdk_availability
from thermography.extract._sdk_availability import (
    _VENDOR_TO_MODULE,
    check_sdk_available,
    required_module,
)


# --------------------------------------------------------------------------- #
# Drift guards                                                                 #
# --------------------------------------------------------------------------- #


def test_vendor_to_module_table_is_documented_set():
    """Drift guard — adding a vendor here without matching
    KNOWN_VENDORS in `_vendor_dispatch` produces a silent mismatch.
    Locked at three vendors per PR α'."""
    assert set(_VENDOR_TO_MODULE) == {"dji", "flir", "workswell"}


def test_dji_binding_is_community_wrapper():
    """The expected community wrapper for the DJI Thermal SDK is
    `dji_thermal_sdk` (PyPI). If we ever swap to an official binding
    or a different wrapper, that's a deliberate decision worth
    surfacing at review time."""
    assert _VENDOR_TO_MODULE["dji"] == "dji_thermal_sdk"


def test_flir_binding_is_flirpy():
    """flirpy (MIT) is the chosen FLIR binding per PR β' of the
    SDK-shim arc — open-source, on PyPI, no commercial license. A
    later swap to FLIR Atlas SDK is PR δ' work."""
    assert _VENDOR_TO_MODULE["flir"] == "flirpy"


def test_workswell_binding_is_none():
    """No public Python binding for Workswell today. PR α' documents
    this as 'defer until a customer fleet uses Workswell'."""
    assert _VENDOR_TO_MODULE["workswell"] is None


# --------------------------------------------------------------------------- #
# check_sdk_available                                                          #
# --------------------------------------------------------------------------- #


def test_check_returns_true_when_module_importable(monkeypatch):
    monkeypatch.setattr(
        _sdk_availability, "_module_is_importable", lambda _name: True
    )
    assert check_sdk_available("dji") is True
    assert check_sdk_available("flir") is True


def test_check_returns_false_when_module_not_importable(monkeypatch):
    monkeypatch.setattr(
        _sdk_availability, "_module_is_importable", lambda _name: False
    )
    assert check_sdk_available("dji") is False
    assert check_sdk_available("flir") is False


def test_check_returns_false_for_vendor_with_no_binding(monkeypatch):
    """Workswell maps to None — the probe is never called and the
    result is always False. Important: even if a future runtime
    happens to have a stub module named 'workswell' installed, this
    function returns False because the table says 'no binding wired'."""
    monkeypatch.setattr(
        _sdk_availability, "_module_is_importable", lambda _name: True
    )
    assert check_sdk_available("workswell") is False


def test_check_returns_false_for_unknown_vendor(monkeypatch):
    """Typo / future-vendor case. The function tolerates it (doesn't
    KeyError) and returns False so the caller can fall through to its
    own 'unknown vendor' handling."""
    monkeypatch.setattr(
        _sdk_availability, "_module_is_importable", lambda _name: True
    )
    assert check_sdk_available("canon") is False
    assert check_sdk_available("") is False


def test_check_passes_correct_module_name_per_vendor(monkeypatch):
    """Belt-and-braces: confirm the vendor → module name plumbing
    actually wires the right probe argument. A swapped pair (DJI's
    probe asking for flirpy or vice versa) would silently produce
    wrong-vendor availability results."""
    seen: list[str] = []

    def _capture(name: str) -> bool:
        seen.append(name)
        return True

    monkeypatch.setattr(_sdk_availability, "_module_is_importable", _capture)
    check_sdk_available("dji")
    check_sdk_available("flir")
    assert seen == ["dji_thermal_sdk", "flirpy"]


# --------------------------------------------------------------------------- #
# required_module                                                              #
# --------------------------------------------------------------------------- #


def test_required_module_returns_pypi_name():
    """The PypI module name is what the extractor's
    NotImplementedError message will tell the operator to install.
    Lock the names so a typo can't slip through."""
    assert required_module("dji") == "dji_thermal_sdk"
    assert required_module("flir") == "flirpy"
    assert required_module("workswell") is None
    assert required_module("unknown") is None


# --------------------------------------------------------------------------- #
# _module_is_importable (real probe)                                           #
# --------------------------------------------------------------------------- #


def test_module_is_importable_returns_true_for_stdlib():
    """Sanity check the real probe against a stdlib module that's
    guaranteed installed. Confirms find_spec is wired without
    actually depending on a vendor SDK being present."""
    from thermography.extract._sdk_availability import _module_is_importable
    assert _module_is_importable("json") is True


def test_module_is_importable_returns_false_for_nonexistent():
    """The probe returns False (not raises) for a module that
    isn't installed. This is the actual contract base + SDK-extras
    install postures depend on."""
    from thermography.extract._sdk_availability import _module_is_importable
    assert _module_is_importable("definitely_not_a_real_module_xyzzy") is False
