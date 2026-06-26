"""Tests for `tnv docs mission-template` — the KML mission-template
generator that fills the gap left by the empty
`templates/mission_templates/` directory (sev-1 finding in the
2026-06-26 fresh-hire pilot/tech assessment)."""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from tnv.docs import cli as docs_cli
from tnv.docs.mission_template import (
    MissionTemplateError,
    SiteContext,
    FlightParams,
    generate,
    load_boundary_coords,
    load_site_context,
    render_kml,
)


def _write_site(tmp_path: Path, **flight_extra: object) -> Path:
    site_dir = tmp_path / "permian-demo-2026-05-18"
    site_dir.mkdir()
    flight_lines = [
        'aircraft = "M3T"',
        "altitude_m_agl = 40",
        'overlap = "80 / 80"',
        "thermal_gsd_cm = 4.7",
    ]
    for k, v in flight_extra.items():
        flight_lines.append(f"{k} = {v!r}" if isinstance(v, str) else f"{k} = {v}")
    (site_dir / "site.toml").write_text(
        textwrap.dedent(
            f"""
            [site]
            name = "Permian Demo Block A"
            short_id = "permian-demo-block-a-2026-05-18"
            location = "Permian Basin, Reeves County, TX, USA"
            capacity_mw = 75.0

            [flight]
            {chr(10).join(flight_lines)}
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )
    return site_dir


def test_load_site_context_reads_flight_block(tmp_path):
    site_dir = _write_site(tmp_path)
    ctx = load_site_context(site_dir)
    assert ctx.name == "Permian Demo Block A"
    assert ctx.short_id == "permian-demo-block-a-2026-05-18"
    assert ctx.location == "Permian Basin, Reeves County, TX, USA"
    assert ctx.capacity_mw == 75.0
    assert ctx.flight.aircraft == "M3T"
    assert ctx.flight.altitude_m_agl == 40
    assert ctx.flight.overlap == "80 / 80"
    assert ctx.flight.thermal_gsd_cm == 4.7


def test_load_site_context_missing_toml_raises(tmp_path):
    site_dir = tmp_path / "no-site"
    site_dir.mkdir()
    with pytest.raises(MissionTemplateError, match="No site.toml"):
        load_site_context(site_dir)


def test_load_site_context_malformed_toml_raises(tmp_path):
    site_dir = tmp_path / "bad-toml"
    site_dir.mkdir()
    (site_dir / "site.toml").write_text("not valid toml = = =\n", encoding="utf-8")
    with pytest.raises(MissionTemplateError, match="malformed"):
        load_site_context(site_dir)


def test_load_boundary_coords_polygon(tmp_path):
    polygon = {
        "type": "Polygon",
        "coordinates": [
            [[-103.5, 31.2], [-103.4, 31.2], [-103.4, 31.3], [-103.5, 31.3], [-103.5, 31.2]],
        ],
    }
    p = tmp_path / "boundary.geojson"
    p.write_text(json.dumps(polygon), encoding="utf-8")
    coords = load_boundary_coords(p)
    assert coords == [
        (-103.5, 31.2),
        (-103.4, 31.2),
        (-103.4, 31.3),
        (-103.5, 31.3),
        (-103.5, 31.2),
    ]


def test_load_boundary_coords_feature_collection(tmp_path):
    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
                },
            },
        ],
    }
    p = tmp_path / "boundary.geojson"
    p.write_text(json.dumps(fc), encoding="utf-8")
    coords = load_boundary_coords(p)
    assert len(coords) == 5
    assert coords[0] == (0.0, 0.0)


def test_load_boundary_coords_no_polygon_raises(tmp_path):
    p = tmp_path / "boundary.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8")
    with pytest.raises(MissionTemplateError, match="no Polygon"):
        load_boundary_coords(p)


def test_load_boundary_coords_short_ring_raises(tmp_path):
    p = tmp_path / "boundary.geojson"
    p.write_text(
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [1, 1]]]}),
        encoding="utf-8",
    )
    with pytest.raises(MissionTemplateError, match="at least 4 points"):
        load_boundary_coords(p)


def test_load_boundary_coords_missing_file_raises(tmp_path):
    with pytest.raises(MissionTemplateError, match="not found"):
        load_boundary_coords(tmp_path / "nope.geojson")


def test_render_kml_quotes_flight_settings():
    ctx = SiteContext(
        name="Demo Site",
        short_id="demo",
        location="Test, TX",
        capacity_mw=10.0,
        flight=FlightParams(
            aircraft="M3T",
            altitude_m_agl=40,
            overlap="80 / 80",
            thermal_gsd_cm=4.7,
            photogrammetry="DJI Terra 4.5",
        ),
    )
    out = render_kml(ctx, None)
    assert '<?xml version="1.0"' in out
    assert "<kml" in out and "</kml>" in out
    assert "Demo Site" in out
    assert "M3T" in out
    assert "40 m AGL" in out
    assert "80 / 80" in out
    # Field-reference cross-ref is part of the description.
    assert "field-reference.md" in out


def test_render_kml_polygon_placemark_emits_coordinates():
    ctx = SiteContext(
        name="Demo",
        short_id="demo",
        location=None,
        capacity_mw=None,
        flight=FlightParams(None, None, None, None, None),
    )
    coords = [(-103.5, 31.2), (-103.4, 31.2), (-103.4, 31.3), (-103.5, 31.2)]
    out = render_kml(ctx, coords)
    assert "<Polygon>" in out
    assert "<LinearRing>" in out
    assert "-103.5,31.2,0" in out
    assert "-103.4,31.3,0" in out


def test_render_kml_no_boundary_says_so():
    ctx = SiteContext(
        name="Demo",
        short_id="demo",
        location=None,
        capacity_mw=None,
        flight=FlightParams(None, None, None, None, None),
    )
    out = render_kml(ctx, None)
    assert "no boundary" in out


def test_generate_writes_default_output(tmp_path):
    site_dir = _write_site(tmp_path)
    out = generate(site_dir, None, None)
    assert out == site_dir / "mission-template.kml"
    assert out.is_file()
    content = out.read_text(encoding="utf-8")
    assert "<kml" in content and "Permian Demo Block A" in content


def test_generate_picks_up_sidecar_boundary(tmp_path):
    site_dir = _write_site(tmp_path)
    # Drop a boundary.geojson next to site.toml.
    boundary = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
    }
    (site_dir / "boundary.geojson").write_text(json.dumps(boundary), encoding="utf-8")
    out = generate(site_dir, None, None)
    content = out.read_text(encoding="utf-8")
    assert "<Polygon>" in content
    assert "0.0,0.0,0" in content


def test_generate_custom_output_path(tmp_path):
    site_dir = _write_site(tmp_path)
    custom = tmp_path / "elsewhere" / "mt.kml"
    custom.parent.mkdir()
    out = generate(site_dir, None, custom)
    assert out == custom
    assert custom.is_file()


def test_generate_missing_site_dir_raises(tmp_path):
    with pytest.raises(MissionTemplateError, match="not found"):
        generate(tmp_path / "no-such-dir", None, None)


def test_cli_writes_kml(tmp_path, capsys):
    site_dir = _write_site(tmp_path)
    rc = docs_cli.cli(["mission-template", str(site_dir)])
    assert rc == 0
    out = capsys.readouterr().out.strip()
    assert "mission-template.kml" in out
    assert (site_dir / "mission-template.kml").is_file()


def test_cli_propagates_error_as_rc1(tmp_path, capsys):
    rc = docs_cli.cli(["mission-template", str(tmp_path / "no-such")])
    assert rc == 1
    err = capsys.readouterr().err
    assert "error:" in err


def test_cli_help_works(capsys):
    with pytest.raises(SystemExit) as excinfo:
        docs_cli.cli(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "mission-template" in out
