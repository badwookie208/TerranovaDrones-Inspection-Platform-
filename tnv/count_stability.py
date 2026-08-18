"""How much does the headline anomaly count depend on the dedup tolerance?

The publishability gate currently blocks every non-RTK run outright, on the grounds that
"the anomaly count is tolerance-dependent". Measured 2026-08-03, that harm is real but
**density-driven, not RTK-driven** — holding the aircraft and the site constant, sparse
runs move ~15–25% across the plausible tolerance band while a dense over-flagging run
moves ~100%. A binary RTK check therefore blocks the wrong thing: it stops a clean
non-RTK flight and would wave through an RTK flight whose count is genuinely unstable.

This module measures the actual quantity. See
``docs/scoping/count-stability-gate-2026-08-03.md``.

⚠️ **THIS REPORTS. IT DOES NOT GATE.**
No threshold is applied here, deliberately. The scope memo requires a threshold be
*derived from measurement across real runs* rather than picked as a round number, and
the numbers only start accumulating once this ships. Wiring a threshold in the same
change that first measures the thing would be choosing the answer before seeing the
data. A later PR gates, once there is a basis.

🔴 **AND A STABLE COUNT IS NOT A GOOD COUNT.**
A detector that finds three things has a perfectly stable count. Any future gate built
on this must be **additive** — paired with the coverage denominator in ``detect_summary``
— or it would reward under-detection, which is precisely the failure the platform spent
July learning to distrust. Nothing here may be read as evidence of detector quality.

Which anomalies
---------------
Measured over :func:`reportable_anomalies` — non-``Reject``, non-monitor — matching
``tnv.production_loss``'s definition of "anomalies found". Until 2026-08-12 it covered
every classified anomaly, which meant it described a number the deliverable never
prints: the monitor tier alone is 74-78% of a run. Records carry a ``population`` field
so the two eras stay distinguishable. See :func:`reportable_anomalies` for the full
derivation and for why the *delivered* set is deliberately not used instead.

Why a band and not a sweep
--------------------------
An earlier pass measured ``max/min`` across an arbitrary 0.5–3.0 m sweep. The endpoints
were arbitrary, so the statistic was too. What is *physical* is the position uncertainty:
non-RTK GPS error is ~1–3 m, and an RTK run's uncertainty is whatever its receiver
reported. Evaluating the count across **that** band answers a question a customer can
act on — "how much does this number move within the accuracy we actually have?" — and
yields a reportable figure like "134-158 findings across a 1-3 m dedup tolerance".

The human-facing phrasing states that RANGE, not a derived ``±``: the count is not
centred on its own uncertainty (see :attr:`CountStability.reportable`), and at block
072's measured spreads a percentage reads like a tolerance on a good number when the
real message is that the count is a function of the tolerance.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import TYPE_CHECKING, Callable, Sequence

from tnv.cluster import MODULE_WIDTH_M

if TYPE_CHECKING:  # pragma: no cover
    from tnv.classify import ClassifiedAnomaly

#: Consumer-GPS horizontal error band, metres. The documented basis for
#: ``NO_RTK_SPATIAL_TOLERANCE_M`` and for the gate's own "~1-3 m GPS-grade" wording.
NO_RTK_ERROR_BAND_M: tuple[float, float] = (1.0, 3.0)

#: Name of the population :func:`assess_count_stability` measures, stamped onto every
#: record it produces. Its ABSENCE from a stored ``count_stability`` block identifies a
#: run measured before 2026-08-12, when the statistic covered every classified anomaly.
#: See :func:`reportable_anomalies` for why the population narrowed.
REPORTABLE_POPULATION = "reportable_non_monitor"


def reportable_anomalies(
    classified: Sequence["ClassifiedAnomaly"],
) -> list["ClassifiedAnomaly"]:
    """The anomalies the deliverable actually counts as "anomalies found".

    Mirrors ``tnv.production_loss.summarize``'s split exactly — ``severity != "Reject"``
    (rejected reflection artifacts are not defects) and ``class_slug !=
    MONITOR_CLASS_SLUG`` (sub-threshold warm cells the standard does not call
    reportable, carried at zero derate so the operator can see them).

    🔴 **Why the statistic is measured over this and not over everything (D-CS2,
    decided 2026-08-12).** The gate this feeds exists to stop *a customer-facing count*
    being quoted as precise. On block 087 the monitor tier was **74% of detections**
    (matching ``detect_summary``'s ``sub_floor_single_cell`` exactly on all three
    sorties), and on block 072 ``production_loss`` records 289 of 370 — **78%**. A
    threshold cut over the full population would therefore be cut against a number the
    deliverable never prints: measured 2026-08-12, block 087 swings 110-112% over
    everything but 58-64% over this population.

    ⚠️ Deliberately NOT narrowed further to the *delivered* set (findings from a
    ``-prod`` component). That set is degenerate while ``hotspot_unet`` is
    ``-candidate`` — block 087 seg 1 delivers **3 findings at a 0.000 band fraction**,
    perfectly stable and meaningless. Gating on it would reward a run for finding
    almost nothing, which is precisely the trap the scope memo names. Keeping withheld
    findings in makes the figure describe what the run *will* deliver once the head is
    promoted.

    The filter lives here, beside :data:`REPORTABLE_POPULATION`, so the label and the
    rule it names cannot drift apart.
    """
    from tnv.classify import MONITOR_CLASS_SLUG

    return [a for a in classified
            if a.severity != "Reject" and a.class_slug != MONITOR_CLASS_SLUG]


@dataclass(frozen=True)
class CountStability:
    """How far the clustered count moves across the run's position uncertainty.

    ``count_tight`` uses the low end of the band (less merging ⇒ MORE clusters) and
    ``count_loose`` the high end (more merging ⇒ FEWER).

    ⚠️ ``band_fraction`` is the FULL-WIDTH spread — ``|tight - loose| / midpoint``,
    where midpoint is ``(tight + loose) / 2``. It is **not** a ``±``: half of it is.
    And its denominator is that midpoint, NOT ``count_at_tolerance`` — the two differ
    whenever the count is convex in tolerance, which it usually is. Block 072 seg 1
    measured 2257 / 1184 / 653, so the midpoint is 1455 while the count actually in use
    is 1184; attaching this fraction to 1184 would quote a percentage of a number it
    was not computed against.

    The definition is deliberately left alone rather than "fixed" to a half-width:
    ``band_fraction`` is already persisted in shipped ``summary.json`` files, and
    silently changing what a stored number means makes old and new runs incomparable
    with nothing to mark the change. Use :attr:`reportable` for anything a human reads.

    ``population`` names which anomalies were measured (see
    :data:`REPORTABLE_POPULATION`). It is stamped explicitly rather than left implicit
    because the population CHANGED on 2026-08-12: records written before then covered
    every classified anomaly, and the two are not comparable. An absent ``population``
    key in a stored ``summary.json`` is exactly that older record — which is the same
    discipline ``band_fraction`` is held to above, applied to the other axis.
    """
    tolerance_m: float
    band_low_m: float
    band_high_m: float
    count_tight: int
    count_at_tolerance: int
    count_loose: int
    band_fraction: float
    basis: str
    population: str = REPORTABLE_POPULATION

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def reportable(self) -> str:
        """A phrasing that states the uncertainty instead of hiding it.

        States the measured RANGE rather than a derived ``±``. Two reasons:

        * A ``±`` implies the count sits at the centre of its own uncertainty, and it
          does not — 1184 is not the midpoint of 653-2257. Quoting "1184 ±55%" invites
          the reader to reconstruct 530-1838, which is not what was measured.
        * At these spreads the percentage is the wrong unit anyway. "±55%" reads like a
          tolerance on a good number; "653-2257" makes it obvious the count is a
          function of the dedup tolerance rather than a property of the site.

        A stable run degrades to the honest short form ("155 findings") rather than
        printing "155-155".
        """
        used = f"{self.count_at_tolerance} findings"
        if self.count_tight == self.count_loose:
            return used
        return (f"{self.count_loose}-{self.count_tight} findings across a "
                f"{self.band_low_m:g}-{self.band_high_m:g} m dedup tolerance "
                f"({self.count_at_tolerance} at the {self.tolerance_m:g} m "
                f"tolerance used)")


def derive_tolerance_band_m(
    tolerance_m: float, tolerance_basis: dict | None,
) -> tuple[float, float, str]:
    """Position-uncertainty band to evaluate the count across.

    Mirrors :func:`tnv.cluster.derive_spatial_tolerance_m`'s discipline: it never
    invents an accuracy it was not given.

    * **RTK with a measured accuracy** — band is the tolerance ± that accuracy, floored
      at :data:`tnv.cluster.MODULE_WIDTH_M` so the low end can never fall below "two
      detections on the same module still merge".
    * **anything else** — the documented consumer-GPS band, because that is the honest
      uncertainty for a run with no RTK fix.
    """
    basis = (tolerance_basis or {})
    accuracy = basis.get("aggregate_horizontal_accuracy_m")
    status = str(basis.get("rtk_status", "unknown"))

    if status == "rtk" and isinstance(accuracy, (int, float)) and accuracy > 0:
        # The floor is the SITE's module width when the basis carries one
        # (derive_spatial_tolerance_m puts it there), else the platform default.
        # Read from the basis rather than re-reading site.toml so the band and
        # the tolerance it brackets can never be floored at different widths.
        floor = basis.get("module_width_m")
        if not isinstance(floor, (int, float)) or isinstance(floor, bool) or floor <= 0:
            floor = MODULE_WIDTH_M
        lo = max(float(floor), float(tolerance_m) - float(accuracy))
        hi = float(tolerance_m) + float(accuracy)
        return lo, hi, "rtk_accuracy_band"
    return NO_RTK_ERROR_BAND_M[0], NO_RTK_ERROR_BAND_M[1], "consumer_gps_band"


def assess_count_stability(
    classified: Sequence["ClassifiedAnomaly"],
    *,
    tolerance_m: float,
    tolerance_basis: dict | None = None,
    cluster_fn: Callable | None = None,
) -> CountStability | None:
    """Measure the count at the tolerance and at both ends of the uncertainty band.

    Measured over :func:`reportable_anomalies` — the population the deliverable counts
    as "anomalies found" — NOT over every classified anomaly. See that function for the
    derivation (D-CS2, 2026-08-12); the short version is that the monitor tier is
    74-78% of a run and never reaches the customer-facing count this gate protects.

    Returns ``None`` when there is nothing to measure — an absent figure rather than a
    fabricated "0% variation", which would read as *stable* and is the opposite of what
    an empty run should convey. 🔑 That now includes a run whose anomalies are **all**
    monitor-tier: it has no reportable count, so it has no reportable stability, and
    saying "0% variation" about it would be the same fabrication in a new place.

    ``cluster_fn`` is an injection seam for tests; production passes
    :func:`tnv.cluster.cluster_anomalies`.
    """
    classified = reportable_anomalies(classified)
    if not classified:
        return None
    if cluster_fn is None:  # pragma: no cover - trivial default
        from tnv.cluster import cluster_anomalies as cluster_fn  # type: ignore

    lo_m, hi_m, band_basis = derive_tolerance_band_m(tolerance_m, tolerance_basis)

    def n_at(t: float) -> int:
        # A fresh list each call: cluster_anomalies stamps cluster_id in place, and
        # letting one pass's stamps leak into the next would silently correlate the
        # measurements this whole statistic depends on being independent.
        return len(cluster_fn(list(classified), spatial_tolerance_m=t))

    tight, mid, loose = n_at(lo_m), n_at(float(tolerance_m)), n_at(hi_m)
    midpoint = (tight + loose) / 2.0
    fraction = (abs(tight - loose) / midpoint) if midpoint > 0 else 0.0

    return CountStability(
        tolerance_m=float(tolerance_m),
        band_low_m=lo_m,
        band_high_m=hi_m,
        count_tight=tight,
        count_at_tolerance=mid,
        count_loose=loose,
        band_fraction=fraction,
        basis=band_basis,
    )
