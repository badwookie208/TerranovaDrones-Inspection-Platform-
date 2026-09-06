"""Re-run-survivable identity for substation detections.

Why this module exists
----------------------
``SubstationDetection.detection_id`` is ``field(default_factory=uuid4)`` — a
fresh id on every run. Solar already paid for this exact mistake: measured on a
60-frame re-run of block 087, **0 of 102** ``detection_id`` values survived
while **101 of 101** ``module_id`` values did, and because ``tnv run`` re-runs
detect immediately before analyse, the screening document rendered "No findings
were confirmed in this review" — false, and false in the direction that reads
as a clean site.

Substation needs the same protection before it can carry human verdicts across
runs, and it cannot borrow solar's answer: there is no module grid here. What
substation has instead is better. **Components are fixed installations.** The
same breaker is at the same coordinates next week and next year, so POSITION is
a natural identity rather than a fragile proxy for one.

Why position is trustworthy here
--------------------------------
``rtk_lost`` is in :data:`thermography.extract.substation.quality.BLOCKING_FLAGS`,
so an extraction without an RTK fix never reaches cv-ml and never produces a
detection. Every detection that exists therefore came from an RTK-grade pose
(centimetres), not a 1–3 m GPS one. That is what makes a half-metre match
tolerance defensible; it would not be on solar, where non-RTK runs are analysed
routinely.

⛔ What this module refuses to do
--------------------------------
:func:`match_by_position` REFUSES an ambiguous match rather than taking the
nearest candidate. ``tnv.yoy.anomaly_matcher`` does take the nearest, and says
so — at its 5 m tolerance, on solar, that is a considered trade. It is the wrong
rule here. A substation verdict names a breaker in a document sent to a utility;
attaching a human's "confirmed" to the wrong phase of the wrong bay is worse
than admitting no match, because the wrong one is actionable and the operator
has no way to see it is wrong.
"""
from __future__ import annotations

from typing import Any, Iterable, NamedTuple, Optional

# Reused rather than reimplemented: a second copy of a geodesic would drift
# from this one silently, and the two would disagree only in the far decimals
# where nobody looks.
from tnv.yoy.anomaly_matcher import _haversine_m as haversine_m

#: Two detections closer than this are treated as candidates for the same
#: physical component. Chosen against the two numbers that bound it: an RTK
#: pose is accurate to ~0.02 m, and distinct energised components in a bay are
#: metres apart (a 138 kV bay's phase spacing is on the order of 1.5–3 m).
#: 0.5 m sits an order of magnitude above the noise and well below the
#: separation, so it is not a tuned constant balanced between two failures.
DEFAULT_MATCH_TOLERANCE_M: float = 0.5

#: When the two nearest candidates are within this factor of each other, the
#: match is called ambiguous even if the nearest is inside the tolerance. A
#: 2:1 margin means "clearly closer", not "closer".
AMBIGUITY_MARGIN: float = 2.0

#: Coordinate rounding used ONLY to build a readable key. 6 decimal places is
#: ~0.11 m at the equator — finer than the match tolerance, so the key never
#: merges components the matcher would keep apart.
_KEY_DECIMALS: int = 6


class MatchOutcome(NamedTuple):
    """Result of a positional match.

    ``index`` is ``None`` whenever no verdict may be carried. ``reason`` always
    explains why, because "no match" and "matched" must never be told apart by
    the absence of a value — that is the shape of every silent-failure bug in
    this repo.
    """

    index: Optional[int]
    reason: str
    distance_m: Optional[float] = None


def asset_key(detection: Any) -> Optional[str]:
    """A stable, human-readable identity for a substation detection.

    ``{bay_id}|{component_class}|{lat}|{lon}`` with coordinates rounded to
    :data:`_KEY_DECIMALS`. Survives a re-run because every part of it is a
    property of the physical asset, not of this execution.

    ⚠️ This is for STORAGE AND DISPLAY, not for joining. Rounding puts a grid
    over the site, and a component sitting on a cell boundary lands either side
    of it between runs — a key comparison would silently fail for exactly the
    detections nearest a boundary. Join with :func:`match_by_position`, which
    has no boundaries.

    Returns ``None`` — never a partial key — when bay, class, or coordinates
    are missing. A key built from half the fields would collide with every
    other half-known detection in the bay.
    """
    bay = getattr(detection, "bay_id", None)
    cls = getattr(detection, "component_class", None)
    lat = getattr(detection, "centroid_lat", None)
    lon = getattr(detection, "centroid_lon", None)
    if not bay or not cls or not _is_num(lat) or not _is_num(lon):
        return None
    return "%s|%s|%.*f|%.*f" % (
        str(bay).strip(), _class_name(cls),
        _KEY_DECIMALS, float(lat), _KEY_DECIMALS, float(lon),
    )


def match_by_position(
    detection: Any,
    candidates: Iterable[Any],
    *,
    tolerance_m: float = DEFAULT_MATCH_TOLERANCE_M,
    require_same_class: bool = True,
) -> MatchOutcome:
    """Find the one candidate that is the same physical component.

    Returns the index of the unique nearest candidate within ``tolerance_m``.

    ⛔ REFUSES in three cases, each returning ``index=None`` with a reason:

    * **No coordinates** on the detection or on every candidate — there is
      nothing to match on, and matching by class alone would attach a verdict
      to whichever breaker happened to be listed first.
    * **Nothing within tolerance** — the honest answer for a genuinely new
      finding, or for a component the previous run did not see.
    * **Ambiguous** — a second candidate lies within :data:`AMBIGUITY_MARGIN`
      of the nearest. Two plausible components mean the run cannot tell which
      one a human looked at, and guessing produces a confidently mislabelled
      finding in a utility's document.

    ``require_same_class`` keeps a "bolted connection" verdict off a CT that
    happens to sit at the same spot after a reclassification. Set it False only
    when deliberately re-joining across a classifier change, and expect to
    review the result.
    """
    lat = getattr(detection, "centroid_lat", None)
    lon = getattr(detection, "centroid_lon", None)
    if not _is_num(lat) or not _is_num(lon):
        return MatchOutcome(None, "detection has no usable coordinates")

    want = _class_name(getattr(detection, "component_class", None))
    scored: list[tuple[float, int]] = []
    for idx, cand in enumerate(candidates):
        c_lat = getattr(cand, "centroid_lat", None)
        c_lon = getattr(cand, "centroid_lon", None)
        if not _is_num(c_lat) or not _is_num(c_lon):
            continue
        if require_same_class and _class_name(
                getattr(cand, "component_class", None)) != want:
            continue
        scored.append((
            haversine_m(float(lat), float(lon), float(c_lat), float(c_lon)),
            idx,
        ))

    if not scored:
        return MatchOutcome(None, "no candidate had usable coordinates")

    scored.sort()
    best_d, best_i = scored[0]
    if best_d > tolerance_m:
        return MatchOutcome(
            None,
            "nearest candidate is %.3f m away, beyond the %.2f m tolerance"
            % (best_d, tolerance_m),
            best_d,
        )

    if len(scored) > 1:
        second_d = scored[1][0]
        # A nearest at 0 m is unambiguous only if the runner-up is outside the
        # tolerance; the ratio test alone would divide by zero and call it a
        # tie. Guard the degenerate case explicitly rather than relying on
        # float behaviour.
        if second_d <= tolerance_m and (
                best_d == 0.0 or second_d < best_d * AMBIGUITY_MARGIN):
            return MatchOutcome(
                None,
                "ambiguous: two candidates within tolerance at %.3f m and "
                "%.3f m, so which component a human reviewed cannot be "
                "determined" % (best_d, second_d),
                best_d,
            )

    return MatchOutcome(best_i, "matched", best_d)


def _is_num(v: Any) -> bool:
    """True for a real number. Bools are excluded: ``True`` is not a latitude."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _class_name(cls: Any) -> str:
    """Component class as a plain string, whether it is an Enum or a str."""
    if cls is None:
        return ""
    return str(getattr(cls, "value", cls)).strip()


__all__ = [
    "AMBIGUITY_MARGIN",
    "DEFAULT_MATCH_TOLERANCE_M",
    "MatchOutcome",
    "asset_key",
    "match_by_position",
]
