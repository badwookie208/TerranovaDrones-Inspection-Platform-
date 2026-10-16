"""
Production loss model.

For each classified anomaly, compute:
    kW_affected_dc     = module_w_dc / 1000 * production_derate * affected_module_count
    annual_kwh_lost    = kW_affected_dc * specific_yield_kwh_per_kw
    annual_loss_usd    = annual_kwh_lost * tariff_usd_per_kwh

⚠️ There is no performance-ratio term in that chain, on purpose — the specific
yield already carries it. See ``LossModel.performance_ratio``.

For string_outage and module_outage classes, the model needs an "affected module
count" to scale up from per-module to per-string. If the anomaly has a string_id
matched to a known string size, use that. Otherwise fall back to the
default_string_size (configurable per site).

The model is explicitly an engineering estimate. The report makes that clear and
offers a paid validation service against SCADA / monitoring data.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from .classify import MONITOR_CLASS_SLUG, ClassifiedAnomaly, severity_to_priority


@dataclass
class LossModel:
    module_w_dc: float                       # Nameplate per module
    #: kWh/kW/yr. Whichever source it comes from, this figure is DELIVERED energy
    #: per installed kW — PVsyst's specific production is ``E_Grid / Pnom``, and
    #: "actuals" is metered output. Both already have the performance ratio in them.
    specific_yield_kwh_per_kw: float
    tariff_usd_per_kwh: float                # PPA or merchant rate
    #: 🔴 RECORDED BUT NOT APPLIED TO LOSS, and that is the correction rather than
    #: an oversight.
    #:
    #: Until 2026-08-09 the loss chain multiplied by this on top of the specific
    #: yield, discounting for the same physical losses twice. The arithmetic looked
    #: right at every one of its six call sites because the two factors are
    #: individually plausible; only their MEANINGS collide.
    #:
    #: The site configs make the double-count visible. West Texas fixed-tilt POA is
    #: ~2,100 kWh/m2/yr, so a PR-inclusive yield lands near 2100 * 0.83 ~= 1,743 and
    #: a DC-ideal one near 2,100. Every config carries ~1,820 — the first family.
    #: Multiplying again produced an effective 1,510 kWh/kW (PR ~= 0.72) and made
    #: every dollar figure in every delivered report ~17% too low.
    #:
    #: It is kept as a field because it is real provenance about the yield figure
    #: above, and because the intake collects it. Anything that reintroduces it into
    #: the arithmetic is a regression — see ``test_production_loss_pr_not_applied``.
    performance_ratio: float = 0.83
    default_string_size: int = 28            # Modules per string at outage scale


def annual_usd(kw_affected: float, model: LossModel) -> float:
    """Annual revenue lost while ``kw_affected`` kW of DC capacity is impaired.

    ⭐ ONE function because there were six copies of this expression, and the
    double-discount described above was in all six. Six identical lines are not
    redundancy, they are six places to be wrong — and a fix applied to five of
    them would have left a report whose punch-list and headline disagreed.

    Unrounded on purpose: ``summarize`` accumulates per-class totals before
    rounding, and rounding here would reintroduce the backwards-range bug the
    comment at ``total_annual_usd_max`` records.
    """
    return kw_affected * model.specific_yield_kwh_per_kw * model.tariff_usd_per_kwh


#: Classes priced at STRING scale rather than per module: they have no
#: module-grouping post-pass, so `affected_module_count` is never populated and
#: the loss is built from the site's `default_string_size` instead.
#:
#: Exported because any surface that reports a module count alongside a loss
#: figure has to agree with this, or the two contradict each other — see
#: `tnv/delivery/saas.py`, where a string outage would otherwise report one
#: module beside a whole string's kW.
STRING_SCALE_CLASSES = frozenset({"string_outage"})


def _module_count_for(a: ClassifiedAnomaly, model: LossModel) -> int:
    """How many modules this anomaly affects.

    Order matters: a MEASURED count beats an assumed one.

    1. ``affected_module_count`` — set by a detector that grouped real modules
       and counted them. The uniform-warm outage post-pass sets it, because a
       dead LBD or a partial string is ONE anomaly covering MANY modules. Before
       this existed such a record fell through to the ``return 1`` below, and
       the report priced a ~30-module outage as a single module: a ~30x
       under-count on the most expensive fault class the platform detects.
    2. ``string_outage`` with no measured count — fall back to the configured
       ``default_string_size``. That is a site ASSUMPTION, not a measurement,
       which is why a measured count outranks it: block 072's operator-marked
       full string spans well beyond the default 28.
    3. Everything else — one module. Every per-frame head emits one detection
       per module crop, so this is correct rather than a default.

    ⚠️ The count MUST be DISTINCT PHYSICAL modules. The detector sees each
    module in ~5.5 overlapping frames, so an observation count would over-bill
    by that factor; ``UniformAnomaly.n_distinct_modules`` collapses repeat views
    and is what reaches this field.
    """
    n = a.affected_module_count
    if n is not None and n > 0:
        return int(n)
    if a.class_slug in STRING_SCALE_CLASSES:
        return model.default_string_size
    # All other classes are scoped to a single module.
    return 1


def _module_count_max_for(a: ClassifiedAnomaly, model: LossModel) -> "int | None":
    """Upper end of the count bracket, or ``None`` when the count is exact.

    Set only for a fault BIGGER THAN ONE FRAME, where ``affected_module_count`` is
    the largest number resolved in a single frame and therefore a floor. Validated
    on block 072's two operator-marked dead LBDs: the truth (~990, ~632) lies
    between the floor (62, 67) and this (1,602, 1,079) on both, so quoting the floor
    alone under-bills an LBD by an order of magnitude — on the most expensive class
    the platform detects.
    """
    n_max = a.affected_module_count_max
    if n_max is None:
        return None
    n_min = _module_count_for(a, model)
    return int(n_max) if int(n_max) > n_min else None



def round_significant(value: "float | None", sig: int = 3) -> "float | None":
    """Round to ``sig`` significant figures, for a figure that must not look
    exact.

    🔴 A DOLLAR FIGURE PRINTED TO THE DOLLAR CLAIMS A PRECISION THIS MODEL
    DOES NOT HAVE. Every loss number is the product of an assumed module
    wattage, an assumed performance ratio, an assumed kWh price, a class
    derate, and a module count that is itself a bracket. Quoting "$18,432"
    invites a reader to reconcile it against their own billing to the dollar;
    "~$18,400" invites them to treat it as the estimate it is.

    ⚠️ Rounding is PRESENTATION and is applied on top of the arithmetic, never
    inside it. The unrounded values stay in the summary so a later consumer can
    do its own maths without inheriting this decision.

    🔴 ABSENCE IN, ABSENCE OUT — AND THIS FUNCTION USED TO RETURN `0.0` FOR IT.
    The guard was `if not value`, which collapses three different things into
    one answer: a genuinely costed $0, a missing field, and NaN. Because the
    report cover reads `annual_revenue_loss_usd_mid | round_sig`, and every
    `summary.json` written before that field existed carries `null`, the cover
    of the census report rendered:

        ~$0
        range $9,675-$48,800

    A point estimate of zero, printed directly above a range that excludes it,
    on 10 of the 11 site summaries in this repo. This is the same defect as
    #819 (the dashboard KPI) and #824 (the report row) arriving through a third
    door -- inside the change that was written to stop it. The failure path
    produced the value that means "no loss".

    So: `None` returns `None`, and a caller that cannot render a `None` must
    say so rather than being handed a number. A real `0.0` still returns
    `0.0` -- that is a measurement, not an absence. NaN raises, because it is
    an arithmetic bug upstream and there is no honest way to display it.

    ⚠️ `backfill_loss_estimates` is what actually repairs the pre-existing
    files; this function only stops the lie from being manufactured here.
    """
    if value is None:
        return None
    if value != value:                   # NaN
        raise ValueError(
            "round_significant received NaN; a loss figure cannot be "
            "displayed as anything honest, so the caller must not print one")
    if value == 0:
        return 0.0
    from math import floor, log10

    magnitude = floor(log10(abs(value)))
    factor = 10 ** (sig - 1 - magnitude)
    return round(value * factor) / factor


def central_estimate(low: float, high: "float | None") -> float:
    """The midpoint of a count bracket — the value we publish as the estimate.

    🔴 WHY NOT THE FLOOR, WHICH IS WHAT THIS REPORTED UNTIL 2026-09-08.
    `affected_module_count` floors out for any fault bigger than one frame
    footprint, so the low end is a genuine lower bound and not an estimate. The
    report nevertheless labelled it "Est. annual revenue loss".

    ⭐ Measured against the platform's ONLY electrical ground truth — block
    072's two operator-marked dead LBDs, confirmed open with a clamp meter at
    0 A:

    | LBD | floor | midpoint | max | MEASURED |
    |---|---|---|---|---|
    | 1 | 62 | 832 | 1,602 | **990** |
    | 2 | 67 | 573 | 1,079 | **632** |

    The floor is **6% and 11%** of truth; the midpoint is **84% and 91%**. On
    the most expensive class the platform detects, publishing the floor
    under-bills by roughly an order of magnitude.

    ⚠️ n = 2. That is the only ground truth that exists, so the DIRECTION is
    unambiguous and the MAGNITUDE is not well pinned. This is why the range
    stays printed beside the estimate rather than being replaced by it.
    """
    if high is None or high <= low:
        return low          # no bracket: the count is exact, nothing to average
    return (low + high) / 2.0


def backfill_loss_estimates(summary: dict, anomalies: "list[dict] | None" = None) -> None:
    """Add the midpoint estimate to records written before it existed.

    🔴 WHY THIS EXISTS. `analysis/summary.json` and `analysis/anomalies.json`
    are written once, at analyse time, and read every time a report or portal
    is regenerated. The midpoint field landed on 2026-09-08; **every file on
    disk predates it**. Measured across this repo when this function was
    written:

    | file | records with a bracket | records with a midpoint |
    |---|---|---|
    | 11 `summary.json` | 4 | **1** (the demo fixture) |
    | 9 `anomalies.json` | 20 | **0** |

    So an operator regenerating a report for any real site today gets `~$0` on
    the cover, `~$0` in the summary table, and `~$0` beside the twenty largest
    findings in the repo -- each one printed next to the range that contradicts
    it. Writing the field at analyse time fixed the NEXT site and none of the
    existing ones.

    ⛔ THE REPAIR BELONGS AT READ TIME, NOT IN A ONE-OFF SCRIPT. A migration
    over `sites/` would fix today's files and leave the next stale one to
    reintroduce the same cover. Every renderer loads through here instead, so a
    record is normalised on the way to a page whenever it was written.

    ⭐ It computes nothing new: `central_estimate` is the same function the
    writer uses, so a backfilled record and a freshly written one produce
    identical output. That is the property worth having -- the repair cannot
    drift from the thing it repairs.

    Idempotent, and it never overwrites a value that is already there.
    Mutates in place; returns None.
    """
    if summary.get("annual_revenue_loss_usd_mid") is None:
        floor_usd = summary.get("annual_revenue_loss_usd")
        # ⛔ A summary with no floor at all is NOT given a midpoint. There is
        # nothing to average, and inventing one here would be this bug again.
        if floor_usd is not None:
            max_usd = (summary.get("annual_revenue_loss_usd_max")
                       if summary.get("has_loss_range") else None)
            summary["annual_revenue_loss_usd_mid"] = round(
                central_estimate(floor_usd, max_usd), 0)

    for a in anomalies or []:
        if a.get("annual_loss_usd_mid") is not None:
            continue
        low = a.get("annual_loss_usd")
        if low is None:
            continue
        # `or None` so a stored 0.0 max is treated as "no bracket" rather than
        # as an upper bound below the floor -- matching the writer exactly.
        a["annual_loss_usd_mid"] = round(
            central_estimate(low, a.get("annual_loss_usd_max") or None), 0)


def _positive_int(value: "object") -> int:
    """``value`` as a positive int, or 0 for anything absent or malformed.

    0 means "no usable number here", which is what every caller below branches
    on. It is deliberately NOT a count of zero modules.
    """
    try:
        n = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def central_finding_estimate(
    a: dict, *, default_string_size: "int | None" = None
) -> dict:
    """The published central estimate for ONE finding: count, kW and $ together.

    🔴 WHY THIS EXISTS. The PDF report publishes the midpoint of a count
    bracket (`central_estimate`, since #821); the cloud envelope and the CMMS
    webhook published the FLOOR. Same site, same findings, two answers ~2.9x
    apart -- measured on block 072 seg2, 1,853 shipped findings: **$10,268
    against $29,824**, and 2,216 affected modules against 2,974. A customer
    holding both the PDF and the dashboard watches us disagree with ourselves.

    ⭐⭐ THE THREE MOVE TOGETHER OR NOT AT ALL. `estimated_power_loss_kw /
    affected_module_count` must equal `module_w_dc/1000 x production_derate`.
    That invariant is what found #849, where the envelope shipped 712 modules
    as 25 beside the money for 712. Midpointing the dollars and leaving the
    count on its floor would rebuild exactly that contradiction one layer out,
    so this returns all three or none.

    ⛔ THE COUNT IS PRIMARY; kW AND $ ARE SCALED FROM IT. They are not
    midpointed independently: the cloud schema requires an integer count, and
    rounding that on its own leaves `kW / count` off the per-module wattage the
    rest of the payload asserts. Both are linear in the module count --
    `kw = module_w_dc/1000 x derate x n` by construction, and
    `annual_usd = kw x specific_yield x tariff` -- so a single ratio moves both
    exactly. Verified over every bracketed finding in the repo (n=20, all
    `module_outage`): per-module kW is identical at both ends of the bracket,
    worst relative difference 1.4e-16, i.e. float noise.

    ⛔ IT SCALES ONLY ON A GENUINE BRACKET, and returns the floor untouched
    otherwise -- no `affected_module_count_max`, a max at or below the floor, a
    missing floor, or a STRING-scale class (whose kW comes from the site's
    `default_string_size`, NOT from `affected_module_count`, so a count ratio
    would be meaningless). The failure mode available here is a silent
    multiplication of a customer-facing dollar figure, so it declines to guess.

    ⚠ A `None` stays `None`. An absent loss is not a loss of zero -- see the
    fabricated-$0 pattern this module's `round_significant` docstring records.

    ⭐ `default_string_size` RESOLVES THE STRING-SCALE COUNT. A
    `string_outage` has no module-grouping post-pass, so it carries no measured
    `affected_module_count` while its kW was priced at the site's
    `default_string_size` (`_module_count_for`). Publishing the `or 1` fallback
    beside that kW asserted **15.4 kW for a single module** on both fixtures in
    this repo -- a 28x overstatement of the per-module wattage, in the same
    payload that carries the correct money.

    Pass the site's configured value and the count matches the pricing, so
    `kW / count` is the real per-module wattage again. Omit it and the floor of
    1 is returned unchanged, because without the site's string size there is no
    honest number to substitute -- `tnv.delivery.saas` warns when that happens.

    Pure -- returns a new dict and mutates nothing.
    """
    floor_count = _positive_int(a.get("affected_module_count"))
    max_count = _positive_int(a.get("affected_module_count_max"))
    kw = a.get("kw_affected")
    usd = a.get("annual_loss_usd")

    # A string-scale class is priced at the site's string size, so that IS its
    # count. Only when the caller could not supply one does it fall back.
    if (
        not floor_count
        and a.get("class_slug") in STRING_SCALE_CLASSES
        and default_string_size
        and default_string_size > 0
    ):
        floor_count = int(default_string_size)

    out = {
        # `or 1`: the field is populated only for faults that span modules, and
        # is absent for the per-module classes where 1 IS the true count.
        "affected_module_count": floor_count or 1,
        "kw_affected": None if kw is None else float(kw),
        "annual_loss_usd": None if usd is None else float(usd),
    }

    if (
        not floor_count
        or not max_count
        or max_count <= floor_count
        or a.get("class_slug") in STRING_SCALE_CLASSES
    ):
        return out

    mid_count = int(round(central_estimate(floor_count, max_count)))
    scale = mid_count / floor_count
    out["affected_module_count"] = mid_count
    if out["kw_affected"] is not None:
        out["kw_affected"] = round(out["kw_affected"] * scale, 3)
    if out["annual_loss_usd"] is not None:
        out["annual_loss_usd"] = round(out["annual_loss_usd"] * scale, 0)
    return out


def compute_per_anomaly_loss(
    anomalies: Iterable[ClassifiedAnomaly],
    model: LossModel,
) -> list[ClassifiedAnomaly]:
    """
    Mutates each anomaly's kw_affected and returns a list of dicts with the
    full per-anomaly loss line items added.

    A fault larger than one frame also gets ``kw_affected_max`` /
    ``annual_loss_usd_max``: the same arithmetic on the upper end of the bracket, so
    the report can say "$X–$Y" instead of a point estimate it cannot support. The
    low end stays exactly what it always was, so nothing that reads only
    ``annual_loss_usd`` changes its number.
    """
    out: list[ClassifiedAnomaly] = []
    for a in anomalies:
        n = _module_count_for(a, model)
        kw_affected = (model.module_w_dc / 1000.0) * a.production_derate * n
        a.kw_affected = round(kw_affected, 3)

        n_max = _module_count_max_for(a, model)
        if n_max is not None:
            a.kw_affected_max = round(
                (model.module_w_dc / 1000.0) * a.production_derate * n_max, 3)
            a.annual_loss_usd_max = round(
                annual_usd(a.kw_affected_max, model), 0)
        # Per-anomaly $ loss (salvaged from HelioSight 2026-05-26). The
        # template's punchlist column reads this directly; the by_class
        # aggregation in summarize() also uses it (no double-counting).
        a.annual_loss_usd = round(annual_usd(a.kw_affected, model), 0)
        # The published per-finding estimate. Equals `annual_loss_usd` when the
        # count is exact, so a single-module fault is unchanged.
        a.annual_loss_usd_mid = round(
            central_estimate(a.annual_loss_usd,
                             getattr(a, "annual_loss_usd_max", None) or None), 0)
        out.append(a)
    return out


def summarize(anomalies: list[ClassifiedAnomaly], model: LossModel, *,
              inspection_complete: "Optional[bool]" = None,
              heads_not_run: "Sequence[str]" = (),
              coverage: "Optional[dict]" = None) -> dict:
    """
    Aggregate per-class totals for the executive summary table.

    Returns the shape expected by the Jinja2 report template:
        {
            "anomaly_count": int,
            "high_severity_count": int,
            "affected_kw": float,
            "annual_revenue_loss_usd": float,
            "by_class": [{class_name, count, severity, kw_affected, annual_loss_usd}, ...],
            "priority_actions": [{priority, description, target_completion}, ...],
            "headline": str,
        }
    """
    # Exclude rejected reflection artifacts from totals — they aren't real defects.
    real = [a for a in anomalies if a.severity != "Reject"]

    # Split the MONITOR tier out of every count that means "anomalies found".
    #
    # These are warm cells the standard does not call reportable, carried at Low
    # severity with zero derate so the operator can see them. On a real block-072
    # run they were 289 of 370 records — 78% — so counting them as anomalies would
    # have made "370 anomalies identified" the number a customer quotes back.
    #
    # 🔴 And it is not only a sentence: ``anomaly_count`` feeds the YEAR-OVER-YEAR
    # delta, the portfolio dashboard rollup and the CMMS payload. Every prior
    # inspection was scored before this tier existed, so including it would show a
    # site's first post-monitor run as a large YoY increase — "the array got much
    # worse" — when nothing changed but the reporting. Excluding keeps the count
    # comparable with every run already delivered.
    monitor = [a for a in real if a.class_slug == MONITOR_CLASS_SLUG]
    reportable = [a for a in real if a.class_slug != MONITOR_CLASS_SLUG]

    # Per-class aggregation
    by_class_map: dict[str, dict] = {}
    for a in real:
        d = by_class_map.setdefault(
            a.class_slug,
            {
                "class_slug": a.class_slug,
                "class_name": a.class_name,
                "severity": a.severity,
                "priority": severity_to_priority(a.severity),
                "count": 0,
                "kw_affected": 0.0,
                "annual_loss_usd": 0.0,
            },
        )
        d["count"] += 1
        d["kw_affected"] += a.kw_affected
        d["annual_loss_usd"] += annual_usd(a.kw_affected, model)

    # Sort by annual_loss_usd descending so highest-impact classes lead the table
    by_class = sorted(by_class_map.values(), key=lambda r: -r["annual_loss_usd"])
    for r in by_class:
        r["kw_affected"] = round(r["kw_affected"], 2)
        r["annual_loss_usd"] = round(r["annual_loss_usd"], 0)

    # Over REPORTABLE only. Monitor items carry production_derate 0.0, so this is
    # the same number today — computing it over the same population the count uses
    # means it stays the same number if that derate is ever touched.
    total_kw = round(sum(a.kw_affected for a in reportable), 2)
    total_annual_usd = round(annual_usd(total_kw, model), 0)
    high_sev_count = sum(
        1 for a in reportable if a.severity in ("High", "Medium-High"))

    # P0 + P1 recoverable headline (salvaged from HelioSight CEO Brief §7).
    # CFO-friendly figure for the report cover hero card: estimated annual
    # revenue recoverable if all P0 (safety/fire) + P1 (urgent production
    # loss) anomalies are repaired. P0/P1 in TerranovaDrones map to severity
    # in {"High", "Medium-High"} via SEVERITY_TO_PRIORITY in tnv/classify.py.
    p1_recoverable_kw = sum(
        a.kw_affected for a in real if a.severity in ("High", "Medium-High")
    )
    p1_recoverable_annual_usd = round(annual_usd(p1_recoverable_kw, model), 0)

    # Headline sentence. The monitor tier gets its own clause rather than being
    # folded into the anomaly count — it is real, the operator asked to see it, and
    # it is explicitly not a work order. Both facts belong in the sentence.
    monitor_clause = (
        f" {len(monitor)} sub-threshold warm cell"
        f"{'s' if len(monitor) != 1 else ''} recorded for monitoring "
        f"(below the IEC single-cell threshold; no action required)."
        if monitor else ""
    )
    total_annual_usd_max = total_annual_usd
    total_annual_usd_mid = total_annual_usd
    has_loss_range = False
    if not reportable:
        # 🔴 A CLEAN BILL OF HEALTH REQUIRES POSITIVE EVIDENCE THAT WE LOOKED.
        #
        # This branch fires whenever `reportable` is empty -- including when a
        # detector silently contributed nothing. Block 085 sat for a month with
        # 10,126 findings read as a fault census of a block whose highest-value
        # class (`module_outage`) was never examined: the uniform head did not
        # exist when it was analysed, and its zero was indistinguishable from a
        # healthy array. The failure path emitted the value that means "fine",
        # in the report's own voice, to a customer.
        #
        # ⚠️ `inspection_complete=None` (unknown) must NOT produce the clean
        # bill. Only an explicit True does. Absence of evidence is not evidence
        # that every head ran -- the same rule `lattice_check` follows when it
        # returns None rather than "agrees".
        # 🔴 AND NOTHING MAY HAVE BEEN WITHHELD. "The heads ran" is not
        # "nothing was found" -- a head can run, find thousands of things, and
        # have every one of them held back because its model is `-candidate`.
        # `inspection_complete` cannot see that: it asks whether the detector
        # EXECUTED, not whether its output reached the reader.
        #
        # Measured 2026-09-01 on block 087, and this is not hypothetical -- the
        # artifact was generated: 9,131 findings withheld, 244 of them CONFIRMED
        # REAL BY A HUMAN INSPECTOR, and the summary read "No anomalies found...
        # Array is performing within expected thermal signature" with
        # `inspection_complete: true`. Every individual guard behaved as
        # designed. The sentence was still false.
        #
        # A withheld finding is a finding. The honest statement when the census
        # is empty only because everything was held back is "we found things we
        # cannot report yet", never "the array is healthy".
        # 🔴 AND NOTHING MAY HAVE BEEN HELD BACK. "The heads ran" is not
        # "nothing was found" -- a head can run, find thousands of things, and
        # have every one of them held back. `inspection_complete` cannot see
        # that: it asks whether the detector EXECUTED, not whether its output
        # reached the reader.
        #
        # Measured 2026-09-01, and the artifact was GENERATED, not imagined:
        # `sites/permian-block087-seg3-2026-08-11/analysis/summary.json` still
        # carries "Array is performing within expected thermal signature" beside
        # `withheld_count: 946` and an eight-entry `not_screened_classes`. Every
        # guard behaved as designed. The sentence was false.
        #
        # ⚠️ `coverage=None` REFUSES, exactly as `inspection_complete=None`
        # does. "We could not establish what was held back" is not "nothing was
        # held back" -- and an int defaulting to 0 would have made the failure
        # path produce the value that means fine.
        held = None if coverage is None else int(
            coverage.get("withheld_count") or 0)
        unscreened = () if coverage is None else tuple(
            coverage.get("not_screened_classes") or ())
        if inspection_complete is True and held == 0 and not unscreened:
            headline = (
                "No anomalies found within IEC TS 62446-3 classification "
                "thresholds. Array is performing within expected thermal "
                "signature." + monitor_clause
            )
        elif inspection_complete is True and coverage is not None:
            # ⚠️ REASON-NEUTRAL. `withheld_count` mixes at least three
            # populations: held for model stage, suppressed as artifact, and
            # REJECTED BY A HUMAN INSPECTOR. `tnv/analyze.py` already warns that
            # calling a human rejection "held for validation" is "a false
            # statement in the one section written to prevent false statements".
            # Asserting a single reason here would reintroduce that one layer
            # up, where more people read it. The Scope section carries the split.
            bits = []
            if held:
                bits.append(f"{held:,} finding(s) were detected but are not "
                            "reported here")
            if unscreened:
                bits.append(f"{len(unscreened)} fault class(es) had no "
                            "producer in this run")
            headline = (
                "No anomalies are REPORTABLE in this run. THIS IS NOT A CLEAN "
                "BILL OF HEALTH: " + "; ".join(bits) +
                ". An empty report here means findings could not be published, "
                "not that the array is free of defects. See Scope for what was "
                "held back and why." + monitor_clause
            )
        else:
            missing = ", ".join(str(h) for h in heads_not_run)
            why = (f" The following did not run: {missing}." if missing else
                   " Which detectors executed could not be established from "
                   "this run.")
            headline = (
                "No anomalies were classified in this run. THIS IS NOT A CLEAN "
                "BILL OF HEALTH: the inspection is incomplete." + why +
                " No conclusion should be drawn about fault classes that were "
                "not examined." + monitor_clause
            )
    else:
        total_kw_max = round(sum(
            (a.kw_affected_max or a.kw_affected) for a in reportable), 2)
        total_annual_usd_max = round(annual_usd(total_kw_max, model), 0)
        # Belt and braces: a range can never run backwards, whatever the
        # arithmetic.
        total_annual_usd_max = max(total_annual_usd_max, total_annual_usd)
        has_loss_range = any(
            getattr(a, "annual_loss_usd_max", 0.0) for a in reportable)
        total_annual_usd_mid = round(central_estimate(
            total_annual_usd,
            total_annual_usd_max if has_loss_range else None), 0)

        # 🔴 WHEN A RANGE EXISTS, THE HEADLINE MUST STATE IT. Until
        # 2026-09-01 this sentence quoted `total_annual_usd` alone -- and that
        # figure is built from `affected_module_count`, which
        # `UniformAnomaly.n_distinct_modules` documents as "a LOWER BOUND,
        # deliberately": a fault larger than one frame footprint (~21 x 17 m)
        # cannot fit in a single frame, so its count FLOORS OUT.
        #
        # Measured on block 072, the site where two circuits are now confirmed
        # open with a clamp meter: seg2 reported "Estimated annual revenue loss
        # $9,555" while `annual_revenue_loss_usd_max` sat in the same dict at
        # $87,040 with `has_loss_range = True`. A 9x range, computed, stored,
        # and not said. The two confirmed LBDs alone cover ~1,622 modules
        # against 712 delivered across seventeen findings.
        #
        # The floor is the right number to COMPUTE -- understating is the safe
        # direction and the count is exact per frame. It is the wrong number to
        # QUOTE alone, because a reader takes a single figure as the estimate
        # rather than as the bottom of one.
        # 🔴 AND IT MUST STATE THE SAME NUMBER THE COVER DOES. Until
        # 2026-09-09 this sentence led with `total_annual_usd` -- the FLOOR --
        # while the KPI seven lines above it on the rendered page led with the
        # midpoint, under a label reading "Est. annual revenue loss" in both
        # places. On block 072 seg2 that put "$9,675" and "~$29,200" on one
        # page under near-identical labels, and the customer portal printed a
        # third figure ($9,675, bare, no range) under "Total annual $ loss".
        #
        # Three surfaces, one quantity, three answers, because the midpoint
        # change reached one of the three. The headline is built HERE and the
        # KPI reads the summary dict, so the only way they cannot disagree is
        # for both to come from this variable.
        span = ''
        if has_loss_range and total_annual_usd_max > total_annual_usd:
            span = (f" (range ${total_annual_usd:,.0f} to "
                    f"${total_annual_usd_max:,.0f}; the lower figure counts "
                    "only modules resolvable in a single frame and is a FLOOR "
                    "for any fault wider than one frame footprint)")
        headline = (
            f"{len(reportable)} anomalies identified, {high_sev_count} requiring "
            f"near-term intervention. Estimated annual revenue loss "
            f"~${round_significant(total_annual_usd_mid):,.0f}{span}, at the "
            f"modeled tariff of "
            f"${model.tariff_usd_per_kwh:.3f}/kWh." + monitor_clause
        )

    # Priority actions: highest-severity classes first, with target windows
    priority_actions: list[dict] = []
    sev_order = {"High": 0, "Medium-High": 1, "Medium": 2, "Low": 3}
    by_severity = sorted(by_class, key=lambda r: (sev_order.get(r["severity"], 9), -r["annual_loss_usd"]))

    target_by_sev = {
        "High": "within 14 days",
        "Medium-High": "within 30 days",
        "Medium": "within next O&M window (60-90 days)",
        "Low": "next scheduled maintenance",
    }
    for r in by_severity[:5]:  # top 5
        priority_actions.append({
            # The class's OWN priority, not its rank in this list. Labelling by
            # loop index called the most urgent action "P1" when it was P0 — the
            # safety / fire-risk tier — pushed every class one tier below its true
            # urgency, and, once a fourth class existed, emitted "P4", which is not
            # a tier at all (SEVERITY_TO_PRIORITY spans P0-P3). Rank and priority
            # are different quantities; they only ever coincided because the report
            # happened to carry three classes arriving in severity order.
            "priority": r["priority"],
            "description": (
                f"{r['class_name']}: {r['count']} affected, "
                f"{r['kw_affected']:.1f} kW, ${r['annual_loss_usd']:,.0f}/yr"
            ),
            "target_completion": target_by_sev.get(r["severity"], "TBD"),
        })

    # Upper end of the site total — computed from kW exactly as the low end is, NOT
    # by summing the per-anomaly dollar figures.
    #
    # 🔴 Summing them was the first version and it produced "$3,552-$3,549": a range
    # running BACKWARDS. Each anomaly's annual_loss_usd is rounded to the dollar,
    # while the headline total comes from unrounded kW, so the two disagree by the
    # accumulated rounding — and on a run with no large fault the "max" landed
    # BELOW the headline. Same arithmetic, same inputs, or the comparison is
    # meaningless.
    # Computed ABOVE the headline since 2026-09-01 -- see the headline for why.

    return {
        # REPORTABLE anomalies only — see the split above. Comparable with every
        # run delivered before the monitor tier existed, which is what keeps the
        # YoY delta, the dashboard rollup and the CMMS payload honest.
        "anomaly_count": len(reportable),
        # The low end stays the headline number, so every existing consumer keeps
        # reading what it always read; the range is additive.
        "annual_revenue_loss_usd_max": total_annual_usd_max,
        "has_loss_range": has_loss_range,
        #: Sub-threshold warm cells, reported separately and never added in.
        "monitor_count": len(monitor),
        "high_severity_count": high_sev_count,
        "affected_kw": total_kw,
        "annual_revenue_loss_usd": total_annual_usd,
        #: ⭐ THE PUBLISHED ESTIMATE. The midpoint of the count bracket, which
        #: is what the customer report leads with. `annual_revenue_loss_usd`
        #: (the floor) and `..._max` are unchanged above and below it, so every
        #: existing consumer keeps reading exactly what it read.
        #: ⛔ THE SAME VARIABLE THE HEADLINE SENTENCE USES. Recomputing it here
        #: is what let the two drift apart in the first place.
        "annual_revenue_loss_usd_mid": total_annual_usd_mid,
        "p1_recoverable_annual_usd": p1_recoverable_annual_usd,
        "by_class": by_class,
        "priority_actions": priority_actions,
        "headline": headline,
    }
