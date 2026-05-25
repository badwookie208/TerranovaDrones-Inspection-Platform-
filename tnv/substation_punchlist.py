"""
Punch-list exporters for SubstationDetection records: XLSX (O&M routing),
GeoJSON (modern GIS), KML (Google Earth / field review).

Kept intentionally separate from tnv.methane_punchlist — substation is a
different domain with different columns, geometry types, NERC CIP tagging,
and NETA-aligned severity vocabulary.

Masking (ISO/IEC 27001:2022 A.8.11)
------------------------------------
``export_all`` accepts an optional ``site_toml`` dict. When present, masking
policy is read from the ``[masking]`` block and applied per-record.  The
``bay_id`` / ``bay_name`` fields are the primary redaction targets for
BCSI / CEII-sensitive substation deliverables. A ``data.masked`` audit-log
event is emitted per output file when masking is active.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import geopandas
import simplekml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from shapely.geometry import mapping

from ml.inference.substation import SubstationDetection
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
    "bay_id",
    "bay_name",
    "voltage_level_kv",
    "modality",
    "component_class",
    "component_material",
    "severity_tier",
    "confidence",
    "peak_temp_c",
    "delta_t_phase_c",
    "discharge_intensity",
    "vegetation_height_estimate_m",
    "model_version",
    "nerc_cip_classification",
    "crs",
    "centroid_lat",
    "centroid_lon",
    "created_at_utc",
    "extractor_version",
]


def _row(d: SubstationDetection, masked_rec: dict | None = None) -> list:
    """Build an XLSX row. When ``masked_rec`` is provided (masking active),
    use masked field values from that dict."""
    created_at = d.to_dict().get("created_at_utc", "")
    if masked_rec is not None:
        tenant_id = masked_rec.get("tenant_id", d.tenant_id)
        bay_id = masked_rec.get("bay_id", d.bay_id)
        bay_name = masked_rec.get("bay_name", d.bay_name)
        centroid_lat = masked_rec.get("centroid_lat", float(d.centroid_lat))
        centroid_lon = masked_rec.get("centroid_lon", float(d.centroid_lon))
    else:
        tenant_id = d.tenant_id
        bay_id = d.bay_id
        bay_name = d.bay_name
        centroid_lat = float(d.centroid_lat)
        centroid_lon = float(d.centroid_lon)
    return [
        str(d.detection_id),
        tenant_id,
        d.mission_id,
        d.site_id,
        bay_id,
        bay_name,
        float(d.voltage_level_kv),
        d.modality,
        d.component_class,
        d.component_material,
        d.severity_tier,
        float(d.confidence),
        float(d.peak_temp_c) if d.peak_temp_c is not None else None,
        float(d.delta_t_phase_c) if d.delta_t_phase_c is not None else None,
        float(d.discharge_intensity) if d.discharge_intensity is not None else None,
        (
            float(d.vegetation_height_estimate_m)
            if d.vegetation_height_estimate_m is not None
            else None
        ),
        d.model_version,
        d.nerc_cip_classification,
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
    detections: list[SubstationDetection],
    policy: MaskingPolicy,
) -> list[tuple[SubstationDetection, dict]]:
    """Return ``[(detection, masked_dict), ...]``. Failed records are omitted."""
    results: list[tuple[SubstationDetection, dict]] = []
    for d in detections:
        try:
            base_dict = d.to_dict()
            masked = apply_to(base_dict, policy, domain="substation")
            results.append((d, masked))
        except Exception as exc:
            det_id = getattr(d, "detection_id", "unknown")
            _logger.error(
                "masking.apply_to failed for detection %s (domain=substation): %s — "
                "record omitted from export",
                det_id,
                exc,
            )
    return results


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def export_xlsx(
    detections: list[SubstationDetection],
    out_path: Path,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Substation Detections"

    ws.append(_HEADERS)
    header_fill = PatternFill("solid", fgColor="003B5C")
    for col in range(1, len(_HEADERS) + 1):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = header_fill
        c.alignment = Alignment(horizontal="left", vertical="center")

    if policy is not None and not policy.is_noop:
        pairs = _apply_masking_to_detections(detections, policy)
        for d, masked in pairs:
            ws.append(_row(d, masked))
    else:
        for d in detections:
            ws.append(_row(d))

    # Column widths derived from longest header name (minimum 12).
    for i, header in enumerate(_HEADERS, start=1):
        width = max(len(header) + 2, 12)
        ws.column_dimensions[get_column_letter(i)].width = width

    ws.freeze_panes = "A2"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


# ---------------------------------------------------------------------------
# GeoJSON
# ---------------------------------------------------------------------------


def export_geojson(
    detections: list[SubstationDetection],
    out_path: Path,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    if not detections:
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
    detections: list[SubstationDetection],
    out_path: Path,
    site_name: str,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    kml = simplekml.Kml(name=f"{site_name} — Substation Detections")

    if policy is not None and not policy.is_noop:
        pairs = _apply_masking_to_detections(detections, policy)
        iter_dets = [(d, m) for d, m in pairs]
    else:
        iter_dets = [(d, None) for d in detections]

    for d, masked in iter_dets:
        name = f"{d.component_class} {str(d.detection_id)[:8]}"
        description = (
            f"Confidence: {d.confidence}\n"
            f"Model version: {d.model_version}\n"
            f"Severity tier: {d.severity_tier}\n"
            f"NERC CIP classification: {d.nerc_cip_classification}\n"
            f"Component class: {d.component_class}\n"
            f"Modality: {d.modality}"
        )

        if masked is not None:
            m_lat = masked.get("centroid_lat")
            m_lon = masked.get("centroid_lon")
        else:
            m_lat = m_lon = None

        geom_type = d.geometry.geom_type.lower()
        if geom_type == "point":
            if m_lat is not None and m_lon is not None:
                pm = kml.newpoint(name=name, coords=[(m_lon, m_lat)])
            else:
                pm = kml.newpoint(name=name, coords=[(d.geometry.x, d.geometry.y)])
            pm.description = description
        elif geom_type in ("polygon", "multipolygon"):
            if geom_type == "polygon":
                exterior = list(d.geometry.exterior.coords)
            else:
                largest = max(d.geometry.geoms, key=lambda g: g.area)
                exterior = list(largest.exterior.coords)
            outline = [(c[0], c[1]) for c in exterior]
            pm = kml.newpolygon(name=name, outerboundaryis=outline)
            pm.description = description
        else:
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
    detections: list[SubstationDetection],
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
    site_toml:
        Full parsed site.toml dict.  When present, the ``[masking]`` block is
        read and applied.  ``bay_id`` / ``bay_name`` are the primary BCSI /
        CEII redaction targets for substation exports.
    site_dir:
        Site directory for audit-log emission.  Skipped when ``None``.
    """
    policy = MaskingPolicy.from_site_toml(site_toml or {})

    xlsx_path = out_dir / f"{short_id}-substation.xlsx"
    geojson_path = out_dir / f"{short_id}-substation.geojson"
    kml_path = out_dir / f"{short_id}-substation.kml"

    paths = {
        "xlsx": export_xlsx(detections, xlsx_path, policy=policy if not policy.is_noop else None),
        "geojson": export_geojson(detections, geojson_path, policy=policy if not policy.is_noop else None),
        "kml": export_kml(detections, kml_path, site_name, policy=policy if not policy.is_noop else None),
    }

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
                domain="substation",
                actor="export",
                details={
                    "deliverable_path": str(path),
                    "policy_summary": _policy_summary,
                    "records_masked_count": len(detections),
                },
            )

    return paths
