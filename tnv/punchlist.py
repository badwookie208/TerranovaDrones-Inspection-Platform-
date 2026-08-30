"""
Punch-list exporters: XLSX (O&M routing), GeoJSON (modern GIS), KML (Google Earth).

All three exports carry the same anomaly records; the formats differ only in
shape. Customers who want to merge results into their own platform pick whichever
format matches their stack.

Masking (ISO/IEC 27001:2022 A.8.11)
------------------------------------
``export_all`` accepts an optional ``site_toml`` dict (the full parsed
site.toml). When present, masking policy is read from the ``[masking]``
block and applied per-record before building XLSX rows / KML placemarks /
GeoJSON features. A ``data.masked`` audit-log event is emitted per output
file when masking is active. If the ``[masking]`` block is absent (or
``site_toml`` is ``None``), behaviour is unchanged from the pre-masking
baseline.

The solar pipeline uses the legacy ``ClassifiedAnomaly`` shape (not the
richer ``SolarDetection`` used by the three new domain punchlists). The
masking module's ``apply_to`` expects ``centroid_lat`` / ``centroid_lon``
keys; this module injects them from ``ClassifiedAnomaly.lat`` /
``ClassifiedAnomaly.lon`` before calling ``apply_to``, then reads the
masked values back into the row/feature. Fields not present on
``ClassifiedAnomaly`` (e.g. ``tenant_id``) are no-ops for the dict-keyed
policy actions — that is the expected behaviour for the legacy shape and
is not a regression to fix here. Full ``SolarDetection`` migration tracked
upstream in the A.8.11 fifth follow-up of
``docs/compliance/regulatory-threshold-audit-2026-05-22.md``.
"""
from __future__ import annotations

import logging
from pathlib import Path
import json

import simplekml
from io import BytesIO

from openpyxl import Workbook
from openpyxl.drawing.image import Image as OpenpyxlImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .qr import generate_qr_png, geo_uri_for_anomaly

from .classify import ClassifiedAnomaly
from .masking import MaskingPolicy, apply_to, pseudonymise

_logger = logging.getLogger(__name__)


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


#: 🔴 `confidence` IS NOT EXPORTED TO THE CUSTOMER, and must not be re-added.
#:
#: `tnv.classify._confidence_for` is a four-level heuristic -- 0.95 when a
#: pattern hint matched and ΔT was in range, down to 0.40 -- and its docstring
#: says so. The word "heuristic" never reached the customer: it was rendered as
#: a bare number in a column headed "Confidence", which a reader takes as
#: "95% likely correct".
#:
#: MEASURED 2026-08-30 against 1,255 adjudicated findings on block 087, it does
#: not merely fail to inform, it points the WRONG WAY:
#:
#:     confidence 0.40   n=808   actually confirmed 43.8%
#:     confidence 0.95   n=447   actually confirmed 30.0%
#:     AUC 0.474
#:
#: The findings it calls 95% confident are LESS likely to be real than the ones
#: it calls 40%. (On the unbiased random sample it measures 0.490 -- both at or
#: below chance.) Only those two of its four branches ever fire, because
#: `classify` returns on the first matching pattern hint.
#:
#: Owner decision 2026-08-30: keep the heuristic internally, where it feeds
#: class assignment and queue ordering, and remove it from the three delivered
#: formats. Any customer-visible form invites a reader to weight findings by a
#: number that is anti-correlated with truth. The artifact rejector's model card
#: already applies this discipline to its own scores; it had not reached the one
#: field actually named "Confidence".
_CONFIDENCE_IS_INTERNAL_ONLY = True


def _sort_for_om(anomalies: list[ClassifiedAnomaly]) -> list[ClassifiedAnomaly]:
    """Severity desc, then production impact desc, then address asc.

    Sort runs on the unmasked attributes so ordering is stable for O&M
    routing regardless of what the export ultimately renders.
    """
    return sorted(
        anomalies,
        key=lambda a: (SEVERITY_RANK.get(a.severity, 9), -a.kw_affected, a.address),
    )


# ---------------------------------------------------------------------------
# Masking helpers (internal)
# ---------------------------------------------------------------------------


def _apply_masking_to_anomalies(
    anomalies: list[ClassifiedAnomaly],
    policy: MaskingPolicy,
) -> list[tuple[ClassifiedAnomaly, dict]]:
    """Return ``[(anomaly, masked_dict), ...]``.

    Records that fail masking are omitted from the returned list and logged
    at ``logger.error`` — better to omit than to leak unmasked data.
    """
    results: list[tuple[ClassifiedAnomaly, dict]] = []
    for a in anomalies:
        try:
            base_dict = a.to_dict()
            # ClassifiedAnomaly stores lat/lon directly; the masking module
            # keys off centroid_lat/centroid_lon. Inject them so coordinate
            # masking takes effect on this shape.
            base_dict.setdefault("centroid_lat", a.lat)
            base_dict.setdefault("centroid_lon", a.lon)
            masked = apply_to(base_dict, policy, domain="solar")
            results.append((a, masked))
        except Exception as exc:
            _logger.error(
                "masking.apply_to failed for anomaly %s (domain=solar): %s — "
                "record omitted from export",
                getattr(a, "id", "unknown"),
                exc,
            )
    return results


def _masked_lat_lon(a: ClassifiedAnomaly, masked: dict | None) -> tuple[float, float]:
    """Return (lat, lon) — masked when present, else the anomaly's own."""
    if masked is not None:
        m_lat = masked.get("centroid_lat")
        m_lon = masked.get("centroid_lon")
        if m_lat is not None and m_lon is not None:
            return float(m_lat), float(m_lon)
    return a.lat, a.lon


def _masked_field(a: ClassifiedAnomaly, masked: dict | None, field: str):
    """Return masked dict's ``field`` if present, else the anomaly's attribute.

    Lets ``redact_metadata_keys`` and ``redact_path_segments`` flow through
    to whatever string field the operator chose to mask (address,
    recommended_action, thumbnails, etc.) without the exporter caring.
    """
    if masked is not None and field in masked:
        return masked[field]
    return getattr(a, field)


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def export_xlsx(
    anomalies: list[ClassifiedAnomaly],
    out_path: Path,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Punch List"

    headers = [
        "ID", "Repeat", "Cluster size", "Severity", "Class",
        "Inverter / String / Module",
        "Latitude", "Longitude", "Delta T (C)",
        "kW affected", "Recommended Action", "QR",
    ]
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="003B5C")  # Terranova navy
        c.alignment = Alignment(horizontal="left", vertical="center")

    sorted_anoms = _sort_for_om(anomalies)

    if policy is not None and not policy.is_noop:
        # Mask preserving the sorted order: build dict-by-id then walk in order.
        masked_by_id = {a.id: m for a, m in _apply_masking_to_anomalies(sorted_anoms, policy)}
        rows = [(a, masked_by_id.get(a.id)) for a in sorted_anoms if a.id in masked_by_id]
    else:
        rows = [(a, None) for a in sorted_anoms]

    for a, masked in rows:
        lat, lon = _masked_lat_lon(a, masked)
        # PR γ of the YoY trend arc — 🔁 marker when the anomaly was
        # tagged by the analyze pipeline as a repeat from a prior
        # inspection. Empty string for new anomalies + for runs that
        # had no prior to compare against (first-inspection path).
        repeat_marker = "🔁" if getattr(a, "is_repeat", False) else ""
        # Anomaly-clustering item — "Cluster size" column shows the
        # number of adjacent-frame observations the primary anomaly
        # represents (1 = singleton; N = clustered). The XLSX input
        # is already de-dupped to primaries by tnv.analyze.run; this
        # column tells O&M crews how many frames consolidated into
        # the line item.
        cluster_size = getattr(a, "cluster_size", 1)
        ws.append([
            a.id,
            repeat_marker,
            cluster_size,
            a.severity,
            a.class_name,
            _masked_field(a, masked, "address"),
            lat,
            lon,
            a.delta_t_c,
            a.kw_affected,
            _masked_field(a, masked, "recommended_action"),
            "",  # QR column — image anchored below.
        ])
        row_idx = ws.max_row
        fill = SEVERITY_FILL.get(a.severity)
        if fill is not None:
            for col in range(1, len(headers) + 1):
                ws.cell(row=row_idx, column=col).fill = fill

        # Per-anomaly QR (unscoped customer-value item) — encodes a
        # `geo:` URI with coords + label. O&M crews scan the QR
        # with a phone camera; system maps app opens with the
        # location pinned and the anomaly metadata as the pin
        # label. Coordinate-precision masking (handled upstream)
        # flows through `lat`/`lon` here so a masked anomaly's
        # QR points at the masked location, not the raw one.
        masked_anomaly_for_qr = {
            "lat": lat,
            "lon": lon,
            "id": a.id,
            "class_slug": a.class_slug,
            "severity": a.severity,
        }
        png_bytes = generate_qr_png(geo_uri_for_anomaly(masked_anomaly_for_qr))
        if png_bytes:
            qr_image = OpenpyxlImage(BytesIO(png_bytes))
            qr_image.width = 60
            qr_image.height = 60
            qr_cell = f"{get_column_letter(len(headers))}{row_idx}"
            ws.add_image(qr_image, qr_cell)
            ws.row_dimensions[row_idx].height = 48

    # Column widths — Repeat + Cluster size columns inserted
    # between ID and Severity (anomaly-clustering item); QR
    # column appended at the rightmost edge (per-anomaly QR
    # codes item; widened to fit ~60px embedded image).
    widths = [10, 8, 10, 14, 28, 28, 12, 12, 11, 11, 12, 40, 10]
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
    anomalies: list[ClassifiedAnomaly],
    out_path: Path,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    if policy is not None and not policy.is_noop:
        pairs = _apply_masking_to_anomalies(anomalies, policy)
    else:
        pairs = [(a, None) for a in anomalies]

    features = []
    for a, masked in pairs:
        lat, lon = _masked_lat_lon(a, masked)
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [lon, lat],
            },
            "properties": {
                "id": a.id,
                "class": a.class_name,
                "class_slug": a.class_slug,
                "severity": a.severity,
                "delta_t_c": a.delta_t_c,
                "address": _masked_field(a, masked, "address"),
                "kw_affected": a.kw_affected,
                "recommended_action": _masked_field(a, masked, "recommended_action"),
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


# ---------------------------------------------------------------------------
# KML
# ---------------------------------------------------------------------------


def export_kml(
    anomalies: list[ClassifiedAnomaly],
    out_path: Path,
    site_name: str,
    *,
    policy: MaskingPolicy | None = None,
) -> Path:
    kml = simplekml.Kml(name=f"{site_name} — Thermal Anomalies")

    # Group folders by severity so it's easy to toggle in Google Earth
    folders: dict[str, simplekml.Folder] = {}
    for sev in ("High", "Medium-High", "Medium", "Low"):
        folders[sev] = kml.newfolder(name=sev)

    sorted_anoms = _sort_for_om(anomalies)

    if policy is not None and not policy.is_noop:
        masked_by_id = {a.id: m for a, m in _apply_masking_to_anomalies(sorted_anoms, policy)}
        rows = [(a, masked_by_id.get(a.id)) for a in sorted_anoms if a.id in masked_by_id]
    else:
        rows = [(a, None) for a in sorted_anoms]

    for a, masked in rows:
        folder = folders.get(a.severity, kml.document)
        lat, lon = _masked_lat_lon(a, masked)
        address = _masked_field(a, masked, "address")
        action = _masked_field(a, masked, "recommended_action")
        pnt = folder.newpoint(name=f"{a.id} — {a.class_name}", coords=[(lon, lat)])
        pnt.description = (
            f"Class: {a.class_name}\n"
            f"Severity: {a.severity}\n"
            f"Delta T: {a.delta_t_c:+.1f} C\n"
            f"Address: {address}\n"
            f"kW affected: {a.kw_affected:.2f}\n"
            f"Action: {action}"
        )
        color = KML_COLORS.get(a.severity, simplekml.Color.white)
        pnt.style.iconstyle.color = color
        pnt.style.iconstyle.scale = 1.1
        pnt.style.labelstyle.color = color

    out_path.parent.mkdir(parents=True, exist_ok=True)
    kml.save(str(out_path))
    return out_path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def export_all(
    anomalies: list[ClassifiedAnomaly],
    deliverable_dir: Path,
    short_id: str,
    site_name: str,
    *,
    site_toml: dict | None = None,
    site_dir: Path | None = None,
    xlsx_primary_only: list[ClassifiedAnomaly] | None = None,
) -> dict[str, Path]:
    """Export all three formats. Returns ``{format: path}``.

    Parameters
    ----------
    anomalies:
        Classified anomalies to export. Geojson + kml use the full
        list (each per-frame observation is a distinct spatial point).
    deliverable_dir:
        Output directory for the three files.
    short_id:
        Short site identifier used in filenames.
    site_name:
        Human-readable site name used in KML document title.
    site_toml:
        Full parsed site.toml dict. When present, the ``[masking]`` block
        is read and applied. When ``None`` or when ``[masking]`` is absent,
        behaviour is unchanged (no masking).
    site_dir:
        Site directory for the audit log. Required for ``data.masked`` audit
        event emission when masking is active. When ``None`` the audit event
        is skipped silently.
    xlsx_primary_only:
        Pre-filtered de-dupped list (one anomaly per cluster — the
        cluster's primary) for the XLSX export. When ``None``
        defaults to *anomalies* (no de-dup; backward-compat with
        callers that haven't run :func:`tnv.cluster.cluster_anomalies`
        beforehand). The anomaly-clustering item routes the
        primary-only list here so O&M crews see one row per cluster
        in the punch list.
    """
    policy = MaskingPolicy.from_site_toml(site_toml or {})
    effective = policy if not policy.is_noop else None

    xlsx_input = xlsx_primary_only if xlsx_primary_only is not None else anomalies

    paths = {
        "xlsx":    export_xlsx(xlsx_input,    deliverable_dir / f"{short_id}-anomalies.xlsx", policy=effective),
        "geojson": export_geojson(anomalies, deliverable_dir / f"{short_id}-anomalies.geojson", policy=effective),
        "kml":     export_kml(anomalies,     deliverable_dir / f"{short_id}-anomalies.kml", site_name, policy=effective),
    }

    if effective is not None and site_dir is not None:
        from tnv.audit_log import emit as _audit_emit

        # ClassifiedAnomaly carries no tenant/site/mission fields; read from
        # site.toml [detect] when present, fall back to empty string.
        detect_cfg = (site_toml or {}).get("detect", {}) if site_toml else {}
        tenant_id = str(detect_cfg.get("tenant_id", ""))
        site_id = str(detect_cfg.get("site_id", ""))
        mission_id = str(detect_cfg.get("mission_id", ""))

        policy_summary = {
            "coordinate_precision_m": policy.coordinate_precision_m,
            "pseudonymise_tenant_id": policy.pseudonymise_tenant_id,
            "pseudonymise_reviewer": policy.pseudonymise_reviewer,
            "redact_metadata_keys": list(policy.redact_metadata_keys),
            "redact_path_segments": list(policy.redact_path_segments),
            "salt_witness": pseudonymise(policy.salt, salt="audit-witness")[:8],
        }
        for fmt, path in paths.items():
            _audit_emit(
                site_dir,
                event_type="data.masked",
                severity="notice",
                tenant_id=tenant_id,
                site_id=site_id,
                mission_id=mission_id,
                domain="solar",
                actor="tnv.punchlist.export_all",
                details={
                    "deliverable_path": str(path),
                    "format": fmt,
                    "policy_summary": policy_summary,
                    "records_masked_count": len(anomalies),
                },
            )

    return paths
