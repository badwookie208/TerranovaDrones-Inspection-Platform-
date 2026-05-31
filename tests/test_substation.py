"""
Unit tests for tnv.substation (substation pipeline orchestrator).

Coverage:
  - Publishability gates (model + extractor version).
  - _require_substation_cfg: every missing-key error path + happy paths
    for each modality (thermal_radiometric / uv_corona / visual_rgb).
  - _resolve_path, _cross_check, _nerc_cip_cross_check (the substation-
    specific tenant guard).
  - _build_ambient, _build_load_context, _build_calibration.
  - _build_unpublishable_reasons: every branch including the substation-
    specific NERC CIP "only public publishes" rule.
  - CLI smoke.

Skipped: full run() end-to-end (real extractors). The publishability
unit tests cover the load-bearing decision.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv import substation as s_mod
from tnv.substation import (
    PUBLISHABLE_EXTRACTOR_SUFFIXES,
    PUBLISHABLE_STAGE_SUFFIXES,
    _build_ambient,
    _build_calibration,
    _build_load_context,
    _build_unpublishable_reasons,
    _cross_check,
    _is_publishable_extractor_version,
    _is_publishable_model_version,
    _nerc_cip_cross_check,
    _require_substation_cfg,
    _resolve_path,
    cli,
)


# --------------------------------------------------------------------------- #
# Publishability constants + gates                                             #
# --------------------------------------------------------------------------- #


def test_publishable_stage_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_STAGE_SUFFIXES == ("-prod",)


def test_publishable_extractor_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_EXTRACTOR_SUFFIXES == ("-prod",)


@pytest.mark.parametrize(
    "mv,expected",
    [
        ("substation_thermal-0.1.0-prod", True),
        ("substation_thermal-0.1.0-scaffold", False),
        ("substation_thermal-0.1.0-prod+refine:corona-0.1.0-prod", True),
        ("substation_thermal-0.1.0-prod+refine:corona-0.1.0-scaffold", False),
    ],
)
def test_is_publishable_model_version_matrix(mv: str, expected: bool) -> None:
    assert _is_publishable_model_version(mv) is expected


def test_is_publishable_extractor_version_prod() -> None:
    assert _is_publishable_extractor_version("substation-0.1.0-prod") is True


def test_is_publishable_extractor_version_scaffold() -> None:
    assert _is_publishable_extractor_version("substation-0.1.0-scaffold") is False


# --------------------------------------------------------------------------- #
# _require_substation_cfg                                                      #
# --------------------------------------------------------------------------- #


def _valid_cfg(modality: str = "thermal_radiometric") -> dict:
    mod_block: dict
    if modality == "thermal_radiometric":
        mod_block = {"image_paths": ["raw/a.jpg"], "telemetry_path": "raw/t.csv"}
    elif modality == "uv_corona":
        mod_block = {"video_path": "raw/v.mp4", "telemetry_path": "raw/t.csv"}
    elif modality == "visual_rgb":
        mod_block = {"image_paths": ["raw/a.jpg"], "telemetry_path": "raw/t.csv"}
    else:
        raise ValueError(modality)
    return {
        "substation": {
            "modality": modality,
            "tenant_id": "tenant-x",
            "site_id": "site-x",
            "mission_id": "mis-1",
            "voltage_level_kv": 138.0,
            "bay_id": "BAY-A1",
            "nerc_cip_classification": "public",
            "ambient": {
                "air_temp_c": 25.0, "rh_percent": 50.0,
                "pressure_hpa": 1013.0, "wind_avg_m_per_s": 2.0,
            },
            "load_context": {"load_percent": 80.0, "inspection_load_class": "normal"},
            "calibration": {
                "sensor_calibration_id": "cal-1",
                "calibration_date_utc": "2026-01-01T00:00:00+00:00",
                "camera_model": "FLIR-X8500",
            },
            modality: mod_block,
        }
    }


@pytest.mark.parametrize("modality", ["thermal_radiometric", "uv_corona", "visual_rgb"])
def test_require_substation_cfg_happy_path(modality: str) -> None:
    scfg = _require_substation_cfg(_valid_cfg(modality))
    assert scfg["modality"] == modality


def test_require_substation_cfg_missing_block() -> None:
    with pytest.raises(KeyError, match=r"\[substation\] section is missing"):
        _require_substation_cfg({})


@pytest.mark.parametrize(
    "missing",
    ["modality", "tenant_id", "site_id", "mission_id",
     "voltage_level_kv", "bay_id", "nerc_cip_classification"],
)
def test_require_substation_cfg_missing_required_key(missing: str) -> None:
    cfg = _valid_cfg()
    del cfg["substation"][missing]
    with pytest.raises(KeyError, match=missing):
        _require_substation_cfg(cfg)


def test_require_substation_cfg_unknown_modality() -> None:
    cfg = _valid_cfg()
    cfg["substation"]["modality"] = "future_modality"
    with pytest.raises(KeyError, match="is not valid"):
        _require_substation_cfg(cfg)


def test_require_substation_cfg_missing_modality_sub_table() -> None:
    cfg = _valid_cfg("thermal_radiometric")
    del cfg["substation"]["thermal_radiometric"]
    with pytest.raises(KeyError, match="thermal_radiometric"):
        _require_substation_cfg(cfg)


def test_require_substation_cfg_missing_modality_path_key() -> None:
    cfg = _valid_cfg("uv_corona")
    del cfg["substation"]["uv_corona"]["video_path"]
    with pytest.raises(KeyError, match="video_path"):
        _require_substation_cfg(cfg)


@pytest.mark.parametrize("missing", ["air_temp_c", "rh_percent", "pressure_hpa", "wind_avg_m_per_s"])
def test_require_substation_cfg_missing_ambient_key(missing: str) -> None:
    cfg = _valid_cfg()
    del cfg["substation"]["ambient"][missing]
    with pytest.raises(KeyError, match=missing):
        _require_substation_cfg(cfg)


@pytest.mark.parametrize("missing", ["load_percent", "inspection_load_class"])
def test_require_substation_cfg_missing_load_context_key(missing: str) -> None:
    cfg = _valid_cfg()
    del cfg["substation"]["load_context"][missing]
    with pytest.raises(KeyError, match=missing):
        _require_substation_cfg(cfg)


# --------------------------------------------------------------------------- #
# Path resolution + cross-checks                                               #
# --------------------------------------------------------------------------- #


def test_resolve_path_absolute_pass_through(tmp_path) -> None:
    assert _resolve_path(tmp_path / "abs", tmp_path / "site") == tmp_path / "abs"


def test_resolve_path_relative_joins(tmp_path) -> None:
    site = tmp_path / "site"
    assert _resolve_path("raw/x.csv", site) == site / "raw" / "x.csv"


def test_cross_check_equal_passes() -> None:
    _cross_check("tenant_id", "tenant-x", "tenant-x")


def test_cross_check_unequal_raises() -> None:
    with pytest.raises(ValueError, match="Tenant isolation violation"):
        _cross_check("tenant_id", "tenant-x", "tenant-y")


def test_nerc_cip_cross_check_equal_passes() -> None:
    _nerc_cip_cross_check("public", "public")


def test_nerc_cip_cross_check_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="NERC CIP classification mismatch"):
        _nerc_cip_cross_check("public", "BCSI")


# --------------------------------------------------------------------------- #
# Builders                                                                     #
# --------------------------------------------------------------------------- #


def test_build_ambient_required_fields() -> None:
    scfg = {"ambient": {
        "air_temp_c": 25.0, "rh_percent": 50.0,
        "pressure_hpa": 1013.0, "wind_avg_m_per_s": 2.0,
    }}
    amb = _build_ambient(scfg)
    assert amb.air_temp_c == 25.0
    assert amb.wind_gust_m_per_s is None  # optional, not provided


def test_build_ambient_includes_optionals_when_present() -> None:
    scfg = {"ambient": {
        "air_temp_c": 25.0, "rh_percent": 50.0,
        "pressure_hpa": 1013.0, "wind_avg_m_per_s": 2.0,
        "wind_gust_m_per_s": 5.0, "solar_irradiance_w_per_m2": 850.0,
    }}
    amb = _build_ambient(scfg)
    assert amb.wind_gust_m_per_s == 5.0
    assert amb.solar_irradiance_w_per_m2 == 850.0


def test_build_load_context_required_fields() -> None:
    scfg = {
        "voltage_level_kv": 138.0,
        "bay_id": "BAY-A1",
        "load_context": {"load_percent": 75.0, "inspection_load_class": "normal"},
    }
    lc = _build_load_context(scfg)
    assert lc.voltage_level_kv == 138.0
    assert lc.bay_id == "BAY-A1"
    assert lc.load_percent == 75.0
    assert lc.phase_a_current_a is None


def test_build_load_context_includes_phase_currents_when_present() -> None:
    scfg = {
        "voltage_level_kv": 138.0,
        "bay_id": "BAY-A1",
        "load_context": {
            "load_percent": 75.0, "inspection_load_class": "normal",
            "phase_a_current_a": 100.0, "phase_b_current_a": 102.0, "phase_c_current_a": 98.0,
        },
    }
    lc = _build_load_context(scfg)
    assert lc.phase_a_current_a == 100.0
    assert lc.phase_b_current_a == 102.0
    assert lc.phase_c_current_a == 98.0


def test_build_calibration_passes_through_all_keys() -> None:
    scfg = {"calibration": {
        "sensor_calibration_id": "cal-1",
        "calibration_date_utc": "2026-01-01",
        "camera_model": "FLIR-X8500",
        "extra_field": "passes through",
    }}
    cal = _build_calibration(scfg)
    assert cal["sensor_calibration_id"] == "cal-1"
    assert cal["extra_field"] == "passes through"


# --------------------------------------------------------------------------- #
# _build_unpublishable_reasons                                                 #
# --------------------------------------------------------------------------- #


def _fake_detection(mv: str = "substation_thermal-0.1.0-prod"):
    class _D: pass
    d = _D()
    d.model_version = mv
    return d


def test_unpublishable_reasons_empty_when_clean() -> None:
    assert _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"substation-0.1.0-prod"},
        seen_nerc_classifications={"public"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    ) == []


def test_unpublishable_reasons_flags_non_prod_model() -> None:
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection("substation_thermal-0.1.0-scaffold")],
        seen_extractor_versions={"substation-0.1.0-prod"},
        seen_nerc_classifications={"public"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    )
    assert any("scaffold model_version" in r for r in reasons)


def test_unpublishable_reasons_nerc_bcsi_blocks() -> None:
    """The substation-specific gate: only 'public' classification publishes.
    BCSI, CEII, and 'unknown' all block."""
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"substation-0.1.0-prod"},
        seen_nerc_classifications={"BCSI"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    )
    assert any("nerc_cip_blocks_publish" in r and "BCSI" in r for r in reasons)


def test_unpublishable_reasons_nerc_unknown_also_blocks() -> None:
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"substation-0.1.0-prod"},
        seen_nerc_classifications={"unknown"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    )
    assert any("nerc_cip_blocks_publish" in r and "unknown" in r for r in reasons)


def test_unpublishable_reasons_public_alone_does_not_block() -> None:
    """The 'public' classification is the ONLY one that does not contribute
    a reason. Confirm it does not show up in the offender list."""
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"substation-0.1.0-prod"},
        seen_nerc_classifications={"public"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=1,
    )
    assert not any("nerc_cip_blocks_publish" in r for r in reasons)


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
