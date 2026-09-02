"""Assign a detection to a named electrical circuit, from the as-built drawings.

A thermal detector sees hot glass. It cannot see wiring, so `uniform_anomaly`
deliberately refuses to claim string topology (`pattern_hint` returns
``full_module``, never ``sub_string``). That refusal is correct and stays.

This module supplies the topology from the one source that actually knows it:
the customer's as-built DC schedule. With it, a finding stops being "51 modules
near 32.1133, -102.5561" and becomes "12A072_LBD06 -- 21 strings, 588 modules,
landing 17, trench T2", which is a work order.

\U0001f534 WHY THIS MATTERS MORE THAN IT LOOKS. `UniformAnomaly.n_distinct_modules`
is capped at the modules resolvable in ONE frame (~21 x 17 m footprint, ~50-60
modules) and is documented as a deliberate lower bound. On block 072 the two
electrically-confirmed dead circuits flag 54 of 54 and 58 of 61 modules in their
best frames -- the count is reporting "the frame was full", not the size of the
fault. No clustering change lifts that. A circuit lookup does: LBD06 -> 588.

⚠️ THE ZONES ARE NOT A GUESS, AND NOT A MEASUREMENT EITHER. They come from the
as-built DC schedule (strings, modules, trackers, landing, trench) joined to
module geometry read out of a GEOREFERENCED source. For Permian that source is
the 2021 Heliolytics IR map book, whose pages carry a real PDF ``/Measure``
dict with ``/Subtype /GEO`` and lat/lon corners. The join was validated by
reconstructing every LBD's module count from the module lattice and checking it
against the schedule: 15 of 15 exact for block 12A072, including the two
awkward ones (LBD08's three 2-string tables -> 588, LBD15's five -> 532). A
mis-chunked lattice fails that check loudly, which is why it is the gate.

⛔ ZONE DATA LIVES UNDER ``sites/``, NOT IN THE REPO. It is derived from customer
drawings (ADR-0032). This module is the code; the geometry is customer data.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_M_PER_DEG_LAT = 111_320.0

#: Systematic offset between drone-GNSS positions and the as-built frame, in
#: metres, measured on block 072 against the two electrically confirmed
#: circuits: +13.2 m and +10.9 m EAST, -0.3 m and -1.1 m north.
#:
#: \U0001f534 IT IS NOT CORRECTED HERE, DELIBERATELY. It is measured from n=2 on
#: one block; applying it as a correction would bake a two-point fit into every
#: future assignment. It is used only to size the AMBIGUITY BAND below, which is
#: the honest use of a bias you know exists but cannot yet model.
KNOWN_EAST_BIAS_M: float = 12.0

#: A detection closer than this to a zone boundary cannot be assigned, because
#: the frame bias (~12 m) plus non-RTK GPS scatter (1-3 m) is of that order
#: against a zone only 33-39 m wide. Returning the nearest zone anyway would be
#: a confident wrong answer on exactly the detections most likely to be wrong.
AMBIGUITY_BAND_M: float = KNOWN_EAST_BIAS_M + 3.0


@dataclass(frozen=True)
class LbdZone:
    """One Load Break Disconnect circuit, as the as-built defines it."""
    name: str
    strings: int
    modules: int
    trackers: int
    landing: int
    trench: str
    lat_c: float
    lon_c: float
    lat_south: float
    lat_north: float
    lon_west: float
    lon_east: float

    def distance_m(self, lat: float, lon: float) -> float:
        dn = (lat - self.lat_c) * _M_PER_DEG_LAT
        de = ((lon - self.lon_c) * _M_PER_DEG_LAT
              * math.cos(math.radians(self.lat_c)))
        return math.hypot(dn, de)

    def margin_m(self, lat: float, lon: float) -> float:
        """Distance INSIDE the zone's nearest boundary. Negative = outside."""
        k = _M_PER_DEG_LAT * math.cos(math.radians(self.lat_c))
        return min((lat - self.lat_south) * _M_PER_DEG_LAT,
                   (self.lat_north - lat) * _M_PER_DEG_LAT,
                   (lon - self.lon_west) * k,
                   (self.lon_east - lon) * k)


@dataclass(frozen=True)
class Assignment:
    """What the lookup concluded, INCLUDING when it concluded nothing."""
    zone: Optional[LbdZone]
    #: ``"inside"`` | ``"nearest"`` | ``"ambiguous"`` | ``"outside"`` | ``"no_data"``
    basis: str
    margin_m: Optional[float] = None
    reason: str = ""

    @property
    def confident(self) -> bool:
        """⚠️ Only ``inside`` with margin beyond the ambiguity band is
        confident. Everything else is reported so a caller can decide, and a
        caller that ignores `basis` gets the same silent wrongness this module
        exists to prevent."""
        return self.basis == "inside"


def load_zones(site_dir: "str | Path") -> "list[LbdZone]":
    """Zones for a site, or [] when the site has no as-built topology.

    ⚠️ Empty means UNKNOWN, never "no circuits". Callers must not read a missing
    file as an absence of hardware -- most sites simply have no drawings yet.
    """
    p = Path(site_dir) / "lbd_zones.json"
    if not p.is_file():
        return []
    raw = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        # A document with provenance keys (`_source`, `_validation`, ...) around
        # a `zones` list, or a bare mapping of name -> zone. Never `.values()`
        # blindly: on the documented form that yields the provenance STRINGS
        # and fails deep inside the constructor rather than here.
        rows = raw.get("zones")
        if rows is None:
            rows = [v for k, v in raw.items() if not k.startswith("_")]
    else:
        rows = raw
    out = []
    for r in rows:
        out.append(LbdZone(
            name=r["name"], strings=int(r["strings"]),
            modules=int(r["modules"]), trackers=int(r["trackers"]),
            landing=int(r["landing"]), trench=str(r["trench"]),
            lat_c=float(r["lat_c"]), lon_c=float(r["lon_c"]),
            lat_south=float(r["lat_south"]), lat_north=float(r["lat_north"]),
            lon_west=float(r["lon_west"]), lon_east=float(r["lon_east"])))
    return out


def assign(lat: float, lon: float, zones: "list[LbdZone]") -> Assignment:
    """Which circuit is this position on? Refuses rather than guesses."""
    if not zones:
        return Assignment(None, "no_data",
                          reason="no as-built topology for this site")
    inside = [z for z in zones if z.margin_m(lat, lon) >= 0]
    if inside:
        z = max(inside, key=lambda z: z.margin_m(lat, lon))
        m = z.margin_m(lat, lon)
        if m >= AMBIGUITY_BAND_M:
            return Assignment(z, "inside", m)
        return Assignment(
            z, "ambiguous", m,
            reason=(f"{m:.1f} m from a boundary, inside the {AMBIGUITY_BAND_M:.0f} m "
                    f"band set by the ~{KNOWN_EAST_BIAS_M:.0f} m frame bias plus "
                    "non-RTK scatter; the neighbouring circuit is not excluded"))
    # ⚠️ BY BOUNDARY DISTANCE, NOT CENTROID DISTANCE. A zone is ~100 m
    # long, so a point 8 m outside its edge is ~1100 m from its centre -- ranking
    # by centroid would call that "off-plan" and drop a detection sitting right
    # on the fence. Caught by `test_just_outside_reports_nearest_but_not_
    # confident`, which is the case that matters: a fault at a circuit boundary
    # is exactly where assignment is both hardest and most consequential.
    near = max(zones, key=lambda z: z.margin_m(lat, lon))
    gap = -near.margin_m(lat, lon)
    if gap <= AMBIGUITY_BAND_M * 2:
        return Assignment(near, "nearest", near.margin_m(lat, lon),
                          reason=(f"outside every zone; nearest boundary is "
                                  f"{gap:.1f} m away"))
    return Assignment(None, "outside", near.margin_m(lat, lon),
                      reason=f"{gap:.1f} m outside the nearest circuit -- off-plan")


def circuit_module_ceiling(lat: float, lon: float,
                           zones: "list[LbdZone]") -> "tuple[Optional[int], str]":
    """The most modules a fault at this position can possibly affect.

    Returns ``(ceiling, basis)``; ``(None, ...)`` when no circuit is in reach.

    🔴 THIS IS A CEILING, NOT A COUNT. A detection ON a circuit does not
    mean the whole circuit is out. What the as-built establishes is that the
    fault CANNOT exceed the circuit it sits on -- 588 modules for
    12A072_LBD06 -- because there is no more hardware on that circuit to lose.

    That bound is worth having because the geometric one is not bounded by
    anything physical. Measured on block 072, `affected_module_count_max` from
    the bounding-box area gives 212 / 1620 / 1081 / 181 for four findings on
    the SAME two circuits. Two of those exceed the circuit's entire module
    count. An area estimate can say anything; a circuit cannot hold more
    modules than it has.

    ⚠️ WHEN THE ASSIGNMENT IS NOT CONFIDENT the ceiling is taken as the
    MAXIMUM over every zone still in contention, not the nearest one. A ceiling
    must err HIGH: picking the nearest zone when a neighbour is not excluded
    could understate, and understating a bound is how a bound stops being one.
    """
    if not zones:
        return None, "no_data"
    a = assign(lat, lon, zones)
    if a.zone is None:
        return None, a.basis
    if a.basis == "inside":
        return a.zone.modules, "inside"
    # Not confident: every zone whose boundary is within the ambiguity band is
    # still a candidate, and the ceiling is the largest of them.
    band = AMBIGUITY_BAND_M
    contenders = [z for z in zones if z.margin_m(lat, lon) >= -band]
    if not contenders:
        contenders = [a.zone]
    return max(z.modules for z in contenders), a.basis


#: Measured tracker (row) pitch inside a block-072 zone: 33.1-38.5 m of zone
#: width over 7-8 trackers. Recorded because it is what RULES OUT a finer
#: address, not because anything uses it.
TRACKER_PITCH_M: float = 4.77


@dataclass(frozen=True)
class AssetAddress:
    """Where a finding is, in the array's own terms rather than the earth's.

    🔑 THE DELIVERABLE DOES NOT NEED A COORDINATE. Measured from the market
    leader's own report for this site (`competitor-deliverable-benchmark-
    2026-08-12.md`): it carries NO GPS at all. Location is electrical --
    inverter, combiner, row, module offset -- and "a crew navigates by asset
    address". The customer's 2021 Heliolytics book says the same thing in its
    legend: "Every 5th row has an orange module border", a row-counting aid on
    a deliverable with no coordinates in it.

    Competitors do not have better absolute positions than we do. They never
    leave the array's frame, so GPS error is irrelevant to their address. We
    projected to lat/lon and inherited an error the address form never carries.

    ⛔ RESOLUTION STOPS AT THE CIRCUIT, AND THAT IS NOT A PLACEHOLDER. Going
    finer would need the tracker index, and the ~12 m frame bias
    (`KNOWN_EAST_BIAS_M`) is 2.5x the 4.77 m tracker pitch -- an address of
    "tracker 3" would be systematically wrong by two or three rows while
    reading as precise. A crew sent to the wrong row with a confident number is
    worse off than one sent to the right box. Row-level addressing needs the
    index derived in the IMAGE frame, where the bias does not exist; the
    per-frame `module_key` (r{row}m{index}) is the seed for that and the
    frame-to-frame matching arc is the link. Not built here.
    """
    block: str
    circuit: str
    strings: int
    modules: int
    landing: int
    trench: str
    #: ``"circuit"`` when a zone was assigned confidently, ``"circuit?"`` when
    #: the neighbouring zone is not excluded. Never finer.
    resolution: str
    note: str = ""

    def format(self) -> str:
        """The line that goes on a punch list."""
        q = "" if self.resolution == "circuit" else " (or an adjacent circuit)"
        return (f"{self.block} / {self.circuit}{q} - {self.strings} strings, "
                f"{self.modules} modules, landing {self.landing}, "
                f"trench {self.trench}")


def asset_address(lat: float, lon: float, zones: "list[LbdZone]",
                  block: str = "") -> "Optional[AssetAddress]":
    """A locatable address for a finding, or ``None`` when one cannot be given.

    ⚠️ ``None`` means NO ADDRESS, never "unaddressed hardware". A site
    with no as-built topology gets None for every finding, and a caller that
    renders that as an empty field is telling the truth; one that renders it as
    "unknown circuit" is inventing a circuit.
    """
    if not zones:
        return None
    a = assign(lat, lon, zones)
    if a.zone is None:
        return None
    name = a.zone.name
    blk = block or (name.split("_")[0] if "_" in name else "")
    circuit = name.split("_")[-1]
    return AssetAddress(
        block=blk, circuit=circuit, strings=a.zone.strings,
        modules=a.zone.modules, landing=a.zone.landing, trench=a.zone.trench,
        resolution="circuit" if a.basis == "inside" else "circuit?",
        note=a.reason)
