"""
Punch-list exporters for MethaneDetection records: XLSX (O&M routing),
GeoJSON (modern GIS), KML (Google Earth / field review).

Kept intentionally separate from tnv.punchlist — methane is a different
domain with different columns, geometry types, and classification vocabulary.

Masking (ISO/IEC 27001:2022 A.8.11)
------------------------------------
``export_all`` accepts an optional ``site_toml`` dict (the full parsed
site.toml). When present, masking policy is read from the ``[masking]``
block and applied per-record before building XLSX rows / KML placemarks /
GeoJSON features. A ``data.masked`` audit-log event is emitted per output
file. If the ``[masking]`` block is absent (or ``site_toml`` is ``None``),
behaviour is unchanged from the pre-masking baseline.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import geopandas
import simplekml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from shapely.geometry import mapping

from ml.inference.oil_gas.methane import MethaneDetection
from tnv.masking import MaskingPolicy, apply_to, pseudonymise

_logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Column definitions (order matters for XLSX)
# ---------------------------------------------------------------------------

_HEADERS = [
    "detection_id",
    "tenant_id",
    "mission_id",
    "site_id",
    "sensor_type",
    "confidence",
    "model_version",
    "regulatory_class",
    "estimated_leak_rate_kg_hr",
    "geometry_type",
    "crs",
    "centroid_lat",
    "centroid_lon",
    "created_at_utc",
    "extractor_version",
]


def _row(d: MethaneDetection, masked_rec: dict | None = None) -> list:
    """Build an XLSX row. When ``masked_rec`` is provided (masking active),
    use masked centroid values and masked metadata from that dict."""
    if masked_rec is not None:
        centroid_lat = masked_rec.get("centroid_lat")
        centroid_lon = masked_rec.get("centroid_lon")
        if centroid_lat is None or centroid_lon is None:
            centroid = d.geometry.centroid
            centroid_lat = centroid.y
            centroid_lon = centroid.x
        tenant_id = masked_rec.get("tenant_id", d.tenant_id)
    else:
        centroid = d.geometry.centroid
        centroid_lat = centroid.y
        centroid_lon = centroid.x
        tenant_id = d.tenant_id

    created_at = d.to_dict().get("created_at_utc", "")
    return [
        str(d.detection_id),
        tenant_id,
        d.mission_id,
        d.site_id,
        d.sensor_type,
        d.confidence,
        d.model_version,
        d.regulatory_class or "unclassified",
        d.estimated_leak_rate_kg_hr,
        d.geometry.geom_type,
        d.crs,
        centroid_lat,
        centroid_lon,
        created_at,
        d.extraction_provenance.get("extractor_version"),
    ]


# ---------------------------------------------------------------------------
# Masking helpers (internal)
# ---------------------------------------------------------------------------

def _apply_masking_to_detections(
    detections: list[MethaneDetection],
    policy: MaskingPolicy,
) -> list[tuple[MethaneDetection, dict]]:
    """Return ``[(detection, masked_dict), ...]``.

    Records that fail masking are omitted from the returned list and logged
    at ``logger.error`` — better to omit than to leak unmasked data.
    """
    results: list[tuple[MethaneDetection, dict]] = []
    for d in detections:
        try:
            base_dict = d.to_dict()
            # Inject centroid fields for the masking function.
            centroid = d.geometry.centroid
            base_dict.setdefault("centroid_lat", centroid.y)
            base_dict.setdefault("centroid_lon", centroid.x)
            masked = apply_to(base_dict, policy, domain="methane")
            results.append((d, masked))
        except Exception as exc:
            det_id = getattr(d, "detection_id", "unknown")
            _logger.error(
                "masking.apply_to failed for detection %s (domain=methane): %s — "
                "record omitted from export",
                det_id,
                exc,
            )
    return results


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------

def export_xlsx(
    detections: list[MethaneDetection],
    out_path: Path,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Methane Detections"

    ws.append(_HEADERS)
    for col in range(1, len(_HEADERS) + 1):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        # Terranova navy — consistent with PV punchlist
        from openpyxl.styles import PatternFill
        c.fill = PatternFill("solid", fgColor="003B5C")
        c.alignment = Alignment(horizontal="left", vertical="center")

    if policy is not None and not policy.is_noop:
        pairs = _apply_masking_to_detections(detections, policy)
        for d, masked in pairs:
            ws.append(_row(d, masked))
    else:
        for d in detections:
            ws.append(_row(d))

    # Column widths tuned to content (15 columns: crs added after geometry_type)
    widths = [38, 20, 20, 20, 14, 11, 28, 18, 26, 16, 12, 13, 13, 28, 20]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.freeze_panes = "A2"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


# ---------------------------------------------------------------------------
# GeoJSON
# ---------------------------------------------------------------------------

def export_geojson(
    detections: list[MethaneDetection],
    out_path: Path,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    if not detections:
        # Write a valid empty FeatureCollection rather than crashing geopandas.
        fc = {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
            "features": [],
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(fc, indent=2), encoding="utf-8")
        return out_path

    if policy is not None and not policy.is_noop:
        pairs = _apply_masking_to_detections(detections, policy)
        records = []
        for d, masked in pairs:
            props = dict(masked)
            props.pop("geometry", None)
            records.append({"geometry": d.geometry, **props})
    else:
        records = []
        for d in detections:
            props = d.to_dict()
            # Remove the geometry key — geopandas carries it separately
            props.pop("geometry", None)
            records.append({"geometry": d.geometry, **props})

    gdf = geopandas.GeoDataFrame(records, geometry="geometry", crs="EPSG:4326")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(str(out_path), driver="GeoJSON")
    return out_path


# ---------------------------------------------------------------------------
# KML
# ---------------------------------------------------------------------------

def export_kml(
    detections: list[MethaneDetection],
    out_path: Path,
    site_name: str,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    kml = simplekml.Kml(name=f"{site_name} — Methane Detections")

    if policy is not None and not policy.is_noop:
        pairs = _apply_masking_to_detections(detections, policy)
        iter_dets = [(d, m) for d, m in pairs]
    else:
        iter_dets = [(d, None) for d in detections]

    for d, masked in iter_dets:
        name = f"{d.sensor_type} {str(d.detection_id)[:8]}"
        description = (
            f"Confidence: {d.confidence}\n"
            f"Model version: {d.model_version}\n"
            f"Regulatory class: {d.regulatory_class or 'unclassified'}\n"
            f"Estimated leak rate (kg/hr): {d.estimated_leak_rate_kg_hr}\n"
            f"Sensor type: {d.sensor_type}"
        )

        # Use masked centroid if available.
        if masked is not None:
            m_lat = masked.get("centroid_lat")
            m_lon = masked.get("centroid_lon")
        else:
            m_lat = m_lon = None

        geom_type = d.geometry.geom_type.lower()
        if geom_type == "point":
            if m_lat is not None and m_lon is not None:
                coords = [(m_lon, m_lat)]
            else:
                coords = [(d.geometry.x, d.geometry.y)]
            pm = kml.newpoint(name=name, coords=coords)
            pm.description = description
        elif geom_type in ("polygon", "multipolygon"):
            # Use the exterior ring of the first polygon for simplekml
            if geom_type == "polygon":
                exterior = list(d.geometry.exterior.coords)
            else:
                # MultiPolygon: use the largest polygon's exterior
                largest = max(d.geometry.geoms, key=lambda g: g.area)
                exterior = list(largest.exterior.coords)
            # simplekml expects (lon, lat[, alt]) tuples
            outline = [(c[0], c[1]) for c in exterior]
            pm = kml.newpolygon(name=name, outerboundaryis=outline)
            pm.description = description
        else:
            # Fallback: drop a point at the centroid for any other geometry type
            if m_lat is not None and m_lon is not None:
                pm = kml.newpoint(name=name, coords=[(m_lon, m_lat)])
            else:
                centroid = d.geometry.centroid
                pm = kml.newpoint(name=name, coords=[(centroid.x, centroid.y)])
            pm.description = description + f"\n(Geometry type: {d.geometry.geom_type})"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    kml.save(str(out_path))
    return out_path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def export_all(
    detections: list[MethaneDetection],
    out_dir: Path,
    *,
    short_id: str,
    site_name: str,
    site_toml: dict | None = None,
    site_dir: "Path | None" = None,
) -> dict[str, Path]:
    """Export all three formats. Returns {format: path}.

    Parameters
    ----------
    detections:
        Detections to export.
    out_dir:
        Output directory for the three files.
    short_id:
        Short site identifier used in filenames.
    site_name:
        Human-readable site name used in KML document title.
    site_toml:
        Full parsed site.toml dict. When present, the ``[masking]`` block
        is read and applied.  When ``None`` or when ``[masking]`` is absent,
        behaviour is unchanged (no masking).
    site_dir:
        Site directory for the audit log. Required for audit log emission
        when masking is active.  When ``None`` the audit log is skipped.
    """
    policy = MaskingPolicy.from_site_toml(site_toml or {})

    xlsx_path = out_dir / f"{short_id}-methane.xlsx"
    geojson_path = out_dir / f"{short_id}-methane.geojson"
    kml_path = out_dir / f"{short_id}-methane.kml"

    paths = {
        "xlsx": export_xlsx(detections, xlsx_path, policy=policy if not policy.is_noop else None),
        "geojson": export_geojson(detections, geojson_path, policy=policy if not policy.is_noop else None),
        "kml": export_kml(detections, kml_path, site_name, policy=policy if not policy.is_noop else None),
    }

    # Emit one data.masked audit event per output file when masking was applied.
    if not policy.is_noop and site_dir is not None:
        from tnv.audit_log import emit as _audit_emit
        _first = (detections[0] if detections else None)
        _tenant_id = getattr(_first, "tenant_id", "") if _first else ""
        _site_id = getattr(_first, "site_id", "") if _first else ""
        _mission_id = getattr(_first, "mission_id", "") if _first else ""
        _policy_summary = {
            "coordinate_precision_m": policy.coordinate_precision_m,
            "pseudonymise_tenant_id": policy.pseudonymise_tenant_id,
            "pseudonymise_reviewer": policy.pseudonymise_reviewer,
            "redact_metadata_keys": list(policy.redact_metadata_keys),
            "salt_hash": pseudonymise(policy.salt, salt="audit-witness")[:8],
        }
        for fmt, path in paths.items():
            _audit_emit(
                site_dir,
                event_type="data.masked",
                severity="notice",
                tenant_id=_tenant_id,
                site_id=_site_id,
                mission_id=_mission_id,
                domain="methane",
                actor="export",
                details={
                    "deliverable_path": str(path),
                    "policy_summary": _policy_summary,
                    "records_masked_count": len(detections),
                },
            )

    return paths
