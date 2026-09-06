"""YoY trend panel data-prep + audit-emit glue (PR δ of the YoY trend arc).

The renderer-glue layer between :func:`tnv.yoy.compute_yoy` (pure
computation, established by PR β) and the two surfaces that display
the result — :mod:`tnv.report` (PDF report) and
:mod:`tnv.customer_portal` (standalone HTML portal).

This module is intentionally Jinja2-free: it only prepares the data
the templates consume (the :class:`YoYReport` already produced by
:func:`compute_yoy`, plus a sparkline SVG string and a "Repeat from
YYYY-MM-DD" date helper). Both renderers import the same functions
so the panel rendered into the PDF and the panel rendered into the
portal share a single source of truth for structure + payloads.

The audit event ``analysis.yoy_panel_rendered`` (event #31, registered
in :data:`tnv.audit_log.KNOWN_EVENT_TYPES`) is emitted by
:func:`emit_panel_rendered` once per panel render — once per PDF
generation, once per portal generation. Best-effort emit: a write
failure is logged but never propagates, matching the posture
established by PR γ's ``analysis.repeat_anomalies_matched`` and PR α's
``site.run_indexed``.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Iterable, Literal

from tnv.site_history import SiteRun, list_runs_for_location, location_id_from_site_toml

from .schema import SparklinePoint, YoYReport
from .yoy import compute_yoy

logger = logging.getLogger(__name__)

PanelKind = Literal["pdf_report", "customer_portal"]

#: Sparkline minimum point count. PR δ surfaces the sparkline only
#: when at least this many points exist — two-run case shows just the
#: headline delta (a single line is enough signal); 3+ runs adds the
#: spark. Per the arc memo Q5 ("Minimum run count for the trend signal").
_SPARKLINE_MIN_POINTS = 3

#: Trailing ``-YYYY-MM-DD`` extractor. Matches the same convention
#: :data:`tnv.site_history._TRAILING_DATE_RE` enforces for short_id
#: identifiers; PR α established this as the platform's short_id
#: convention. The renderer uses it to display "(Repeat from
#: YYYY-MM-DD)" on per-anomaly action lines without forcing PR γ's
#: ``prior_run_match`` payload to carry the date as a separate field.
_TRAILING_DATE_RE = re.compile(r"-(\d{4}-\d{2}-\d{2})$")


def build_yoy_report_for_render(
    site_dir: Path,
    cfg: dict,
    *,
    audit_site_dir: Path | None = None,
) -> YoYReport | None:
    """Resolve the location's run history and compute the YoY report
    for *site_dir*'s inspection.

    Returns ``None`` when the site has no usable ``location_id`` or
    when the repo root can't be located (renderer skips the panel
    entirely in that case — the report still ships with the rest of
    the deliverable intact).

    Best-effort throughout. The two upstream calls
    (:func:`location_id_from_site_toml` and
    :func:`list_runs_for_location`) are both best-effort themselves
    (PR α posture), so the only IO this function adds is the
    :func:`compute_yoy` read of summary.json + anomalies.json which is
    also best-effort (PR β's ``load_run_summary`` /
    ``load_run_anomalies`` return empty on any failure).

    Passing ``audit_site_dir`` causes :func:`list_runs_for_location`
    to emit ``site.run_indexed`` (PR α event #29) to that site's
    audit log; renderers supply the current inspection's site_dir for
    the compliance trail.
    """
    site_dir = Path(site_dir).resolve()
    repo_root = _find_repo_root(site_dir)
    if repo_root is None:
        logger.debug("yoy.panel: repo root not found above %s", site_dir)
        return None

    short_id = ""
    if isinstance(cfg.get("site"), dict):
        short_candidate = cfg["site"].get("short_id")
        if isinstance(short_candidate, str):
            short_id = short_candidate.strip()

    location_id = location_id_from_site_toml(
        site_dir / "site.toml", short_id=short_id or None
    )
    if not location_id:
        logger.debug(
            "yoy.panel: location_id not resolvable for %s — skipping panel",
            site_dir,
        )
        return None

    try:
        all_runs = list_runs_for_location(
            repo_root, location_id, audit_site_dir=audit_site_dir
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception("yoy.panel: list_runs_for_location raised for %s", location_id)
        return None

    current_run, prior_runs = _split_current_vs_prior(all_runs, short_id, site_dir)
    if current_run is None:
        # The current site isn't represented in list_runs_for_location's
        # output — happens when the site.toml was edited but the
        # indexer hasn't seen the change, OR when running against a
        # bench fixture that lives outside repo_root/sites/. Build a
        # synthetic SiteRun so compute_yoy still has the current-run
        # summary/anomalies to delta against (or to surface as the
        # first-inspection placeholder).
        current_run = _synthesize_current_run(site_dir, cfg, location_id)

    return compute_yoy(current_run, prior_runs)


def repeat_from_iso(prior_run_match: dict | None) -> str | None:
    """Return the ISO date of the prior inspection that an anomaly
    matched against, or ``None`` if no match / no extractable date.

    PR γ's ``prior_run_match`` payload carries ``prior_short_id``
    (e.g. ``"acme-block-a-2025-05-18"``) but not a separate
    ``prior_flight_date_iso`` field — this helper recovers the date
    from the slug's ``-YYYY-MM-DD`` suffix per the platform's
    short_id convention (PR α's :func:`derive_location_id_from_short_id`
    is the inverse).

    Renderer-side helper: the templates display "(Repeat from
    YYYY-MM-DD)" on per-anomaly Action lines when this returns a
    date. When the slug doesn't carry a date suffix (operator may
    have used a custom short_id), the helper returns ``None`` and
    the template falls back to "(Repeat from prior inspection)".
    """
    if not isinstance(prior_run_match, dict):
        return None
    short = prior_run_match.get("prior_short_id")
    if not isinstance(short, str) or not short:
        return None
    match = _TRAILING_DATE_RE.search(short)
    if match is None:
        return None
    return match.group(1)


def attach_repeat_from_iso(anomalies: list[dict]) -> list[dict]:
    """Decorate a list of anomaly dicts (the on-disk shape from
    ``anomalies.json``) with a ``repeat_from_iso`` key derived from
    each anomaly's ``prior_run_match``.

    Returns a NEW list of NEW dicts — the input is not mutated, so
    the analyze pipeline's downstream consumers see the canonical
    shape. The template uses ``a.repeat_from_iso`` to suffix the
    Action column / line with "(Repeat from YYYY-MM-DD)".

    Anomalies without ``prior_run_match`` get ``repeat_from_iso =
    None``; the template treats the absence as "not a repeat".
    """
    out: list[dict] = []
    for a in anomalies:
        b = dict(a)
        b["repeat_from_iso"] = repeat_from_iso(a.get("prior_run_match"))
        out.append(b)
    return out


def build_sparkline_svg(
    points: list[SparklinePoint],
    *,
    width: int = 240,
    height: int = 36,
    padding: int = 4,
) -> str:
    """Render a sparkline of P1-recoverable annual USD across runs as
    inline SVG.

    Returns an empty string when fewer than
    :data:`_SPARKLINE_MIN_POINTS` points are available — the caller
    (the template) tests truthiness and omits the sparkline block in
    that case. Two-run case skips the sparkline (a single delta is
    enough signal); 3+ runs adds the spark.

    The SVG is sized for an inline display next to the headline
    delta — 240×36 px by default, suitable for both the PDF report
    (Edge headless rasterizes it at print resolution) and the
    customer portal (renders at 1:1 in the browser).

    The polyline is the only stroked element; dots are drawn at each
    point so the reader can count inspections. The most-recent point
    is filled with the tnv-accent color; older points stay outlined
    so the eye is drawn to "this inspection".
    """
    if len(points) < _SPARKLINE_MIN_POINTS:
        return ""

    values = [float(p.p1_recoverable_annual_usd) for p in points]
    if not values:
        return ""

    vmin = min(values)
    vmax = max(values)
    vrange = vmax - vmin
    if vrange <= 0:
        # Flat history — render as a horizontal mid-line so the SVG
        # still shows something. PR δ does NOT collapse to "no
        # sparkline" here because a perfectly-flat trend is itself
        # a signal (zero degradation).
        vrange = 1.0

    plot_width = width - 2 * padding
    plot_height = height - 2 * padding
    n = len(values)
    coords: list[tuple[float, float]] = []
    for i, v in enumerate(values):
        x = padding + (plot_width * i / (n - 1)) if n > 1 else padding + plot_width / 2
        # Y axis inverted: larger values go up (smaller y).
        # When vrange == 1.0 (flat history) every value plots to mid-line.
        if vrange == 1.0 and vmax == vmin:
            y = padding + plot_height / 2
        else:
            y = padding + plot_height * (1 - (v - vmin) / vrange)
        coords.append((x, y))

    polyline_points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Trend sparkline">',
        f'<polyline fill="none" stroke="#00A0B0" stroke-width="1.5" '
        f'points="{polyline_points}"/>',
    ]
    for i, (x, y) in enumerate(coords):
        if i == len(coords) - 1:
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" '
                f'fill="#003B5C" stroke="#003B5C"/>'
            )
        else:
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.0" '
                f'fill="white" stroke="#00A0B0" stroke-width="1.2"/>'
            )
    parts.append("</svg>")
    return "".join(parts)


def yoy_template_payload(
    yoy_report: YoYReport | None,
) -> tuple[dict | None, str]:
    """Translate a :class:`YoYReport` into the plain-dict shape the
    Jinja2 templates consume, plus the inline sparkline SVG string.

    Returns ``(None, "")`` when *yoy_report* is ``None`` — templates
    test ``{% if yoy %}`` and render only the existing sections in
    that case. When present, the dict carries delta metrics
    (current / prior / delta / pct_delta / direction per headline),
    class-mix shift partitioned into top-5 growing + top-5 shrinking,
    repeat / new / resolved counts, and the pair of ISO date strings
    the panel headlines reference.

    Both :func:`tnv.report.render_html` and
    :func:`tnv.customer_portal.render_portal` consume this — keeping
    the dict shape in this one place means the two surfaces can't
    drift apart without one of them failing a structure assertion.
    """
    if yoy_report is None:
        return None, ""

    def _delta(metric) -> dict:
        return {
            "current": metric.current,
            "prior": metric.prior,
            "delta": metric.delta,
            "pct_delta": metric.pct_delta,
            "direction": metric.direction,
        }

    growing = [s for s in yoy_report.class_mix_shift if s.direction == "growing"][:5]
    shrinking = [s for s in yoy_report.class_mix_shift if s.direction == "shrinking"][:5]
    payload: dict = {
        "is_first_inspection": yoy_report.is_first_inspection,
        "current_short_id": yoy_report.current_short_id,
        "current_flight_date_iso": (
            yoy_report.current_flight_date.isoformat()
            if yoy_report.current_flight_date is not None
            else None
        ),
        "prior_short_id": yoy_report.prior_short_id,
        "prior_flight_date_iso": (
            yoy_report.prior_flight_date.isoformat()
            if yoy_report.prior_flight_date is not None
            else None
        ),
        "anomaly_count_delta": _delta(yoy_report.anomaly_count_delta),
        "affected_kw_delta": _delta(yoy_report.affected_kw_delta),
        "annual_loss_recoverable_delta": _delta(yoy_report.annual_loss_recoverable_delta),
        "class_mix_growing": [
            {
                "class_slug": s.class_slug,
                "class_name": s.class_name,
                "current_count": s.current_count,
                "prior_count": s.prior_count,
                "delta": s.delta,
            }
            for s in growing
        ],
        "class_mix_shrinking": [
            {
                "class_slug": s.class_slug,
                "class_name": s.class_name,
                "current_count": s.current_count,
                "prior_count": s.prior_count,
                "delta": s.delta,
            }
            for s in shrinking
        ],
        "worsening_repeat_count": yoy_report.worsening_repeat_count,
        "improving_repeat_count": yoy_report.improving_repeat_count,
        "repeat_match_count": len(yoy_report.repeat_anomalies),
        "new_anomaly_count": len(yoy_report.new_anomalies),
        "resolved_anomaly_count": len(yoy_report.resolved_anomalies),
        "sparkline_point_count": len(yoy_report.sparkline_history),
    }
    sparkline_svg = build_sparkline_svg(yoy_report.sparkline_history)
    return payload, sparkline_svg


def panel_audit_details(yoy: YoYReport, panel_kind: PanelKind) -> dict:
    """Flatten a :class:`YoYReport` into the audit event #31 payload.

    Keeps the per-anomaly classification lists OUT (they're large
    and PII-adjacent; carrying counts only matches the audit-log
    contract of "IDs, counts, classification strings — never full
    detection records").
    """
    return {
        "panel_kind": panel_kind,
        "is_first_inspection": yoy.is_first_inspection,
        "current_short_id": yoy.current_short_id,
        "current_flight_date_iso": (
            yoy.current_flight_date.isoformat()
            if yoy.current_flight_date is not None
            else None
        ),
        "prior_short_id": yoy.prior_short_id,
        "prior_flight_date_iso": (
            yoy.prior_flight_date.isoformat()
            if yoy.prior_flight_date is not None
            else None
        ),
        "anomaly_count_delta": yoy.anomaly_count_delta.delta,
        "affected_kw_delta": yoy.affected_kw_delta.delta,
        "annual_loss_recoverable_delta": yoy.annual_loss_recoverable_delta.delta,
        "worsening_repeat_count": yoy.worsening_repeat_count,
        "improving_repeat_count": yoy.improving_repeat_count,
        "repeat_match_count": len(yoy.repeat_anomalies),
        "new_anomaly_count": len(yoy.new_anomalies),
        "resolved_anomaly_count": len(yoy.resolved_anomalies),
        "class_mix_shift_count": len(yoy.class_mix_shift),
        "sparkline_point_count": len(yoy.sparkline_history),
    }


def emit_panel_rendered(
    site_dir: Path,
    cfg: dict,
    yoy: YoYReport,
    *,
    panel_kind: PanelKind,
    domain: str = "solar",
) -> None:
    """Emit the ``analysis.yoy_panel_rendered`` event (#31) for one
    panel render. Best-effort — never raises.

    Lazy-imports :func:`tnv.audit_log.emit` to keep this module
    importable from a thin worker without the audit-log dep loaded.
    Catches all exceptions so an audit-log write failure can't take
    down the report / portal generation pipeline (the panel renders
    correctly; only the compliance trail is missed).
    """
    try:
        from tnv.audit_log import emit as _audit_emit
    except ImportError:  # pragma: no cover — audit_log is in-repo
        logger.debug("yoy.panel: tnv.audit_log not importable")
        return
    detect_cfg = cfg.get("detect", {}) if isinstance(cfg.get("detect"), dict) else {}
    try:
        _audit_emit(
            site_dir=site_dir,
            tenant_id=str(detect_cfg.get("tenant_id", "")),
            site_id=str(detect_cfg.get("site_id", "")),
            mission_id=str(detect_cfg.get("mission_id", "")),
            domain=domain,  # type: ignore[arg-type]
            actor=f"tnv.yoy.panel.{panel_kind}",
            event_type="analysis.yoy_panel_rendered",
            severity="info",
            details=panel_audit_details(yoy, panel_kind),
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "yoy.panel: analysis.yoy_panel_rendered emit failed for %s", site_dir
        )


def _split_current_vs_prior(
    all_runs: Iterable[SiteRun],
    current_short_id: str,
    current_site_dir: Path,
) -> tuple[SiteRun | None, list[SiteRun]]:
    """Split the run list into (current, list-of-priors).

    Match current by short_id first, then by resolved site_dir as a
    fallback in case the operator renamed the directory but kept the
    short_id. Returns ``(None, all_runs)`` when no match — the caller
    synthesizes a SiteRun for the current inspection in that case.

    Mirrors PR γ's :func:`tnv.analyze._apply_repeat_tagging` self-
    matching guard: the current run is filtered out of the prior pool
    so a stale ``anomalies.json`` from this same inspection can't be
    picked as a "prior".
    """
    runs = list(all_runs)
    current: SiteRun | None = None
    for run in runs:
        if current_short_id and run.short_id == current_short_id:
            current = run
            break
        try:
            if run.site_dir == current_site_dir:
                current = run
                break
        except Exception:  # pragma: no cover — Path equality is total
            continue
    # 🔴 A PRIOR INSPECTION MUST BE EARLIER. This was `[r for r in runs if r
    # is not current]` -- every OTHER run in the location group, with no date
    # test at all -- and `compute_yoy` then takes `prior_runs[-1]`.
    #
    # Measured on block 087's audit log before this fix:
    #
    #     current_short_id  permian-block087-2026-08-11
    #     prior_short_id    permian-block087-seg3-2026-08-11
    #     prior_flight_date 2026-08-11
    #
    # The "previous inspection" was ANOTHER SEGMENT OF THE SAME SORTIE, flown
    # the same afternoon. Its location group holds five runs, four of them
    # dated 2026-08-11, so a sort on date alone leaves same-day ties resolving
    # on directory-walk order. The one genuine earlier visit -- 2026-07-29, 13
    # days back -- was never selected.
    #
    # ⚠️ WHAT THE CUSTOMER READS. The pilot script sells year-over-year
    # tracking as a headline feature of the platform fee. A panel comparing a
    # flight to itself reports near-zero change and near-total "repeat"
    # matching, which reads as a stable site rather than as a broken
    # comparison. Nothing about the output looks wrong.
    #
    # Strictly-earlier also correctly excludes the same-day segments: they are
    # the SAME inspection split across sorties, not a previous one.
    priors = [r for r in runs
              if r is not current and _is_strictly_earlier(r, current)]
    return current, priors


def _is_strictly_earlier(run, current) -> bool:
    """True when ``run`` flew before ``current``.

    ⛔ UNKNOWN DATES ARE EXCLUDED, not admitted. A run whose `flight_date`
    cannot be read is a run that cannot be shown to be earlier, and admitting
    it would put an unordered comparison in front of a customer -- the exact
    state this guard exists to stop. Losing a prior costs a "first inspection"
    placeholder; admitting a wrong one costs a false trend.
    """
    a = getattr(run, "flight_date", None)
    b = getattr(current, "flight_date", None) if current is not None else None
    if a is None or b is None:
        return False
    try:
        return a < b
    except TypeError:      # pragma: no cover - mismatched date types
        return False


def _synthesize_current_run(
    site_dir: Path, cfg: dict, location_id: str
) -> SiteRun:
    """Build a :class:`SiteRun` for the current inspection when the
    indexer didn't surface it.

    Happens for bench fixtures that live outside ``<repo>/sites/`` and
    for the (theoretically possible) case where the indexer's walk
    misses the current site. Pulls short_id / flight_date / customer
    slug / site name from *cfg* so the resulting SiteRun is shaped
    identically to one the indexer would return.
    """
    from datetime import date, datetime

    site = cfg.get("site", {}) if isinstance(cfg.get("site"), dict) else {}
    flight = cfg.get("flight", {}) if isinstance(cfg.get("flight"), dict) else {}
    customer = cfg.get("customer", {}) if isinstance(cfg.get("customer"), dict) else {}

    flight_date: date | None = None
    raw_date = flight.get("date")
    if isinstance(raw_date, date) and not isinstance(raw_date, datetime):
        flight_date = raw_date
    elif isinstance(raw_date, datetime):
        flight_date = raw_date.date()
    elif isinstance(raw_date, str):
        try:
            flight_date = date.fromisoformat(raw_date.strip())
        except ValueError:
            flight_date = None

    short_id_raw = site.get("short_id", "")
    short_id = short_id_raw.strip() if isinstance(short_id_raw, str) else ""
    name_raw = site.get("name", "")
    customer_slug_raw = customer.get("slug", "")
    return SiteRun(
        location_id=location_id,
        short_id=short_id,
        site_dir=site_dir,
        flight_date=flight_date,
        customer_slug=(
            customer_slug_raw.strip() if isinstance(customer_slug_raw, str) else ""
        ),
        site_name=name_raw.strip() if isinstance(name_raw, str) else "",
    )


def _find_repo_root(site_dir: Path) -> Path | None:
    """Walk up from *site_dir* until a ``sites/`` sibling appears.

    Matches the lookup convention :func:`tnv.analyze._find_repo_root`
    uses (PR γ established it); kept duplicated rather than imported
    to keep the dependency direction one-way (panel ← analyze, never
    panel → analyze).
    """
    for parent in [site_dir.parent, *site_dir.parents]:
        if (parent / "sites").is_dir():
            return parent
    return None
