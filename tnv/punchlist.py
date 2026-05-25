"""
Punch-list exporters: XLSX (O&M routing), GeoJSON (modern GIS), KML (Google Earth).

All three exports carry the same anomaly records; the formats differ only in
shape. Customers who want to merge results into their own platform pick whichever
format matches their stack.
"""
from __future__ import annotations

import json
from pathlib import Path

import simplekml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .classify import ClassifiedAnomaly


SEVERITY_RANK = {"High": 0, "Medium-High": 1, "Medium": 2, "Low": 3, "Reject": 9}

SEVERITY_FILL = {
    "High":         PatternFill("solid", fgColor="F8D7DA"),  # light red
    "Medium-High":  PatternFill("solid", fgColor="FFE8CC"),  # light orange
    "Medium":       PatternFill("solid", fgColor="FFF3CD"),  # light yellow
    "Low":          PatternFill("solid", fgColor="E2E3E5"),  # light grey
}

KML_COLORS = {
    "High":         simplekml.Color.rgb(200, 50, 50, 255),
    "Medium-High":  simplekml.Color.rgb(230, 130, 30, 255),
    "Medium":       simplekml.Color.rgb(230, 200, 30, 255),
    "Low":          simplekml.Color.rgb(120, 120, 120, 255),
}


def _sort_for_om(anomalies: list[ClassifiedAnomaly]) -> list[ClassifiedAnomaly]:
    """Severity desc, then production impact desc, then address asc."""
    return sorted(
        anomalies,
        key=lambda a: (SEVERITY_RANK.get(a.severity, 9), -a.kw_affected, a.address),
    )


def export_xlsx(anomalies: list[ClassifiedAnomaly], out_path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Punch List"

    headers = [
        "ID", "Severity", "Class", "Inverter / String / Module",
        "Latitude", "Longitude", "Delta T (C)", "Confidence",
        "kW affected", "Recommended Action",
    ]
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="003B5C")  # Terranova navy
        c.alignment = Alignment(horizontal="left", vertical="center")

    for a in _sort_for_om(anomalies):
        ws.append([
            a.id,
            a.severity,
            a.class_name,
            a.address,
            a.lat,
            a.lon,
            a.delta_t_c,
            a.confidence,
            a.kw_affected,
            a.recommended_action,
        ])
        fill = SEVERITY_FILL.get(a.severity)
        if fill is not None:
            row_idx = ws.max_row
            for col in range(1, len(headers) + 1):
                ws.cell(row=row_idx, column=col).fill = fill

    # Column widths
    widths = [10, 14, 28, 28, 12, 12, 11, 11, 12, 40]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.freeze_panes = "A2"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


def export_geojson(anomalies: list[ClassifiedAnomaly], out_path: Path) -> Path:
    features = []
    for a in anomalies:
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [a.lon, a.lat],
            },
            "properties": {
                "id": a.id,
                "class": a.class_name,
                "class_slug": a.class_slug,
                "severity": a.severity,
                "delta_t_c": a.delta_t_c,
                "confidence": a.confidence,
                "address": a.address,
                "kw_affected": a.kw_affected,
                "recommended_action": a.recommended_action,
            },
        })

    fc = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
        "features": features,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(fc, indent=2), encoding="utf-8")
    return out_path


def export_kml(anomalies: list[ClassifiedAnomaly], out_path: Path, site_name: str) -> Path:
    kml = simplekml.Kml(name=f"{site_name} — Thermal Anomalies")

    # Group folders by severity so it's easy to toggle in Google Earth
    folders: dict[str, simplekml.Folder] = {}
    for sev in ("High", "Medium-High", "Medium", "Low"):
        folders[sev] = kml.newfolder(name=sev)

    for a in _sort_for_om(anomalies):
        folder = folders.get(a.severity, kml.document)
        pnt = folder.newpoint(name=f"{a.id} — {a.class_name}", coords=[(a.lon, a.lat)])
        pnt.description = (
            f"Class: {a.class_name}\n"
            f"Severity: {a.severity}\n"
            f"Delta T: {a.delta_t_c:+.1f} C\n"
            f"Confidence: {a.confidence:.2f}\n"
            f"Address: {a.address}\n"
            f"kW affected: {a.kw_affected:.2f}\n"
            f"Action: {a.recommended_action}"
        )
        color = KML_COLORS.get(a.severity, simplekml.Color.white)
        pnt.style.iconstyle.color = color
        pnt.style.iconstyle.scale = 1.1
        pnt.style.labelstyle.color = color

    out_path.parent.mkdir(parents=True, exist_ok=True)
    kml.save(str(out_path))
    return out_path


def export_all(
    anomalies: list[ClassifiedAnomaly],
    deliverable_dir: Path,
    short_id: str,
    site_name: str,
    masking_policy: object = None,  # type: ignore[assignment]
) -> dict[str, Path]:
    """Export all three formats. Returns {format: path}.

    .. note::
        ``masking_policy`` is accepted but NOT YET applied. The solar
        punchlist uses the legacy ``ClassifiedAnomaly`` type rather than the
        ``SolarDetection`` dataclass used by the three new domain punchlists.
        TODO(masking): wire ``site_toml`` through the solar call chain
        (``tnv/analyze.py`` → ``tnv/punchlist.py``) once the solar pipeline is
        migrated to ``SolarDetection``. Tracked as a known partial gap in the
        A.8.11 fifth follow-up in
        ``docs/compliance/regulatory-threshold-audit-2026-05-22.md``.
    """
    paths = {
        "xlsx":    export_xlsx(anomalies,    deliverable_dir / f"{short_id}-anomalies.xlsx"),
        "geojson": export_geojson(anomalies, deliverable_dir / f"{short_id}-anomalies.geojson"),
        "kml":     export_kml(anomalies,     deliverable_dir / f"{short_id}-anomalies.kml", site_name),
    }
    return paths
