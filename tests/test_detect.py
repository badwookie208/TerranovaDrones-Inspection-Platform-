"""
Unit tests for tnv.detect.

Coverage:
  - Publishability gate functions (_is_publishable_model_version,
    _is_publishable_extractor_version) — pure, exhaustively tested.
  - Unpublishable-reasons builder for every branch (no issues, non-prod
    model, non-prod extractor, blocking quality flags, zero extractions,
    and combinations).
  - site.toml [detect] validation: every missing-key error path + happy.
  - Path resolution against site_dir.
  - Tenant/site/mission cross-check.
  - Ambient + calibration builders: override vs default paths.
  - CLI argument parsing (--force, usage error, non-directory arg).

Skipped: the full `run()` end-to-end. That requires real extractors and
the ML inference path; the publishability unit tests above cover the
load-bearing logic that gates whether the run is publishable. Adding a
mocked run() test would be all scaffolding and little signal.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from tnv import detect as detect_mod
from tnv.detect import (
    PUBLISHABLE_EXTRACTOR_SUFFIXES,
    PUBLISHABLE_STAGE_SUFFIXES,
    _build_ambient,
    _build_calibration,
    _build_unpublishable_reasons,
    _cross_check,
    _is_publishable_extractor_version,
    _is_publishable_model_version,
    _require_detect_cfg,
    _resolve_path,
    cli,
)


# --------------------------------------------------------------------------- #
# Suffix constants                                                             #
# --------------------------------------------------------------------------- #


def test_publishable_stage_suffixes_is_prod_only() -> None:
    """Drift guard: a future relaxation to include -shadow or -candidate
    is a publishability-policy change that needs explicit sign-off."""
    assert PUBLISHABLE_STAGE_SUFFIXES == ("-prod",)


def test_publishable_extractor_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_EXTRACTOR_SUFFIXES == ("-prod",)


# --------------------------------------------------------------------------- #
# _is_publishable_model_version                                                #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "model_version,expected",
    [
        # Plain originating-head, prod-stage.
        ("hotspot_unet-0.1.0-prod", True),
        # Plain originating-head, non-prod stage.
        ("hotspot_unet-0.1.0-scaffold", False),
        ("hotspot_unet-0.1.0-candidate", False),
        ("hotspot_unet-0.1.0-shadow", False),
        # Refined: both prod.
        ("hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-prod", True),
        # Refined: head prod, refiner scaffold.
        ("hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-scaffold", False),
        # Refined: head scaffold, refiner prod.
        ("hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-prod", False),
        # Refined: both scaffold.
        ("hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-scaffold", False),
    ],
)
def test_is_publishable_model_version_matrix(model_version: str, expected: bool) -> None:
    assert _is_publishable_model_version(model_version) is expected


def test_model_version_with_extra_refine_components_all_prod() -> None:
    """Forward-compat: a chain of three refiners all prod -> still publishable."""
    mv = "hotspot_unet-0.1.0-prod+refine:a-0.1.0-prod+refine:b-0.1.0-prod"
    assert _is_publishable_model_version(mv) is True


def test_model_version_with_extra_refine_components_one_non_prod() -> None:
    """Forward-compat: any non-prod component in the chain fails the gate."""
    mv = "hotspot_unet-0.1.0-prod+refine:a-0.1.0-prod+refine:b-0.1.0-scaffold"
    assert _is_publishable_model_version(mv) is False


# --------------------------------------------------------------------------- #
# _is_publishable_extractor_version                                            #
# --------------------------------------------------------------------------- #


def test_is_publishable_extractor_version_prod() -> None:
    assert _is_publishable_extractor_version("solar-0.1.0-prod") is True


def test_is_publishable_extractor_version_scaffold() -> None:
    assert _is_publishable_extractor_version("solar-0.1.0-scaffold") is False


def test_is_publishable_extractor_version_empty() -> None:
    assert _is_publishable_extractor_version("") is False


# --------------------------------------------------------------------------- #
# _build_unpublishable_reasons                                                 #
# --------------------------------------------------------------------------- #


def _fake_detection(model_version: str = "hotspot_unet-0.1.0-prod"):
    """Minimal duck-typed object for the reasons-builder — it only reads
    .model_version on each element. Avoids importing the real
    SolarDetection class which requires shapely geometry construction."""
    class _D:
        pass
    d = _D()
    d.model_version = model_version
    return d


def test_unpublishable_reasons_empty_when_all_clean() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=1,
    )
    assert reasons == []


def test_unpublishable_reasons_flags_non_prod_model() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[
            _fake_detection("hotspot_unet-0.1.0-scaffold"),
            _fake_detection("hotspot_unet-0.1.0-prod"),
        ],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=2,
    )
    assert any("Non-production model version" in r for r in reasons)
    # Only the scaffold version is in the offender list (prod is fine).
    assert any("scaffold" in r for r in reasons)


def test_unpublishable_reasons_flags_non_prod_extractor() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-scaffold", "solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=2,
    )
    assert any("Non-production extractor version" in r for r in reasons)
    assert any("scaffold" in r for r in reasons)


def test_unpublishable_reasons_flags_blocking_quality_flag() -> None:
    from thermography.extract.solar import BLOCKING_FLAGS
    a_blocking = next(iter(BLOCKING_FLAGS))
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags={a_blocking, "non_blocking_advisory"},
        total_extractions=1,
    )
    assert any("Blocking quality flag" in r for r in reasons)
    assert any(a_blocking in r for r in reasons)


def test_unpublishable_reasons_flags_zero_extractions() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[],
        seen_extractor_versions=set(),
        union_quality_flags=set(),
        total_extractions=0,
    )
    assert any("zero extractions" in r for r in reasons)


def test_unpublishable_reasons_multiple_issues_accumulate() -> None:
    from thermography.extract.solar import BLOCKING_FLAGS
    a_blocking = next(iter(BLOCKING_FLAGS))
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-scaffold")],
        seen_extractor_versions={"solar-0.1.0-scaffold"},
        union_quality_flags={a_blocking},
        total_extractions=1,
    )
    # All three issues should be present.
    assert any("model version" in r for r in reasons)
    assert any("extractor version" in r for r in reasons)
    assert any("Blocking quality flag" in r for r in reasons)


# --------------------------------------------------------------------------- #
# _require_detect_cfg                                                          #
# --------------------------------------------------------------------------- #


def _valid_detect_cfg() -> dict:
    return {
        "source_type": "validated_ortho",
        "tenant_id": "tenant-x",
        "site_id": "site-x",
        "mission_id": "mis-1",
        "validated_ortho": {"ortho_path": "ortho/x.tif"},
    }


def test_require_detect_cfg_happy_path_validated_ortho() -> None:
    dcfg = _require_detect_cfg({"detect": _valid_detect_cfg()})
    assert dcfg["source_type"] == "validated_ortho"


def test_require_detect_cfg_happy_path_rjpeg_frame() -> None:
    cfg = {
        "detect": {
            "source_type": "rjpeg_frame",
            "tenant_id": "t", "site_id": "s", "mission_id": "m",
            "rjpeg_frame": {"frames_dir": "raw/"},
        }
    }
    dcfg = _require_detect_cfg(cfg)
    assert dcfg["source_type"] == "rjpeg_frame"


def test_require_detect_cfg_missing_detect_block() -> None:
    with pytest.raises(KeyError, match=r"\[detect\] section is missing"):
        _require_detect_cfg({})


@pytest.mark.parametrize("missing_key", ["source_type", "tenant_id", "site_id", "mission_id"])
def test_require_detect_cfg_missing_required_key(missing_key: str) -> None:
    cfg = {"detect": _valid_detect_cfg()}
    del cfg["detect"][missing_key]
    with pytest.raises(KeyError, match=missing_key):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_rejects_unknown_source_type() -> None:
    cfg = {"detect": _valid_detect_cfg()}
    cfg["detect"]["source_type"] = "fancy_new_format"
    with pytest.raises(KeyError, match="not valid"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_validated_ortho_sub_table() -> None:
    cfg = {"detect": _valid_detect_cfg()}
    del cfg["detect"]["validated_ortho"]
    with pytest.raises(KeyError, match=r"\[detect\.validated_ortho\]"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_validated_ortho_path() -> None:
    cfg = {"detect": _valid_detect_cfg()}
    del cfg["detect"]["validated_ortho"]["ortho_path"]
    with pytest.raises(KeyError, match="ortho_path"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_rjpeg_sub_table() -> None:
    cfg = {
        "detect": {
            "source_type": "rjpeg_frame",
            "tenant_id": "t", "site_id": "s", "mission_id": "m",
        }
    }
    with pytest.raises(KeyError, match=r"\[detect\.rjpeg_frame\]"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_rjpeg_frames_dir() -> None:
    cfg = {
        "detect": {
            "source_type": "rjpeg_frame",
            "tenant_id": "t", "site_id": "s", "mission_id": "m",
            "rjpeg_frame": {},
        }
    }
    with pytest.raises(KeyError, match="frames_dir"):
        _require_detect_cfg(cfg)


# --------------------------------------------------------------------------- #
# _resolve_path                                                                #
# --------------------------------------------------------------------------- #


def test_resolve_path_absolute_stays_absolute(tmp_path) -> None:
    abs_path = tmp_path / "absolute"
    assert _resolve_path(abs_path, tmp_path / "other-site") == abs_path


def test_resolve_path_relative_joined_to_site_dir(tmp_path) -> None:
    site_dir = tmp_path / "site-1"
    assert _resolve_path("raw/IR_0001.JPG", site_dir) == site_dir / "raw" / "IR_0001.JPG"


# --------------------------------------------------------------------------- #
# _cross_check (tenant isolation)                                              #
# --------------------------------------------------------------------------- #


def test_cross_check_equal_values_pass() -> None:
    _cross_check("tenant_id", "tenant-x", "tenant-x")  # no raise


def test_cross_check_unequal_values_raise() -> None:
    with pytest.raises(ValueError, match="Tenant isolation violation"):
        _cross_check("tenant_id", "tenant-x", "tenant-y")


def test_cross_check_coerces_to_string() -> None:
    """Int and str representations of the same value should match."""
    _cross_check("site_id", 42, "42")  # no raise


# --------------------------------------------------------------------------- #
# _build_ambient                                                               #
# --------------------------------------------------------------------------- #


def test_build_ambient_no_override_reads_acquisition() -> None:
    cfg = {
        "acquisition": {
            "ambient_c_takeoff": 28.0,
            "irradiance_w_per_m2": 750,
            "wind_avg_m_per_s": 3.0,
            "wind_gust_m_per_s": 6.0,
            "rh_percent": 45,
            "pressure_hpa": 1013,
        }
    }
    dcfg = {}
    amb = _build_ambient(cfg, dcfg)
    assert amb.air_temp_c == 28.0
    assert amb.irradiance_w_per_m2 == 750.0
    assert amb.wind_avg_m_per_s == 3.0
    assert amb.wind_gust_m_per_s == 6.0
    assert amb.rh_percent == 45.0
    assert amb.pressure_hpa == 1013.0


def test_build_ambient_override_reads_detect() -> None:
    cfg = {"acquisition": {"ambient_c_takeoff": 99.0, "irradiance_w_per_m2": 999}}
    dcfg = {
        "ambient_override": True,
        "air_temp_c": 28.0,
        "irradiance_w_per_m2": 750,
        "wind_avg_m_per_s": 3.0,
    }
    amb = _build_ambient(cfg, dcfg)
    # Detect-side values win; acquisition values are ignored.
    assert amb.air_temp_c == 28.0
    assert amb.irradiance_w_per_m2 == 750.0


def test_build_ambient_missing_acquisition_yields_none() -> None:
    """Missing optional ambient fields stay None so quality_flags can fire."""
    amb = _build_ambient({"acquisition": {}}, {})
    assert amb.irradiance_w_per_m2 is None
    assert amb.wind_avg_m_per_s is None
    assert amb.rh_percent is None


# --------------------------------------------------------------------------- #
# _build_calibration                                                           #
# --------------------------------------------------------------------------- #


def test_build_calibration_defaults_emissivity_to_iec(tmp_path) -> None:
    cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.emissivity == 0.85


def test_build_calibration_detect_override_for_emissivity(tmp_path) -> None:
    cal = _build_calibration({"acquisition": {}}, {"emissivity": 0.92}, tmp_path)
    assert cal.emissivity == 0.92


def test_build_calibration_parses_iso_calibration_date(tmp_path) -> None:
    cal = _build_calibration(
        {"acquisition": {}},
        {"calibration_date_utc": "2026-03-15T00:00:00+00:00"},
        tmp_path,
    )
    assert cal.calibration_date_utc == dt.datetime(
        2026, 3, 15, tzinfo=dt.timezone.utc
    )


def test_build_calibration_missing_date_warns_and_uses_placeholder(
    tmp_path, caplog
) -> None:
    import logging
    with caplog.at_level(logging.WARNING, logger="tnv.detect"):
        cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.calibration_date_utc == dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
    assert any("calibration_date_utc" in rec.message for rec in caplog.records)


def test_build_calibration_naive_datetime_is_made_utc(tmp_path) -> None:
    """Naive datetime in TOML should be coerced to UTC, not raise."""
    cal = _build_calibration(
        {"acquisition": {}},
        {"calibration_date_utc": dt.datetime(2026, 3, 15)},  # naive
        tmp_path,
    )
    assert cal.calibration_date_utc.tzinfo == dt.timezone.utc


def test_build_calibration_camera_model_from_detect(tmp_path) -> None:
    cal = _build_calibration(
        {"acquisition": {}, "flight": {"aircraft": "M3T"}},
        {"camera_model": "H30T-Custom"},
        tmp_path,
    )
    assert cal.camera_model == "H30T-Custom"


def test_build_calibration_camera_model_fallback_to_aircraft(tmp_path) -> None:
    cal = _build_calibration(
        {"acquisition": {}, "flight": {"aircraft": "M3T"}}, {}, tmp_path
    )
    assert cal.camera_model == "M3T"


def test_build_calibration_camera_model_fallback_to_unknown(tmp_path) -> None:
    cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.camera_model == "unknown"


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_returns_2_on_wrong_arg_count(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_returns_2_when_arg_is_not_directory(monkeypatch, capsys, tmp_path) -> None:
    not_a_dir = tmp_path / "iam-a-file"
    not_a_dir.write_text("x")
    monkeypatch.setattr("sys.argv", ["prog", str(not_a_dir)])
    assert cli() == 2
    assert "Not a directory" in capsys.readouterr().err


def test_cli_strips_force_flag_before_arg_count_check(
    monkeypatch, tmp_path
) -> None:
    """--force is removed from argv before counting positional args; the run()
    body is mocked so the test only validates the CLI parser."""
    site_dir = tmp_path / "site"
    site_dir.mkdir()

    call_log: dict = {}

    def fake_run(d, *, force):
        call_log["site_dir"] = d
        call_log["force"] = force
        return {"detection_count": 0, "raw_anomaly_count": 0, "unpublishable": False,
                "raw_anomalies_json": "x", "solar_detections_json": "y", "summary_json": "z"}

    monkeypatch.setattr(detect_mod, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["prog", "--force", str(site_dir)])
    rc = cli()
    assert rc == 0
    assert call_log["force"] is True
    assert call_log["site_dir"] == Path(str(site_dir))


def test_cli_default_force_false(monkeypatch, tmp_path) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    call_log: dict = {}

    def fake_run(d, *, force):
        call_log["force"] = force
        return {"detection_count": 0, "raw_anomaly_count": 0, "unpublishable": False,
                "raw_anomalies_json": "x", "solar_detections_json": "y", "summary_json": "z"}

    monkeypatch.setattr(detect_mod, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["prog", str(site_dir)])
    assert cli() == 0
    assert call_log["force"] is False
