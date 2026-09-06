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
    # OperatorFacingError since 2026-09-06: this is the FIRST failure a
    # substation operator meets, because no GUI panel writes the [substation]
    # block. As a KeyError it read as "This step didn't finish. Try again."
    from tnv.errors import OperatorFacingError

    with pytest.raises(OperatorFacingError) as ei:
        _require_substation_cfg({})
    text = str(ei.value)
    # The technical detail is kept, below a sentence the operator can act on.
    assert "[substation] section is missing" in text
    assert "bootstrap" in text or "wizard" in text, (
        "the message must point somewhere the operator can actually go")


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


# ---------------------------------------------------------------------------
# NETA tier bucketing — the gaps that graded a mild finding "repair immediately"
# ---------------------------------------------------------------------------

def test_the_NETA_bins_TILE_the_line_with_no_gaps():
    """🔴 A LIVE FALSE-EMERGENCY BUG, latent only because the bbox above it
    is a stub.

    The bins were inclusive-inclusive with integer-looking edges — (1,3),
    (4,14), (15,39) — leaving 3.0–4.0, 14.0–15.0 and 39.0–40.0 matching
    nothing, and the bucketing loop's defensive fall-through returned
    ``"critical"``. Measured on the shipped code before the fix:

        ΔT_phase  3.1 K -> "critical"
        ΔT_phase 14.5 K -> "critical"
        ΔT_phase 39.5 K -> "critical"

    3.1 K is NETA's mildest band — "possible deficiency, warrants
    investigation". Reporting it to a utility as "repair immediately" is the
    worst direction this table can fail in: the first false emergency burns
    the crew's trust and every real one after it is discounted.
    """
    from ml.inference.substation.models.thermal_anomaly_detector import (
        _bucket_delta_t_phase,
    )

    # The three former gaps, each now in the band a thermographer expects.
    assert _bucket_delta_t_phase(3.1) == "monitor"
    assert _bucket_delta_t_phase(3.9) == "monitor"
    assert _bucket_delta_t_phase(14.5) == "minor"
    assert _bucket_delta_t_phase(39.5) == "major"

    # And nothing below the critical threshold may read as critical.
    for dt in (1.0, 3.0, 3.1, 3.9, 4.0, 14.0, 14.9, 15.0, 39.0, 39.9):
        assert _bucket_delta_t_phase(dt) != "critical", (
            "%.1f K graded 'repair immediately'" % dt)


def test_the_bin_EDGES_land_in_the_higher_band():
    """Half-open [lo, hi): an edge belongs to the band it opens, so the bins
    tile without overlapping. A value cannot be in two tiers at once."""
    from ml.inference.substation.models.thermal_anomaly_detector import (
        _bucket_delta_t_phase,
    )

    assert _bucket_delta_t_phase(1.0) == "monitor"
    assert _bucket_delta_t_phase(4.0) == "minor"
    assert _bucket_delta_t_phase(15.0) == "major"
    assert _bucket_delta_t_phase(40.0) == "critical"
    assert _bucket_delta_t_phase(0.999) == "none"


def test_a_TABLE_GAP_yields_NO_grade_rather_than_the_worst_one(monkeypatch, caplog):
    """⛔ THE FALL-THROUGH'S DIRECTION IS THE WHOLE POINT.

    If the table ever develops a gap again, an ungradeable reading must read
    as ABSENT, not as the most alarming tier. `None` is a severity nobody
    could derive; `"critical"` is a claim the data does not support — and this
    function is one bbox fix away from feeding a customer document.
    """
    import logging

    from ml.inference.substation.models import thermal_anomaly_detector as m

    monkeypatch.setattr(m, "NETA_SEVERITY_TIERS",
                        {"monitor": (1.0, 3.0), "critical": (40.0, float("inf"))})
    with caplog.at_level(logging.ERROR):
        got = m._bucket_delta_t_phase(20.0)   # falls in the injected gap
    assert got is None, "an ungradeable reading must not default to critical"
    assert any("gap" in r.message.lower() for r in caplog.records), (
        "a table gap must be reported, not absorbed")


def test_the_tiers_stay_ORDERED_and_contiguous():
    """The config is the contract. A future edit that reintroduces a gap, an
    overlap or an out-of-order band fails here rather than in a deliverable."""
    from ml.inference.substation.config import NETA_SEVERITY_TIERS

    bounds = list(NETA_SEVERITY_TIERS.values())
    for (lo, hi) in bounds:
        assert lo < hi, "a band must open below it closes"
    for (_, hi), (lo2, _) in zip(bounds, bounds[1:]):
        assert hi == lo2, (
            "bands must be contiguous: %.3f -> %.3f leaves a gap or overlap"
            % (hi, lo2))
    assert bounds[-1][1] == float("inf"), "the top band must be unbounded"
