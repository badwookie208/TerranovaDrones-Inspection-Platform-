"""Map a verdict's OLD grid position onto the NEW one, exactly.

``module_id`` is ``{frame_id}:r{row}m{index_in_row}`` -- a POSITION IN A GRID,
and the only re-run-survivable join key the platform has (``detection_id`` is
uuid4: 0 of 102 survived a 60-frame re-run of block 087, against 101 of 101
``module_id``s). Change the grid and the same string names different glass,
silently.

``tnv.verdicts.grid_join_decision`` handles that by REFUSING when the recorded
and running grid strings differ. That is correct, and it is blunt: it refuses
the whole corpus in order to avoid mis-joining part of it.

WHY A STRING COMPARISON IS NOT ENOUGH HERE
------------------------------------------
Measured 2026-08-30, across the dims + GSD correction (#740/#741):

    pitch_px   37.47 -> 37.54     +0.19%

The old ``module_width_m`` was ~13% too large and the old GSD ~11% too large,
and **the two errors nearly cancelled**. So module POSITIONS are preserved --
accumulated drift is 0.05 modules by index 27, far inside a single module.

But a row is divided by ``round(long_side / pitch)``, and that flips on **4.9%
of row lengths**. On those rows the module COUNT changes by one and every index
in the row shifts. The grid STRING changed for the whole corpus; the GEOMETRY
changed for about a twentieth of it, and a string comparison cannot tell which
twentieth.

    refuse everything      1,427 verdicts discarded to protect ~70
    accept everything      ~70 verdicts silently land on the wrong glass
    THIS MODULE            map the ones that can be mapped, refuse the rest

WHAT IT KEYS ON
---------------
``(frame_id, centroid of pixel_polygon)`` -- the defect's position in **frame
pixel space**, which owes nothing to the module grid and is unchanged by a
re-key. ``frame_id`` is a content hash of the source frame, so it survives too.

⚠️ It maps GRID POSITIONS, not detections. Detections are re-derived and a
re-run may produce a different set of them. What this asserts is only *"the old
module r3m7 in frame X is the glass now called r3m8"*.

HOW IT REFUSES
--------------
Fail-closed at two levels, because a mis-joined verdict is a wrong finding on a
real defect -- strictly worse than a missing one.

* **Per detection:** exactly ONE new detection within ``tolerance_px``. Zero is
  unmatched; two or more is ambiguous. Nearest-wins would let a neighbouring
  defect capture the vote.
* **Per module:** every voting detection must agree. An old module whose
  detections point at two different new modules is refused outright, not
  resolved by majority -- a split vote is evidence the geometry moved, which is
  precisely the case this exists to catch.

🔑 Absent is never "unchanged". A module that could not be mapped is reported as
unmapped, and its verdict must be re-adjudicated.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

#: How far a defect's frame-pixel centroid may move and still be the same
#: defect. Module pitch is ~37 px, so this sits well under a quarter of a
#: module and a neighbouring defect cannot be captured by it. Only the GRID
#: changed between the two runs being compared, so a real centroid shift should
#: be ~0 -- this is slack for re-derivation noise, not for genuine movement.
DEFAULT_TOLERANCE_PX = 8.0


@dataclass(frozen=True)
class Remap:
    """An old-grid to new-grid module mapping, and what it could not map."""

    #: ``{old_module_id: new_module_id}``. Unambiguous, unanimous entries only.
    by_module: dict = field(default_factory=dict)
    #: Mapped, and the id CHANGED. The re-key, measured rather than estimated.
    rekeyed: int = 0
    #: Mapped, and the id is the same string.
    unchanged: int = 0
    #: Old modules whose voting detections disagreed. Refused.
    ambiguous: int = 0
    #: Old modules with no new detection within tolerance. Refused.
    unmatched: int = 0
    tolerance_px: float = DEFAULT_TOLERANCE_PX

    @property
    def mapped(self) -> int:
        return len(self.by_module)

    @property
    def considered(self) -> int:
        return self.mapped + self.ambiguous + self.unmatched

    @property
    def rekey_fraction(self):
        """Share of MAPPED modules whose id moved; ``None`` when none mapped.

        🔑 ``None``, not ``0.0``. "No modules were mapped" and "no modules
        moved" are opposite findings and must not render as the same number --
        the failure path must not emit the value that means *fine*.
        """
        return (self.rekeyed / self.mapped) if self.mapped else None

    def as_dict(self) -> dict:
        return {
            "mapped": self.mapped, "rekeyed": self.rekeyed,
            "unchanged": self.unchanged, "ambiguous": self.ambiguous,
            "unmatched": self.unmatched, "considered": self.considered,
            "tolerance_px": self.tolerance_px,
            "rekey_fraction": self.rekey_fraction,
        }


def polygon_centroid(poly):
    """Mean vertex of ``[[x, y], ...]``; ``None`` when it is not usable.

    The mean vertex rather than the area centroid: these are near-rectangular
    module footprints where the two agree closely, and the mean cannot be
    undefined for a degenerate polygon.
    """
    try:
        pts = [(float(p[0]), float(p[1])) for p in poly]
    except (TypeError, ValueError, IndexError):
        return None
    if not pts:
        return None
    n = len(pts)
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)


def _usable(rec):
    """``(frame_id, module_id, centroid)`` or ``None`` when a record cannot vote."""
    if not isinstance(rec, dict):
        return None
    fid, mid = rec.get("frame_id"), rec.get("module_id")
    if not fid or not mid:
        return None
    c = polygon_centroid(rec.get("pixel_polygon") or [])
    return (str(fid), str(mid), c) if c else None


def build_module_id_remap(old_dets, new_dets, *,
                          tolerance_px: float = DEFAULT_TOLERANCE_PX) -> Remap:
    """Map old ``module_id`` to new ``module_id`` via frame-pixel position.

    Both arguments are iterables of detection dicts carrying ``frame_id``,
    ``module_id`` and ``pixel_polygon``. A record missing any of those is
    skipped: it cannot vote, and it is not evidence of agreement either.
    """
    if tolerance_px <= 0:
        raise ValueError("tolerance_px must be positive")

    new_by_frame: dict = {}
    for rec in new_dets:
        u = _usable(rec)
        if u:
            new_by_frame.setdefault(u[0], []).append((u[2], u[1]))

    votes: dict = {}
    for rec in old_dets:
        u = _usable(rec)
        if not u:
            continue
        fid, old_mid, (ox, oy) = u
        votes.setdefault(old_mid, set())
        near = [mid for (cx, cy), mid in new_by_frame.get(fid, ())
                if (cx - ox) ** 2 + (cy - oy) ** 2 <= tolerance_px ** 2]
        # Exactly one, or no vote at all. Nearest-wins would let a neighbouring
        # defect capture the vote whenever two sit inside the tolerance.
        if len(near) == 1:
            votes[old_mid].add(near[0])

    by_module, rekeyed, unchanged, ambiguous, unmatched = {}, 0, 0, 0, 0
    for old_mid, cands in votes.items():
        if not cands:
            unmatched += 1
        elif len(cands) > 1:
            # A split vote is evidence the geometry moved. Refusing is the
            # point; a majority would paper over exactly the case this catches.
            ambiguous += 1
        else:
            new_mid = next(iter(cands))
            by_module[old_mid] = new_mid
            if new_mid == old_mid:
                unchanged += 1
            else:
                rekeyed += 1

    remap = Remap(by_module=by_module, rekeyed=rekeyed, unchanged=unchanged,
                  ambiguous=ambiguous, unmatched=unmatched,
                  tolerance_px=float(tolerance_px))
    logger.info("module_id remap: %s", remap.as_dict())
    if remap.considered and not remap.mapped:
        # 🔴 Loud. An empty mapping and a mapping where nothing moved are
        # opposite findings, and ``by_module == {}`` is what both look like to a
        # caller that only checks truthiness.
        logger.warning(
            "module_id remap mapped NOTHING: %d old module(s) considered, %d "
            "ambiguous, %d unmatched. This is not 'the grid did not move' - it "
            "is 'no correspondence could be established', and every verdict "
            "must be re-adjudicated.",
            remap.considered, remap.ambiguous, remap.unmatched)
    return remap


__all__ = ["DEFAULT_TOLERANCE_PX", "Remap", "build_module_id_remap",
           "polygon_centroid"]
