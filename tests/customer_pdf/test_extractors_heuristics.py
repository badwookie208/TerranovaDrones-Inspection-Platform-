from __future__ import annotations

"""Tests for the pure-Python extraction heuristics (PR C).

No PDFs involved — these are unit tests against synthetic table
arrays and text strings. The PDF-driven tests live in
``test_extractors_native.py`` (integration) and
``test_extractors_orchestrator.py`` (dispatch).
"""

import pytest

from tnv.customer_pdf.extractors.heuristics import (
    ColumnMap,
    detect_table_columns,
    findings_from_table,
    findings_from_text,
)
from tnv.customer_pdf.schema import ConfidenceTier, FindingSource


# ---------------------------------------------------------------------------
# detect_table_columns
# ---------------------------------------------------------------------------


def test_detect_columns_matches_common_headers():
    headers = [
        "Component ID", "Type", "Defect", "Severity",
        "Latitude", "Longitude", "Delta T (C)", "Notes",
    ]
    cmap = detect_table_columns(headers)
    assert cmap.component_id == 0
    assert cmap.component_type == 1
    assert cmap.defect_type == 2
    assert cmap.severity == 3
    assert cmap.latitude == 4
    assert cmap.longitude == 5
    assert cmap.delta_t_c == 6
    assert cmap.notes == 7


def test_detect_columns_normalizes_whitespace_and_case():
    headers = ["  COMPONENT  ID  ", " defect Type ", "SEVERITY"]
    cmap = detect_table_columns(headers)
    assert cmap.component_id == 0
    assert cmap.defect_type == 1
    assert cmap.severity == 2


def test_detect_columns_returns_empty_map_when_no_match():
    cmap = detect_table_columns(["Page", "Footer", "Reference"])
    assert cmap.component_id is None
    assert cmap.is_finding_table() is False


def test_is_finding_table_requires_component_plus_defect_or_severity():
    only_component = ColumnMap(component_id=0)
    assert only_component.is_finding_table() is False

    component_plus_defect = ColumnMap(component_id=0, defect_type=1)
    assert component_plus_defect.is_finding_table() is True

    component_plus_severity = ColumnMap(component_id=0, severity=2)
    assert component_plus_severity.is_finding_table() is True

    no_component = ColumnMap(defect_type=0, severity=1)
    assert no_component.is_finding_table() is False


# ---------------------------------------------------------------------------
# findings_from_table
# ---------------------------------------------------------------------------


def test_findings_from_table_extracts_row_per_finding():
    table = [
        ["Component", "Defect", "Severity", "Latitude", "Longitude", "Delta T"],
        ["INV-01/STR-02/MOD-03", "bypass diode", "high", "31.61", "-103.50", "18.4"],
        ["INV-01/STR-02/MOD-04", "soiling", "low", "31.62", "-103.51", "4.0"],
    ]
    findings = findings_from_table(table)
    assert len(findings) == 2

    assert findings[0].source == FindingSource.CUSTOMER_PDF
    assert findings[0].component_id == "INV-01/STR-02/MOD-03"
    assert findings[0].defect_type == "bypass diode"
    assert findings[0].severity == "high"
    assert findings[0].readings == {"delta_t_c": 18.4}
    assert findings[0].coordinates is not None
    assert findings[0].coordinates.x == pytest.approx(-103.50)
    assert findings[0].coordinates.y == pytest.approx(31.61)
    # Tables with lat/lon should be tagged at the standard-GPS tier.
    assert findings[0].confidence_tier == ConfidenceTier.STANDARD_GPS_M

    assert findings[1].component_id == "INV-01/STR-02/MOD-04"


def test_findings_from_table_returns_empty_when_no_finding_columns():
    table = [
        ["Page", "Reference", "Section"],
        ["1", "A.1", "Site overview"],
    ]
    assert findings_from_table(table) == []


def test_findings_from_table_skips_rows_with_no_component_id():
    table = [
        ["Component", "Defect"],
        ["", "stray row"],
        ["MOD-99", "real finding"],
        [None, "another stray"],
    ]
    findings = findings_from_table(table)
    assert len(findings) == 1
    assert findings[0].component_id == "MOD-99"


def test_findings_from_table_handles_missing_lat_lon():
    table = [
        ["Component", "Defect", "Severity"],
        ["MOD-12", "hot spot", "medium"],
    ]
    findings = findings_from_table(table)
    assert len(findings) == 1
    assert findings[0].coordinates is None
    # No coordinate → tier stays UNRESOLVED.
    assert findings[0].confidence_tier == ConfidenceTier.UNRESOLVED


def test_findings_from_table_handles_non_numeric_lat_lon():
    table = [
        ["Component", "Defect", "Latitude", "Longitude"],
        ["MOD-12", "hot spot", "N/A", "see notes"],
    ]
    findings = findings_from_table(table)
    assert len(findings) == 1
    assert findings[0].coordinates is None


def test_findings_from_table_handles_only_headers():
    table = [["Component", "Defect"]]
    assert findings_from_table(table) == []


def test_findings_from_table_handles_empty_input():
    assert findings_from_table([]) == []


# ---------------------------------------------------------------------------
# findings_from_text
# ---------------------------------------------------------------------------


def test_findings_from_text_single_component_with_coord():
    text = (
        "Inspection notes — Panel INV-03/STR-12/MOD-08 showed a hot spot at "
        "31.605, -103.504 during the morning pass."
    )
    findings = findings_from_text(text)
    assert len(findings) == 1
    assert findings[0].component_id == "INV-03-STR-12-MOD-08"
    assert findings[0].source == FindingSource.CUSTOMER_PDF
    assert findings[0].coordinates is not None
    assert findings[0].coordinates.x == pytest.approx(-103.504)
    assert findings[0].coordinates.y == pytest.approx(31.605)
    assert findings[0].confidence_tier == ConfidenceTier.STANDARD_GPS_M


def test_findings_from_text_dedupes_by_component_id():
    text = (
        "Panel MOD-42 is bad. MOD-42 again later in the prose. MOD-42 third time."
    )
    findings = findings_from_text(text)
    assert len(findings) == 1
    assert findings[0].component_id == "MOD-42"


def test_findings_from_text_multiple_components():
    text = "MOD-1 OK; MOD-2 has a hot spot; STR-7 has bypass diode issues."
    findings = findings_from_text(text)
    component_ids = [f.component_id for f in findings]
    assert "MOD-1" in component_ids
    assert "MOD-2" in component_ids
    assert "STR-7" in component_ids


def test_findings_from_text_skips_invalid_coordinate_range():
    """Two decimal numbers that look like lat/lon but are out of range
    should NOT produce a coordinate."""
    text = "MOD-1 with reference numbers 999.99, 888.88."
    findings = findings_from_text(text)
    assert len(findings) == 1
    assert findings[0].coordinates is None


def test_findings_from_text_no_components_returns_empty():
    text = "Site inspected on 2026-05-31. Weather sunny. No specific component references."
    assert findings_from_text(text) == []


def test_findings_from_text_empty_input():
    assert findings_from_text("") == []
    assert findings_from_text(None) == []  # type: ignore[arg-type]


def test_findings_from_text_normalizes_component_id_separators():
    text = "Issue at INV03/STR12/MOD08."
    findings = findings_from_text(text)
    assert len(findings) == 1
    # Normalized form: uppercase with hyphens.
    assert "MOD08" in findings[0].component_id or "MOD-08" in findings[0].component_id
