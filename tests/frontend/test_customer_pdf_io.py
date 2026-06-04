from __future__ import annotations

"""Tests for the pure-Python customer-PDF persistence + projection
helpers used by the Streamlit review view (PR E)."""

from pathlib import Path

import pandas as pd
import pytest

from frontend.customer_pdf_io import (
    EXTRACTED_FILENAME,
    REVIEW_STATE_CHOICES,
    RESOLVED_FILENAME,
    apply_and_snap_placement,
    apply_manual_coords,
    apply_review_state_edits,
    coord_label,
    extracted_findings_path,
    file_mtime_utc,
    find_ortho,
    findings_to_dataframe,
    list_site_dirs,
    list_uploaded_pdfs,
    persist_uploaded_pdf,
    placement_map_center,
    rendered_dir,
    resolved_findings_path,
    split_unplaced,
    uploads_dir,
)
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
    PixelPosition,
    ReviewState,
)


@pytest.fixture
def site_dir(tmp_path: Path) -> Path:
    """A bare site directory with the customer_pdf/ tree missing — the
    helpers should create it on demand."""
    site = tmp_path / "sites" / "smoke-2026-06-04"
    site.mkdir(parents=True)
    return site


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def test_path_helpers_compose_expected_layout(site_dir: Path):
    assert uploads_dir(site_dir) == site_dir / "customer_pdf" / "uploads"
    assert rendered_dir(site_dir) == site_dir / "customer_pdf" / "rendered"
    assert extracted_findings_path(site_dir) == (
        site_dir / "customer_pdf" / EXTRACTED_FILENAME
    )
    assert resolved_findings_path(site_dir) == (
        site_dir / "customer_pdf" / RESOLVED_FILENAME
    )


# ---------------------------------------------------------------------------
# Upload persistence
# ---------------------------------------------------------------------------


def test_persist_uploaded_pdf_writes_under_uploads(site_dir: Path):
    path = persist_uploaded_pdf(site_dir, "customer.pdf", b"%PDF-1.4 fake\n")
    assert path == uploads_dir(site_dir) / "customer.pdf"
    assert path.read_bytes() == b"%PDF-1.4 fake\n"


def test_persist_uploaded_pdf_strips_path_components(site_dir: Path):
    """Browsers / drag-and-drop can leak path components into the
    filename. ``persist_uploaded_pdf`` must store the basename only."""
    path = persist_uploaded_pdf(
        site_dir, "../../etc/passwd.pdf", b"%PDF-1.4 attack\n"
    )
    assert path.parent == uploads_dir(site_dir)
    assert path.name == "passwd.pdf"


def test_persist_uploaded_pdf_rejects_non_pdf_extension(site_dir: Path):
    with pytest.raises(ValueError):
        persist_uploaded_pdf(site_dir, "evil.exe", b"MZ\x90")


def test_persist_uploaded_pdf_creates_uploads_dir(site_dir: Path):
    assert not uploads_dir(site_dir).exists()
    persist_uploaded_pdf(site_dir, "x.pdf", b"%PDF-1.4\n")
    assert uploads_dir(site_dir).is_dir()


def test_list_uploaded_pdfs_returns_sorted_pdfs(site_dir: Path):
    persist_uploaded_pdf(site_dir, "b.pdf", b"%PDF-1.4\n")
    persist_uploaded_pdf(site_dir, "a.pdf", b"%PDF-1.4\n")
    persist_uploaded_pdf(site_dir, "c.pdf", b"%PDF-1.4\n")
    pdfs = list_uploaded_pdfs(site_dir)
    assert [p.name for p in pdfs] == ["a.pdf", "b.pdf", "c.pdf"]


def test_list_uploaded_pdfs_returns_empty_when_no_dir(site_dir: Path):
    assert list_uploaded_pdfs(site_dir) == []


# ---------------------------------------------------------------------------
# Findings → DataFrame
# ---------------------------------------------------------------------------


def _make_finding(**overrides) -> Finding:
    base: dict = dict(
        source=FindingSource.CUSTOMER_PDF,
        component_id="MOD-01",
        component_type="panel",
        defect_type="hot spot",
        severity="high",
        timestamp="2026-05-31T14:00:00Z",
        notes="from page 4 table",
    )
    base.update(overrides)
    f = Finding.new(**base)
    return f


def test_findings_to_dataframe_has_stable_columns():
    df = findings_to_dataframe([_make_finding()])
    assert list(df.columns) == [
        "finding_id",
        "source",
        "component_id",
        "component_type",
        "defect_type",
        "severity",
        "confidence_tier",
        "review_state",
        "latitude",
        "longitude",
        "pixel_col",
        "pixel_row",
        "timestamp",
        "notes",
    ]


def test_findings_to_dataframe_includes_review_state_defaulting_to_pending():
    df = findings_to_dataframe([_make_finding()])
    assert df.loc[0, "review_state"] == "pending"


def test_review_state_choices_is_pending_confirmed_dismissed_in_order():
    """Drop-down option order — operator typically walks pending →
    confirmed → dismissed in that direction."""
    assert REVIEW_STATE_CHOICES == ("pending", "confirmed", "dismissed")


def test_findings_to_dataframe_projects_coordinates_and_pixel():
    finding = _make_finding(
        coordinates=Coordinates(x=-103.5, y=31.6, crs="EPSG:4326"),
    )
    finding.pixel_position = PixelPosition(col=42, row=84)
    df = findings_to_dataframe([finding])
    assert df.loc[0, "latitude"] == pytest.approx(31.6)
    assert df.loc[0, "longitude"] == pytest.approx(-103.5)
    assert df.loc[0, "pixel_col"] == 42
    assert df.loc[0, "pixel_row"] == 84


def test_findings_to_dataframe_handles_missing_optional_fields():
    finding = _make_finding()
    df = findings_to_dataframe([finding])
    assert pd.isna(df.loc[0, "latitude"])
    assert pd.isna(df.loc[0, "pixel_col"])


def test_findings_to_dataframe_empty_input():
    df = findings_to_dataframe([])
    assert df.empty
    # Columns still set even with no rows.
    assert "finding_id" in df.columns


# ---------------------------------------------------------------------------
# split_unplaced
# ---------------------------------------------------------------------------


def test_split_unplaced_partitions_by_pixel_position_and_tier():
    placed = _make_finding(component_id="P-1")
    placed.pixel_position = PixelPosition(col=10, row=10)
    placed.confidence_tier = ConfidenceTier.STANDARD_GPS_M

    unresolved = _make_finding(component_id="U-1")
    # No pixel_position; tier is UNRESOLVED by default.

    has_pixel_but_unresolved = _make_finding(component_id="HU-1")
    has_pixel_but_unresolved.pixel_position = PixelPosition(col=20, row=20)
    has_pixel_but_unresolved.confidence_tier = ConfidenceTier.UNRESOLVED

    findings = [placed, unresolved, has_pixel_but_unresolved]
    placed_out, unplaced_out = split_unplaced(findings)
    assert [f.component_id for f in placed_out] == ["P-1"]
    assert {f.component_id for f in unplaced_out} == {"U-1", "HU-1"}


# ---------------------------------------------------------------------------
# Manual placement
# ---------------------------------------------------------------------------


def test_apply_manual_coords_sets_wgs84_and_manual_tier():
    finding = _make_finding()
    apply_manual_coords(finding, latitude=31.6, longitude=-103.5)
    assert finding.coordinates is not None
    assert finding.coordinates.crs == "EPSG:4326"
    assert finding.coordinates.x == pytest.approx(-103.5)
    assert finding.coordinates.y == pytest.approx(31.6)
    assert finding.confidence_tier == ConfidenceTier.MANUAL
    # Pixel_position is NOT set — caller re-runs resolver.
    assert finding.pixel_position is None


# ---------------------------------------------------------------------------
# Site discovery
# ---------------------------------------------------------------------------


def test_list_site_dirs_lists_non_dot_subdirs(tmp_path: Path):
    sites_root = tmp_path / "sites"
    (sites_root / "acme-2026-05-01").mkdir(parents=True)
    (sites_root / "permian-2026-05-15").mkdir()
    (sites_root / ".archived-old-site").mkdir()  # hidden, should be skipped
    (sites_root / "a_file.txt").write_text("not a dir", encoding="utf-8")
    sites = list_site_dirs(tmp_path)
    assert [s.name for s in sites] == ["acme-2026-05-01", "permian-2026-05-15"]


def test_list_site_dirs_returns_empty_when_no_sites_dir(tmp_path: Path):
    assert list_site_dirs(tmp_path) == []


def test_find_ortho_prefers_exports_ortho_tif(site_dir: Path):
    (site_dir / "exports").mkdir()
    target = site_dir / "exports" / "ortho.tif"
    target.write_bytes(b"GTiff fake")
    assert find_ortho(site_dir) == target


def test_find_ortho_falls_back_to_any_tif_in_exports(site_dir: Path):
    (site_dir / "exports").mkdir()
    fallback = site_dir / "exports" / "drone_mosaic_b.tif"
    fallback.write_bytes(b"GTiff fake")
    assert find_ortho(site_dir) == fallback


def test_find_ortho_returns_none_when_no_tif(site_dir: Path):
    assert find_ortho(site_dir) is None


# ---------------------------------------------------------------------------
# file_mtime_utc
# ---------------------------------------------------------------------------


def test_file_mtime_utc_returns_iso8601_for_existing_file(site_dir: Path):
    target = site_dir / "extracted.json"
    target.write_text("[]", encoding="utf-8")
    stamp = file_mtime_utc(target)
    assert stamp.endswith("Z")
    assert len(stamp) == 20  # YYYY-MM-DDTHH:MM:SSZ


def test_file_mtime_utc_returns_empty_for_missing_file(tmp_path: Path):
    assert file_mtime_utc(tmp_path / "missing.json") == ""


# ---------------------------------------------------------------------------
# placement_map_center + coord_label (PR #70)
# ---------------------------------------------------------------------------


def _placed(lat: float, lon: float) -> Finding:
    finding = _make_finding(coordinates=Coordinates(x=lon, y=lat))
    finding.pixel_position = PixelPosition(col=0, row=0)
    finding.confidence_tier = ConfidenceTier.STANDARD_GPS_M
    return finding


def test_placement_map_center_uses_target_coords_when_present():
    target = _make_finding(coordinates=Coordinates(x=-103.5, y=31.6))
    assert placement_map_center(target, []) == (31.6, -103.5)


def test_placement_map_center_uses_target_even_if_unresolved():
    """UNRESOLVED findings with off-ortho coords still anchor the map
    where the operator can see them — better than centering on (0, 0)."""
    target = _make_finding(coordinates=Coordinates(x=-100.0, y=50.0))
    target.confidence_tier = ConfidenceTier.UNRESOLVED
    assert placement_map_center(target, []) == (50.0, -100.0)


def test_placement_map_center_falls_back_to_centroid_of_placed():
    target = _make_finding()  # no coords
    placed = [_placed(31.0, -103.0), _placed(32.0, -104.0)]
    lat, lon = placement_map_center(target, placed)
    assert lat == pytest.approx(31.5)
    assert lon == pytest.approx(-103.5)


def test_placement_map_center_skips_placed_findings_without_coords():
    target = _make_finding()
    placed = [_placed(31.0, -103.0), _make_finding()]
    assert placement_map_center(target, placed) == (31.0, -103.0)


def test_placement_map_center_zero_zero_last_resort():
    target = _make_finding()
    assert placement_map_center(target, []) == (0.0, 0.0)


def test_coord_label_formats_six_decimal_places():
    assert coord_label(31.605833, -103.504722) == "31.605833, -103.504722"


def test_coord_label_em_dash_when_either_is_none():
    assert coord_label(None, -103.5) == "—"
    assert coord_label(31.6, None) == "—"
    assert coord_label(None, None) == "—"


# ---------------------------------------------------------------------------
# apply_review_state_edits (PR #79)
# ---------------------------------------------------------------------------


def test_apply_review_state_edits_mutates_matching_findings():
    f = _make_finding()
    edits = {f.finding_id: "dismissed"}
    changed = apply_review_state_edits([f], edits)
    assert changed == 1
    assert f.review_state == ReviewState.DISMISSED


def test_apply_review_state_edits_ignores_unknown_finding_ids():
    f = _make_finding()
    edits = {"some-other-uuid": "confirmed", f.finding_id: "confirmed"}
    changed = apply_review_state_edits([f], edits)
    assert changed == 1
    assert f.review_state == ReviewState.CONFIRMED


def test_apply_review_state_edits_skips_invalid_state_strings():
    f = _make_finding()
    edits = {f.finding_id: "not-a-state"}
    changed = apply_review_state_edits([f], edits)
    assert changed == 0
    assert f.review_state == ReviewState.PENDING


def test_apply_review_state_edits_skips_no_op_updates():
    f = _make_finding()
    # f.review_state is already PENDING; supplying the same value
    # shouldn't bump the changed counter.
    edits = {f.finding_id: "pending"}
    changed = apply_review_state_edits([f], edits)
    assert changed == 0


def test_apply_review_state_edits_handles_empty_input():
    findings = [_make_finding(), _make_finding()]
    assert apply_review_state_edits(findings, {}) == 0
    assert apply_review_state_edits(findings, None) == 0  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# apply_and_snap_placement (PR #71)
# ---------------------------------------------------------------------------


@pytest.fixture
def synth_ortho(tmp_path: Path) -> Path:
    """Reuse the same UTM Zone 13N footprint as the customer_pdf
    resolver tests so the snap target lands deterministically."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin

    path = tmp_path / "ortho.tif"
    transform = from_origin(500_000.0, 3_500_000.0, 1.0, 1.0)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=100,
        width=100,
        count=1,
        dtype="uint8",
        crs="EPSG:32613",
        transform=transform,
    ) as dst:
        dst.write(np.zeros((100, 100), dtype="uint8"), 1)
    return path


def _utm_center_in_wgs84():
    """Reproject the ortho centre to WGS84 so the test feeds the
    placement helper lat/lon (as the operator would type)."""
    from tnv.customer_pdf.schema import Coordinates
    from tnv.ortho_io import reproject_coordinates

    geo = reproject_coordinates(
        Coordinates(x=500_050.0, y=3_499_950.0, crs="EPSG:32613"),
        "EPSG:4326",
    )
    return geo.y, geo.x


def test_apply_and_snap_placement_sets_pixel_position(synth_ortho: Path):
    lat, lon = _utm_center_in_wgs84()
    finding = _make_finding()
    result = apply_and_snap_placement(finding, lat, lon, synth_ortho)
    assert result.snapped is True
    assert result.ortho_found is True
    assert result.out_of_footprint is False
    assert result.error is None
    assert finding.pixel_position is not None
    assert abs(finding.pixel_position.col - 50) <= 1
    assert abs(finding.pixel_position.row - 50) <= 1
    assert finding.confidence_tier == ConfidenceTier.MANUAL


def test_apply_and_snap_placement_no_ortho_path():
    finding = _make_finding()
    result = apply_and_snap_placement(finding, 31.6, -103.5, None)
    assert result.snapped is False
    assert result.ortho_found is False
    assert result.out_of_footprint is False
    assert result.error is None
    assert finding.pixel_position is None
    # Coords + MANUAL tier still applied even without ortho.
    assert finding.coordinates is not None
    assert finding.confidence_tier == ConfidenceTier.MANUAL


def test_apply_and_snap_placement_missing_ortho_file(tmp_path: Path):
    finding = _make_finding()
    result = apply_and_snap_placement(
        finding, 31.6, -103.5, tmp_path / "missing.tif"
    )
    assert result.snapped is False
    assert result.ortho_found is False
    assert finding.pixel_position is None
    assert finding.coordinates is not None


def test_apply_and_snap_placement_out_of_footprint(synth_ortho: Path):
    """Lat/lon way south of the synthetic ortho footprint — snap
    fails but the WGS84 coord stays on the finding."""
    finding = _make_finding()
    result = apply_and_snap_placement(finding, 10.0, -103.5, synth_ortho)
    assert result.snapped is False
    assert result.ortho_found is True
    assert result.out_of_footprint is True
    assert finding.pixel_position is None
    assert finding.coordinates is not None
    assert finding.coordinates.y == pytest.approx(10.0)
    assert finding.confidence_tier == ConfidenceTier.MANUAL


def test_apply_and_snap_placement_corrupt_ortho(tmp_path: Path):
    bogus = tmp_path / "not_an_ortho.tif"
    bogus.write_bytes(b"definitely not a geotiff")
    finding = _make_finding()
    result = apply_and_snap_placement(finding, 31.6, -103.5, bogus)
    assert result.snapped is False
    assert result.ortho_found is True
    assert result.error is not None
    # Coords + MANUAL tier still applied even on failed open.
    assert finding.coordinates is not None
    assert finding.confidence_tier == ConfidenceTier.MANUAL
