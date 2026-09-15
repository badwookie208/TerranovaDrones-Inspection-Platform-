"""Top-level YoY computation (PR β of the YoY trend arc).

Public surface: :func:`compute_yoy` consumes the multi-run list
returned by :func:`tnv.site_history.list_runs_for_location` and
produces a :class:`YoYReport` for the most recent run vs the prior
run. The full run history feeds the sparkline.

Pure-Python; no HMI; no report change. PR δ wires the report renderer
+ customer portal against this output.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from tnv.site_history import SiteRun

from .anomaly_matcher import MatchResult, match_anomalies
from .schema import (
    ClassMixShift,
    DeltaMetric,
    SparklinePoint,
    YoYReport,
)

logger = logging.getLogger(__name__)

#: Pre-RTK-tier hardcoded matching tolerance, kept ONLY as the fallback for a
#: derivation that raises (see :func:`compute_yoy`). It is ~4x the 1.13 m module
#: pitch, so it is not a safe default to match at — it is the loud-failure value,
#: retained because narrowing it on an error path would silently change matching
#: behaviour on exactly the runs we understand least.
_HISTORICAL_TOLERANCE_M = 5.0

#: Sparkline cap. PR δ renders sparklines with up to this many points;
#: beyond that the per-run dots get too dense to be useful at the
#: thumbnail size the report uses. ~3 years of biannual inspections.
_SPARKLINE_MAX_POINTS = 6

#: Top N growing + top N shrinking classes surfaced in the panel.
#: Reports + portals get cluttered beyond this.
_CLASS_MIX_TOP_N = 5


def load_run_anomalies(site_dir: Path) -> list[dict]:
    """Return the classified anomaly list from a run's
    ``analysis/anomalies.json``, or an empty list on any IO / parse
    failure.

    Never raises — the YoY computation continues across missing /
    malformed runs (logged at debug level). PR γ-of-camera-cal's
    best-effort posture lineage.
    """
    path = Path(site_dir) / "analysis" / "anomalies.json"
    if not path.is_file():
        logger.debug("yoy: no anomalies.json at %s", path)
        return []
    try:
        with open(path, "rb") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.debug("yoy: could not read %s: %s", path, exc)
        return []
    if not isinstance(data, list):
        return []
    # 🔴 WITHHELD findings are dropped HERE — the single point every YoY consumer
    # reads through. anomalies.json deliberately holds BOTH sets (adjudication needs
    # the withheld ones), so any consumer that does not filter will show findings the
    # report's own Scope section says it does not report.
    #
    # Not hypothetical: the Trend page's "Class mix shift" table listed 297
    # warm-cell-monitor, 33 single-cell and 3 multi-cell rows — the exact three
    # classes page 2 had just said were not reported. Third code path to make this
    # mistake, after the punch-list exports and the findings table.
    #
    # `.get(...)`: a PRIOR run's anomalies.json, written before this flag existed,
    # counts in full — which is the correct historical comparison.
    return [a for a in data
            if isinstance(a, dict) and not a.get("withheld_from_deliverable")]


def load_run_summary(site_dir: Path) -> dict:
    """Return the per-run summary dict from
    ``analysis/summary.json``, or an empty dict on any failure.

    Never raises. The summary carries the headline figures (anomaly
    count, affected kW, p1 recoverable annual USD) the YoY panel
    deltas against.
    """
    path = Path(site_dir) / "analysis" / "summary.json"
    if not path.is_file():
        logger.debug("yoy: no summary.json at %s", path)
        return {}
    try:
        with open(path, "rb") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.debug("yoy: could not read %s: %s", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def compute_yoy(
    current_run: SiteRun,
    prior_runs: list[SiteRun],
    *,
    spatial_tolerance_m: float | None = None,
) -> YoYReport:
    """Build a :class:`YoYReport` for *current_run* vs the most recent
    of *prior_runs*.

    ``spatial_tolerance_m=None`` (the default) **derives** the matching
    tolerance from the two inspections' own RTK accuracy via
    :func:`tnv.cluster.yoy_tolerance_for_pair`. Pass a float only to
    override it deliberately.

    ⚠️ This default used to be a hardcoded ``5.0``, which is ~4 module
    widths at the 1.13 m pitch — wide enough to match this year's fault
    to a NEIGHBOURING module's prior fault, and it reads on a customer
    report as "also present at the previous inspection". The analyze-side
    matcher (:func:`tnv.yoy.tag_repeat_anomalies`) was made RTK-aware
    when the RTK tier was scoped; this path was missed, so the panel's
    repeat counts and the per-anomaly repeat marks in the SAME document
    were computed at different distances. Derivation is deliberately not
    inlined here — see the rationale on
    :func:`tnv.cluster.yoy_tolerance_for_pair`.

    The full ``prior_runs + [current_run]`` history feeds the
    sparkline; only the most recent prior is used for the delta /
    matcher computation. The list of priors is expected to be
    chronologically sorted ascending (as
    :func:`tnv.site_history.list_runs_for_location` returns them);
    if not, the function still works but the sparkline ordering
    will follow input order.

    First-inspection path (no prior runs): returns a
    :class:`YoYReport` flagged ``is_first_inspection=True`` with
    zero-valued deltas and empty match lists. The PR δ renderer
    surfaces a "first inspection of this location" placeholder
    rather than fabricating trend data.
    """
    current_summary = load_run_summary(current_run.site_dir)
    current_anomalies = load_run_anomalies(current_run.site_dir)

    # 🔴 A PRIOR MUST PRECEDE THE CURRENT FLIGHT. Defence in depth: this
    # function is PUBLIC and compares `prior_runs[-1]`, so it cannot rely on
    # every caller having filtered. Measured on block 087 before this landed,
    # the selected "previous inspection" was `permian-block087-seg3-2026-08-11`
    # -- another segment of the SAME sortie, the same afternoon.
    #
    # ⚠️ The failure is silent and flatters the site: comparing a flight to
    # itself yields near-zero deltas and near-total repeat matching, which
    # reads as a stable array rather than as a broken comparison.
    #
    # Dropped rather than raised, and the filter sits ABOVE the
    # first-inspection branch on purpose: a location whose only candidates are
    # same-day segments has genuinely not been inspected twice, and
    # "first inspection of this location" is the honest rendering of that.
    _cur_date = getattr(current_run, "flight_date", None)
    if _cur_date is not None and prior_runs:
        _earlier = []
        for _r in prior_runs:
            _rd = getattr(_r, "flight_date", None)
            try:
                if _rd is not None and _rd < _cur_date:
                    _earlier.append(_r)
            except TypeError:   # pragma: no cover - mismatched date types
                continue
        if len(_earlier) != len(prior_runs):
            logger.warning(
                "%d of %d candidate prior run(s) for %s are not EARLIER than "
                "this inspection (%s) and were dropped. A prior must precede "
                "the current flight; a same-day segment is the same "
                "inspection, not a previous one.",
                len(prior_runs) - len(_earlier), len(prior_runs),
                getattr(current_run, "short_id", "?"), _cur_date)
        prior_runs = _earlier

    if not prior_runs:
        zero = DeltaMetric.from_pair(
            _float_or_zero(current_summary.get("anomaly_count")), 0.0
        )
        return YoYReport(
            current_short_id=current_run.short_id,
            current_flight_date=current_run.flight_date,
            prior_short_id=None,
            prior_flight_date=None,
            is_first_inspection=True,
            anomaly_count_delta=zero,
            affected_kw_delta=DeltaMetric.from_pair(
                _float_or_zero(current_summary.get("affected_kw")), 0.0
            ),
            annual_loss_recoverable_delta=DeltaMetric.from_pair(
                _float_or_zero(current_summary.get("p1_recoverable_annual_usd")),
                0.0,
            ),
            sparkline_history=[
                SparklinePoint(
                    flight_date=current_run.flight_date,
                    short_id=current_run.short_id,
                    p1_recoverable_annual_usd=_float_or_zero(
                        current_summary.get("p1_recoverable_annual_usd")
                    ),
                )
            ],
        )

    prior_run = prior_runs[-1]
    prior_summary = load_run_summary(prior_run.site_dir)
    prior_anomalies = load_run_anomalies(prior_run.site_dir)

    if spatial_tolerance_m is None:
        # Imported inside the function: tnv.cluster imports tnv.yoy.anomaly_matcher
        # at module level, so a module-level import here would close the cycle.
        # tnv.analyze does the same for the same reason.
        try:
            from tnv.cluster import yoy_tolerance_for_pair

            spatial_tolerance_m, basis = yoy_tolerance_for_pair(
                current_run.site_dir, prior_run.site_dir,
            )
            # Provenance. analyze emits its equivalent to the audit log; this
            # path has no emit, and a tolerance with no recorded basis is
            # unexplainable after the fact when a repeat count is questioned.
            logger.debug(
                "yoy: matching %s vs %s at %.2f m (%s; current=%s, prior=%s)",
                current_run.short_id, prior_run.short_id, spatial_tolerance_m,
                basis.get("yoy_basis"), basis.get("current_rtk_status"),
                basis.get("prior_rtk_status"),
            )
        except Exception:
            # Best-effort posture (a YoY failure must not break report
            # generation) but NOT silent: falling back here means matching at
            # ~4 module widths, so the panel can call a neighbouring module's
            # fault a repeat. yoy_tolerance_for_pair already absorbs absent or
            # unreadable RTK data internally, so reaching this handler is a
            # BUG, not a data condition.
            logger.warning(
                "yoy: tolerance derivation failed; falling back to the historical "
                "%.1f m default. Repeat/new/resolved counts on the panel are being "
                "computed at a wider tolerance than this pair of flights warrants.",
                _HISTORICAL_TOLERANCE_M,
                exc_info=True,
            )
            spatial_tolerance_m = _HISTORICAL_TOLERANCE_M

    matches = match_anomalies(
        current_anomalies,
        prior_anomalies,
        spatial_tolerance_m=spatial_tolerance_m,
    )
    class_mix_shift = _compute_class_mix_shift(current_anomalies, prior_anomalies)
    sparkline = _build_sparkline(prior_runs + [current_run])

    return YoYReport(
        current_short_id=current_run.short_id,
        current_flight_date=current_run.flight_date,
        prior_short_id=prior_run.short_id,
        prior_flight_date=prior_run.flight_date,
        is_first_inspection=False,
        # 🔴 _float_or_none, NOT _float_or_zero. A prior inspection analysed
        # before `p1_recoverable_annual_usd` existed carries no such key, and
        # coercing that to 0.0 made block 087's panel read "Annual loss
        # recoverable $877, +$877 (vs 0)" with the prior column stating $0 as
        # fact. Four of the four real comparisons on that location compare
        # against a prior whose figure was never computed.
        #
        # `DeltaMetric.from_pair` turns an unknown side into
        # direction="unknown" with no delta, which both templates render as
        # em-dashes. See that class's docstring.
        anomaly_count_delta=DeltaMetric.from_pair(
            _float_or_none(current_summary.get("anomaly_count")),
            _float_or_none(prior_summary.get("anomaly_count")),
        ),
        affected_kw_delta=DeltaMetric.from_pair(
            _float_or_none(current_summary.get("affected_kw")),
            _float_or_none(prior_summary.get("affected_kw")),
        ),
        annual_loss_recoverable_delta=DeltaMetric.from_pair(
            _float_or_none(current_summary.get("p1_recoverable_annual_usd")),
            _float_or_none(prior_summary.get("p1_recoverable_annual_usd")),
        ),
        class_mix_shift=class_mix_shift,
        repeat_anomalies=matches.repeats,
        new_anomalies=matches.new,
        resolved_anomalies=matches.resolved,
        sparkline_history=sparkline,
    )


def _compute_class_mix_shift(
    current_anomalies: list[dict],
    prior_anomalies: list[dict],
) -> list[ClassMixShift]:
    """Per-class current-vs-prior count delta, sorted by descending
    absolute delta. Top N growing + top N shrinking are surfaced by
    PR δ; the rest stay in the list for completeness."""
    cur_counts = _count_by_class(current_anomalies)
    pri_counts = _count_by_class(prior_anomalies)
    names = {
        slug: _name_for_class(slug, current_anomalies, prior_anomalies)
        for slug in set(cur_counts) | set(pri_counts)
    }
    shifts: list[ClassMixShift] = []
    for slug, name in names.items():
        cur = cur_counts.get(slug, 0)
        pri = pri_counts.get(slug, 0)
        delta = cur - pri
        if delta > 0:
            direction = "growing"
        elif delta < 0:
            direction = "shrinking"
        else:
            direction = "flat"
        shifts.append(
            ClassMixShift(
                class_slug=slug,
                class_name=name,
                current_count=cur,
                prior_count=pri,
                delta=delta,
                direction=direction,  # type: ignore[arg-type]
            )
        )
    # Sort by absolute delta descending; growing classes ahead of
    # shrinking at equal magnitude so PR δ's "top 5 growing" + "top 5
    # shrinking" partitioning is stable.
    shifts.sort(key=lambda s: (-abs(s.delta), 0 if s.direction == "growing" else 1))
    return shifts[: _CLASS_MIX_TOP_N * 2]


def _count_by_class(anomalies: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for a in anomalies:
        slug = str(a.get("class_slug", "")).strip()
        if not slug:
            continue
        out[slug] = out.get(slug, 0) + 1
    return out


def _name_for_class(
    slug: str,
    current: list[dict],
    prior: list[dict],
) -> str:
    """Resolve a class_name for the slug from whichever run carries
    it. Current takes precedence so a class-name rename surfaces with
    the most recent label."""
    for source in (current, prior):
        for a in source:
            if a.get("class_slug") == slug:
                name = a.get("class_name")
                if isinstance(name, str) and name.strip():
                    return name.strip()
    return slug


def _build_sparkline(runs: list[SiteRun]) -> list[SparklinePoint]:
    """Build a sparkline of P1-recoverable annual loss across runs.

    Capped at :data:`_SPARKLINE_MAX_POINTS` (most recent N runs). PR
    δ renders this as inline SVG when 3+ points exist; one or two
    points skip the sparkline entirely."""
    tail = runs[-_SPARKLINE_MAX_POINTS:]
    points: list[SparklinePoint] = []
    for run in tail:
        summary = load_run_summary(run.site_dir)
        points.append(
            SparklinePoint(
                flight_date=run.flight_date,
                short_id=run.short_id,
                p1_recoverable_annual_usd=_float_or_zero(
                    summary.get("p1_recoverable_annual_usd")
                ),
            )
        )
    return points


def _float_or_none(value) -> "float | None":
    """``value`` as a float, or None when absent or malformed.

    ⛔ Use this for anything compared ACROSS inspections. `_float_or_zero`
    is still correct for the first-inspection path below, where prior=0.0 is a
    deliberate sentinel for "there is no prior" and the template renders a
    placeholder instead of the table — but on a real current-vs-prior
    comparison a missing figure is unknown, not zero.
    """
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _float_or_zero(value) -> float:
    """Best-effort float coercion with 0.0 fallback. Handles missing
    keys + non-numeric values + None — necessary because pre-arc
    summary.json files may lack the keys YoY reads."""
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
