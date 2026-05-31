"""
Unit tests for tnv.methane (methane pipeline orchestrator).

Coverage:
  - Publishability gates (_is_publishable_model_version / extractor_version).
  - _require_methane_cfg validation: every missing-key error path + happy
    paths for each of the three sensor types (ogi / tdlas / hyperspectral).
  - _resolve_path: absolute pass-through, relative joins to site_dir.
  - _cross_check: tenant-isolation guard.
  - _build_wind: present + absent + ISO-string vs datetime measured_at_utc.
  - _build_extractor_kwargs: per-sensor kwargs assembly (the OGI/TDLAS/
    hyperspectral dispatch matters because TDLAS doesn't accept ambient/wind
    as direct kwargs — they're computed internally from time series paths).
  - _build_unpublishable_reasons: every branch.
  - CLI smoke: usage error + --force flag.

Skipped: full run() end-to-end (requires real extractors; the publishability
unit tests cover the load-bearing decision — same call as test_detect.py).
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from tnv import methane as m_mod
from tnv.methane import (
    PUBLISHABLE_EXTRACTOR_SUFFIXES,
    PUBLISHABLE_STAGE_SUFFIXES,
    _build_extractor_kwargs,
    _build_unpublishable_reasons,
    _build_wind,
    _cross_check,
    _is_publishable_extractor_version,
    _is_publishable_model_version,
    _require_methane_cfg,
    _resolve_path,
    cli,
)


# --------------------------------------------------------------------------- #
# Publishability constants                                                     #
# --------------------------------------------------------------------------- #


def test_publishable_stage_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_STAGE_SUFFIXES == ("-prod",)


def test_publishable_extractor_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_EXTRACTOR_SUFFIXES == ("-prod",)


# --------------------------------------------------------------------------- #
# Publishability gates                                                         #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "mv,expected",
    [
        ("methane_hyperspectral-0.1.0-prod", True),
        ("methane_hyperspectral-0.1.0-scaffold", False),
        ("methane_hyperspectral-0.1.0-prod+refine:rate-0.1.0-prod", True),
        ("methane_hyperspectral-0.1.0-prod+refine:rate-0.1.0-scaffold", False),
        ("methane_hyperspectral-0.1.0-scaffold+refine:rate-0.1.0-prod", False),
    ],
)
def test_is_publishable_model_version_matrix(mv: str, expected: bool) -> None:
    assert _is_publishable_model_version(mv) is expected


def test_is_publishable_extractor_version_prod() -> None:
    assert _is_publishable_extractor_version("methane-0.1.0-prod") is True


def test_is_publishable_extractor_version_scaffold() -> None:
    assert _is_publishable_extractor_version("methane-0.1.0-scaffold") is False


# --------------------------------------------------------------------------- #
# _require_methane_cfg                                                         #
# --------------------------------------------------------------------------- #


def _valid_cfg(sensor_type: str = "ogi") -> dict:
    sensor_block: dict
    if sensor_type == "ogi":
        sensor_block = {"video_path": "raw/ogi.mp4", "telemetry_path": "raw/tlm.csv"}
    elif sensor_type == "tdlas":
        sensor_block = {
            "measurements_path": "raw/m.csv",
            "telemetry_path": "raw/t.csv",
            "ambient_series_path": "raw/a.csv",
        }
    elif sensor_type == "hyperspectral":
        sensor_block = {
            "cube_path": "raw/cube.tif",
            "wavelength_cal_path": "raw/wl.json",
            "telemetry_path": "raw/t.csv",
        }
    else:
        raise ValueError(f"unknown sensor_type for test fixture: {sensor_type}")
    return {
        "methane": {
            "sensor_type": sensor_type,
            "tenant_id": "tenant-x",
            "site_id": "site-x",
            "mission_id": "mis-1",
            "ambient": {"air_temp_c": 22.0, "rh_percent": 45.0, "pressure_hpa": 1013.0},
            "calibration": {
                "sensor_calibration_id": "cal-1",
                "calibration_date_utc": "2026-01-01T00:00:00+00:00",
            },
            sensor_type: sensor_block,
        }
    }


@pytest.mark.parametrize("sensor_type", ["ogi", "tdlas", "hyperspectral"])
def test_require_methane_cfg_happy_path(sensor_type: str) -> None:
    mcfg = _require_methane_cfg(_valid_cfg(sensor_type))
    assert mcfg["sensor_type"] == sensor_type


def test_require_methane_cfg_missing_block() -> None:
    with pytest.raises(KeyError, match=r"\[methane\] section is missing"):
        _require_methane_cfg({})


@pytest.mark.parametrize("missing_key", ["sensor_type", "tenant_id", "site_id", "mission_id"])
def test_require_methane_cfg_missing_top_level_key(missing_key: str) -> None:
    cfg = _valid_cfg()
    del cfg["methane"][missing_key]
    with pytest.raises(KeyError, match=missing_key):
        _require_methane_cfg(cfg)


def test_require_methane_cfg_unknown_sensor_type() -> None:
    cfg = _valid_cfg()
    cfg["methane"]["sensor_type"] = "future_sensor"
    with pytest.raises(KeyError, match="is not valid"):
        _require_methane_cfg(cfg)


def test_require_methane_cfg_missing_sensor_sub_table() -> None:
    cfg = _valid_cfg("ogi")
    del cfg["methane"]["ogi"]
    with pytest.raises(KeyError, match=r"\[methane\.ogi\]"):
        _require_methane_cfg(cfg)


def test_require_methane_cfg_missing_sensor_path_key() -> None:
    cfg = _valid_cfg("tdlas")
    del cfg["methane"]["tdlas"]["measurements_path"]
    with pytest.raises(KeyError, match="measurements_path"):
        _require_methane_cfg(cfg)


def test_require_methane_cfg_missing_ambient_key() -> None:
    cfg = _valid_cfg()
    del cfg["methane"]["ambient"]["rh_percent"]
    with pytest.raises(KeyError, match="rh_percent"):
        _require_methane_cfg(cfg)


def test_require_methane_cfg_missing_calibration_key() -> None:
    cfg = _valid_cfg()
    del cfg["methane"]["calibration"]["sensor_calibration_id"]
    with pytest.raises(KeyError, match="sensor_calibration_id"):
        _require_methane_cfg(cfg)


# --------------------------------------------------------------------------- #
# Path resolution + cross-check                                                #
# --------------------------------------------------------------------------- #


def test_resolve_path_absolute_pass_through(tmp_path) -> None:
    abs_path = tmp_path / "x"
    assert _resolve_path(abs_path, tmp_path / "site") == abs_path


def test_resolve_path_relative_joins(tmp_path) -> None:
    site = tmp_path / "site"
    assert _resolve_path("raw/x.csv", site) == site / "raw" / "x.csv"


def test_cross_check_equal_passes() -> None:
    _cross_check("tenant_id", "tenant-x", "tenant-x")


def test_cross_check_unequal_raises() -> None:
    with pytest.raises(ValueError, match="Tenant isolation violation"):
        _cross_check("tenant_id", "tenant-x", "tenant-y")


# --------------------------------------------------------------------------- #
# _build_wind                                                                  #
# --------------------------------------------------------------------------- #


def test_build_wind_returns_none_when_block_absent() -> None:
    assert _build_wind({"sensor_type": "ogi"}) is None


def test_build_wind_parses_iso_string_measured_at() -> None:
    mcfg = {
        "wind": {
            "speed_m_s": 3.0,
            "direction_deg_from": 90.0,
            "source": "operator",
            "measured_at_utc": "2026-05-30T12:00:00+00:00",
            "height_agl_m": 2.0,
        }
    }
    w = _build_wind(mcfg)
    assert w is not None
    assert w.speed_m_s == 3.0
    assert w.direction_deg_from == 90.0
    assert w.measured_at_utc == dt.datetime(2026, 5, 30, 12, 0, tzinfo=dt.timezone.utc)


def test_build_wind_accepts_native_datetime_measured_at() -> None:
    """tomllib parses RFC3339 datetimes natively — the builder must accept either."""
    when = dt.datetime(2026, 5, 30, 12, 0, tzinfo=dt.timezone.utc)
    mcfg = {
        "wind": {
            "speed_m_s": 1.5,
            "direction_deg_from": 270.0,
            "source": "operator",
            "measured_at_utc": when,
        }
    }
    w = _build_wind(mcfg)
    assert w.measured_at_utc == when
    assert w.height_agl_m is None
    assert w.gust_m_s is None


# --------------------------------------------------------------------------- #
# _build_extractor_kwargs — per-sensor dispatch                                #
# --------------------------------------------------------------------------- #


def test_build_extractor_kwargs_ogi_includes_ambient_and_wind(tmp_path) -> None:
    mcfg = _valid_cfg("ogi")["methane"]
    kwargs = _build_extractor_kwargs(
        "ogi", mcfg, ambient={"air_temp_c": 22.0}, wind=None,
        calibration={"sensor_calibration_id": "c1"}, site_dir=tmp_path,
    )
    assert "ambient" in kwargs
    assert "wind" in kwargs
    assert kwargs["video_path"] == tmp_path / "raw" / "ogi.mp4"
    assert kwargs["tenant_id"] == "tenant-x"


def test_build_extractor_kwargs_tdlas_does_not_pass_ambient_wind_directly(tmp_path) -> None:
    """TDLAS extractor computes ambient and wind internally from time-series
    paths — the kwargs MUST NOT include them as direct keys."""
    mcfg = _valid_cfg("tdlas")["methane"]
    kwargs = _build_extractor_kwargs(
        "tdlas", mcfg, ambient={"air_temp_c": 22.0}, wind=None,
        calibration={"sensor_calibration_id": "c1"}, site_dir=tmp_path,
    )
    assert "ambient" not in kwargs
    assert "wind" not in kwargs
    assert "ambient_series_path" in kwargs
    assert kwargs["measurements_path"] == tmp_path / "raw" / "m.csv"


def test_build_extractor_kwargs_hyperspectral_includes_ambient(tmp_path) -> None:
    mcfg = _valid_cfg("hyperspectral")["methane"]
    kwargs = _build_extractor_kwargs(
        "hyperspectral", mcfg, ambient={"air_temp_c": 22.0}, wind=None,
        calibration={"sensor_calibration_id": "c1"}, site_dir=tmp_path,
    )
    assert "ambient" in kwargs
    assert kwargs["cube_path"] == tmp_path / "raw" / "cube.tif"


def test_build_extractor_kwargs_unknown_sensor_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported sensor_type"):
        _build_extractor_kwargs(
            "future", {"tenant_id": "t", "site_id": "s", "mission_id": "m"},
            ambient={}, wind=None, calibration={}, site_dir=Path("."),
        )


# --------------------------------------------------------------------------- #
# _build_unpublishable_reasons                                                 #
# --------------------------------------------------------------------------- #


def _fake_detection(mv: str = "methane_hyperspectral-0.1.0-prod"):
    class _D: pass
    d = _D()
    d.model_version = mv
    return d


def test_unpublishable_reasons_empty_when_clean() -> None:
    assert _build_unpublishable_reasons(
        detections=[_fake_detection()],
        seen_extractor_versions={"methane-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=1,
    ) == []


def test_unpublishable_reasons_flags_non_prod_model() -> None:
    reasons = _build_unpublishable_reasons(
        detections=[_fake_detection("methane_x-0.1.0-scaffold")],
        seen_extractor_versions={"methane-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=1,
    )
    assert any("Non-production model version" in r for r in reasons)


def test_unpublishable_reasons_flags_zero_extractions() -> None:
    reasons = _build_unpublishable_reasons(
        detections=[], seen_extractor_versions=set(),
        union_quality_flags=set(), total_extractions=0,
    )
    assert any("zero extractions" in r for r in reasons)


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


def test_cli_force_flag_is_stripped_before_arg_count_check(monkeypatch, tmp_path) -> None:
    site = tmp_path / "site"
    site.mkdir()
    captured: dict = {}

    def fake_run(d, *, force):
        captured["force"] = force
        return {"detection_count": 0, "raw_anomaly_count": 0, "unpublishable": False,
                "raw_anomalies_json": "x", "solar_detections_json": "y", "summary_json": "z"}

    monkeypatch.setattr(m_mod, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["prog", "--force", str(site)])
    assert cli() == 0
    assert captured["force"] is True
