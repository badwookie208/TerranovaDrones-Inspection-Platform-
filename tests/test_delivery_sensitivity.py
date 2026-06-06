"""Tests for tnv.delivery.sensitivity — extracted from
terranova_operator.services.calibration_narrator at PR δ''.1 of the
adaptive-assistant arc so both the calibration narrator and the
new assistant_context module share a single source of truth for
vertical → class mapping.

Coverage:
- Each vertical maps to the right default class.
- Unknown vertical falls through to DEFAULT_SENSITIVITY_CLASS.
- Explicit [security].sensitivity_class field overrides vertical
  default.
- Pure function: no IO, no side effects.
- Robust to garbage input (non-dict sections, non-string vertical,
  etc.).
"""
from __future__ import annotations

import pytest

from tnv.delivery.sensitivity import (
    DEFAULT_SENSITIVITY_CLASS,
    VERTICAL_SENSITIVITY_DEFAULT,
    resolve_sensitivity_class_for_site,
)


def _cfg(vertical: str | None = None,
         sensitivity_override: str | None = None) -> dict:
    cfg: dict = {}
    if vertical is not None:
        cfg["identity"] = {"vertical": vertical}
    if sensitivity_override is not None:
        cfg["security"] = {"sensitivity_class": sensitivity_override}
    return cfg


@pytest.mark.parametrize(
    "vertical,expected",
    list(VERTICAL_SENSITIVITY_DEFAULT.items()),
)
def test_each_vertical_maps_to_documented_class(vertical, expected):
    assert resolve_sensitivity_class_for_site(_cfg(vertical=vertical)) == expected


def test_unknown_vertical_falls_back_to_default():
    assert resolve_sensitivity_class_for_site(_cfg(vertical="unknown_vertical")) == DEFAULT_SENSITIVITY_CLASS


def test_explicit_security_override_wins():
    assert resolve_sensitivity_class_for_site(
        _cfg(vertical="solar", sensitivity_override="BCSI")
    ) == "BCSI"


def test_empty_cfg_returns_default():
    assert resolve_sensitivity_class_for_site({}) == DEFAULT_SENSITIVITY_CLASS


def test_non_dict_sections_fall_through():
    """Robustness: a malformed cfg with non-dict sections shouldn't
    crash the resolver."""
    cfg = {"identity": "not a dict", "security": ["not", "a", "dict"]}
    assert resolve_sensitivity_class_for_site(cfg) == DEFAULT_SENSITIVITY_CLASS


def test_non_string_vertical_falls_through():
    cfg = {"identity": {"vertical": 12345}}
    assert resolve_sensitivity_class_for_site(cfg) == DEFAULT_SENSITIVITY_CLASS


def test_empty_security_override_does_not_short_circuit():
    """Empty-string override is treated as missing per the
    three-layer pattern PR α of YoY established."""
    cfg = {"identity": {"vertical": "solar"},
           "security": {"sensitivity_class": "   "}}
    assert resolve_sensitivity_class_for_site(cfg) == "farmer_confidential"


def test_pure_function_no_mutation():
    """The resolver must not mutate its input."""
    cfg = {"identity": {"vertical": "solar"}, "security": {"sensitivity_class": "public"}}
    snapshot = dict(cfg)
    snapshot["identity"] = dict(cfg["identity"])
    snapshot["security"] = dict(cfg["security"])
    resolve_sensitivity_class_for_site(cfg)
    assert cfg == snapshot
