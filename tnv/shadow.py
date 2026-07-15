"""Shadow-mode detection comparison — in-house detector vs DJI Terra.

.. warning::

   **The oracle this harness compares against does not exist.** DJI Terra has no
   PV thermal inspection capability in any version, so it never produces the
   defect set the ``terra`` side of :func:`compare_detections` expects. Every
   ``*_vs_terra`` metric below is therefore unreachable on real data; the harness
   was only ever dress-rehearsed against *synthetic* Terra input, which is
   precisely why nothing caught this. See
   ``docs/scoping/terra-premise-correction-2026-07-15.md``.

   The in-house detector is not a candidate replacement for Terra — **it is the
   only detector we have.** Validating its detection quality without an oracle is
   an open problem, not a solved one. Do not run this harness expecting a
   meaningful number, and do not gate a ``prod`` promotion on its output.

   Kept in place pending a decision on whether to re-point it at a real
   third-party detector or delete it. The comparison core itself is sound and
   detector-agnostic — only the assumed reference is wrong.

Phase 0 of the train-detectors arc (``docs/scoping/train-detectors-arc-2026-07-13.md``).
This is the *comparison core*: a pure function that takes two sets of raw
anomalies on the **same flight** — the in-house detector's output and DJI
Terra's — and produces a comparison record measuring how close the (non-``prod``)
in-house detector is to the current production oracle.

Nothing here reaches a customer. The publishability gate (``tnv/detect.py`` +
``tnv/analyze.py``) already keeps non-``prod`` detections out of deliverables;
this module is the *measurement* half of the same Phase 0 work — it tells us
whether the candidate detector is getting closer to Terra so we know when it is
worth promoting.

Design notes
------------
* **Common shape.** Both inputs are :class:`tnv.classify.RawAnomaly`
  (``id``/``lat``/``lon``/``delta_t_c`` + optional module ids). The in-house side
  arrives via :meth:`SolarDetection.to_raw_anomaly` (ΔT always a finite float);
  the Terra side via the ingestion parser, where ``delta_t_c`` may be ``None``
  for non-thermal defects. Comparing on this locked shape keeps the harness
  detector-agnostic.
* **Terra is the reference, not truth.** D2 in the scoping memo picks Terra as
  the *practical* oracle for volume/shadow while a hand-labeled gold set gives the
  honest metric that gates ``prod``. So the numbers here are framed as
  **agreement** with Terra (``*_vs_terra``), never as accuracy. An unmatched
  in-house detection is a *disagreement*, which could be an in-house false
  positive **or** a real defect Terra missed — the harness cannot tell, and does
  not pretend to.
* **Spatial matching.** One-to-one greedy nearest within ``tolerance_m``, reusing
  the same :func:`_haversine_m` primitive the year-over-year matcher and the
  clusterer use. Greedy-by-ascending-distance is the standard detection-matching
  approximation and is deterministic given a stable input order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from tnv.yoy.anomaly_matcher import _haversine_m

if TYPE_CHECKING:
    from tnv.classify import RawAnomaly

#: Default spatial tolerance in metres for calling two detections "the same
#: physical anomaly". Wider than the 2 m intra-run dedup tolerance because this
#: matches *across two independent detectors* (Terra vs in-house), whose centroid
#: georeferencing can disagree by a few metres even on the same module. 5 m
#: matches the year-over-year matcher's band.
DEFAULT_TOLERANCE_M: float = 5.0


@dataclass(frozen=True)
class MatchedPair:
    """One in-house detection matched to one Terra anomaly (same physical spot)."""

    in_house_id: str
    terra_id: str
    distance_m: float
    #: Signed ΔT (°C) each detector reported. The Terra side may be ``None``:
    #: Terra exports non-thermal defects (string outage, soiling) with no ΔT, and
    #: the harness compares against ALL Terra defects. The in-house side is always
    #: a finite float (``SolarDetection`` validates it).
    delta_t_in_house: Optional[float]
    delta_t_terra: Optional[float]

    @property
    def delta_t_comparable(self) -> bool:
        """True only when both detectors reported a ΔT for this matched anomaly."""
        return self.delta_t_in_house is not None and self.delta_t_terra is not None

    @property
    def delta_t_abs_error(self) -> Optional[float]:
        """Absolute disagreement in reported ΔT (°C), or ``None`` when either
        detector gave no ΔT for this anomaly — so a missing Terra ΔT can never
        pollute the ΔT aggregates. Severity keys off ΔT, so a matched *location*
        with a large ΔT gap is still a meaningful divergence."""
        if self.delta_t_in_house is None or self.delta_t_terra is None:
            return None
        return abs(self.delta_t_in_house - self.delta_t_terra)

    def to_dict(self) -> dict:
        err = self.delta_t_abs_error
        return {
            "in_house_id": self.in_house_id,
            "terra_id": self.terra_id,
            "distance_m": round(self.distance_m, 3),
            "delta_t_in_house": self.delta_t_in_house,
            "delta_t_terra": self.delta_t_terra,
            "delta_t_abs_error": None if err is None else round(err, 3),
        }


@dataclass(frozen=True)
class ShadowComparison:
    """Result of comparing an in-house detection set against Terra's.

    Counts are always exact. The ``*_vs_terra`` rates are ``None`` when their
    denominator is zero (undefined, not zero) so a caller never mistakes "nothing
    to measure" for "perfectly wrong".
    """

    tolerance_m: float
    n_in_house: int
    n_terra: int
    matched: list[MatchedPair] = field(default_factory=list)
    #: IDs the in-house detector flagged that Terra did not corroborate.
    only_in_house: list[str] = field(default_factory=list)
    #: IDs Terra flagged that the in-house detector did not find.
    only_terra: list[str] = field(default_factory=list)

    @property
    def n_matched(self) -> int:
        return len(self.matched)

    @property
    def precision_vs_terra(self) -> Optional[float]:
        """Fraction of in-house detections Terra corroborates. ``None`` if the
        in-house set is empty."""
        if self.n_in_house == 0:
            return None
        return self.n_matched / self.n_in_house

    @property
    def recall_vs_terra(self) -> Optional[float]:
        """Fraction of Terra's anomalies the in-house detector found. ``None`` if
        Terra's set is empty."""
        if self.n_terra == 0:
            return None
        return self.n_matched / self.n_terra

    @property
    def f1_vs_terra(self) -> Optional[float]:
        """Harmonic mean of the two rates. ``None`` if either is undefined or both
        are zero."""
        p, r = self.precision_vs_terra, self.recall_vs_terra
        if p is None or r is None or (p + r) == 0:
            return None
        return 2 * p * r / (p + r)

    @property
    def n_delta_comparable(self) -> int:
        """Matched pairs where BOTH detectors reported a ΔT — the population the
        ΔT aggregates below are computed over (a matched non-thermal Terra defect
        with no ΔT is excluded)."""
        return sum(1 for m in self.matched if m.delta_t_comparable)

    @property
    def delta_t_mae(self) -> Optional[float]:
        """Mean absolute ΔT disagreement over ΔT-comparable matched pairs.
        ``None`` if no matched pair has a ΔT on both sides."""
        errs = [m.delta_t_abs_error for m in self.matched if m.delta_t_comparable]
        if not errs:
            return None
        return sum(errs) / len(errs)

    @property
    def delta_t_bias(self) -> Optional[float]:
        """Mean *signed* (in-house − Terra) ΔT over ΔT-comparable matched pairs —
        a systematic offset if consistently non-zero. ``None`` if no matched pair
        has a ΔT on both sides."""
        pairs = [m for m in self.matched if m.delta_t_comparable]
        if not pairs:
            return None
        return sum(m.delta_t_in_house - m.delta_t_terra for m in pairs) / len(pairs)

    def to_dict(self) -> dict:
        """JSON-serialisable snapshot for the comparison store. Rates are rounded
        for readability but ``None`` passes through as ``null``."""

        def _r(x: Optional[float]) -> Optional[float]:
            return None if x is None else round(x, 4)

        return {
            "tolerance_m": self.tolerance_m,
            "counts": {
                "in_house": self.n_in_house,
                "terra": self.n_terra,
                "matched": self.n_matched,
                "delta_comparable": self.n_delta_comparable,
                "only_in_house": len(self.only_in_house),
                "only_terra": len(self.only_terra),
            },
            "agreement_vs_terra": {
                "precision": _r(self.precision_vs_terra),
                "recall": _r(self.recall_vs_terra),
                "f1": _r(self.f1_vs_terra),
                "delta_t_mae": _r(self.delta_t_mae),
                "delta_t_bias": _r(self.delta_t_bias),
            },
            "matched": [m.to_dict() for m in self.matched],
            "only_in_house": list(self.only_in_house),
            "only_terra": list(self.only_terra),
        }


def compare_detections(
    in_house: list["RawAnomaly"],
    terra: list["RawAnomaly"],
    *,
    tolerance_m: float = DEFAULT_TOLERANCE_M,
) -> ShadowComparison:
    """Compare an in-house detection set against Terra's on the same flight.

    Both lists are :class:`~tnv.classify.RawAnomaly` (see module docstring).
    Matching is one-to-one greedy nearest: every cross-set pair within
    ``tolerance_m`` is considered, shortest distances claimed first, and no
    detection is matched twice. The result carries exact counts plus the
    ``*_vs_terra`` agreement rates.

    ΔT (``delta_t_c``) may be ``None`` on the Terra side — Terra exports
    non-thermal defects (string outage, soiling) without a ΔT, and the harness
    compares against all of them. Matching is purely spatial, so those defects
    still match / count as ``only_terra`` normally; they are excluded only from
    the ΔT aggregates (``delta_t_mae`` / ``delta_t_bias``), which never see a
    fabricated ΔT.

    :param in_house: the in-house detector's raw anomalies for the flight.
    :param terra: DJI Terra's raw anomalies for the *same* flight.
    :param tolerance_m: max centroid separation to call two detections the same
        physical anomaly. Must be > 0.
    :raises ValueError: if ``tolerance_m`` is not positive.
    """
    if tolerance_m <= 0:
        raise ValueError(f"tolerance_m must be positive, got {tolerance_m}")

    # Candidate cross-set pairs within tolerance, cheapest distance first. O(N·M)
    # is fine: a flight is hundreds of anomalies, not millions.
    candidates: list[tuple[float, int, int]] = []
    for i, ih in enumerate(in_house):
        for j, tr in enumerate(terra):
            d = _haversine_m(ih.lat, ih.lon, tr.lat, tr.lon)
            if d <= tolerance_m:
                candidates.append((d, i, j))
    # Sort by distance, then by (i, j) so ties resolve deterministically
    # regardless of the platform's sort stability guarantees.
    candidates.sort(key=lambda c: (c[0], c[1], c[2]))

    ih_used: set[int] = set()
    tr_used: set[int] = set()
    matched: list[MatchedPair] = []
    for d, i, j in candidates:
        if i in ih_used or j in tr_used:
            continue
        ih_used.add(i)
        tr_used.add(j)
        ih, tr = in_house[i], terra[j]
        matched.append(
            MatchedPair(
                in_house_id=ih.id,
                terra_id=tr.id,
                distance_m=d,
                delta_t_in_house=ih.delta_t_c,
                delta_t_terra=tr.delta_t_c,
            )
        )

    only_in_house = [ih.id for i, ih in enumerate(in_house) if i not in ih_used]
    only_terra = [tr.id for j, tr in enumerate(terra) if j not in tr_used]

    return ShadowComparison(
        tolerance_m=tolerance_m,
        n_in_house=len(in_house),
        n_terra=len(terra),
        matched=matched,
        only_in_house=only_in_house,
        only_terra=only_terra,
    )
