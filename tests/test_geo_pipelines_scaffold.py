from __future__ import annotations

"""
Geo pipeline scaffold test suite.

Per ADR-0030 §Verification:
- Pipeline-version registry shape.
- Three pipeline classes (solar + substation orthomosaic stitchers +
  domain-agnostic tile pyramid generator).
- Each pipeline class: importability + adapter version round-trip +
  scaffold gates fire (NotImplementedError on stitch() / generate()).
- Data contracts (BoundingBox / Capture / Orthomosaic / TilePyramid):
  tenant isolation, value-range gates.

These tests do NOT exercise any real vendor tool (NodeODM / Pix4D /
OpenDroneMap / rio-cogeo / gdal2tiles / TiTiler). They cover the
contract + scaffold gates only.
"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from geo import MODEL_VERSION_REGISTRY, PipelineVersion
from geo.pipelines import (
    DEFAULT_MAX_ZOOM,
    DEFAULT_MIN_ZOOM,
    DEFAULT_TILE_FORMAT,
    BoundingBox,
    Capture,
    Orthomosaic,
    TileFormat,
    TilePyramid,
    TilePyramidPipeline,
)
from geo.pipelines.solar import SolarOrthomosaicStitchingPipeline
from geo.pipelines.substation import SubstationOrthomosaicStitchingPipeline


# ---------------------------------------------------------------------------
# Registry shape
# ---------------------------------------------------------------------------


def test_registry_has_solar_stitcher_at_scaffold() -> None:
    assert "solar_orthomosaic_stitcher" in MODEL_VERSION_REGISTRY
    v = MODEL_VERSION_REGISTRY["solar_orthomosaic_stitcher"]
    assert isinstance(v, PipelineVersion)
    assert v.name == "solar_orthomosaic_stitcher"
    assert v.stage == "scaffold"
    assert str(v) == "solar_orthomosaic_stitcher-0.1.0-scaffold"


def test_registry_has_substation_stitcher_at_scaffold() -> None:
    v = MODEL_VERSION_REGISTRY["substation_orthomosaic_stitcher"]
    assert v.name == "substation_orthomosaic_stitcher"
    assert v.stage == "scaffold"


def test_registry_has_tile_pyramid_generator_at_scaffold() -> None:
    v = MODEL_VERSION_REGISTRY["tile_pyramid_generator"]
    assert v.name == "tile_pyramid_generator"
    assert v.stage == "scaffold"


def test_registry_contains_three_pipelines() -> None:
    """ADR-0030 + ADR-0025 IN-FOCUS scope: 2 domain pipelines + 1 generic."""
    assert set(MODEL_VERSION_REGISTRY.keys()) == {
        "solar_orthomosaic_stitcher",
        "substation_orthomosaic_stitcher",
        "tile_pyramid_generator",
    }
    for v in MODEL_VERSION_REGISTRY.values():
        assert v.stage == "scaffold"


# ---------------------------------------------------------------------------
# BoundingBox
# ---------------------------------------------------------------------------


def test_bounding_box_valid() -> None:
    bb = BoundingBox(min_lat=40.0, min_lon=-105.0, max_lat=40.01, max_lon=-104.99)
    assert bb.centroid_lat == pytest.approx(40.005)
    assert bb.centroid_lon == pytest.approx(-104.995)


def test_bounding_box_inverted_lat_rejected() -> None:
    with pytest.raises(ValueError, match="min_lat"):
        BoundingBox(min_lat=40.01, min_lon=-105.0, max_lat=40.0, max_lon=-104.99)


def test_bounding_box_inverted_lon_rejected() -> None:
    with pytest.raises(ValueError, match="min_lon"):
        BoundingBox(min_lat=40.0, min_lon=-104.99, max_lat=40.01, max_lon=-105.0)


def test_bounding_box_lat_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="lat"):
        BoundingBox(min_lat=-91.0, min_lon=0.0, max_lat=0.0, max_lon=10.0)


def test_bounding_box_lon_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="lon"):
        BoundingBox(min_lat=0.0, min_lon=181.0, max_lat=10.0, max_lon=181.5)


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------


def _valid_capture(**overrides) -> Capture:
    defaults = dict(
        image_path=Path("/tmp/img_001.tiff"),
        tenant_id="t1",
        mission_id="m1",
        site_id="s1",
        capture_lat=40.0155,
        capture_lon=-105.2695,
        capture_alt_m_wgs84=1660.0,
        yaw_deg=90.0,
        gimbal_pitch_deg=-90.0,
        focal_length_px=5500.0,
        sensor_width_px=4056,
        sensor_height_px=3040,
        captured_at_utc=datetime(2026, 6, 27, 12, 0, 0, tzinfo=timezone.utc),
    )
    defaults.update(overrides)
    return Capture(**defaults)


def test_capture_happy_path() -> None:
    c = _valid_capture()
    assert c.tenant_id == "t1"
    assert c.gimbal_pitch_deg == -90.0


def test_capture_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_capture(tenant_id="")


def test_capture_whitespace_mission_id_rejected() -> None:
    with pytest.raises(ValueError, match="mission_id"):
        _valid_capture(mission_id="   ")


def test_capture_lat_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="capture_lat"):
        _valid_capture(capture_lat=91.0)


def test_capture_yaw_360_rejected() -> None:
    with pytest.raises(ValueError, match="yaw_deg"):
        _valid_capture(yaw_deg=360.0)


def test_capture_pitch_too_steep_rejected() -> None:
    with pytest.raises(ValueError, match="gimbal_pitch_deg"):
        _valid_capture(gimbal_pitch_deg=-91.0)


def test_capture_zero_focal_length_rejected() -> None:
    with pytest.raises(ValueError, match="focal_length_px"):
        _valid_capture(focal_length_px=0.0)


def test_capture_negative_sensor_dim_rejected() -> None:
    with pytest.raises(ValueError, match="sensor dimensions"):
        _valid_capture(sensor_width_px=-1)


# ---------------------------------------------------------------------------
# Orthomosaic
# ---------------------------------------------------------------------------


def _valid_orthomosaic(**overrides) -> Orthomosaic:
    defaults = dict(
        output_path=Path("/tmp/ortho.tiff"),
        tenant_id="t1",
        mission_id="m1",
        site_id="s1",
        bounding_box=BoundingBox(40.0, -105.0, 40.01, -104.99),
        crs="EPSG:4326",
        gsd_cm_per_px=3.5,
        capture_count=42,
        pipeline_version="solar_orthomosaic_stitcher-0.1.0-scaffold",
        vendor_tool="NodeODM v3.5",
        created_at_utc=datetime(2026, 6, 27, 14, 0, 0, tzinfo=timezone.utc),
    )
    defaults.update(overrides)
    return Orthomosaic(**defaults)


def test_orthomosaic_happy_path() -> None:
    o = _valid_orthomosaic()
    assert o.tenant_id == "t1"
    assert o.gsd_cm_per_px == 3.5


def test_orthomosaic_empty_site_rejected() -> None:
    with pytest.raises(ValueError, match="site_id"):
        _valid_orthomosaic(site_id="")


def test_orthomosaic_negative_gsd_rejected() -> None:
    with pytest.raises(ValueError, match="gsd_cm_per_px"):
        _valid_orthomosaic(gsd_cm_per_px=-1.0)


def test_orthomosaic_zero_capture_count_rejected() -> None:
    with pytest.raises(ValueError, match="capture_count"):
        _valid_orthomosaic(capture_count=0)


# ---------------------------------------------------------------------------
# TilePyramid
# ---------------------------------------------------------------------------


def _valid_tile_pyramid(**overrides) -> TilePyramid:
    defaults = dict(
        output_path=Path("/tmp/tiles.mbtiles"),
        tenant_id="t1",
        mission_id="m1",
        site_id="s1",
        source_orthomosaic_path=Path("/tmp/ortho.tiff"),
        bounding_box=BoundingBox(40.0, -105.0, 40.01, -104.99),
        min_zoom=10,
        max_zoom=21,
        tile_format="webp",
        pipeline_version="tile_pyramid_generator-0.1.0-scaffold",
        vendor_tool="rio-cogeo + mbutil",
        created_at_utc=datetime(2026, 6, 27, 15, 0, 0, tzinfo=timezone.utc),
    )
    defaults.update(overrides)
    return TilePyramid(**defaults)


def test_tile_pyramid_happy_path() -> None:
    tp = _valid_tile_pyramid()
    assert tp.tile_format == "webp"
    assert tp.min_zoom == 10
    assert tp.max_zoom == 21


def test_tile_pyramid_max_below_min_rejected() -> None:
    with pytest.raises(ValueError, match="max_zoom"):
        _valid_tile_pyramid(min_zoom=15, max_zoom=10)


def test_tile_pyramid_max_zoom_above_24_rejected() -> None:
    with pytest.raises(ValueError, match="max_zoom"):
        _valid_tile_pyramid(max_zoom=25)


def test_tile_pyramid_invalid_format_rejected() -> None:
    with pytest.raises(ValueError, match="tile_format"):
        _valid_tile_pyramid(tile_format="gif")  # type: ignore[arg-type]


def test_tile_pyramid_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_tile_pyramid(tenant_id="")


# ---------------------------------------------------------------------------
# Solar orthomosaic stitcher scaffold gates
# ---------------------------------------------------------------------------


def test_solar_stitcher_empty_vendor_tool_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_tool"):
        SolarOrthomosaicStitchingPipeline(vendor_tool="")


def test_solar_stitcher_adapter_version_round_trip() -> None:
    p = SolarOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    assert p.pipeline_version_str == "solar_orthomosaic_stitcher-0.1.0-scaffold"
    assert p.pipeline_version.stage == "scaffold"


def test_solar_stitcher_stitch_raises_at_scaffold() -> None:
    p = SolarOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    with pytest.raises(NotImplementedError, match="ADR-0030"):
        p.stitch([], tenant_id="t1", mission_id="m1", site_id="s1",
                 output_dir=Path("/tmp"))


def test_solar_stitcher_empty_tenant_pre_validation_before_notimplemented() -> None:
    """Per 2026-06-30 reviewer-agent M1: scaffold pre-validation fires BEFORE NotImplementedError."""
    p = SolarOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    with pytest.raises(ValueError, match="tenant_id"):
        p.stitch([], tenant_id="", mission_id="m1", site_id="s1",
                 output_dir=Path("/tmp"))


def test_solar_stitcher_non_path_output_dir_rejected() -> None:
    """Per 2026-06-30 reviewer-agent M1: output_dir type check fires BEFORE NotImplementedError."""
    p = SolarOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    with pytest.raises(TypeError, match="output_dir"):
        p.stitch([], tenant_id="t1", mission_id="m1", site_id="s1",
                 output_dir="/tmp")  # str instead of Path


# ---------------------------------------------------------------------------
# Substation orthomosaic stitcher scaffold gates
# ---------------------------------------------------------------------------


def test_substation_stitcher_empty_vendor_tool_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_tool"):
        SubstationOrthomosaicStitchingPipeline(vendor_tool="   ")


def test_substation_stitcher_adapter_version_round_trip() -> None:
    p = SubstationOrthomosaicStitchingPipeline(vendor_tool="Pix4D Engine v4.7")
    assert p.pipeline_version_str == "substation_orthomosaic_stitcher-0.1.0-scaffold"


def test_substation_stitcher_stitch_raises_at_scaffold() -> None:
    p = SubstationOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5 + RTKLIB")
    with pytest.raises(NotImplementedError, match="ADR-0030"):
        p.stitch([], tenant_id="t1", mission_id="m1", site_id="s1",
                 output_dir=Path("/tmp"))


def test_substation_stitcher_empty_mission_pre_validation_before_notimplemented() -> None:
    """Per 2026-06-30 reviewer-agent M1: scaffold pre-validation fires BEFORE NotImplementedError."""
    p = SubstationOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    with pytest.raises(ValueError, match="mission_id"):
        p.stitch([], tenant_id="t1", mission_id="", site_id="s1",
                 output_dir=Path("/tmp"))


def test_substation_stitcher_non_path_output_dir_rejected() -> None:
    """Per 2026-06-30 reviewer-agent M1: output_dir type check fires BEFORE NotImplementedError."""
    p = SubstationOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    with pytest.raises(TypeError, match="output_dir"):
        p.stitch([], tenant_id="t1", mission_id="m1", site_id="s1",
                 output_dir="/tmp")  # str instead of Path


def test_substation_stitcher_error_mentions_nerc_cip_concern() -> None:
    """Substation scaffold's error should cite NERC CIP classification flow concern."""
    p = SubstationOrthomosaicStitchingPipeline(vendor_tool="NodeODM v3.5")
    with pytest.raises(NotImplementedError) as exc_info:
        p.stitch([], tenant_id="t1", mission_id="m1", site_id="s1",
                 output_dir=Path("/tmp"))
    msg = str(exc_info.value)
    assert "NERC CIP" in msg, f"substation scaffold error should cite NERC CIP; got: {msg}"


# ---------------------------------------------------------------------------
# Tile pyramid pipeline scaffold gates
# ---------------------------------------------------------------------------


def test_tile_pyramid_pipeline_empty_vendor_tool_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_tool"):
        TilePyramidPipeline(vendor_tool="")


def test_tile_pyramid_pipeline_adapter_version_round_trip() -> None:
    p = TilePyramidPipeline(vendor_tool="rio-cogeo + mbutil")
    assert p.pipeline_version_str == "tile_pyramid_generator-0.1.0-scaffold"


def test_tile_pyramid_pipeline_defaults_constants() -> None:
    assert DEFAULT_MIN_ZOOM == 10
    assert DEFAULT_MAX_ZOOM == 21
    assert DEFAULT_TILE_FORMAT == "webp"


def test_tile_pyramid_pipeline_generate_raises_at_scaffold() -> None:
    p = TilePyramidPipeline(vendor_tool="rio-cogeo + mbutil")
    o = _valid_orthomosaic()
    with pytest.raises(NotImplementedError, match="ADR-0030"):
        p.generate(o, output_dir=Path("/tmp"))


def test_tile_pyramid_pipeline_invalid_min_zoom_rejected() -> None:
    p = TilePyramidPipeline(vendor_tool="rio-cogeo + mbutil")
    o = _valid_orthomosaic()
    with pytest.raises(ValueError, match="min_zoom"):
        p.generate(o, output_dir=Path("/tmp"), min_zoom=-1)


def test_tile_pyramid_pipeline_invalid_max_zoom_rejected() -> None:
    p = TilePyramidPipeline(vendor_tool="rio-cogeo + mbutil")
    o = _valid_orthomosaic()
    with pytest.raises(ValueError, match="max_zoom"):
        p.generate(o, output_dir=Path("/tmp"), min_zoom=15, max_zoom=10)


def test_tile_pyramid_pipeline_invalid_tile_format_rejected() -> None:
    p = TilePyramidPipeline(vendor_tool="rio-cogeo + mbutil")
    o = _valid_orthomosaic()
    with pytest.raises(ValueError, match="tile_format"):
        p.generate(o, output_dir=Path("/tmp"), tile_format="gif")  # type: ignore[arg-type]
