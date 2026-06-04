from __future__ import annotations

"""Tests for the top-level render_labels_on_ortho() entry point.

Uses the same ``synth_ortho_path`` fixture as the PR B resolver tests
(100×100 single-band GeoTIFF in UTM Zone 13N at a known origin), so
the rendering layer is exercised against the SAME ortho contract the
resolver writes pixel_position values against.
"""

from pathlib import Path

import pytest

from tests.customer_pdf.conftest import (
    SYNTH_ORTHO_CRS,
    SYNTH_ORTHO_H,
    SYNTH_ORTHO_W,
)

from tnv.customer_pdf.rendering import render_labels_on_ortho
from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Finding,
    FindingSource,
    PixelPosition,
)


def _placed(
    col: int,
    row: int,
    *,
    source: FindingSource = FindingSource.OWN_INSPECTION,
    component_id: str = "MOD-01",
    component_type: str = "panel",
    severity: str = "high",
    tier: ConfidenceTier = ConfidenceTier.STANDARD_GPS_M,
) -> Finding:
    f = Finding.new(
        source=source,
        component_id=component_id,
        component_type=component_type,
        severity=severity,
    )
    f.confidence_tier = tier
    f.pixel_position = PixelPosition(col=col, row=row)
    return f


def test_writes_png_and_geotiff(synth_ortho_path: Path, tmp_path: Path):
    out_dir = tmp_path / "deliverable"
    result = render_labels_on_ortho(
        synth_ortho_path,
        [_placed(50, 50)],
        out_dir,
    )
    assert result.png_path.is_file()
    assert result.geotiff_path.is_file()
    assert result.png_path.suffix == ".png"
    assert result.geotiff_path.suffix == ".tif"
    assert result.png_path.name.endswith("-labeled.png")


def test_geotiff_preserves_crs_and_affine(synth_ortho_path: Path, tmp_path: Path):
    result = render_labels_on_ortho(
        synth_ortho_path,
        [_placed(50, 50)],
        tmp_path,
    )
    import rasterio

    with rasterio.open(synth_ortho_path) as orig, rasterio.open(result.geotiff_path) as out:
        assert str(out.crs) == str(orig.crs)
        assert out.transform == orig.transform
        assert out.width == orig.width
        assert out.height == orig.height
        # Output is 3-band RGB regardless of input band layout.
        assert out.count == 3


def test_counts_rendered_vs_unplaced(synth_ortho_path: Path, tmp_path: Path):
    placed_1 = _placed(20, 20, component_id="MOD-A")
    placed_2 = _placed(80, 80, component_id="MOD-B")
    unplaced = Finding.new(source=FindingSource.CUSTOMER_PDF, component_id="MOD-C")
    # No pixel_position → unplaced.
    result = render_labels_on_ortho(
        synth_ortho_path,
        [placed_1, placed_2, unplaced],
        tmp_path,
    )
    assert result.rendered_count == 2
    assert result.skipped_unplaced == 1


def test_unresolved_finding_with_no_pixel_position_is_skipped(
    synth_ortho_path: Path, tmp_path: Path
):
    """UNRESOLVED + no pixel_position should NOT be drawn at (0, 0).
    The brief calls out manual placement; the renderer skips them."""
    unresolved = Finding.new(
        source=FindingSource.CUSTOMER_PDF, component_id="MOD-UNK"
    )
    assert unresolved.pixel_position is None
    result = render_labels_on_ortho(synth_ortho_path, [unresolved], tmp_path)
    assert result.rendered_count == 0
    assert result.skipped_unplaced == 1


def test_render_actually_modifies_image_at_pixel_position(
    synth_ortho_path: Path, tmp_path: Path
):
    """Round-trip: write the labeled PNG, re-open, verify the pixel
    at the finding's pixel_position differs from the source ortho
    pixel."""
    result = render_labels_on_ortho(
        synth_ortho_path,
        [_placed(50, 50, severity="high")],
        tmp_path,
    )
    from PIL import Image

    with Image.open(result.png_path) as img:
        rgb = img.convert("RGB")
        center = rgb.getpixel((50, 50))
    # Source ortho is all-zeros greyscale → (0, 0, 0). Center should
    # now be the high-severity color (orange-ish).
    assert center != (0, 0, 0)


def test_empty_findings_still_writes_outputs(
    synth_ortho_path: Path, tmp_path: Path
):
    result = render_labels_on_ortho(synth_ortho_path, [], tmp_path)
    assert result.png_path.is_file()
    assert result.geotiff_path.is_file()
    assert result.rendered_count == 0
    assert result.skipped_unplaced == 0


def test_out_dir_created_if_missing(synth_ortho_path: Path, tmp_path: Path):
    target = tmp_path / "deep" / "nested" / "deliverable"
    assert not target.exists()
    result = render_labels_on_ortho(
        synth_ortho_path, [_placed(50, 50)], target
    )
    assert target.is_dir()
    assert result.png_path.parent == target


def test_custom_palette_changes_color(synth_ortho_path: Path, tmp_path: Path):
    """A custom palette should actually drive the marker color —
    proves the plugin honors the injected palette."""
    custom = SeverityPalette(mapping={"high": (123, 45, 67), "": (0, 0, 0)})
    result = render_labels_on_ortho(
        synth_ortho_path,
        [_placed(50, 50, severity="high")],
        tmp_path,
        palette=custom,
    )
    from PIL import Image

    with Image.open(result.png_path) as img:
        center = img.convert("RGB").getpixel((50, 50))
    # Tolerate JPEG-style halo blending but the channel order should
    # roughly match (R high, G low, B mid).
    assert center[0] > 80 and center[1] < 80 and center[2] < 100
