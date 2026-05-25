"""
Generate placeholder fixture files in the four example site directories so that
each of the four domain smoke commands can progress past the input-file layer
and exercise the scaffold deeper (down to the vendor SDK / model stubs).

Run from the repo root:

    python scripts/generate_smoke_fixtures.py

The script is idempotent — re-running overwrites the fixtures in place. Operators
who add real flight data should NOT run this script (it would clobber their
data). Intended exclusively for the example-* site directories that ship with
the scaffold.

Generated artefacts:

- sites/acme-energy-bighorn-2-2026-05-15/thermal_ortho/bighorn-2-2026-05-15-radiometric.tif
    100 x 100 float32 single-band radiometric GeoTIFF, EPSG:32614 (UTM 14N),
    0.02 m/px GSD, values 25-50 degC with a few warmer Gaussian "panel" patches.
    Passes tnv/validate.py::validate_ortho() and lets solar smoke reach the
    rasterio tile-read body in extract_tiles().

- sites/example-agriculture-2026-05-22/ortho/multispectral_5band.tif
    100 x 100 float32 5-band reflectance GeoTIFF in MicaSense RedEdge-MX band
    order [blue, green, red, nir, red_edge]. Realistic vegetation-ish values.

- sites/example-agriculture-2026-05-22/raw/panel_capture_pre.tif
    50 x 50 float32 5-band uniform Lambertian panel at ~0.5 reflectance per band.
    Matches MicaSense calibration-panel capture convention.

- sites/example-agriculture-2026-05-22/field_boundaries/north80_rows.geojson
    Five north-south crop-row polygons in WGS84. Exercises geo.rasterise.

Zero-byte placeholders for methane MP4 / CSV and substation JPG / CSV are
created by the PowerShell preamble in scripts/generate_smoke_fixtures.ps1 (or
the equivalent New-Item touch). They only need to exist for the SHA-256 step;
the subsequent vendor SDK calls raise NotImplementedError as designed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

REPO_ROOT = Path(__file__).resolve().parent.parent
SITES = REPO_ROOT / "sites"

# UTM 14N origin near Midland, TX (representative of the Bighorn / Permian Basin)
ORIGIN_X_M = 700_000.0   # easting (UTM 14N)
ORIGIN_Y_M = 3_550_000.0  # northing (UTM 14N, north up)
CRS_UTM14N = "EPSG:32614"
GSD_M = 0.02              # 2 cm/px — within IEC TS 62446-3's 5 cm/px ceiling


def _gauss2d(h: int, w: int, cy: float, cx: float, sigma: float, amp: float) -> np.ndarray:
    """Tiny Gaussian patch centred at (cy, cx) with given sigma + peak amplitude."""
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    r2 = (yy - cy) ** 2 + (xx - cx) ** 2
    return amp * np.exp(-r2 / (2 * sigma ** 2))


def write_solar_radiometric_ortho() -> Path:
    out = SITES / "acme-energy-bighorn-2-2026-05-15" / "thermal_ortho" / "bighorn-2-2026-05-15-radiometric.tif"
    out.parent.mkdir(parents=True, exist_ok=True)

    h, w = 100, 100
    base = np.full((h, w), 30.0, dtype=np.float32)  # ~30 degC ambient panel temp
    base += _gauss2d(h, w, 30, 30, 4.0, 15.0).astype(np.float32)  # hotter spot (~45 degC)
    base += _gauss2d(h, w, 70, 70, 3.0, 18.0).astype(np.float32)  # hotter spot (~48 degC)
    # Random texture so validate_ortho sees a non-uniform field.
    rng = np.random.default_rng(seed=42)
    base += (rng.standard_normal((h, w)) * 0.2).astype(np.float32)
    # Clip to a plausible PV thermography range (validate_ortho's check is roughly
    # -20 to +95 degC; we stay safely inside).
    base = np.clip(base, 20.0, 60.0).astype(np.float32)

    transform = from_origin(ORIGIN_X_M, ORIGIN_Y_M, GSD_M, GSD_M)
    profile = {
        "driver": "GTiff",
        "dtype": rasterio.float32,
        "count": 1,
        "height": h,
        "width": w,
        "crs": CRS_UTM14N,
        "transform": transform,
        "nodata": -9999.0,
        "compress": "deflate",
    }
    with rasterio.open(out, "w", **profile) as dst:
        dst.write(base, 1)
    return out


def write_ag_multispectral_ortho() -> Path:
    out = SITES / "example-agriculture-2026-05-22" / "ortho" / "multispectral_5band.tif"
    out.parent.mkdir(parents=True, exist_ok=True)

    h, w = 100, 100
    # MicaSense RedEdge-MX band order: [blue, green, red, nir, red_edge]
    rng = np.random.default_rng(seed=43)
    # Vegetation-typical reflectance values (mid-canopy mid-season).
    # NIR high, RED low, RED_EDGE between NIR and RED.
    bands = {
        "blue":     0.05 + 0.01 * rng.standard_normal((h, w)),
        "green":    0.10 + 0.02 * rng.standard_normal((h, w)),
        "red":      0.07 + 0.01 * rng.standard_normal((h, w)),
        "nir":      0.55 + 0.04 * rng.standard_normal((h, w)),
        "red_edge": 0.35 + 0.03 * rng.standard_normal((h, w)),
    }
    # Add a small stressed patch (lower NIR, higher red — visible NDVI deficit).
    stress = _gauss2d(h, w, 60, 40, 6.0, 1.0)
    bands["nir"] -= 0.25 * stress
    bands["red"] += 0.04 * stress

    stack = np.stack(
        [bands["blue"], bands["green"], bands["red"], bands["nir"], bands["red_edge"]],
        axis=0,
    ).astype(np.float32)
    stack = np.clip(stack, 0.0, 1.0)

    transform = from_origin(ORIGIN_X_M, ORIGIN_Y_M, GSD_M, GSD_M)
    profile = {
        "driver": "GTiff",
        "dtype": rasterio.float32,
        "count": 5,
        "height": h,
        "width": w,
        "crs": CRS_UTM14N,
        "transform": transform,
        "nodata": -9999.0,
        "compress": "deflate",
    }
    with rasterio.open(out, "w", **profile) as dst:
        for i in range(5):
            dst.write(stack[i], i + 1)
    return out


def write_ag_panel_reflectance() -> Path:
    out = SITES / "example-agriculture-2026-05-22" / "raw" / "panel_capture_pre.tif"
    out.parent.mkdir(parents=True, exist_ok=True)

    h, w = 50, 50
    # Lambertian gray panel at ~0.50 reflectance per band (typical calibration panel).
    rng = np.random.default_rng(seed=44)
    bands = []
    for nominal in (0.48, 0.50, 0.51, 0.49, 0.50):
        bands.append((nominal + 0.005 * rng.standard_normal((h, w))).astype(np.float32))
    stack = np.stack(bands, axis=0)
    stack = np.clip(stack, 0.0, 1.0)

    transform = from_origin(ORIGIN_X_M, ORIGIN_Y_M, GSD_M, GSD_M)
    profile = {
        "driver": "GTiff",
        "dtype": rasterio.float32,
        "count": 5,
        "height": h,
        "width": w,
        "crs": CRS_UTM14N,
        "transform": transform,
        "compress": "deflate",
    }
    with rasterio.open(out, "w", **profile) as dst:
        for i in range(5):
            dst.write(stack[i], i + 1)
    return out


def write_ag_row_geojson() -> Path:
    out = SITES / "example-agriculture-2026-05-22" / "field_boundaries" / "north80_rows.geojson"
    out.parent.mkdir(parents=True, exist_ok=True)

    # Five north-south row polygons in WGS84, around a notional field near Midland, TX.
    # Each row is a narrow vertical strip; the cluster sits within ~80 ft east-west.
    lat0 = 31.9
    lon0 = -102.1
    row_width_deg = 0.00003       # ~3 m east-west at this lat
    row_spacing_deg = 0.00006     # ~6 m between row centres
    row_length_deg = 0.00200      # ~220 m north-south

    features = []
    for i in range(5):
        cx = lon0 + i * row_spacing_deg
        coords = [
            [cx - row_width_deg / 2, lat0],
            [cx + row_width_deg / 2, lat0],
            [cx + row_width_deg / 2, lat0 + row_length_deg],
            [cx - row_width_deg / 2, lat0 + row_length_deg],
            [cx - row_width_deg / 2, lat0],
        ]
        features.append({
            "type": "Feature",
            "properties": {"row_id": i + 1, "crop": "corn"},
            "geometry": {
                "type": "Polygon",
                "coordinates": [coords],
            },
        })

    fc = {
        "type": "FeatureCollection",
        "name": "north80_rows",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": features,
    }
    out.write_text(json.dumps(fc, indent=2), encoding="utf-8")
    return out


def main() -> int:
    written: list[Path] = []
    try:
        written.append(write_solar_radiometric_ortho())
        written.append(write_ag_multispectral_ortho())
        written.append(write_ag_panel_reflectance())
        written.append(write_ag_row_geojson())
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    print("Generated smoke fixtures:")
    for p in written:
        size_kb = os.path.getsize(p) / 1024.0
        print(f"  {p.relative_to(REPO_ROOT)}  ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
