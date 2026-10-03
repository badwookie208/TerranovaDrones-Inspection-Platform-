"""The marker map: every listed finding as a point with its position disc.

Owner decision 3 (2026-09-16): point markers on a site map with a stated
±15 m disc, chosen over circuit-level shading. The disc is not decoration:
the aircraft carries no RTK (1–3 m scatter) and the drone frame sits ~12 m
east of the as-built frame where that has been measured (block 072, n=2), so
a marker read as a module is the wrong tracker. The disc says how far to
look.

What the map is drawn ON:
* the as-built LBD zones (`sites/<site>/lbd_zones.json`) when the site has
  them — rectangles with the circuit name, the only structure the platform
  can vouch for; otherwise
* a plain frame around the findings with a metre grid, a scale bar and a
  north arrow. No basemap: the repo has no orthomosaic extractor, and a
  vendor tile would put a third party's imagery in a customer document.

⛔ NOTHING here asserts a module. Markers are numbered by the finding's rank
in the list so a reader goes from map to entry and back; the disc, the grid
and the scale bar are what make the coordinate usable on foot.

The output is inline SVG (no external resource, no font beyond the
document's own), sized to the page in the template.
"""
from __future__ import annotations

import html
import math
from dataclasses import dataclass
from typing import Optional, Sequence

#: Tier → marker colour (the template's pill colours).
TIER_COLOURS = {1: "#8a2a1b", 2: "#8a5300", 3: "#3f5f6b"}
_M_PER_DEG_LAT = 111_320.0


@dataclass(frozen=True)
class Marker:
    rank: int
    lat: float
    lon: float
    tier: int
    label: str          # class display name, for the title tooltip


def _project(markers: Sequence[Marker], zones: Sequence) -> tuple:
    """Local metres (east, north) about the centroid of everything drawn."""
    lats = [m.lat for m in markers] + [z.lat_c for z in zones]
    lons = [m.lon for m in markers] + [z.lon_c for z in zones]
    lat0, lon0 = sum(lats) / len(lats), sum(lons) / len(lons)
    k_lon = _M_PER_DEG_LAT * math.cos(math.radians(lat0))

    def xy(lat: float, lon: float) -> tuple[float, float]:
        return (lon - lon0) * k_lon, (lat - lat0) * _M_PER_DEG_LAT
    return lat0, lon0, xy


def _nice_grid(span_m: float) -> float:
    for step in (10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if span_m / step <= 12:
            return float(step)
    return 1000.0


def render_marker_map(markers: Sequence[Marker], zones: Sequence = (), *,
                      disc_m: float = 15.0, width_px: int = 1000,
                      title: str = "") -> str:
    """One SVG of every marker over the zones (or a plain frame).

    Coordinates are metres east/north of the centroid; the drawing is
    flipped so north is up. Returns '' when there is nothing to draw.
    """
    if not markers and not zones:
        return ""
    _, _, xy = _project(markers, zones)
    pts = [xy(m.lat, m.lon) for m in markers]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    for z in zones:
        for lat in (z.lat_south, z.lat_north):
            for lon in (z.lon_west, z.lon_east):
                x, y = xy(lat, lon)
                xs.append(x)
                ys.append(y)
    pad = max(disc_m * 1.5, 20.0)
    x0, x1 = min(xs) - pad, max(xs) + pad
    y0, y1 = min(ys) - pad, max(ys) + pad
    span_x, span_y = x1 - x0, y1 - y0
    scale = width_px / span_x                     # px per metre
    height_px = int(math.ceil(span_y * scale))
    margin = 36                                   # px, for axis labels

    def px(x: float, y: float) -> tuple[float, float]:
        return margin + (x - x0) * scale, margin + (y1 - y) * scale

    out: list[str] = []
    W, H = width_px + 2 * margin, height_px + 2 * margin
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
               f'width="100%" role="img" aria-label="{html.escape(title or "Finding locations")}">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')
    fx0, fy0 = px(x0, y1)
    fx1, fy1 = px(x1, y0)
    out.append(f'<rect x="{fx0:.1f}" y="{fy0:.1f}" width="{fx1 - fx0:.1f}" '
               f'height="{fy1 - fy0:.1f}" fill="#f5f3ee" stroke="#7b828b" stroke-width="1"/>')
    # metre grid
    step = _nice_grid(max(span_x, span_y))
    gx = math.floor(x0 / step) * step
    while gx <= x1:
        if x0 <= gx <= x1:
            ax, _ = px(gx, 0)
            out.append(f'<line x1="{ax:.1f}" y1="{fy0:.1f}" x2="{ax:.1f}" y2="{fy1:.1f}" '
                       f'stroke="#e2ded5" stroke-width="0.8"/>')
            out.append(f'<text x="{ax:.1f}" y="{fy1 + 14:.1f}" font-size="10" '
                       f'text-anchor="middle" fill="#7b828b">{gx:+.0f} m</text>')
        gx += step
    gy = math.floor(y0 / step) * step
    while gy <= y1:
        if y0 <= gy <= y1:
            _, ay = px(0, gy)
            out.append(f'<line x1="{fx0:.1f}" y1="{ay:.1f}" x2="{fx1:.1f}" y2="{ay:.1f}" '
                       f'stroke="#e2ded5" stroke-width="0.8"/>')
            out.append(f'<text x="{fx0 - 4:.1f}" y="{ay + 3:.1f}" font-size="10" '
                       f'text-anchor="end" fill="#7b828b">{gy:+.0f}</text>')
        gy += step
    # zones
    for z in zones:
        zx0, zy0 = px(*xy(z.lat_north, z.lon_west))
        zx1, zy1 = px(*xy(z.lat_south, z.lon_east))
        out.append(f'<rect x="{zx0:.1f}" y="{zy0:.1f}" width="{zx1 - zx0:.1f}" '
                   f'height="{zy1 - zy0:.1f}" fill="#ffffff" stroke="#0e3b46" '
                   f'stroke-width="1.2"/>')
        out.append(f'<text x="{zx0 + 4:.1f}" y="{zy0 + 13:.1f}" font-size="11" '
                   f'fill="#0e3b46">{html.escape(str(z.name))}</text>')
    # markers: disc, dot, rank
    r_disc = disc_m * scale
    for m, (x, y) in zip(markers, pts):
        cx, cy = px(x, y)
        col = TIER_COLOURS.get(m.tier, "#454b53")
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_disc:.1f}" fill="{col}" '
                   f'fill-opacity="0.12" stroke="{col}" stroke-opacity="0.5" stroke-width="0.6"/>')
    for m, (x, y) in zip(markers, pts):
        cx, cy = px(x, y)
        col = TIER_COLOURS.get(m.tier, "#454b53")
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3" fill="{col}" stroke="#ffffff" '
                   f'stroke-width="0.8"><title>{m.rank} — {html.escape(m.label)}</title></circle>')
        out.append(f'<text x="{cx + 4:.1f}" y="{cy - 3:.1f}" font-size="9" font-weight="600" '
                   f'fill="{col}">{m.rank}</text>')
    # scale bar and north arrow
    bar_m = step
    bx0, by = fx0 + 12, fy1 - 14
    out.append(f'<line x1="{bx0:.1f}" y1="{by:.1f}" x2="{bx0 + bar_m * scale:.1f}" y2="{by:.1f}" '
               f'stroke="#16191d" stroke-width="2"/>')
    out.append(f'<text x="{bx0:.1f}" y="{by - 5:.1f}" font-size="10" fill="#16191d">{bar_m:.0f} m</text>')
    nx, ny = fx1 - 20, fy0 + 30
    out.append(f'<polygon points="{nx},{ny - 18} {nx - 6},{ny} {nx + 6},{ny}" fill="#16191d"/>')
    out.append(f'<text x="{nx:.1f}" y="{ny + 12:.1f}" font-size="10" text-anchor="middle" '
               f'fill="#16191d">N</text>')
    out.append("</svg>")
    return "\n".join(out)


def markers_from_entries(entries: Sequence, tier_index_of, name_of) -> list[Marker]:
    """One marker per entry that has a coordinate, in rank order."""
    out = []
    for e in entries:
        if e.lat is None or e.lon is None:
            continue
        out.append(Marker(rank=int(e.rank), lat=float(e.lat), lon=float(e.lon),
                          tier=int(tier_index_of(e.verdict_class)),
                          label=str(name_of(e.verdict_class))))
    return out


__all__ = ["Marker", "TIER_COLOURS", "render_marker_map", "markers_from_entries"]
