"""DJI Terra output parsing — operator-side port of the backend parser.

.. warning::

   **This parser has no real producer.** DJI Terra has no PV thermal inspection
   capability in any version — it never emits a defect CSV. The format parsed
   here was inferred, never observed; the fixture it was built against
   (``terranova/backend/tests/fixtures/terra_sample/``) is self-described as
   synthetic. See ``docs/scoping/terra-premise-correction-2026-07-15.md``.

   Kept in place pending a decision on whether to re-point it at a real
   third-party defect export or delete it. **Do not build on it, and do not read
   its green tests as evidence that Terra ingestion works** — they prove the
   parser reads what we imagined, not what exists. Production defect detection is
   in-house (``ml/inference/*`` via ``source_type="rjpeg_frame"``).

Faithful port of ``terranova/backend/app/ingestion/terra_parser.py`` into the
operator package. The operator (``tnv``/``ml``) is import-isolated from the
backend — they run in separate venvs and ``tnv`` never imports
``terranova.backend`` — so the shadow-mode harness (train-detectors Phase 0)
cannot reuse the backend parser in-process. Porting it verbatim keeps the
operator reading a Terra folder **exactly** as the backend ingests it, which is
what makes the in-house-vs-Terra shadow comparison apples-to-apples.

KEEP IN SYNC with the backend original. This is intentionally a copy, not a
re-implementation: the column aliases, type mapping, and coercion rules must
match what production ingests or the shadow numbers drift from reality. The only
difference from the backend file is this docstring.

Shapefile support is preserved but its ``import shapefile`` (pyshp) stays lazy —
porting it adds no hard dependency to the operator package; it only raises if an
operator actually parses a ``.shp`` without pyshp installed. Terra thermal
defect exports are CSV in practice.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


# Terra defect type label → Terranova taxonomy code (defect_types.code).
# Keys are lowercased; the lookup also tries the canonical code directly.
TERRA_TYPE_MAPPING: dict[str, str] = {
    "hotspot": "hotspot_single",
    "single hotspot": "hotspot_single",
    "hotspot single": "hotspot_single",
    "single-cell hotspot": "hotspot_single",
    "single cell hotspot": "hotspot_single",
    "multi-cell hotspot": "hotspot_multi",
    "multi hotspot": "hotspot_multi",
    "hotspot multi": "hotspot_multi",
    "multicell hotspot": "hotspot_multi",
    "hotspot cluster": "hotspot_multi",
    "bypass diode": "bypass_diode",
    "bypass diode failure": "bypass_diode",
    "diode failure": "bypass_diode",
    "string outage": "string_outage",
    "string-outage": "string_outage",
    "string failure": "string_outage",
    "pid": "pid",
    "potential induced degradation": "pid",
    "cell crack": "cell_crack",
    "cell-crack": "cell_crack",
    "microcrack": "cell_crack",
    "crack": "cell_crack",
    "soiling": "soiling",
    "dirt": "soiling",
    "dirty": "soiling",
    "vegetation": "vegetation",
    "shading": "vegetation",
    "junction box": "junction_box",
    "junction-box": "junction_box",
    "junction box failure": "junction_box",
    "disconnected": "disconnected",
    "disconnected module": "disconnected",
    "open circuit": "disconnected",
}


# CSV/shapefile column name alias → canonical name.
# Keys are lowercased + space/dash → underscore normalized.
COLUMN_ALIASES: dict[str, str] = {
    "id": "external_id",
    "defect_id": "external_id",
    "object_id": "external_id",
    "objectid": "external_id",
    "index": "external_id",
    "fid": "external_id",
    "lat": "latitude",
    "y": "latitude",
    "latitude": "latitude",
    "lng": "longitude",
    "lon": "longitude",
    "long": "longitude",
    "x": "longitude",
    "longitude": "longitude",
    "defect_type": "defect_type",
    "defect_typ": "defect_type",  # DBF 10-char truncation
    "type": "defect_type",
    "anomaly_type": "defect_type",
    "label": "defect_type",
    "severity": "severity",
    "severity_level": "severity",
    "delta_temp_c": "delta_temp_c",
    "delta_temperature": "delta_temp_c",
    "delta_t": "delta_temp_c",
    "deltat": "delta_temp_c",
    "dt": "delta_temp_c",
    "affected_modules": "affected_modules",
    "affected_m": "affected_modules",  # DBF 10-char truncation
    "module_count": "affected_modules",
    "modules": "affected_modules",
    "thermal_image": "thermal_image",
    "thermal_image_url": "thermal_image",
    "ir_image": "thermal_image",
    "rgb_image": "rgb_image",
    "rgb_image_url": "rgb_image",
    "visible_image": "rgb_image",
    "confidence": "confidence",
    "score": "confidence",
}


_VALID_TERRANOVA_CODES = frozenset(
    {
        "hotspot_single", "hotspot_multi", "string_outage", "bypass_diode",
        "pid", "cell_crack", "soiling", "vegetation", "junction_box",
        "disconnected", "none_detected",
    }
)


@dataclass
class ParsedDefect:
    external_id: str | None
    latitude: float
    longitude: float
    terra_type: str
    severity: int
    delta_temp_c: float | None
    affected_modules: int
    thermal_image_url: str | None
    rgb_image_url: str | None
    confidence: float | None


@dataclass
class TerraOutput:
    folder: Path
    thermal_ortho_path: Path | None
    rgb_ortho_path: Path | None
    defects_path: Path
    defects_format: str  # "csv" | "shp"


def _normalize_key(k: str) -> str:
    return k.lower().strip().replace("-", "_").replace(" ", "_")


def _normalize_row(row: dict) -> dict:
    out: dict = {}
    for k, v in row.items():
        if k is None:
            continue
        nk = _normalize_key(k)
        canonical = COLUMN_ALIASES.get(nk, nk)
        out[canonical] = v
    return out


def map_terra_type(raw: str | None) -> str | None:
    """Map a Terra label to a Terranova defect code, or None if unknown."""
    if not raw:
        return None
    key = raw.lower().strip()
    if key in TERRA_TYPE_MAPPING:
        return TERRA_TYPE_MAPPING[key]
    candidate = key.replace(" ", "_").replace("-", "_")
    if candidate in _VALID_TERRANOVA_CODES:
        return candidate
    return None


def _coerce_int(v, default: int, lo: int = 1, hi: int = 5) -> int:
    try:
        return max(lo, min(hi, int(float(v))))
    except (TypeError, ValueError):
        return default


def _coerce_modules(v) -> int:
    try:
        return max(1, int(float(v)))
    except (TypeError, ValueError):
        return 1


def _coerce_float(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _build_defect(row: dict) -> ParsedDefect | None:
    lat = _coerce_float(row.get("latitude"))
    lng = _coerce_float(row.get("longitude"))
    if lat is None or lng is None:
        return None
    return ParsedDefect(
        external_id=(str(row["external_id"]) if row.get("external_id") not in (None, "") else None),
        latitude=lat,
        longitude=lng,
        terra_type=str(row.get("defect_type", "")).strip(),
        severity=_coerce_int(row.get("severity"), default=3),
        delta_temp_c=_coerce_float(row.get("delta_temp_c")),
        affected_modules=_coerce_modules(row.get("affected_modules", 1)),
        thermal_image_url=(str(row["thermal_image"]) if row.get("thermal_image") else None),
        rgb_image_url=(str(row["rgb_image"]) if row.get("rgb_image") else None),
        confidence=_coerce_float(row.get("confidence")),
    )


def parse_defect_csv(path: Path) -> list[ParsedDefect]:
    import csv

    defects: list[ParsedDefect] = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            row = _normalize_row(raw)
            d = _build_defect(row)
            if d is not None:
                defects.append(d)
    return defects


def parse_defect_shapefile(path: Path) -> list[ParsedDefect]:
    import shapefile  # pyshp

    reader = shapefile.Reader(str(path))
    field_names = [f[0] for f in reader.fields[1:]]
    defects: list[ParsedDefect] = []
    for sr in reader.shapeRecords():
        shape = sr.shape
        # Accept Point (1), PointZ (11), PointM (21)
        if shape.shapeType not in (1, 11, 21) or not shape.points:
            continue
        attrs = dict(zip(field_names, sr.record, strict=False))
        attrs = _normalize_row(attrs)
        lng, lat = shape.points[0][0], shape.points[0][1]
        attrs["latitude"] = lat
        attrs["longitude"] = lng
        d = _build_defect(attrs)
        if d is not None:
            defects.append(d)
    return defects


def scan_terra_folder(folder: Path) -> TerraOutput:
    """Locate the standard Terra output artifacts in a folder.

    Looks for thermal/rgb GeoTIFFs by filename (recurses into subfolders) and
    a defects.csv or .shp. Raises if no defects file is present.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"Terra output folder not found: {folder}")

    thermal: Path | None = None
    rgb: Path | None = None
    for tif in _iter_tifs(folder):
        name = tif.name.lower()
        if thermal is None and ("thermal" in name or "_ir" in name or "ir." in name):
            thermal = tif
        elif rgb is None and ("rgb" in name or "visible" in name):
            rgb = tif

    defects_csv = _find_one(folder, ["**/defects*.csv", "**/*defect*.csv"])
    defects_shp = _find_one(folder, ["**/defects*.shp", "**/*defect*.shp"])
    if defects_csv is not None:
        return TerraOutput(folder, thermal, rgb, defects_csv, "csv")
    if defects_shp is not None:
        return TerraOutput(folder, thermal, rgb, defects_shp, "shp")
    raise FileNotFoundError(f"No defects CSV or shapefile found in {folder}")


def _iter_tifs(folder: Path) -> Iterable[Path]:
    yield from folder.glob("*.tif")
    yield from folder.glob("**/*.tif")


def _find_one(folder: Path, patterns: list[str]) -> Path | None:
    for pat in patterns:
        hit = next(folder.glob(pat), None)
        if hit is not None:
            return hit
    return None


def parse_defects(terra: TerraOutput) -> list[ParsedDefect]:
    if terra.defects_format == "csv":
        return parse_defect_csv(terra.defects_path)
    return parse_defect_shapefile(terra.defects_path)
