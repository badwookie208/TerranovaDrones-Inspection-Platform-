"""
Unit tests for tnv.agriculture (agriculture pipeline orchestrator).

Coverage:
  - Publishability gates.
  - _require_agriculture_cfg: every missing-key error path + happy paths
    for each modality (multispectral / hyperspectral / rgb).
  - _resolve_path, _cross_check, _data_classification_cross_check.
  - _build_ambient, _build_field_context (with date / ISO-string handling
    for planting_date_utc), _build_calibration (with modality-specific
    fold-ins of multispectral / hyperspectral / rgb keys).
  - _build_unpublishable_reasons: every branch. NOTE: farmer_confidential
    data_classification is the SAFE DEFAULT here and does NOT block
    publishability (different from substation's NERC CIP gate).
  - CLI smoke.

Skipped: full run() end-to-end (real extractors).
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from tnv import agriculture as a_mod
from tnv.agriculture import (
    PUBLISHABLE_EXTRACTOR_SUFFIXES,
    PUBLISHABLE_STAGE_SUFFIXES,
    _build_ambient,
    _build_calibration,
    _build_field_context,
    _build_unpublishable_reasons,
    _cross_check,
    _data_classification_cross_check,
    _is_publishable_extractor_version,
    _is_publishable_model_version,
    _require_agriculture_cfg,
    _resolve_path,
    cli,
)


# --------------------------------------------------------------------------- #
# Publishability                                                               #
# --------------------------------------------------------------------------- #


def test_publishable_stage_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_STAGE_SUFFIXES == ("-prod",)


def test_publishable_extractor_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_EXTRACTOR_SUFFIXES == ("-prod",)


@pytest.mark.parametrize(
    "mv,expected",
    [
        ("agriculture_crop_stress-0.1.0-prod", True),
        ("agriculture_crop_stress-0.1.0-scaffold", False),
        ("ag-0.1.0-prod+refine:vigor-0.1.0-prod", True),
        ("ag-0.1.0-prod+refine:vigor-0.1.0-scaffold", False),
    ],
)
def test_is_publishable_model_version_matrix(mv: str, expected: bool) -> None:
    assert _is_publishable_model_version(mv) is expected


def test_is_publishable_extractor_version() -> None:
    assert _is_publishable_extractor_version("ag-0.1.0-prod") is True
    assert _is_publishable_extractor_version("ag-0.1.0-scaffold") is False


# --------------------------------------------------------------------------- #
# _require_agriculture_cfg                                                     #
# --------------------------------------------------------------------------- #


def _valid_cfg(modality: str = "multispectral") -> dict:
    mod_block: dict
    if modality == "multispectral":
        mod_block = {
            "ortho_path": "raw/ms.tif",
            "panel_reflectance_image_path": "raw/panel.tif",
        }
    elif modality == "hyperspectral":
        mod_block = {
            "cube_path": "raw/cube.tif",
            "wavelength_cal_path": "raw/wl.json",
            "panel_reflectance_cube_path": "raw/panel_cube.tif",
        }
    elif modality == "rgb":
        mod_block = {"ortho_path": "raw/rgb.tif"}
    else:
        raise ValueError(modality)
    return {
        "agriculture": {
            "modality": modality,
            "tenant_id": "tenant-x",
            "site_id": "site-x",
            "mission_id": "mis-1",
            "field_name": "North 40",
            "field_context": {"crop_type": "corn"},
            "ambient": {
                "air_temp_c": 25.0, "rh_percent": 50.0,
                "pressure_hpa": 1013.0, "wind_avg_m_per_s": 2.0,
            },
            "calibration": {
                "sensor_calibration_id": "cal-1",
                "calibration_date_utc": "2026-05-01T00:00:00+00:00",
                "camera_model": "MicaSense-RedEdge",
            },
            modality: mod_block,
        }
    }


@pytest.mark.parametrize("modality", ["multispectral", "hyperspectral", "rgb"])
def test_require_agriculture_cfg_happy_path(modality: str) -> None:
    acfg = _require_agriculture_cfg(_valid_cfg(modality))
    assert acfg["modality"] == modality


def test_require_agriculture_cfg_missing_block() -> None:
    with pytest.raises(KeyError, match=r"\[agriculture\] section is missing"):
        _require_agriculture_cfg({})


@pytest.mark.parametrize(
    "missing", ["modality", "tenant_id", "site_id", "mission_id", "field_name"],
)
def test_require_agriculture_cfg_missing_required_key(missing: str) -> None:
    cfg = _valid_cfg()
    del cfg["agriculture"][missing]
    with pytest.raises(KeyError, match=missing):
        _require_agriculture_cfg(cfg)


def test_require_agriculture_cfg_unknown_modality() -> None:
    cfg = _valid_cfg()
    cfg["agriculture"]["modality"] = "future_modality"
    with pytest.raises(KeyError, match="is not valid"):
        _require_agriculture_cfg(cfg)


def test_require_agriculture_cfg_missing_modality_sub_table() -> None:
    cfg = _valid_cfg("rgb")
    del cfg["agriculture"]["rgb"]
    with pytest.raises(KeyError, match="rgb"):
        _require_agriculture_cfg(cfg)


def test_require_agriculture_cfg_missing_modality_path_key() -> None:
    cfg = _valid_cfg("hyperspectral")
    del cfg["agriculture"]["hyperspectral"]["cube_path"]
    with pytest.raises(KeyError, match="cube_path"):
        _require_agriculture_cfg(cfg)


def test_require_agriculture_cfg_missing_field_context_crop_type() -> None:
    cfg = _valid_cfg()
    del cfg["agriculture"]["field_context"]["crop_type"]
    with pytest.raises(KeyError, match="crop_type"):
        _require_agriculture_cfg(cfg)


@pytest.mark.parametrize("missing", ["air_temp_c", "rh_percent", "pressure_hpa", "wind_avg_m_per_s"])
def test_require_agriculture_cfg_missing_ambient_key(missing: str) -> None:
    cfg = _valid_cfg()
    del cfg["agriculture"]["ambient"][missing]
    with pytest.raises(KeyError, match=missing):
        _require_agriculture_cfg(cfg)


# --------------------------------------------------------------------------- #
# Path resolution + cross-checks                                               #
# --------------------------------------------------------------------------- #


def test_resolve_path_absolute_pass_through(tmp_path) -> None:
    assert _resolve_path(tmp_path / "abs", tmp_path / "site") == tmp_path / "abs"


def test_resolve_path_relative_joins(tmp_path) -> None:
    site = tmp_path / "site"
    assert _resolve_path("raw/x.tif", site) == site / "raw" / "x.tif"


def test_cross_check_equal_passes() -> None:
    _cross_check("tenant_id", "tenant-x", "tenant-x")


def test_cross_check_unequal_raises() -> None:
    with pytest.raises(ValueError, match="Tenant isolation violation"):
        _cross_check("tenant_id", "tenant-x", "tenant-y")


def test_data_classification_cross_check_equal_passes() -> None:
    _data_classification_cross_check("farmer_confidential", "farmer_confidential")


def test_data_classification_cross_check_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="Data classification mismatch"):
        _data_classification_cross_check("farmer_confidential", "public")


# --------------------------------------------------------------------------- #
# Builders                                                                     #
# --------------------------------------------------------------------------- #


def test_build_ambient_required_fields() -> None:
    acfg = {"ambient": {
        "air_temp_c": 25.0, "rh_percent": 50.0,
        "pressure_hpa": 1013.0, "wind_avg_m_per_s": 2.0,
    }}
    amb = _build_ambient(acfg)
    assert amb.air_temp_c == 25.0
    assert amb.solar_elevation_deg is None


def test_build_ambient_includes_optionals() -> None:
    acfg = {"ambient": {
        "air_temp_c": 25.0, "rh_percent": 50.0,
        "pressure_hpa": 1013.0, "wind_avg_m_per_s": 2.0,
        "wind_gust_m_per_s": 4.0, "solar_irradiance_w_per_m2": 900.0,
        "solar_elevation_deg": 65.0,
    }}
    amb = _build_ambient(acfg)
    assert amb.wind_gust_m_per_s == 4.0
    assert amb.solar_elevation_deg == 65.0


def test_build_field_context_minimal() -> None:
    fc = _build_field_context({"field_context": {"crop_type": "corn"}})
    assert fc.crop_type == "corn"
    assert fc.growth_stage_bbch is None
    assert fc.planting_date_utc is None


def test_build_field_context_parses_iso_string_planting_date() -> None:
    fc = _build_field_context({"field_context": {
        "crop_type": "soybean",
        "planting_date_utc": "2026-04-15",
    }})
    assert fc.planting_date_utc == dt.date(2026, 4, 15)


def test_build_field_context_accepts_native_date() -> None:
    """tomllib parses bare dates to datetime.date — the builder accepts either."""
    when = dt.date(2026, 4, 15)
    fc = _build_field_context({"field_context": {
        "crop_type": "wheat", "planting_date_utc": when,
    }})
    assert fc.planting_date_utc == when


def test_build_field_context_all_optionals() -> None:
    fc = _build_field_context({"field_context": {
        "crop_type": "corn",
        "growth_stage_bbch": 45,
        "growth_stage_label": "anthesis",
        "field_acres": 120.5,
        "irrigation_type": "pivot",
    }})
    assert fc.growth_stage_bbch == 45
    assert fc.growth_stage_label == "anthesis"
    assert fc.field_acres == 120.5
    assert fc.irrigation_type == "pivot"


def test_build_calibration_multispectral_folds_in_panel_keys() -> None:
    acfg = {
        "modality": "multispectral",
        "calibration": {"sensor_calibration_id": "c1", "calibration_date_utc": "2026-05-01",
                        "camera_model": "MicaSense"},
        "multispectral": {
            "panel_reflectance_image_path": "raw/panel.tif",
            "panel_reflectance_values": [0.5, 0.5, 0.5, 0.5, 0.5],
        },
    }
    cal = _build_calibration(acfg)
    assert cal["sensor_calibration_id"] == "c1"
    assert cal["panel_reflectance_image_path"] == "raw/panel.tif"
    assert cal["panel_reflectance_values"] == [0.5, 0.5, 0.5, 0.5, 0.5]


def test_build_calibration_hyperspectral_folds_in_wavelength_keys() -> None:
    acfg = {
        "modality": "hyperspectral",
        "calibration": {"sensor_calibration_id": "c1", "calibration_date_utc": "2026-05-01",
                        "camera_model": "Headwall"},
        "hyperspectral": {
            "wavelength_cal_id": "wl-1", "wavelength_rmse_nm": 0.3,
            "panel_reflectance_cube_path": "raw/panel_cube.tif",
        },
    }
    cal = _build_calibration(acfg)
    assert cal["wavelength_cal_id"] == "wl-1"
    assert cal["wavelength_rmse_nm"] == 0.3


def test_build_calibration_rgb_folds_in_focal_length() -> None:
    acfg = {
        "modality": "rgb",
        "calibration": {"sensor_calibration_id": "c1", "calibration_date_utc": "2026-05-01",
                        "camera_model": "DJI-Zenmuse"},
        "rgb": {"focal_length_mm": 24.0},
    }
    cal = _build_calibration(acfg)
    assert cal["focal_length_mm"] == 24.0


# --------------------------------------------------------------------------- #
# _build_unpublishable_reasons                                                 #
# --------------------------------------------------------------------------- #


def _fake_detection(mv: str = "agriculture_crop_stress-0.1.0-prod"):
    class _D: pass
    d = _D()
    d.model_version = mv
    return d


def test_unpublishable_reasons_empty_when_clean() -> None:
    assert _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"ag-0.1.0-prod"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    ) == []


def test_unpublishable_reasons_flags_non_prod_model() -> None:
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection("agriculture_crop_stress-0.1.0-scaffold")],
        seen_extractor_versions={"ag-0.1.0-prod"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    )
    assert any("scaffold model_version" in r for r in reasons)


def test_unpublishable_reasons_flags_zero_extractions() -> None:
    reasons = _build_unpublishable_reasons(
        detections=[], seen_extractor_versions=set(),
        union_quality_flags=set(), any_blocking_gate_fired=False,
        total_extractions=0,
    )
    assert any("zero extractions" in r for r in reasons)


def test_unpublishable_reasons_does_NOT_block_on_farmer_confidential() -> None:
    """Critical: farmer_confidential is the DEFAULT and SAFE classification
    here. It MUST NOT appear as an unpublishable reason — that's the
    substation NERC pattern, not the ag pattern. The reasons function
    intentionally doesn't even take data_classification as an argument."""
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"ag-0.1.0-prod"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    )
    assert all("farmer_confidential" not in r for r in reasons)
    assert all("data_classification" not in r for r in reasons)


# --------------------------------------------------------------------------- #
# CLI smoke                                                                    #
# --------------------------------------------------------------------------- #


def test_cli_returns_2_on_no_args(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_returns_2_when_arg_not_directory(monkeypatch, capsys, tmp_path) -> None:
    not_a_dir = tmp_path / "iam-a-file"
    not_a_dir.write_text("x")
    monkeypatch.setattr("sys.argv", ["prog", str(not_a_dir)])
    assert cli() == 2
