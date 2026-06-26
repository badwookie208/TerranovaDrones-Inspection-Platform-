"""KML mission-template generator for DJI Pilot 2 import.

Generates a `mission-template.kml` from a site directory's
`site.toml` (flight params) + an optional `boundary.geojson` (site
perimeter as GeoJSON Polygon or FeatureCollection). The KML carries:

  - **Site boundary** as a Placemark with a closed LinearRing if a
    boundary was provided; otherwise a single point Placemark at
    the centroid if the site.toml `[site]` block has lat/lng.
  - **Inline description** quoting the recommended altitude /
    overlap / payload from `[flight]` so the pilot can verify the
    settings in DJI Pilot 2's Edit Mission view against the field-
    reference table without flipping back to the laptop.

Pilots import the KML in DJI Pilot 2 → Edit Mission, then configure
waypoints, overlap, and payload toggles per
`docs/operator/field-reference.md` §2 thresholds. The platform
doesn't ship full WPML waypoint commands because those are
airframe-specific (M3T vs M400 + H30T have different schema
extensions) and a wrong WPML can cause flight errors.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

if sys.version_info >= (3, 11):
    import tomllib  # type: ignore[import]
else:  # pragma: no cover
    import tomli as tomllib  # type: ignore[import]


@dataclass(frozen=True)
class FlightParams:
    aircraft: str | None
    altitude_m_agl: float | None
    overlap: str | None
    thermal_gsd_cm: float | None
    photogrammetry: str | None


@dataclass(frozen=True)
class SiteContext:
    name: str
    short_id: str
    location: str | None
    capacity_mw: float | None
    flight: FlightParams


class MissionTemplateError(RuntimeError):
    """Raised for any operator-visible failure during generation.

    Carries a single-line message suitable for `print(..., file=sys.stderr)`
    without a Python traceback (per strategic-direction priority 2: no
    Python tracebacks surface in the GUI).
    """


def load_site_context(site_dir: Path) -> SiteContext:
    """Read `<site_dir>/site.toml` into a typed `SiteContext`.

    Raises `MissionTemplateError` with a human-readable message if the
    file is missing or its `[site]` / `[flight]` blocks are unparseable.
    """
    site_toml = site_dir / "site.toml"
    if not site_toml.is_file():
        raise MissionTemplateError(
            f"No site.toml found at {site_toml} — is this a site directory?"
        )
    try:
        with site_toml.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as e:
        raise MissionTemplateError(
            f"site.toml is malformed: {e}"
        ) from e

    site = data.get("site", {})
    flight = data.get("flight", {})
    name = site.get("name") or site.get("short_id") or site_dir.name
    short_id = site.get("short_id") or site_dir.name
    fp = FlightParams(
        aircraft=flight.get("aircraft"),
        altitude_m_agl=flight.get("altitude_m_agl"),
        overlap=flight.get("overlap"),
        thermal_gsd_cm=flight.get("thermal_gsd_cm"),
        photogrammetry=flight.get("photogrammetry"),
    )
    return SiteContext(
        name=name,
        short_id=short_id,
        location=site.get("location"),
        capacity_mw=site.get("capacity_mw"),
        flight=fp,
    )


def load_boundary_coords(
    boundary_path: Path | None,
) -> list[tuple[float, float]] | None:
    """Read a GeoJSON Polygon / FeatureCollection into [(lng, lat), ...].

    Returns the outer ring of the first polygon found. If the file is
    a FeatureCollection, walks features until the first Polygon. The
    coord order is GeoJSON's native (lng, lat) — matches KML's
    coordinate-tuple order.

    Returns None when boundary_path is None (operator didn't supply
    one). Raises MissionTemplateError for any parse / structure
    problem so the operator gets a single-line explanation.
    """
    if boundary_path is None:
        return None
    if not boundary_path.is_file():
        raise MissionTemplateError(
            f"Boundary file not found: {boundary_path}"
        )
    try:
        data = json.loads(boundary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise MissionTemplateError(
            f"Boundary file is not valid JSON: {e}"
        ) from e

    geom = _find_polygon(data)
    if geom is None:
        raise MissionTemplateError(
            "Boundary file has no Polygon geometry."
        )
    rings = geom.get("coordinates") or []
    if not rings or not rings[0]:
        raise MissionTemplateError(
            "Polygon has no coordinates."
        )
    outer = rings[0]
    coords: list[tuple[float, float]] = []
    for c in outer:
        if not isinstance(c, (list, tuple)) or len(c) < 2:
            raise MissionTemplateError(
                "Polygon coordinates must be [lng, lat] pairs."
            )
        coords.append((float(c[0]), float(c[1])))
    if len(coords) < 4:
        # GeoJSON polygons close at the start/end so the minimum is 4.
        raise MissionTemplateError(
            "Polygon outer ring needs at least 4 points (3 + closing)."
        )
    return coords


def _find_polygon(node: object) -> dict | None:
    """Walk a GeoJSON tree until the first Polygon geometry, return it."""
    if not isinstance(node, dict):
        return None
    t = node.get("type")
    if t == "Polygon":
        return node
    if t == "Feature":
        return _find_polygon(node.get("geometry"))
    if t == "FeatureCollection":
        for feat in node.get("features") or []:
            found = _find_polygon(feat)
            if found is not None:
                return found
    if t in ("GeometryCollection",):
        for geom in node.get("geometries") or []:
            found = _find_polygon(geom)
            if found is not None:
                return found
    return None


def render_kml(
    ctx: SiteContext,
    boundary: list[tuple[float, float]] | None,
) -> str:
    """Render a KML 2.2 document string ready to write to disk."""
    description = _build_description(ctx)
    placemark = (
        _polygon_placemark(boundary) if boundary
        else _no_boundary_placemark(ctx)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2">\n'
        '  <Document>\n'
        f'    <name>{xml_escape(ctx.name)} — mission template</name>\n'
        f'    <description><![CDATA[{description}]]></description>\n'
        f'{placemark}'
        '  </Document>\n'
        '</kml>\n'
    )


def _build_description(ctx: SiteContext) -> str:
    """Inline description block — quoted in DJI Pilot 2's import preview."""
    fp = ctx.flight
    lines = [
        f"<b>{xml_escape(ctx.name)}</b> ({xml_escape(ctx.short_id)})",
    ]
    if ctx.location:
        lines.append(f"<i>{xml_escape(ctx.location)}</i>")
    if ctx.capacity_mw is not None:
        lines.append(f"Capacity: {ctx.capacity_mw} MW")
    lines.append("")
    lines.append("<b>Flight settings (from site.toml [flight])</b>")
    if fp.aircraft:
        lines.append(f"Aircraft: {xml_escape(fp.aircraft)}")
    if fp.altitude_m_agl is not None:
        lines.append(f"Altitude: {fp.altitude_m_agl} m AGL")
    if fp.overlap:
        lines.append(f"Overlap: {xml_escape(fp.overlap)}")
    if fp.thermal_gsd_cm is not None:
        lines.append(f"Thermal GSD: {fp.thermal_gsd_cm} cm/px")
    if fp.photogrammetry:
        lines.append(f"Photogrammetry: {xml_escape(fp.photogrammetry)}")
    lines.append("")
    lines.append(
        "<b>In DJI Pilot 2</b>: Edit Mission → set the above "
        "altitude + overlap, confirm BOTH Wide and Infrared "
        "payloads are ticked. Refer to "
        "docs/operator/field-reference.md §2 for emissivity, "
        "reflected-apparent-temp, and NUC settings."
    )
    return "<br>\n".join(lines)


def _polygon_placemark(coords: list[tuple[float, float]]) -> str:
    coord_text = " ".join(f"{lng},{lat},0" for lng, lat in coords)
    return (
        '    <Placemark>\n'
        '      <name>Site boundary</name>\n'
        '      <Polygon>\n'
        '        <outerBoundaryIs>\n'
        '          <LinearRing>\n'
        f'            <coordinates>{coord_text}</coordinates>\n'
        '          </LinearRing>\n'
        '        </outerBoundaryIs>\n'
        '      </Polygon>\n'
        '    </Placemark>\n'
    )


def _no_boundary_placemark(ctx: SiteContext) -> str:
    """Stub Placemark when no boundary was provided.

    Carries no coordinates — DJI Pilot 2 will import the document but
    show no map feature. The description still surfaces the flight
    settings so the operator gets the cheat-sheet effect.
    """
    return (
        '    <Placemark>\n'
        '      <name>(no boundary — provide --boundary &lt;geojson&gt; '
        'to embed the perimeter)</name>\n'
        '    </Placemark>\n'
    )


def generate(
    site_dir: Path,
    boundary: Path | None,
    output: Path | None,
) -> Path:
    """End-to-end: read inputs, render KML, write to disk, return path."""
    if not site_dir.is_dir():
        raise MissionTemplateError(
            f"Site directory not found: {site_dir}"
        )
    ctx = load_site_context(site_dir)
    coords = load_boundary_coords(boundary)
    if coords is None:
        # Fall back to a sibling boundary.geojson if it exists.
        sidecar = site_dir / "boundary.geojson"
        if sidecar.is_file():
            coords = load_boundary_coords(sidecar)
    kml_text = render_kml(ctx, coords)
    out = output if output is not None else site_dir / "mission-template.kml"
    out.write_text(kml_text, encoding="utf-8")
    return out
