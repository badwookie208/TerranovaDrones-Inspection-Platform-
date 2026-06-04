from __future__ import annotations

"""Tests for the coordinate-resolution fallback chain (PR B).

Every tier is exercised both in isolation (only that tier's inputs
present) and in the chain (preceding tier fails, the next picks up).
The provenance contract — resolver never mutates ``finding.source`` —
is asserted across the suite.
"""

from pathlib import Path

import pytest

from tests.customer_pdf.conftest import (
    SYNTH_ORTHO_CRS,
    SYNTH_ORTHO_ORIGIN_X,
    SYNTH_ORTHO_ORIGIN_Y,
)

from tnv.customer_pdf.flight_log import FlightLog, FlightLogEntry
from tnv.customer_pdf.resolver import (
    DictAssetDB,
    ResolverInputs,
    resolve_finding,
    resolve_findings,
)
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
)
from tnv.ortho_io import OrthoContext


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_CENTER_X = SYNTH_ORTHO_ORIGIN_X + 50.0  # 50 m east of NW corner
_CENTER_Y = SYNTH_ORTHO_ORIGIN_Y - 50.0  # 50 m south of NW corner


def _new(source: FindingSource = FindingSource.CUSTOMER_PDF, **kwargs) -> Finding:
    return Finding.new(source=source, **kwargs)


def _inputs(synth_ortho_path: Path, **overrides) -> ResolverInputs:
    base = {
        "ortho": OrthoContext.from_geotiff(synth_ortho_path),
        "image_root": None,
        "flight_log": None,
        "asset_db": None,
    }
    base.update(overrides)
    return ResolverInputs(**base)


# ---------------------------------------------------------------------------
# Tier 1 — existing coordinates
# ---------------------------------------------------------------------------


def test_tier1_existing_coords_in_ortho_crs(synth_ortho_path: Path):
    finding = _new(
        coordinates=Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
    )
    tier = resolve_finding(finding, _inputs(synth_ortho_path))
    assert tier == ConfidenceTier.STANDARD_GPS_M
    assert finding.coordinates is not None
    assert finding.coordinates.crs == SYNTH_ORTHO_CRS
    assert finding.pixel_position is not None
    assert finding.pixel_position.col == 50
    assert finding.pixel_position.row == 50


def test_tier1_existing_coords_in_wgs84_get_reprojected(synth_ortho_path: Path):
    """A finding with WGS84 coords inside the ortho's bounding box
    should reproject + land inside; pixel_position should be a sane
    cell index."""
    ortho = OrthoContext.from_geotiff(synth_ortho_path)
    # Reuse the ortho_io reprojection to find a real lat/lon that
    # lands at the center pixel.
    from tnv.ortho_io import reproject_coordinates as rc
    geo = rc(
        Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
        "EPSG:4326",
    )
    finding = _new(coordinates=geo)
    tier = resolve_finding(finding, ResolverInputs(ortho=ortho))
    assert tier == ConfidenceTier.STANDARD_GPS_M
    assert finding.coordinates is not None and finding.coordinates.crs == SYNTH_ORTHO_CRS
    assert finding.pixel_position is not None
    # pyproj round-trip introduces sub-meter drift → pixel ± 1.
    assert abs(finding.pixel_position.col - 50) <= 1
    assert abs(finding.pixel_position.row - 50) <= 1


def test_tier1_existing_coords_outside_ortho_fall_through(synth_ortho_path: Path):
    """Coords outside the ortho footprint must NOT resolve Tier 1 —
    they fall through so a later tier (EXIF, flight log) can rescue."""
    finding = _new(
        coordinates=Coordinates(
            x=SYNTH_ORTHO_ORIGIN_X + 10_000,  # 10 km east, way outside
            y=SYNTH_ORTHO_ORIGIN_Y - 50,
            crs=SYNTH_ORTHO_CRS,
        ),
    )
    tier = resolve_finding(finding, _inputs(synth_ortho_path))
    assert tier == ConfidenceTier.UNRESOLVED
    assert finding.coordinates is None  # cleared because Tier 1 failed
    assert finding.pixel_position is None


# ---------------------------------------------------------------------------
# Tier 2 — EXIF GPS from source image
# ---------------------------------------------------------------------------


def test_tier2_exif_resolves_when_image_has_gps(
    synth_ortho_path: Path, jpeg_with_gps: Path, monkeypatch
):
    """The fixture image's EXIF puts the GPS at ~31.6058 N / -103.5048 W,
    which lies inside the synthetic ortho footprint. EXIF tier should
    fire."""
    finding = _new(source_image=jpeg_with_gps.name)
    tier = resolve_finding(
        finding,
        _inputs(synth_ortho_path, image_root=jpeg_with_gps.parent),
    )
    assert tier == ConfidenceTier.STANDARD_GPS_M
    assert finding.coordinates is not None
    assert finding.pixel_position is not None


def test_tier2_skipped_when_no_image_root(
    synth_ortho_path: Path, jpeg_with_gps: Path
):
    finding = _new(source_image=jpeg_with_gps.name)
    tier = resolve_finding(finding, _inputs(synth_ortho_path))
    assert tier == ConfidenceTier.UNRESOLVED


def test_tier2_skipped_when_image_has_no_gps(
    synth_ortho_path: Path, jpeg_without_gps: Path
):
    finding = _new(source_image=jpeg_without_gps.name)
    tier = resolve_finding(
        finding,
        _inputs(synth_ortho_path, image_root=jpeg_without_gps.parent),
    )
    assert tier == ConfidenceTier.UNRESOLVED


# ---------------------------------------------------------------------------
# Tier 3 — flight log telemetry
# ---------------------------------------------------------------------------


def test_tier3_flight_log_resolves_by_timestamp(synth_ortho_path: Path):
    # Manually build an entry whose lat/lon land near the ortho centre.
    from tnv.ortho_io import reproject_coordinates as rc
    geo = rc(
        Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
        "EPSG:4326",
    )
    flight_log = FlightLog([
        FlightLogEntry(timestamp="2026-05-31T14:00:00Z", lat=geo.y, lon=geo.x),
    ])
    finding = _new(timestamp="2026-05-31T14:00:05Z")
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, flight_log=flight_log)
    )
    assert tier == ConfidenceTier.FLIGHT_LOG_M
    assert finding.pixel_position is not None


def test_tier3_skipped_when_no_timestamp(synth_ortho_path: Path):
    flight_log = FlightLog([
        FlightLogEntry(timestamp="2026-05-31T14:00:00Z", lat=31.6, lon=-103.5),
    ])
    finding = _new(timestamp="")
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, flight_log=flight_log)
    )
    assert tier == ConfidenceTier.UNRESOLVED


def test_tier3_skipped_when_log_position_is_offsite(synth_ortho_path: Path):
    """Flight log places the drone offsite — telemetry tier should fail
    and the finding should remain UNRESOLVED (no later tier inputs)."""
    flight_log = FlightLog([
        # 1 degree south = ~110 km — well outside the synthetic ortho.
        FlightLogEntry(timestamp="2026-05-31T14:00:00Z", lat=30.0, lon=-103.5),
    ])
    finding = _new(timestamp="2026-05-31T14:00:00Z")
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, flight_log=flight_log)
    )
    assert tier == ConfidenceTier.UNRESOLVED


# ---------------------------------------------------------------------------
# Tier 4 — asset DB
# ---------------------------------------------------------------------------


def test_tier4_asset_db_resolves_by_component_id(synth_ortho_path: Path):
    asset_db = DictAssetDB({
        "INV-03/STR-12/MOD-08": Coordinates(
            x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS
        ),
    })
    finding = _new(component_id="INV-03/STR-12/MOD-08")
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, asset_db=asset_db)
    )
    assert tier == ConfidenceTier.DB_APPROX
    assert finding.pixel_position is not None


def test_tier4_skipped_when_component_unknown(synth_ortho_path: Path):
    asset_db = DictAssetDB({})
    finding = _new(component_id="some-other-component")
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, asset_db=asset_db)
    )
    assert tier == ConfidenceTier.UNRESOLVED


def test_tier4_skipped_when_no_component_id(synth_ortho_path: Path):
    asset_db = DictAssetDB({
        "X": Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
    })
    finding = _new(component_id="")
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, asset_db=asset_db)
    )
    assert tier == ConfidenceTier.UNRESOLVED


# ---------------------------------------------------------------------------
# Chain — fallback ordering
# ---------------------------------------------------------------------------


def test_chain_falls_through_to_asset_db_when_earlier_tiers_silent(
    synth_ortho_path: Path, jpeg_without_gps: Path
):
    """No existing coords, image has no GPS, no flight log → asset DB
    should be hit last and resolve."""
    asset_db = DictAssetDB({
        "INV-01": Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
    })
    finding = _new(
        component_id="INV-01",
        source_image=jpeg_without_gps.name,
    )
    tier = resolve_finding(
        finding,
        _inputs(
            synth_ortho_path,
            image_root=jpeg_without_gps.parent,
            asset_db=asset_db,
        ),
    )
    assert tier == ConfidenceTier.DB_APPROX


def test_chain_outside_ortho_tier1_then_asset_db_rescue(
    synth_ortho_path: Path
):
    """Tier 1 fails (coord offsite), but the asset DB has the right
    location → Tier 4 takes over."""
    asset_db = DictAssetDB({
        "INV-01": Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
    })
    finding = _new(
        component_id="INV-01",
        coordinates=Coordinates(
            x=SYNTH_ORTHO_ORIGIN_X + 50_000, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS
        ),
    )
    tier = resolve_finding(
        finding, _inputs(synth_ortho_path, asset_db=asset_db)
    )
    assert tier == ConfidenceTier.DB_APPROX
    assert finding.coordinates is not None
    assert finding.coordinates.x == pytest.approx(_CENTER_X)


def test_chain_all_inputs_absent_leaves_finding_unresolved(synth_ortho_path: Path):
    finding = _new()
    tier = resolve_finding(finding, _inputs(synth_ortho_path))
    assert tier == ConfidenceTier.UNRESOLVED
    assert finding.coordinates is None
    assert finding.pixel_position is None


# ---------------------------------------------------------------------------
# Provenance contract — the resolver must NEVER change source
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [FindingSource.CUSTOMER_PDF, FindingSource.OWN_INSPECTION],
)
def test_resolver_preserves_source_on_success(
    synth_ortho_path: Path, source: FindingSource
):
    finding = _new(
        source=source,
        coordinates=Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
    )
    resolve_finding(finding, _inputs(synth_ortho_path))
    assert finding.source == source


@pytest.mark.parametrize(
    "source",
    [FindingSource.CUSTOMER_PDF, FindingSource.OWN_INSPECTION],
)
def test_resolver_preserves_source_on_unresolved(
    synth_ortho_path: Path, source: FindingSource
):
    finding = _new(source=source)
    resolve_finding(finding, _inputs(synth_ortho_path))
    assert finding.source == source


# ---------------------------------------------------------------------------
# Batch helper
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# snap_manual_finding (PR #71)
# ---------------------------------------------------------------------------


def test_snap_manual_finding_sets_pixel_position(synth_ortho_path: Path):
    from tnv.customer_pdf.resolver import snap_manual_finding

    finding = _new(coordinates=Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS))
    finding.confidence_tier = ConfidenceTier.MANUAL
    snapped = snap_manual_finding(finding, _inputs(synth_ortho_path))
    assert snapped is True
    assert finding.pixel_position is not None
    assert finding.pixel_position.col == 50
    assert finding.pixel_position.row == 50


def test_snap_manual_finding_preserves_manual_tier(synth_ortho_path: Path):
    """The regular Tier 1 path upgrades UNRESOLVED → STANDARD_GPS_M.
    snap_manual_finding must leave MANUAL alone — the operator
    deliberately placed it."""
    from tnv.customer_pdf.resolver import snap_manual_finding

    finding = _new(coordinates=Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS))
    finding.confidence_tier = ConfidenceTier.MANUAL
    snap_manual_finding(finding, _inputs(synth_ortho_path))
    assert finding.confidence_tier == ConfidenceTier.MANUAL


def test_snap_manual_finding_out_of_footprint_keeps_coords(synth_ortho_path: Path):
    """Out-of-footprint manual placement keeps the WGS84 coord intact
    (operator may have placed it on a partial mosaic). Only
    pixel_position stays None."""
    from tnv.customer_pdf.resolver import snap_manual_finding

    offsite = Coordinates(
        x=SYNTH_ORTHO_ORIGIN_X + 100_000,
        y=_CENTER_Y,
        crs=SYNTH_ORTHO_CRS,
    )
    finding = _new(coordinates=offsite)
    finding.confidence_tier = ConfidenceTier.MANUAL
    snapped = snap_manual_finding(finding, _inputs(synth_ortho_path))
    assert snapped is False
    assert finding.coordinates is not None
    assert finding.coordinates.x == pytest.approx(offsite.x)
    assert finding.pixel_position is None
    assert finding.confidence_tier == ConfidenceTier.MANUAL


def test_snap_manual_finding_no_coords(synth_ortho_path: Path):
    from tnv.customer_pdf.resolver import snap_manual_finding

    finding = _new()
    finding.confidence_tier = ConfidenceTier.MANUAL
    assert snap_manual_finding(finding, _inputs(synth_ortho_path)) is False


def test_snap_manual_finding_reprojects_wgs84_to_ortho_crs(synth_ortho_path: Path):
    """Operator types lat/lon; the snap should reproject into the
    ortho's CRS (here UTM Zone 13N) before pixel snapping."""
    from tnv.customer_pdf.resolver import snap_manual_finding
    from tnv.ortho_io import reproject_coordinates

    geo = reproject_coordinates(
        Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
        "EPSG:4326",
    )
    finding = _new(coordinates=geo)
    finding.confidence_tier = ConfidenceTier.MANUAL
    snapped = snap_manual_finding(finding, _inputs(synth_ortho_path))
    assert snapped is True
    assert finding.coordinates is not None
    assert finding.coordinates.crs == SYNTH_ORTHO_CRS
    assert finding.pixel_position is not None
    assert abs(finding.pixel_position.col - 50) <= 1
    assert abs(finding.pixel_position.row - 50) <= 1


def test_resolve_findings_returns_tier_tally(
    synth_ortho_path: Path, jpeg_without_gps: Path
):
    """Three findings — one resolves via Tier 1, one via Tier 4, one
    UNRESOLVED → tally should reflect the breakdown."""
    asset_db = DictAssetDB({
        "INV-01": Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
    })
    findings = [
        _new(coordinates=Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS)),
        _new(component_id="INV-01"),
        _new(),
    ]
    counts = resolve_findings(
        findings, _inputs(synth_ortho_path, asset_db=asset_db)
    )
    assert counts.get(ConfidenceTier.STANDARD_GPS_M) == 1
    assert counts.get(ConfidenceTier.DB_APPROX) == 1
    assert counts.get(ConfidenceTier.UNRESOLVED) == 1
