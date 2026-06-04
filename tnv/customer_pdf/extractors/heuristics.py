from __future__ import annotations

"""Pure-Python heuristics for turning extracted text + tables into
:class:`Finding` objects.

Knows nothing about how the text was obtained. Two surfaces:

* :func:`findings_from_table` — accepts a 2D ``list[list[str]]`` and
  tries to identify which columns map to which Finding fields by
  fuzzy-matching the header row against known column-name patterns.
* :func:`findings_from_text` — scans free-form text for component-ID
  patterns and nearby coordinates / defect labels.

Both are deliberately conservative. False-positives (a Finding that
shouldn't exist) are worse than false-negatives — the operator can
review and add missing findings manually; spurious ones pollute the
deliverable. When in doubt, return nothing and let the operator
notice the gap.

Every Finding emitted here gets ``source=FindingSource.CUSTOMER_PDF``
— provenance is non-negotiable, and the extractor is the boundary
where it gets stamped.
"""

import logging
import re
from dataclasses import dataclass

from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Column-header patterns
# ---------------------------------------------------------------------------

_COMPONENT_HEADERS: frozenset[str] = frozenset({
    "component", "component id", "id", "module", "panel",
    "module id", "panel id", "asset", "asset id",
})
_COMPONENT_TYPE_HEADERS: frozenset[str] = frozenset({
    "type", "component type", "asset type",
})
_DEFECT_HEADERS: frozenset[str] = frozenset({
    "defect", "defect type", "anomaly", "anomaly type",
    "issue", "fault", "fault type", "classification",
})
_SEVERITY_HEADERS: frozenset[str] = frozenset({
    "severity", "priority", "criticality", "risk", "class",
})
_LAT_HEADERS: frozenset[str] = frozenset({
    "lat", "latitude", "gps lat", "gps latitude",
})
_LON_HEADERS: frozenset[str] = frozenset({
    "lon", "lng", "long", "longitude", "gps lon", "gps longitude",
})
_DELTA_T_HEADERS: frozenset[str] = frozenset({
    "delta t", "delta_t", "deltat", "δt", "delta-t",
    "delta t (c)", "delta t (°c)", "dt", "δt (c)",
})
_TIMESTAMP_HEADERS: frozenset[str] = frozenset({
    "timestamp", "time", "datetime", "date", "captured at",
})
_NOTES_HEADERS: frozenset[str] = frozenset({
    "notes", "note", "comments", "comment", "description",
})


@dataclass
class ColumnMap:
    """Index of which table column carries which Finding field.

    Built by :func:`detect_table_columns`; consumed by
    :func:`findings_from_table`. A value of ``None`` means that
    column wasn't found in the header row — Finding gets the field's
    default at construction.
    """

    component_id: int | None = None
    component_type: int | None = None
    defect_type: int | None = None
    severity: int | None = None
    latitude: int | None = None
    longitude: int | None = None
    delta_t_c: int | None = None
    timestamp: int | None = None
    notes: int | None = None

    def is_finding_table(self) -> bool:
        """At minimum we need a component identifier + either a defect
        or a severity to call this a findings table. Anything less and
        we'd be inventing findings from random tables (page-number
        tables, contact-info tables, etc.).
        """
        if self.component_id is None:
            return False
        return self.defect_type is not None or self.severity is not None


def _normalise_header(cell: str) -> str:
    return re.sub(r"\s+", " ", (cell or "").strip().lower())


def detect_table_columns(headers: list[str]) -> ColumnMap:
    """Match a row of header strings against known patterns.

    Returns a :class:`ColumnMap` populated with whichever columns
    matched. Call ``map.is_finding_table()`` to decide whether to
    process the rest of the table.
    """
    out = ColumnMap()
    for idx, raw in enumerate(headers):
        norm = _normalise_header(raw)
        if not norm:
            continue
        if out.component_id is None and norm in _COMPONENT_HEADERS:
            out.component_id = idx
        elif out.component_type is None and norm in _COMPONENT_TYPE_HEADERS:
            out.component_type = idx
        elif out.defect_type is None and norm in _DEFECT_HEADERS:
            out.defect_type = idx
        elif out.severity is None and norm in _SEVERITY_HEADERS:
            out.severity = idx
        elif out.latitude is None and norm in _LAT_HEADERS:
            out.latitude = idx
        elif out.longitude is None and norm in _LON_HEADERS:
            out.longitude = idx
        elif out.delta_t_c is None and norm in _DELTA_T_HEADERS:
            out.delta_t_c = idx
        elif out.timestamp is None and norm in _TIMESTAMP_HEADERS:
            out.timestamp = idx
        elif out.notes is None and norm in _NOTES_HEADERS:
            out.notes = idx
    return out


def _cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return (row[idx] or "").strip()


def _safe_float(value: str) -> float | None:
    if not value:
        return None
    try:
        return float(value.replace(",", "").strip())
    except ValueError:
        return None


def findings_from_table(table: list[list[str]]) -> list[Finding]:
    """Walk a 2D table with the first row taken as headers.

    Returns ``[]`` when the header row doesn't match enough of our
    known column patterns (i.e. ``ColumnMap.is_finding_table()``
    returns False). Empty result is the safe default — better than
    fabricating findings from unrelated tables.
    """
    if not table or len(table) < 2:
        return []
    headers = table[0]
    column_map = detect_table_columns(headers)
    if not column_map.is_finding_table():
        return []

    findings: list[Finding] = []
    for row in table[1:]:
        if not row or not _cell(row, column_map.component_id):
            continue
        readings: dict[str, float] = {}
        dt = _safe_float(_cell(row, column_map.delta_t_c))
        if dt is not None:
            readings["delta_t_c"] = dt

        coordinates: Coordinates | None = None
        lat = _safe_float(_cell(row, column_map.latitude))
        lon = _safe_float(_cell(row, column_map.longitude))
        if lat is not None and lon is not None:
            coordinates = Coordinates(x=lon, y=lat, crs="EPSG:4326")

        findings.append(
            Finding.new(
                source=FindingSource.CUSTOMER_PDF,
                component_id=_cell(row, column_map.component_id),
                component_type=_cell(row, column_map.component_type),
                defect_type=_cell(row, column_map.defect_type),
                severity=_cell(row, column_map.severity),
                readings=readings,
                timestamp=_cell(row, column_map.timestamp),
                coordinates=coordinates,
                notes=_cell(row, column_map.notes),
            )
        )
        # Findings extracted from tables that include a coordinate are
        # already at "consumer GPS" precision (vendor reports typically
        # use the same source as our own EXIF). Tag accordingly so the
        # resolver doesn't downgrade them.
        if coordinates is not None:
            findings[-1].confidence_tier = ConfidenceTier.STANDARD_GPS_M
    return findings


# ---------------------------------------------------------------------------
# Free-text scanning
# ---------------------------------------------------------------------------


# INV-03/STR-12/MOD-08, INV03-STR12-MOD08, MOD-08, STR-12, etc.
_COMPONENT_ID_RE = re.compile(
    r"\b(?:INV[-/]?\d+[-/]STR[-/]?\d+[-/]MOD[-/]?\d+"
    r"|INV[-/]?\d+[-/]STR[-/]?\d+"
    r"|MOD[-/]?\d{1,4}"
    r"|STR[-/]?\d{1,4}"
    r"|PANEL[-/]?\d{1,6})\b",
    re.IGNORECASE,
)

# (-103.5048, 31.6058) or 31.6058,-103.5048 or 31.6058 N 103.5048 W
_LAT_LON_PAIR_RE = re.compile(
    r"(-?\d{1,3}\.\d{2,8})\s*[,\s]\s*(-?\d{1,3}\.\d{2,8})"
)


def findings_from_text(text: str) -> list[Finding]:
    """Scan free-form text for component-ID patterns; emit one Finding
    per unique component_id seen.

    Looks for nearby coordinates (within 200 chars after the component
    ID) and pulls them onto the Finding when found. This is a coarse
    fallback for vendor reports that publish findings as prose ("Panel
    INV-03/STR-12/MOD-08 showed a hot spot at 31.605, -103.504 …")
    instead of as a structured table; precision is poor and most
    deliverables benefit more from the table pass — but a partial
    finding is better than nothing for the operator to start with.
    """
    if not text:
        return []
    seen: set[str] = set()
    findings: list[Finding] = []
    for match in _COMPONENT_ID_RE.finditer(text):
        comp_id = match.group(0).upper().replace("/", "-")
        if comp_id in seen:
            continue
        seen.add(comp_id)
        # Look for a coordinate within ~one sentence after the
        # component mention.
        window_end = min(match.end() + 200, len(text))
        snippet = text[match.start():window_end]
        coords = _scan_coordinates(snippet)
        findings.append(
            Finding.new(
                source=FindingSource.CUSTOMER_PDF,
                component_id=comp_id,
                coordinates=coords,
                notes=snippet.replace("\n", " ").strip()[:200],
            )
        )
        if coords is not None:
            findings[-1].confidence_tier = ConfidenceTier.STANDARD_GPS_M
    return findings


def _scan_coordinates(snippet: str) -> Coordinates | None:
    """Return the first plausible lat/lon pair in ``snippet`` or
    ``None``.

    Plausibility check: latitude in ``[-90, 90]``, longitude in
    ``[-180, 180]``. Rejects out-of-range matches (which can appear
    when a regex catches two random decimal numbers).
    """
    for match in _LAT_LON_PAIR_RE.finditer(snippet):
        a = float(match.group(1))
        b = float(match.group(2))
        # Try (lat, lon) first then (lon, lat).
        for lat, lon in ((a, b), (b, a)):
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return Coordinates(x=lon, y=lat, crs="EPSG:4326")
    return None
