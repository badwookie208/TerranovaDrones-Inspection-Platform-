from __future__ import annotations

"""Tests for the Finding schema (PR A).

Provenance is mandatory; the constructor doesn't have a default for
``source`` and ``Finding.new`` makes it keyword-required.
"""

import json
from pathlib import Path

import pytest

from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
    PixelPosition,
    ReviewState,
    dump_findings,
    load_findings,
)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


def test_finding_source_values_are_documented_strings():
    assert FindingSource.CUSTOMER_PDF.value == "customer_pdf"
    assert FindingSource.OWN_INSPECTION.value == "own_inspection"
    assert {m.value for m in FindingSource} == {"customer_pdf", "own_inspection"}


def test_confidence_tier_values_are_documented_strings():
    assert ConfidenceTier.RTK_CM.value == "rtk_cm"
    assert ConfidenceTier.STANDARD_GPS_M.value == "standard_gps_m"
    assert ConfidenceTier.FLIGHT_LOG_M.value == "flight_log_m"
    assert ConfidenceTier.DB_APPROX.value == "db_approx"
    assert ConfidenceTier.MANUAL.value == "manual"
    assert ConfidenceTier.UNRESOLVED.value == "unresolved"


# ---------------------------------------------------------------------------
# Provenance contract
# ---------------------------------------------------------------------------


def test_finding_new_requires_source_keyword():
    """Source is keyword-required at every call site — explicitness
    matters for provenance and we never want it defaulted."""
    with pytest.raises(TypeError):
        Finding.new()  # type: ignore[call-arg]


def test_finding_new_accepts_either_source():
    customer = Finding.new(source=FindingSource.CUSTOMER_PDF)
    own = Finding.new(source=FindingSource.OWN_INSPECTION)
    assert customer.source == FindingSource.CUSTOMER_PDF
    assert own.source == FindingSource.OWN_INSPECTION
    assert customer.finding_id != own.finding_id  # UUIDs differ


def test_finding_defaults_confidence_to_unresolved():
    f = Finding.new(source=FindingSource.CUSTOMER_PDF)
    assert f.confidence_tier == ConfidenceTier.UNRESOLVED
    assert f.coordinates is None
    assert f.pixel_position is None


# ---------------------------------------------------------------------------
# Round-trip
# ---------------------------------------------------------------------------


def _full_finding() -> Finding:
    return Finding(
        finding_id="abc-123",
        component_id="INV-03/STR-12/MOD-08",
        component_type="panel",
        defect_type="bypass_diode",
        severity="high",
        source=FindingSource.CUSTOMER_PDF,
        confidence_tier=ConfidenceTier.STANDARD_GPS_M,
        readings={"delta_t_c": 18.4, "irradiance_w_per_m2": 720.0},
        source_image="DJI_0023.JPG",
        source_frame="frame_0042",
        timestamp="2026-05-31T14:25:00Z",
        coordinates=Coordinates(
            x=-103.50,
            y=31.60,
            crs="EPSG:4326",
            elevation_m=1100.5,
        ),
        pixel_position=PixelPosition(col=42, row=84),
        notes="From customer report page 4",
    )


def test_finding_round_trips_to_dict_and_back():
    original = _full_finding()
    restored = Finding.from_dict(original.to_dict())
    assert restored == original


def test_finding_with_no_coordinates_round_trips():
    f = Finding.new(source=FindingSource.OWN_INSPECTION, component_id="P-12")
    restored = Finding.from_dict(f.to_dict())
    assert restored.coordinates is None
    assert restored.pixel_position is None
    assert restored.source == FindingSource.OWN_INSPECTION


def test_dump_and_load_findings(tmp_path: Path):
    findings = [_full_finding(), Finding.new(source=FindingSource.OWN_INSPECTION)]
    path = dump_findings(findings, tmp_path / "out" / "findings.json")
    assert path.is_file()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, list)
    assert len(payload) == 2
    # Every dumped record names its source.
    assert all("source" in record for record in payload)
    assert payload[0]["source"] == "customer_pdf"
    assert payload[1]["source"] == "own_inspection"

    restored = load_findings(path)
    assert restored == findings


def test_load_findings_rejects_non_list(tmp_path: Path):
    bogus = tmp_path / "bogus.json"
    bogus.write_text(json.dumps({"not": "a list"}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_findings(bogus)


# ---------------------------------------------------------------------------
# Coordinates / PixelPosition
# ---------------------------------------------------------------------------


def test_coordinates_is_geographic_helper():
    assert Coordinates(x=0, y=0, crs="EPSG:4326").is_geographic()
    assert Coordinates(x=0, y=0, crs="WGS84").is_geographic()
    assert not Coordinates(x=500000, y=3500000, crs="EPSG:32613").is_geographic()


def test_coordinates_round_trip_without_elevation():
    original = Coordinates(x=-103.5, y=31.6, crs="EPSG:4326")
    restored = Coordinates.from_dict(original.to_dict())
    assert restored == original
    assert restored.elevation_m is None


# ---------------------------------------------------------------------------
# ReviewState (PR #79)
# ---------------------------------------------------------------------------


def test_review_state_values_are_documented_strings():
    assert ReviewState.PENDING.value == "pending"
    assert ReviewState.CONFIRMED.value == "confirmed"
    assert ReviewState.DISMISSED.value == "dismissed"
    assert {m.value for m in ReviewState} == {"pending", "confirmed", "dismissed"}


def test_finding_defaults_review_state_to_pending():
    f = Finding.new(source=FindingSource.CUSTOMER_PDF)
    assert f.review_state == ReviewState.PENDING


def test_finding_new_accepts_review_state_override():
    f = Finding.new(
        source=FindingSource.OWN_INSPECTION,
        review_state=ReviewState.DISMISSED,
    )
    assert f.review_state == ReviewState.DISMISSED


def test_finding_round_trip_preserves_review_state():
    original = Finding.new(
        source=FindingSource.CUSTOMER_PDF,
        review_state=ReviewState.CONFIRMED,
    )
    restored = Finding.from_dict(original.to_dict())
    assert restored.review_state == ReviewState.CONFIRMED


def test_from_dict_treats_missing_review_state_as_pending():
    """Backward-compat: extracted.json files written before PR #79
    have no ``review_state`` key. They must round-trip as PENDING."""
    payload = {
        "finding_id": "abc",
        "component_id": "MOD-1",
        "component_type": "",
        "defect_type": "",
        "severity": "",
        "source": "customer_pdf",
    }
    restored = Finding.from_dict(payload)
    assert restored.review_state == ReviewState.PENDING


def test_pixel_position_round_trip():
    original = PixelPosition(col=42, row=84)
    assert PixelPosition.from_dict(original.to_dict()) == original
