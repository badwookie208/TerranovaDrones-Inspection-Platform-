"""Dataclasses for YoY trend computation.

PR β of the YoY trend arc. All dataclasses are frozen + JSON-
serializable via :meth:`asdict` so the report-renderer in PR δ can
inject them directly into Jinja2 templates.

The schema is forward-compatible with a future ``tnv.fleet_baseline``
module per the arc memo's Q6 deferral — fleet baseline computes
cross-site stats at one point in time; YoY computes per-site stats
across time; both can carry the same per-class +/- counts via the
:class:`ClassMixShift` shape.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal


SeverityDirection = Literal["worsening", "improving", "same"]
DeltaDirection = Literal["up", "down", "flat", "unknown"]
ClassMixDirection = Literal["growing", "shrinking", "flat"]
MatchMethod = Literal["address", "spatial"]


@dataclass(frozen=True)
class DeltaMetric:
    """A current/prior pair with derived delta + direction.

    Used for the three headline metrics on the YoY panel (count,
    affected kW, annual loss recoverable). Rendered as a three-row
    mini-table in the report.

    ``pct_delta`` is ``None`` when ``prior == 0`` — the math is
    undefined; the renderer shows "—" instead of "+inf%".

    🔴 AN UNKNOWN SIDE IS NOT A ZERO SIDE. ``p1_recoverable_annual_usd``
    landed after some inspections were already analysed, so a prior run's
    ``summary.json`` may not carry it at all. Coercing that to ``0.0`` made
    block 087's panel report **"Annual loss recoverable $877, +$877 (vs 0)"**
    against a prior inspection whose figure was never computed — the prior
    column stating $0 as fact, and the delta claiming the whole of the current
    figure as deterioration.

    So ``current``/``prior``/``delta`` are nullable and ``direction`` gains
    ``"unknown"``. A metric with an unknown side has NO delta and NO direction:
    there is nothing to compare, and any arrow drawn here would be invented.
    Templates must render "—" for every derived cell when
    ``direction == "unknown"``.
    """

    current: float | None
    prior: float | None
    delta: float | None
    pct_delta: float | None
    direction: DeltaDirection

    @classmethod
    def from_pair(
        cls, current: "float | None", prior: "float | None"
    ) -> "DeltaMetric":
        if current is None or prior is None:
            # ⛔ Deliberately no delta and no direction. Returning 0/"flat"
            # here is what the caller used to do by coercing upstream, and it
            # is indistinguishable from a real no-change result.
            return cls(
                current=None if current is None else float(current),
                prior=None if prior is None else float(prior),
                delta=None,
                pct_delta=None,
                direction="unknown",
            )
        delta = float(current) - float(prior)
        if prior == 0:
            pct_delta: float | None = None
        else:
            pct_delta = (delta / float(prior)) * 100.0
        if delta > 0:
            direction: DeltaDirection = "up"
        elif delta < 0:
            direction = "down"
        else:
            direction = "flat"
        return cls(
            current=float(current),
            prior=float(prior),
            delta=delta,
            pct_delta=pct_delta,
            direction=direction,
        )


@dataclass(frozen=True)
class ClassMixShift:
    """Per-class anomaly-count delta record.

    The YoY panel surfaces the top N growing + top N shrinking
    classes — both are signal: a growing class points to a new
    failure mode emerging; a shrinking class rewards O&M follow-
    through on a class the operator targeted for remediation.
    """

    class_slug: str
    class_name: str
    current_count: int
    prior_count: int
    delta: int
    direction: ClassMixDirection


@dataclass(frozen=True)
class RepeatAnomaly:
    """An anomaly that appeared at the same physical position in
    both the current and prior inspections.

    The ``severity_direction`` field is the load-bearing signal —
    asset managers care MOST about anomalies whose severity is
    worsening across inspections (the actively-degrading-defect
    signal). The PR δ panel + the PR γ ``anomalies.json``
    ``prior_run_match`` field both surface this.

    ``match_method`` records how the matcher made the link —
    ``"address"`` for exact-address match (the primary case);
    ``"spatial"`` for the within-tolerance lat/lon fallback used
    when string-recabling has changed the address. PR δ surfaces
    the method as a subscript so a reviewer can see "this match is
    by-position not by-address" at a glance.
    """

    address: str
    current_anomaly_id: str
    prior_anomaly_id: str
    current_severity: str
    prior_severity: str
    severity_direction: SeverityDirection
    class_slug: str
    match_method: MatchMethod


@dataclass(frozen=True)
class NewAnomaly:
    """An anomaly in the current inspection that has no match in the
    prior — either a brand-new defect or a previously-missed one.

    The renderer surfaces these alongside the total count delta so
    the asset manager can see "you have N new anomalies, here they
    are."
    """

    address: str
    anomaly_id: str
    class_slug: str
    severity: str


@dataclass(frozen=True)
class ResolvedAnomaly:
    """An anomaly in the prior inspection that has no match in the
    current — either repaired by O&M or no longer detectable.

    Surfacing resolved anomalies is the positive signal that rewards
    O&M follow-through — a deliberate counterweight to the worsening-
    repeats callout. The asset manager sees "you fixed Y, your team
    is working."
    """

    address: str
    prior_anomaly_id: str
    class_slug: str
    severity: str


@dataclass(frozen=True)
class SparklinePoint:
    """One data point on the multi-run sparkline.

    Rendered as inline SVG by PR δ when 3+ runs exist for the
    location. Two-run case skips the sparkline (single delta is
    sufficient signal); one-run case skips the whole panel.
    """

    flight_date: date | None
    short_id: str
    p1_recoverable_annual_usd: float


@dataclass(frozen=True)
class YoYReport:
    """Top-level YoY computation result for one inspection.

    Returned by :func:`tnv.yoy.compute_yoy`; consumed by the report
    renderer (PR δ) + the customer-portal mirror.

    ``is_first_inspection`` is the "no prior runs" sentinel — the
    renderer shows a placeholder rather than fabricated zero-deltas.
    """

    current_short_id: str
    current_flight_date: date | None
    prior_short_id: str | None
    prior_flight_date: date | None
    is_first_inspection: bool

    anomaly_count_delta: DeltaMetric
    affected_kw_delta: DeltaMetric
    annual_loss_recoverable_delta: DeltaMetric

    class_mix_shift: list[ClassMixShift] = field(default_factory=list)
    repeat_anomalies: list[RepeatAnomaly] = field(default_factory=list)
    new_anomalies: list[NewAnomaly] = field(default_factory=list)
    resolved_anomalies: list[ResolvedAnomaly] = field(default_factory=list)
    sparkline_history: list[SparklinePoint] = field(default_factory=list)

    @property
    def worsening_repeat_count(self) -> int:
        """Count of repeat anomalies whose severity got worse — the
        load-bearing asset-manager metric. PR δ surfaces this as the
        red callout above the punchlist link."""
        return sum(
            1 for r in self.repeat_anomalies
            if r.severity_direction == "worsening"
        )

    @property
    def improving_repeat_count(self) -> int:
        return sum(
            1 for r in self.repeat_anomalies
            if r.severity_direction == "improving"
        )
