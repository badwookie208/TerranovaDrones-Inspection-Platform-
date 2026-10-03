"""How much ground a sortie's frames cover, and what share of the block that is.

The outsider review of the screening report (2026-09-16) asked the obvious
question the document could not answer: "the cover says Block 087 — how much
of it did you fly?" The measurement reviewer had a figure (sortie 1 ≈ 43 % of
the area the three 087 sorties cover) but it came from a one-off script over
detection centroids, which under-states the flown area wherever nothing was
flagged. This module is the pipeline's own producer of that number.

How it is measured
------------------
Every DJI thermal frame carries its GPS position, `RelativeAltitude` and
`GimbalYawDegree` in EXIF/XMP. The thermal footprint on the ground scales
linearly with altitude from the documented 21 × 17 m at 22.9 m AGL
(`tnv/detect.py`). Each frame's footprint is rotated by the gimbal yaw and
rasterised onto a 1 m grid in local metres; the flown area is the number of
occupied cells. A block's coverage is the same union over every sortie that
shares the site's `location_id` and whose frames are readable.

⚠️ This is the FLOWN area, not the array area: the footprint includes the
ground between rows. It answers "what share of the flown block does this
report describe", never "how many modules". Positions are 1–3 m GPS and the
grid is 1 m (each footprint over-counts by up to a cell along each edge,
~10 % on a single 21 × 17 m frame, far less once frames overlap), so read
the areas to two significant figures. Measured 2026-09-16 on block 087:
3.1 / 4.0 / 1.5 ha for the three sorties, 7.3 ha together, sortie 1 = 43 %
— the same figure a detection-centroid method gave independently.

⛔ Absent frames → None, never a guess. The document prints the coverage
sentence only when the frames of THIS sortie were readable, and the block
fraction only when every sibling sortie's frames were readable too.
"""
from __future__ import annotations

import logging
import math
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

logger = logging.getLogger(__name__)

#: Thermal footprint at the reference altitude, metres (tnv/detect.py: "21x17 m").
FOOTPRINT_W_M, FOOTPRINT_H_M, FOOTPRINT_REF_ALT_M = 21.0, 17.0, 22.9
GRID_M = 1.0
_M_PER_DEG_LAT = 111_320.0


@dataclass(frozen=True)
class FramePose:
    name: str
    lat: float
    lon: float
    alt_m: float
    yaw_deg: float


@dataclass(frozen=True)
class FlownArea:
    n_frames: int
    area_m2: float
    #: Occupied 1 m cells in local metres about `origin` — kept so a block
    #: union can be formed without re-reading every frame.
    cells: frozenset
    origin: tuple[float, float]


@dataclass(frozen=True)
class BlockCoverage:
    this_area_m2: float
    this_frames: int
    #: (site short_id, area_m2) for every sibling sortie whose frames were
    #: readable, this one included.
    sorties: tuple
    union_area_m2: Optional[float]
    fraction: Optional[float]
    #: sibling sorties whose frames could NOT be read (the fraction is then None).
    unreadable: tuple


def _dms(v) -> float:
    d, m, s = (float(x) for x in v)
    return d + m / 60.0 + s / 3600.0


def read_frame_poses(frames_dir: "str | Path", *, suffix: str = "_T.JPG") -> list[FramePose]:
    """Poses of every thermal frame in `frames_dir`, from EXIF GPS + XMP.

    Frames without a GPS fix or an altitude are skipped and counted in the
    log; a frames directory that does not exist raises FileNotFoundError.
    """
    from PIL import Image
    d = Path(frames_dir)
    if not d.is_dir():
        raise FileNotFoundError(str(d))
    out: list[FramePose] = []
    skipped = 0
    for p in sorted(d.iterdir()):
        if not p.name.upper().endswith(suffix.upper()):
            continue
        try:
            with Image.open(p) as im:
                gps = im.getexif().get_ifd(0x8825)
            lat = _dms(gps[2]) * (-1 if str(gps.get(1, "N")).upper().startswith("S") else 1)
            lon = _dms(gps[4]) * (-1 if str(gps.get(3, "E")).upper().startswith("W") else 1)
            raw = p.read_bytes()
            alt = re.search(rb'RelativeAltitude="([-+]?[\d.]+)"', raw)
            yaw = re.search(rb'GimbalYawDegree="([-+]?[\d.]+)"', raw)
            if alt is None:
                skipped += 1
                continue
            out.append(FramePose(p.name, lat, lon, float(alt.group(1)),
                                 float(yaw.group(1)) if yaw else 0.0))
        except Exception:
            skipped += 1
    if skipped:
        logger.warning("%d frame(s) in %s carried no usable GPS/altitude and were "
                       "left out of the flown area", skipped, d)
    return out


def _footprint_cells(pose: FramePose, origin: tuple[float, float]) -> set:
    lat0, lon0 = origin
    k_lon = _M_PER_DEG_LAT * math.cos(math.radians(lat0))
    cx = (pose.lon - lon0) * k_lon
    cy = (pose.lat - lat0) * _M_PER_DEG_LAT
    scale = pose.alt_m / FOOTPRINT_REF_ALT_M
    hw, hh = FOOTPRINT_W_M * scale / 2.0, FOOTPRINT_H_M * scale / 2.0
    # yaw: degrees clockwise from north; rotate the frame's local axes
    a = math.radians(pose.yaw_deg)
    ca, sa = math.cos(a), math.sin(a)
    cells = set()
    u = -hw
    while u <= hw:
        v = -hh
        while v <= hh:
            # (u along the frame's width, v along its height) -> east/north
            e = cx + u * ca + v * sa
            n = cy - u * sa + v * ca
            cells.add((int(math.floor(e / GRID_M)), int(math.floor(n / GRID_M))))
            v += GRID_M * 0.5
        u += GRID_M * 0.5
    return cells


def flown_area(poses: Sequence[FramePose],
               origin: Optional[tuple[float, float]] = None) -> Optional[FlownArea]:
    """Union of the frames' footprints on a 1 m grid; None when no poses."""
    if not poses:
        return None
    if origin is None:
        origin = (sum(p.lat for p in poses) / len(poses),
                  sum(p.lon for p in poses) / len(poses))
    cells: set = set()
    for p in poses:
        cells |= _footprint_cells(p, origin)
    return FlownArea(n_frames=len(poses), area_m2=len(cells) * GRID_M * GRID_M,
                     cells=frozenset(cells), origin=origin)


def frames_dir_of(site_cfg: dict, site_dir: Path) -> Optional[Path]:
    raw = str(((site_cfg.get("detect", {}) or {}).get("rjpeg_frame", {}) or {}).get("frames_dir")
              or (site_cfg.get("flight", {}) or {}).get("frames_dir") or "")
    if not raw:
        return None
    d = Path(raw)
    return d if d.is_absolute() else (site_dir / d).resolve()


def sibling_sorties(site_dir: Path, site_cfg: dict) -> list[tuple[Path, dict]]:
    """The other sorties of the SAME flight over this block: site directories
    under the same `sites/` root with this site's `location_id` AND `[flight]
    date`, one per distinct frames directory.

    ⚠️ Measured 2026-09-16 on block 087: the location id alone matched five
    directories — the three sorties, an earlier recon flight (2026-07-29) and
    a pairing EXPERIMENT that points at sortie 1's own frames. The date
    excludes the recon; the frames-directory key excludes the copy, which
    would otherwise have counted sortie 1's area twice.
    """
    site = site_cfg.get("site", {}) or {}
    loc = str(site.get("location_id") or "")
    date = str((site_cfg.get("flight", {}) or {}).get("date") or "")
    if not loc or not date:
        return []
    seen = {str(frames_dir_of(site_cfg, site_dir) or "")}
    out = []
    for d in sorted(site_dir.parent.iterdir()):
        if d == site_dir or not (d / "site.toml").is_file():
            continue
        try:
            cfg = tomllib.loads((d / "site.toml").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        s = cfg.get("site", {}) or {}
        if str(s.get("location_id") or "") != loc:
            continue
        if str((cfg.get("flight", {}) or {}).get("date") or "") != date:
            continue
        key = str(frames_dir_of(cfg, d) or "")
        if key in seen:
            continue
        seen.add(key)
        out.append((d, cfg))
    return out


def block_coverage(site_dir: "str | Path", site_cfg: dict) -> Optional[BlockCoverage]:
    """This sortie's flown area and its share of the flown block, or None
    when this sortie's own frames are not readable."""
    site_dir = Path(site_dir)
    fd = frames_dir_of(site_cfg, site_dir)
    if fd is None or not fd.is_dir():
        return None
    mine = flown_area(read_frame_poses(fd))
    if mine is None:
        return None
    my_id = str((site_cfg.get("site", {}) or {}).get("short_id") or site_dir.name)
    sorties = [(my_id, mine.area_m2)]
    union = set(mine.cells)
    unreadable = []
    for d, cfg in sibling_sorties(site_dir, site_cfg):
        sid = str((cfg.get("site", {}) or {}).get("short_id") or d.name)
        sfd = frames_dir_of(cfg, d)
        if sfd is None or not sfd.is_dir():
            unreadable.append(sid)
            continue
        fa = flown_area(read_frame_poses(sfd), origin=mine.origin)
        if fa is None:
            unreadable.append(sid)
            continue
        sorties.append((sid, fa.area_m2))
        union |= fa.cells
    if unreadable or len(sorties) == 1:
        return BlockCoverage(mine.area_m2, mine.n_frames, tuple(sorties), None, None,
                             tuple(unreadable))
    ua = len(union) * GRID_M * GRID_M
    return BlockCoverage(mine.area_m2, mine.n_frames, tuple(sorties), ua,
                         mine.area_m2 / ua if ua else None, tuple(unreadable))


def hectares(m2: float) -> str:
    """Two significant figures, in hectares."""
    ha = m2 / 10_000.0
    if ha >= 10:
        return f"{ha:.0f} ha"
    return f"{ha:.1f} ha"


__all__ = ["FramePose", "FlownArea", "BlockCoverage", "read_frame_poses", "flown_area",
           "frames_dir_of", "sibling_sorties", "block_coverage", "hectares",
           "FOOTPRINT_W_M", "FOOTPRINT_H_M", "FOOTPRINT_REF_ALT_M", "GRID_M"]
