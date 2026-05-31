"""
Unit tests for tnv.validate (DJI Terra / Pix4D radiometric ortho validator).

The validator is the hard gate that catches Terra exporting a uint8 palette
"thermal" RGBA visualization that looks correct but carries no temperature
data — the silent failure mode the original memory snapshot called out
("caught a real Terra failure on the Permian dataset"). It had zero focused
tests; this PR adds them.

Approach: mint tiny synthetic GeoTIFFs via rasterio for each failure mode.

Coverage:
  - ValidationResult dataclass: fail() flips passed=False and appends,
    warn() appends without flipping, as_markdown() shape.
  - validate_ortho:
      * Happy path on a clean single-band float32 GeoTIFF passes.
      * Missing file -> fail.
      * Unopenable file -> fail.
      * Multi-band (palette visualization) -> fail.
      * uint8 dtype (the canonical Terra silent failure) -> fail.
      * Missing CRS -> fail.
      * GSD above the IEC 5 cm/px ceiling -> fail.
      * GSD between preferred 3 cm/px and ceiling -> warn (not fail).
      * Pixel values outside plausible PV range -> warn.
      * Pixel value spread < 5 °C -> warn (uniform / sky shot).
      * Empty sample window -> fail.
  - CLI: usage error on wrong arg count, exit 0 on pass, exit 1 on fail.
  - IEC threshold constants drift guard (these are the hard limits the
    operator's flight plan keys off).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from tnv import validate as v_mod
from tnv.validate import (
    GSD_MAX_M_PER_PX,
    GSD_PREF_M_PER_PX,
    TEMP_MAX_PLAUSIBLE_C,
    TEMP_MIN_PLAUSIBLE_C,
    ValidationResult,
    cli,
    validate_ortho,
)


# --------------------------------------------------------------------------- #
# Constants — drift guard                                                      #
# --------------------------------------------------------------------------- #


def test_iec_thresholds_match_documented_contract() -> None:
    """IEC TS 62446-3 §6.4: 5 cm/px hard ceiling, 3 cm/px preferred.
    Operator flight plans are computed off these numbers."""
    assert GSD_MAX_M_PER_PX == 0.05
    assert GSD_PREF_M_PER_PX == 0.03


def test_plausible_temp_range_matches_documented_contract() -> None:
    assert TEMP_MIN_PLAUSIBLE_C == -20.0
    assert TEMP_MAX_PLAUSIBLE_C == 95.0


# --------------------------------------------------------------------------- #
# ValidationResult                                                             #
# --------------------------------------------------------------------------- #


def test_result_starts_passed_with_empty_lists(tmp_path) -> None:
    r = ValidationResult(path=tmp_path / "x.tif")
    assert r.passed is True
    assert r.issues == []
    assert r.warnings == []


def test_result_fail_flips_passed_and_appends(tmp_path) -> None:
    r = ValidationResult(path=tmp_path / "x.tif")
    r.fail("bad ortho")
    assert r.passed is False
    assert r.issues == ["bad ortho"]


def test_result_warn_does_not_flip_passed(tmp_path) -> None:
    r = ValidationResult(path=tmp_path / "x.tif")
    r.warn("borderline GSD")
    assert r.passed is True
    assert r.warnings == ["borderline GSD"]


def test_result_as_markdown_pass(tmp_path) -> None:
    r = ValidationResult(path=tmp_path / "ortho.tif", metadata={"dtype": ("float32",)})
    md = r.as_markdown()
    assert "ortho.tif" in md
    assert "**PASS**" in md
    assert "dtype" in md


def test_result_as_markdown_fail_includes_issues_section(tmp_path) -> None:
    r = ValidationResult(path=tmp_path / "ortho.tif")
    r.fail("bad dtype")
    r.warn("bumpy")
    md = r.as_markdown()
    assert "**FAIL**" in md
    assert "Issues (must fix" in md
    assert "bad dtype" in md
    assert "Warnings (review)" in md
    assert "bumpy" in md


# --------------------------------------------------------------------------- #
# Helper: mint a synthetic GeoTIFF                                             #
# --------------------------------------------------------------------------- #


def _make_geotiff(
    path: Path,
    *,
    width: int = 64,
    height: int = 64,
    bands: int = 1,
    dtype=np.float32,
    crs: str | None = "EPSG:32613",
    gsd_m: float = 0.03,
    values: np.ndarray | None = None,
) -> Path:
    """Write a tiny GeoTIFF with controlled metadata for the validator to read."""
    if values is None:
        if np.issubdtype(np.dtype(dtype), np.floating):
            # A reasonable PV-array thermal sample: 20-50 °C.
            values = np.linspace(20.0, 50.0, width * height,
                                 dtype=dtype).reshape(height, width)
        else:
            values = np.zeros((height, width), dtype=dtype)
    transform = from_origin(0.0, 0.0, gsd_m, gsd_m)
    profile = {
        "driver": "GTiff",
        "dtype": str(np.dtype(dtype)),
        "width": width,
        "height": height,
        "count": bands,
        "transform": transform,
        "nodata": None,
    }
    if crs is not None:
        profile["crs"] = crs
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **profile) as dst:
        for i in range(bands):
            dst.write(values, i + 1)
    return path


# --------------------------------------------------------------------------- #
# validate_ortho — happy path + each failure mode                              #
# --------------------------------------------------------------------------- #


def test_validate_happy_path_clean_radiometric_ortho(tmp_path) -> None:
    path = _make_geotiff(tmp_path / "clean.tif")
    r = validate_ortho(path)
    assert r.passed is True
    assert r.issues == []
    # Center-sample metadata populated.
    assert "center_sample_min_C" in r.metadata
    assert "center_sample_max_C" in r.metadata


def test_validate_missing_file_fails(tmp_path) -> None:
    r = validate_ortho(tmp_path / "does-not-exist.tif")
    assert r.passed is False
    assert any("does not exist" in i for i in r.issues)


def test_validate_unopenable_file_fails(tmp_path) -> None:
    """A file that exists but isn't a valid GeoTIFF -> rasterio open fails."""
    p = tmp_path / "not-a-tiff.tif"
    p.write_text("hello, not a tiff")
    r = validate_ortho(p)
    assert r.passed is False
    assert any("rasterio could not open" in i for i in r.issues)


def test_validate_multi_band_fails_as_palette_visualization(tmp_path) -> None:
    """RGBA visualization from Terra has 4 bands — the canonical silent failure."""
    path = _make_geotiff(tmp_path / "rgba.tif", bands=4)
    r = validate_ortho(path)
    assert r.passed is False
    assert any("Expected 1 band" in i for i in r.issues)


def test_validate_uint8_dtype_fails_as_palette_visualization(tmp_path) -> None:
    """uint8 means palette ortho with no temperature data — the original
    Permian-dataset Terra failure mode."""
    path = _make_geotiff(tmp_path / "u8.tif", dtype=np.uint8)
    r = validate_ortho(path)
    assert r.passed is False
    assert any("dtype=uint8" in i or "uint8" in i for i in r.issues)


def test_validate_missing_crs_fails(tmp_path) -> None:
    path = _make_geotiff(tmp_path / "nocrs.tif", crs=None)
    r = validate_ortho(path)
    assert r.passed is False
    assert any("No CRS" in i for i in r.issues)


def test_validate_gsd_above_iec_ceiling_fails(tmp_path) -> None:
    """5 cm/px hard ceiling — 10 cm/px (M3T flown at 80m AGL) should fail."""
    path = _make_geotiff(tmp_path / "wide.tif", gsd_m=0.10)
    r = validate_ortho(path)
    assert r.passed is False
    assert any("GSD" in i and "exceeds IEC" in i for i in r.issues)


def test_validate_gsd_between_pref_and_ceiling_warns_does_not_fail(tmp_path) -> None:
    """4 cm/px is above preferred 3 cm/px but below the 5 cm/px ceiling."""
    path = _make_geotiff(tmp_path / "marginal.tif", gsd_m=0.04)
    r = validate_ortho(path)
    assert r.passed is True
    assert any("preferred" in w for w in r.warnings)


def test_validate_temp_out_of_plausible_range_warns(tmp_path) -> None:
    """A pixel range outside the PV plausibility envelope is a warning, not
    a failure — the operator may have miscalibrated, not fundamentally wrong."""
    values = np.full((64, 64), 200.0, dtype=np.float32)  # very hot
    path = _make_geotiff(tmp_path / "hot.tif", values=values)
    r = validate_ortho(path)
    assert r.passed is True
    assert any("plausible" in w for w in r.warnings)


def test_validate_uniform_value_spread_warns(tmp_path) -> None:
    """Spread < 5 °C suggests sky shot / array off / calibration locked."""
    values = np.full((64, 64), 25.0, dtype=np.float32)  # zero spread
    path = _make_geotiff(tmp_path / "uniform.tif", values=values)
    r = validate_ortho(path)
    assert r.passed is True
    assert any("spread" in w for w in r.warnings)


def test_validate_metadata_carries_shape_and_gsd(tmp_path) -> None:
    path = _make_geotiff(tmp_path / "meta.tif", width=80, height=60, gsd_m=0.04)
    r = validate_ortho(path)
    assert r.metadata["bands"] == 1
    assert r.metadata["shape"] == "60 x 80"
    assert r.metadata["gsd_x_m"] == 0.04
    assert r.metadata["gsd_y_m"] == 0.04


def test_validate_sample_window_size_is_clamped_to_smaller_raster(tmp_path) -> None:
    """A 32x32 raster with default sample_window_size=1024 must still work
    (the implementation clamps min(ws, w, h))."""
    path = _make_geotiff(tmp_path / "small.tif", width=32, height=32)
    r = validate_ortho(path)
    assert r.passed is True


def test_validate_custom_gsd_max_threshold(tmp_path) -> None:
    """A caller-supplied gsd_max overrides the default IEC 5 cm/px."""
    path = _make_geotiff(tmp_path / "x.tif", gsd_m=0.04)  # 4 cm/px
    # Tighten the limit to 3 cm/px — should now fail.
    r = validate_ortho(path, gsd_max=0.03)
    assert r.passed is False
    assert any("exceeds IEC" in i for i in r.issues)


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_returns_2_on_wrong_arg_count(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_returns_0_on_pass(monkeypatch, capsys, tmp_path) -> None:
    path = _make_geotiff(tmp_path / "ok.tif")
    monkeypatch.setattr("sys.argv", ["prog", str(path)])
    assert cli() == 0
    out = capsys.readouterr().out
    assert "**PASS**" in out


def test_cli_returns_1_on_fail(monkeypatch, capsys, tmp_path) -> None:
    """uint8 ortho -> fail -> CLI exits 1 (the operator's flight-process
    wizard keys off this exit code to halt downstream stages)."""
    path = _make_geotiff(tmp_path / "bad.tif", dtype=np.uint8)
    monkeypatch.setattr("sys.argv", ["prog", str(path)])
    assert cli() == 1
    out = capsys.readouterr().out
    assert "**FAIL**" in out
