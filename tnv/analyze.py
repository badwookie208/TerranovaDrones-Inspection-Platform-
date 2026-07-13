"""
Pipeline driver: reads a site directory, runs classify -> production_loss ->
punchlist exports, and writes analysis/anomalies.json + analysis/summary.json
so tnv.report can produce the customer PDF.

Inputs expected in <site_dir>/:
    site.toml                            - filled in by tnv-new-site.ps1 + operator
    analysis/raw_anomalies.json          - list of raw anomaly observations
                                           (output of tnv.detect, or hand-crafted
                                           for synthetic tests)

Outputs written:
    analysis/anomalies.json              - list of ClassifiedAnomaly dicts (for report)
    analysis/summary.json                - aggregated summary (for report)
    deliverable/<id>-anomalies.xlsx      - customer punch-list (publishable runs)
    deliverable/<id>-anomalies.geojson
    deliverable/<id>-anomalies.kml
    deliverable_unpublishable/           - same exports + README.txt when the
                                           in-house detector's model is non-prod
                                           (publishability gate; see detect_summary.json)

Publishability gate: when analysis/detect_summary.json (written by tnv.detect)
marks the run unpublishable — the in-house model is scaffold/candidate, not
`-prod` — the punch-list exports are routed to deliverable_unpublishable/ instead
of deliverable/, so a non-prod detection can never reach a customer. A run with
no detect_summary (Terra / hand-crafted raw_anomalies) is publishable.

Run as module:
    python -m tnv.analyze <site_dir>
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

from .audit_log import emit as _audit_emit
from .classify import RawAnomaly, ClassifiedAnomaly, classify
from .cluster import ClusteredAnomaly, cluster_anomalies
from .preflight import PreflightGateError, enforce_preflight_gate
from .production_loss import LossModel, compute_per_anomaly_loss, summarize
from .punchlist import export_all
from .site_history import list_runs_for_location, location_id_from_site_toml
from .yoy import TaggingStats, tag_repeat_anomalies


def _load_raw_anomalies(path: Path) -> list[RawAnomaly]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for d in data:
        out.append(RawAnomaly(
            id=d["id"],
            lat=d["lat"],
            lon=d["lon"],
            delta_t_c=d["delta_t_c"],
            module_id=d.get("module_id"),
            inverter_id=d.get("inverter_id"),
            string_id=d.get("string_id"),
            pattern_hints=d.get("pattern_hints", []),
            rgb_thumbnail=d.get("rgb_thumbnail"),
            thermal_thumbnail=d.get("thermal_thumbnail"),
        ))
    return out


def _load_site_cfg(site_dir: Path) -> dict:
    with open(site_dir / "site.toml", "rb") as f:
        return tomllib.load(f)


def run(site_dir: Path) -> dict:
    site_dir = site_dir.resolve()
    cfg = _load_site_cfg(site_dir)

    # Pre-flight gate (unscoped customer-value item from the
    # 2026-06-05 three-perspective evaluation). Refuses to run when
    # the operator hasn't recorded a [pre_flight_gate].checklist_completed
    # confirmation OR an explicit bypass + reason. Emits
    # pipeline.preflight_gate_fired on both pass + block paths so
    # compliance can query gate outcome on every analyze run.
    # Existing fixtures (demo bundle + test sites) carry an explicit
    # [pre_flight_gate].bypass = true + bypass_reason so they don't
    # get retro-gated.
    enforce_preflight_gate(site_dir, cfg, audit_emit=_audit_emit)

    raw_path = site_dir / "analysis" / "raw_anomalies.json"
    if not raw_path.exists():
        raise FileNotFoundError(
            f"No raw anomalies at {raw_path}. "
            "Run tnv.detect first (week 2 deliverable), or place a hand-crafted "
            "raw_anomalies.json here for testing."
        )
    raws = _load_raw_anomalies(raw_path)

    # 1. Classify
    classified = classify(raws)

    # 2. Production loss
    lm = LossModel(
        module_w_dc=float(cfg["loss_model"]["module_w_dc"]),
        specific_yield_kwh_per_kw=float(cfg["loss_model"]["specific_yield_kwh_per_kw"]),
        tariff_usd_per_kwh=float(cfg["loss_model"]["tariff_usd_per_kwh"]),
        performance_ratio=float(cfg["loss_model"].get("performance_ratio", 0.83)),
    )
    classified = compute_per_anomaly_loss(classified, lm)
    summary = summarize(classified, lm)

    # 2b. YoY repeat-anomaly tagging (PR γ of the YoY trend arc).
    # Best-effort — failures fall back to "no tagging applied" so a
    # missing prior run / unparseable site.toml / audit-log write
    # failure never breaks the analyze pipeline.
    tagging_stats = _apply_repeat_tagging(site_dir, cfg, classified)

    # 2c. Anomaly clustering (highest-ROI item from the 2026-06-05
    # three-perspective evaluation). Stamps cluster_id + cluster_size
    # on each ClassifiedAnomaly so the XLSX export + PDF report can
    # de-dup to one row per cluster — O&M crews dispatched against
    # the punchlist see one defect per cluster instead of N adjacent-
    # frame observations. Best-effort — failures fall back to "no
    # clustering applied" so per-frame records flow through unchanged.
    clusters = _apply_clustering(site_dir, cfg, classified)

    # 3. Write JSON for report.py
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    anomalies_json = analysis_dir / "anomalies.json"
    summary_json = analysis_dir / "summary.json"
    anomalies_json.write_text(
        json.dumps([a.to_dict() for a in classified], indent=2),
        encoding="utf-8",
    )
    summary_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # 4. Publishability gate (Phase 0, train-detectors arc). The in-house
    # detector records its publishability decision in analysis/detect_summary.json
    # (written by tnv.detect); a non-prod model (scaffold/candidate) MUST NOT reach
    # a customer deliverable. When unpublishable, route the punch-list exports to
    # deliverable_unpublishable/ with a README instead of deliverable/ (mirrors
    # tnv.methane's reroute). No detect_summary — the Terra / hand-crafted
    # raw_anomalies path has no in-house model to gate — => publishable, normal
    # export. This is the customer-facing barrier the tnv.detect docstring
    # describes; before this it was computed-but-never-enforced.
    unpublishable, gate_reasons = _read_publishability(site_dir)
    deliverable_dir = site_dir / (
        "deliverable_unpublishable" if unpublishable else "deliverable"
    )
    deliverable_dir.mkdir(parents=True, exist_ok=True)

    # 5. Export punchlist formats. XLSX de-dups to primary-only per
    # cluster (the per-row "Cluster size" column tells O&M how many
    # adjacent-frame observations the primary represents); geojson +
    # kml keep all records since they're per-coordinate spatial files
    # and a cluster's constituents represent distinct frame positions.
    primary_only = [a for a in classified if a.is_cluster_primary]
    exports = export_all(
        classified,
        deliverable_dir,
        short_id=cfg["site"]["short_id"],
        site_name=cfg["site"]["name"],
        site_toml=cfg,
        site_dir=site_dir,
        xlsx_primary_only=primary_only,
    )
    if unpublishable:
        _write_unpublishable_readme(deliverable_dir, gate_reasons)
        _emit_gate_fired(site_dir, cfg, gate_reasons)

    return {
        "anomalies_json": str(anomalies_json),
        "summary_json": str(summary_json),
        "exports": {k: str(v) for k, v in exports.items()},
        "deliverable_dir": str(deliverable_dir),
        "unpublishable": unpublishable,
        "anomaly_count": summary["anomaly_count"],
        "annual_loss_usd": summary["annual_revenue_loss_usd"],
    }


def _apply_clustering(
    site_dir: Path,
    cfg: dict,
    classified: list[ClassifiedAnomaly],
) -> list[ClusteredAnomaly]:
    """Cluster *classified* in place + emit
    ``analysis.anomalies_clustered`` (event #35).

    Best-effort throughout. Cluster computation is pure-Python; the
    only failure path is the audit emit which is caught + logged.
    The cluster pass itself mutates anomalies in place via
    :func:`tnv.cluster.cluster_anomalies` (stamps cluster_id +
    cluster_size on every record) so the JSON write picks up the
    stamps automatically.
    """
    try:
        clusters = cluster_anomalies(classified)
    except Exception:  # pragma: no cover — clusterer is pure-Python
        return []

    _emit_clustered(site_dir, cfg, classified, clusters)
    return clusters


def _read_publishability(site_dir: Path) -> tuple[bool, list[str]]:
    """Read the in-house detector's publishability decision from
    ``analysis/detect_summary.json`` (written by :mod:`tnv.detect`).

    Returns ``(unpublishable, reasons)``. A missing or malformed summary means
    **publishable** — the Terra / hand-crafted ``raw_anomalies.json`` path has no
    in-house model to gate, and Terra is the production detection source.
    """
    summary_path = site_dir / "analysis" / "detect_summary.json"
    if not summary_path.is_file():
        return False, []
    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError):
        return False, []
    if not isinstance(data, dict):
        return False, []
    reasons = data.get("unpublishable_reasons", [])
    return bool(data.get("unpublishable", False)), list(reasons or [])


def _write_unpublishable_readme(export_dir: Path, reasons: list[str]) -> None:
    """Drop a README.txt in the rerouted export dir explaining the gate."""
    reason_block = (
        "\n".join(f"  - {r}" for r in reasons)
        if reasons
        else "  - (no reasons recorded)"
    )
    (export_dir / "README.txt").write_text(
        "NOT FOR CUSTOMER DELIVERY.\n\n"
        "These punch-list exports came from an in-house detector run whose model\n"
        "is not yet promoted to the '-prod' stage, so they were routed here\n"
        "(deliverable_unpublishable/) instead of deliverable/. Publishing a\n"
        "non-prod detection to a customer is barred by the model-version registry\n"
        "gate (see ml/inference/solar/thermal/_version.py). Reasons:\n\n"
        f"{reason_block}\n\n"
        "Once the detector is promoted to -prod (per its model-card promotion\n"
        "criteria), re-run `tnv analyze` and the exports will land in deliverable/.\n",
        encoding="utf-8",
    )


def _emit_gate_fired(site_dir: Path, cfg: dict, reasons: list[str]) -> None:
    """Best-effort audit emit for the deliverable-boundary publishability gate."""
    try:
        detect_cfg = cfg.get("detect", {}) if isinstance(cfg.get("detect"), dict) else {}
        _audit_emit(
            site_dir=site_dir,
            tenant_id=str(detect_cfg.get("tenant_id", "")),
            site_id=str(detect_cfg.get("site_id", "")),
            mission_id=str(detect_cfg.get("mission_id", "")),
            domain="solar",
            actor="tnv.analyze.run",
            event_type="publishability.gate_fired",
            severity="warning",
            details={
                "stage": "deliverable_export",
                "unpublishable_reasons": reasons,
                "rerouted_to": "deliverable_unpublishable",
            },
        )
    except Exception:  # pragma: no cover — best-effort
        pass


def _emit_clustered(
    site_dir: Path,
    cfg: dict,
    classified: list[ClassifiedAnomaly],
    clusters: list[ClusteredAnomaly],
) -> None:
    """Best-effort audit emit for ``analysis.anomalies_clustered``."""
    if not clusters:
        return
    cluster_count = len(clusters)
    total_anomalies = len(classified)
    max_cluster_size = max((c.cluster_size for c in clusters), default=0)
    avg_cluster_size = (
        total_anomalies / cluster_count if cluster_count else 0.0
    )
    from .cluster import DEFAULT_SPATIAL_TOLERANCE_M

    try:
        detect_cfg = cfg.get("detect", {}) if isinstance(cfg.get("detect"), dict) else {}
        _audit_emit(
            site_dir=site_dir,
            tenant_id=str(detect_cfg.get("tenant_id", "")),
            site_id=str(detect_cfg.get("site_id", "")),
            mission_id=str(detect_cfg.get("mission_id", "")),
            domain="solar",
            actor="tnv.analyze.run",
            event_type="analysis.anomalies_clustered",
            severity="info",
            details={
                "cluster_count": cluster_count,
                "total_anomalies": total_anomalies,
                "dedupped_anomaly_count": cluster_count,
                "max_cluster_size": max_cluster_size,
                "avg_cluster_size": avg_cluster_size,
                "spatial_tolerance_m": DEFAULT_SPATIAL_TOLERANCE_M,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        pass


def _apply_repeat_tagging(
    site_dir: Path,
    cfg: dict,
    classified: list[ClassifiedAnomaly],
) -> TaggingStats:
    """Tag repeat anomalies in *classified* against the most-recent
    prior inspection at the same ``location_id``.

    Best-effort throughout — every failure path falls through to "no
    tagging applied + empty stats" so the analyze pipeline never
    breaks on missing prior runs / unparseable site.toml / audit-log
    write errors. Emits ``analysis.repeat_anomalies_matched`` per
    invocation (even on the no-prior-runs path) for compliance
    traceability.

    Repo-root lookup walks up from *site_dir* until it finds a
    ``sites/`` sibling — same convention the rest of ``tnv.*`` uses.
    """
    repo_root = _find_repo_root(site_dir)
    location_id: str | None = None
    if repo_root is not None:
        location_id = location_id_from_site_toml(
            site_dir / "site.toml",
            short_id=cfg.get("site", {}).get("short_id"),
        )

    prior_run = None
    if repo_root is not None and location_id:
        try:
            runs = list_runs_for_location(repo_root, location_id)
        except Exception:  # pragma: no cover — best-effort
            runs = []
        # Filter out the current run (matches by short_id) so the
        # tagger doesn't compare current against itself.
        current_short_id = cfg.get("site", {}).get("short_id", "")
        prior_runs = [r for r in runs if r.short_id != current_short_id]
        if prior_runs:
            prior_run = prior_runs[-1]

    stats = tag_repeat_anomalies(classified, prior_run)
    _emit_repeat_matched(site_dir, cfg, stats)
    return stats


def _find_repo_root(site_dir: Path) -> Path | None:
    """Walk up from *site_dir* until a ``sites/`` sibling appears."""
    for parent in [site_dir.parent, *site_dir.parents]:
        if (parent / "sites").is_dir():
            return parent
    return None


def _emit_repeat_matched(
    site_dir: Path, cfg: dict, stats: TaggingStats
) -> None:
    """Best-effort audit emit. Catches all exceptions so an audit-log
    write failure never breaks the analyze pipeline."""
    try:
        detect_cfg = cfg.get("detect", {}) if isinstance(cfg.get("detect"), dict) else {}
        _audit_emit(
            site_dir=site_dir,
            tenant_id=str(detect_cfg.get("tenant_id", "")),
            site_id=str(detect_cfg.get("site_id", "")),
            mission_id=str(detect_cfg.get("mission_id", "")),
            domain="solar",
            actor="tnv.analyze.run",
            event_type="analysis.repeat_anomalies_matched",
            severity="info",
            details={
                "prior_short_id": stats.prior_short_id,
                "prior_flight_date_iso": stats.prior_flight_date_iso,
                "match_count": stats.match_count,
                "worsening_count": stats.worsening_count,
                "improving_count": stats.improving_count,
                "same_count": stats.same_count,
                "new_count": stats.new_count,
                "resolved_count": stats.resolved_count,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        pass


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if len(sys.argv) != 2:
        print("usage: python -m tnv.analyze <site_dir>", file=sys.stderr)
        return 2
    site_dir = Path(sys.argv[1])
    if not site_dir.is_dir():
        print(f"Not a directory: {site_dir}", file=sys.stderr)
        return 2
    result = run(site_dir)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
