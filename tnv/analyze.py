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
`-prod`, OR the run has no RTK fix (see gap-review C5 below) — the punch-list
exports are routed to deliverable_unpublishable/ instead of deliverable/, so
neither a non-prod detection nor a non-RTK anomaly count can ever reach a
customer. A run with no detect_summary (Terra / hand-crafted raw_anomalies)
is publishable.

Gap-review C5 (2026-07-25, "gate customer deliverables on RTK"): non-RTK GPS
error (~1-3 m) is comparable to the anomaly-dedup spatial tolerance, so the
unique-anomaly count swings hard with small tolerance changes on a non-RTK
run. Two things follow: (1) the dedup tolerance itself is derived per run
from the site's RTK status (tnv.cluster.derive_spatial_tolerance_m) instead
of always using the historical hardcoded default, and (2) a non-RTK run
(tnv.detect's `rtk_absent_acknowledged` quality flag — the [rtk_gate]
bypass=true downgrade of the blocking `rtk_lost` flag) is unpublishable, so
its count never headlines a customer deliverable. It still analyzes fully —
only the deliverable/ vs deliverable_unpublishable/ export split is gated —
so a validation flight with [rtk_gate] bypass=true (e.g. permian-r1-full)
keeps producing its (labelled, tolerance-dependent) count for internal
review. See analysis/summary.json's `rtk_status` / `anomaly_count_caveat`.

Run as module:
    python -m tnv.analyze <site_dir>
"""
from __future__ import annotations

import json
import logging
import sys
import tomllib
from pathlib import Path

from .audit_log import emit as _audit_emit
from .classify import RawAnomaly, ClassifiedAnomaly, classify
from .cluster import (
    ClusteredAnomaly,
    cluster_anomalies,
    derive_spatial_tolerance_m,
    read_module_width_m,
    read_rtk_info,
)
from . import suppression
from .detect import _is_publishable_model_version
from .errors import OperatorFacingError
from .preflight import PreflightGateError, enforce_preflight_gate
from .production_loss import LossModel, compute_per_anomaly_loss, summarize
from .classify import _load_thresholds
from .verdicts import apply_verdicts, load_site_adjudications
from .punchlist import export_all
from .site_history import list_runs_for_location, location_id_from_site_toml
from .yoy import TaggingStats, tag_repeat_anomalies

logger = logging.getLogger(__name__)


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
            crop_grid_version=d.get("crop_grid_version"),
            inverter_id=d.get("inverter_id"),
            string_id=d.get("string_id"),
            pattern_hints=d.get("pattern_hints", []),
            rgb_thumbnail=d.get("rgb_thumbnail"),
            thermal_thumbnail=d.get("thermal_thumbnail"),
            # .get() so raw_anomalies.json written before this field existed
            # still loads. Those are all per-frame detections, and None means
            # "one module" -- which is what they were already priced at.
            affected_module_count=d.get("affected_module_count"),
            # .get() for the same reason: a file written before the bracket
            # existed has no max, which correctly means "no range".
            affected_module_count_max=d.get("affected_module_count_max"),
            model_version=d.get("model_version"),
        ))
    return out


def _apply_circuit_ceiling(raws: list, site_dir: Path) -> None:
    """Bound `affected_module_count_max` by the circuit the finding sits on.

    🔴 A CEILING FROM HARDWARE, NOT FROM AREA. The existing max comes from
    the finding's bounding-box area, which is bounded by nothing physical.
    Measured on block 072: four findings on the SAME two circuits carry maxima
    of 212 / 1620 / 1081 / 181, and two of those exceed the entire module count
    of the circuit they are on. The as-built says 12A072_LBD06 has 588 modules;
    a fault on it cannot affect 1620, because there is no more hardware there.

    ⚠️ ONLY EVER LOWERS. `min(existing, ceiling)`. A circuit ceiling
    cannot RAISE a bracket -- that would be inventing modules the imagery never
    saw -- and a fault genuinely spanning two circuits keeps whatever geometric
    max it had. Silently no-ops when the site has no as-built topology, which is
    most of them.
    """
    try:
        from tnv.lbd_zones import circuit_module_ceiling, load_zones
        zones = load_zones(site_dir)
    except Exception:
        logger.exception("circuit ceiling unavailable; leaving the bracket alone")
        return
    if not zones:
        return
    n = 0
    for r in raws:
        cur = getattr(r, "affected_module_count_max", None)
        if not cur:
            continue
        ceiling, basis = circuit_module_ceiling(r.lat, r.lon, zones)
        if ceiling and ceiling < cur:
            r.affected_module_count_max = int(ceiling)
            n += 1
    if n:
        logger.warning(
            "circuit ceiling lowered %d of %d bracket maxima: the as-built "
            "circuit at that position holds fewer modules than the "
            "bounding-box area implied. The area estimate is not bounded by "
            "hardware; the circuit is.", n, len(raws))


def _coverage_statement(delivered: list, withheld: list, *,
                        class_config: "dict | None" = None,
                        suppressed_count: int = 0,
                        would_suppress_count=None,
                        operator_rejected_count: int = 0,
                        operator_rejected_by_reason=None) -> dict:
    """What this inspection actually reports on, and what it does not.

    🔴 A deliverable that silently omits a fault class is worse than one that never
    looked for it: the reader cannot distinguish "no hotspots found" from "hotspots
    not reported". So the withheld classes are named in the report, with the reason,
    rather than vanishing.

    Counts are by IEC class slug — the vocabulary a customer already reads in the
    findings table — not by model name, which means nothing to them.
    """
    from collections import Counter

    from .classify import classes_with_no_producer

    delivered_classes = Counter(a.class_slug for a in delivered)
    withheld_classes = Counter(a.class_slug for a in withheld)

    # 🔴 THE HALF THIS DOCSTRING PROMISED AND DID NOT DELIVER.
    #
    # Both Counters above are over records that EXIST, so a class with NO
    # PRODUCER appears in neither list and vanishes from the disclosure
    # entirely. `module_outage` / `string_outage` are the largest dollar
    # lines in the taxonomy; on a run where the uniform head silently
    # contributed nothing they were absent from the findings AND from the
    # statement of what was not reported.
    #
    # Built from the TAXONOMY minus what was produced, through the one
    # shared implementation `tnv.screening` already used correctly.
    produced = set(delivered_classes) | set(withheld_classes)
    not_screened = classes_with_no_producer(class_config, produced)

    return {
        "delivered_classes": sorted(delivered_classes),
        "delivered_count": len(delivered),
        "withheld_classes": sorted(withheld_classes),
        "withheld_count": len(withheld),
        "withheld_by_class": dict(withheld_classes),
        # Configured classes this run produced NOTHING for. ⚠️ An EMPTY
        # list means "every configured class produced something", NOT
        # "nothing to disclose" - the template renders the section either
        # way, or absence reads as fine all over again.
        "not_screened_classes": not_screened,
        # Suppression is counted SEPARATELY from the stage gate. Both withhold,
        # but for reasons a reader would judge very differently: one says "not
        # validated yet", the other says "we think this is ground".
        "suppressed_as_artifact_count": suppressed_count,
        # Stage-withheld findings the gate WOULD remove if they became
        # deliverable. None means the gate is inert - distinct from 0, which
        # would claim it had looked and found nothing.
        "would_suppress_if_promoted_count": would_suppress_count,
        # 🔴 A THIRD withholding reason, and the STRONGEST of the three. "Not
        # validated yet", "the model thinks this is ground", and "a qualified
        # inspector examined this image and determined it is not a defect" are
        # completely different statements about the same missing line item.
        # Without this the third renders as the first — the report would tell a
        # customer a finding was held for validation reasons when in fact a
        # human looked at it and dismissed it. That is a false statement in the
        # one section written to prevent false statements.
        "operator_rejected_count": operator_rejected_count,
        "operator_rejected_by_reason": dict(operator_rejected_by_reason or {}),
        "operator_rejected_reason": (
            "A field inspector reviewed these and judged them not to be module "
            "defects — bare ground, specular glint, or crop-edge artifacts. "
            "They remain in the review queue."
        ) if operator_rejected_count else None,
        "suppressed_reason": (
            "Withheld because the artifact rejector scored them as probable "
            "ground, glint or array-edge signal rather than module defects. "
            "They remain in the review queue for adjudication."
        ) if suppressed_count else None,
        # Named so the report can say WHY, in the customer's terms rather than ours.
        "withheld_reason": (
            "Detected by a component that has not completed validation, so these "
            "findings are held for internal review and are not reported here."
        ) if withheld else None,
    }


def _load_site_cfg(site_dir: Path) -> dict:
    with open(site_dir / "site.toml", "rb") as f:
        return tomllib.load(f)


def _index_artifact_scores(analysis_dir: Path) -> dict:
    """``anomaly id -> artifact_score`` from the rich detection records.

    The score is produced per module at detect time and persisted on
    `solar_detections.json`; `ClassifiedAnomaly` does not carry it, so it is
    joined by id here — the same join `tnv.review_queue._index_solar_detections`
    makes for the queue.

    Missing file, malformed rows or absent scores all yield an empty/partial
    map, and an id with no score is KEPT by `suppression.is_suppressed`. A
    finding must never be suppressed because its score could not be read.
    """
    path = analysis_dir / "solar_detections.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return {}, {}
    if not isinstance(data, list):
        return {}, {}
    out: dict = {}
    versions: dict = {}
    for rec in data:
        if not isinstance(rec, dict):
            continue
        did = rec.get("detection_id")
        score = rec.get("artifact_score")
        if did and isinstance(score, (int, float)):
            out[str(did)] = float(score)
            versions[str(did)] = rec.get("artifact_rejector_version")
    return out, versions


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
    _apply_circuit_ceiling(raws, site_dir)

    # 1. Classify
    classified = classify(raws)

    # 1a. OPERATOR VERDICTS (D-BD3, 2026-08-25). Until this landed, an
    # adjudication was a training label and nothing else: the platform held 42
    # verdicts saying `bypass_diode` while the deliverable called those same
    # modules `warm_cell_monitor` at zero derate, with the contradiction visible
    # nowhere. Applied BEFORE the stage split and before pricing, so a
    # reclassified finding is delivered, withheld and costed as what the
    # inspector said it is. See docs/scoping/bypass-diode-band-2026-08-25.md.
    verdict_overlay = apply_verdicts(
        classified, load_site_adjudications(site_dir), _load_thresholds()
    )

    # Artifact scores live on the rich detection records, not on the classified
    # anomaly, so they are joined by id — the same join `tnv.review_queue` makes.
    artifact_scores, artifact_versions = _index_artifact_scores(site_dir / "analysis")
    # Drop any score a DIFFERENT rejector produced - a threshold is only valid
    # for the model whose scores it was measured on.
    artifact_scores = suppression.usable_scores(artifact_scores, artifact_versions)

    # 1b. DELIVERED vs WITHHELD, by the publishability of the component that
    # produced each finding.
    #
    # A run legitimately contains both now: uniform_anomaly and module_segmenter are
    # -prod (scope-limited to the validated site), while hotspot_unet stays
    # -candidate because it finds 0 of 39 marked hotspots. Only proven findings may
    # reach a customer — but the ones held back are NOT deleted: they stay in
    # analysis/ and the review queue, which is where adjudication happens.
    #
    # 🔴 The withheld set is what the report's coverage section is built from. A
    # deliverable that silently omits a whole fault class is worse than one that
    # never looked: the reader cannot tell the difference between "no hotspots
    # found" and "hotspots not reported".
    delivered, withheld = [], []
    for a in classified:
        # 🔴 An inspector's rejection outranks the stage gate. `tnv.verdicts`
        # already set the flag; honouring it here is what keeps a finding a
        # human called unreal out of the deliverable and out of the dollar
        # figure — withheld, never deleted, so the coverage statement still
        # counts it.
        if getattr(a, "withheld_from_deliverable", False):
            withheld.append(a)
            continue
        mv = a.model_version
        # No model_version at all = a hand-authored or Terra-era row, which this
        # gate has never covered. Treated as delivered, exactly as before.
        (delivered if mv is None or _is_publishable_model_version(mv)
         else withheld).append(a)
    # 1c. ARTIFACT SUPPRESSION. Of what survives the stage gate, withhold the
    # findings the rejector judges to be artifacts — ground, glint, array edges.
    # Measured on an unbiased random sample, 29.6% of a delivered queue is real;
    # at the accepted 5% real-defect cost that rises to 71.4%.
    #
    # Applied to `delivered` only: a finding already withheld for stage reasons
    # cannot be withheld harder, and scoring it again would double-count it in
    # the coverage statement.
    #
    # 🔴 Suppressed findings join `withheld`, they are NOT dropped. They stay in
    # analysis/ and in the review queue, and the coverage statement counts them
    # under their own reason. A gate that is too aggressive is invisible to
    # everyone — a suppressed finding is by definition not shown — so the only
    # protection is that it is always reported as suppressed.
    delivered, suppressed = suppression.annotate(delivered, artifact_scores)
    for a in suppressed:
        a.withheld_from_deliverable = True
    withheld.extend(suppressed)

    for a in withheld:
        a.withheld_from_deliverable = True

    # What promotion would cost: score the stage-withheld findings too, and
    # report the count without acting on it. Measured every run, so the gate is
    # never first exercised at scale on the day the detector goes -prod.
    would_suppress = suppression.count_suppressible(
        [a for a in withheld if a not in suppressed], artifact_scores
    )
    coverage = _coverage_statement(
        delivered, withheld,
        class_config=(_load_thresholds() or {}).get("anomaly_classes", {}),
        suppressed_count=len(suppressed),
        would_suppress_count=would_suppress,
        operator_rejected_count=verdict_overlay.rejected,
        operator_rejected_by_reason=verdict_overlay.rejected_by_reason,
    )

    # 2. Production loss
    nameplate = (cfg.get("loss_model") or {}).get("module_w_dc")
    if (not isinstance(nameplate, (int, float)) or isinstance(nameplate, bool)
            or nameplate <= 0):
        # 🔴 No default, ever. Every kW, MWh and $ figure in the report
        # multiplies by this number, and a default of 550 W sat silently
        # behind Permian's 405 W modules. A missing nameplate is a missing
        # fact about the site; say so and stop (owner's call 2026-10-20).
        raise OperatorFacingError(
            "This site has no module nameplate: [loss_model].module_w_dc is "
            "missing from site.toml, or is not a number above 0. Set it to the "
            "W DC per module from the module datasheet — in the app: open the "
            "customer record, fill 'Module nameplate (W DC)', save, and Submit "
            "the inspection again; or edit site.toml by hand — then run "
            "Analyze again. There is no default: every MW and $ figure in the "
            "report multiplies by it."
        )
    lm = LossModel(
        module_w_dc=float(nameplate),
        specific_yield_kwh_per_kw=float(cfg["loss_model"]["specific_yield_kwh_per_kw"]),
        tariff_usd_per_kwh=float(cfg["loss_model"]["tariff_usd_per_kwh"]),
        performance_ratio=float(cfg["loss_model"].get("performance_ratio", 0.83)),
        # 🔴 THIS LINE WAS MISSING, so `default_string_size` was documented as
        # "configurable per site" (production_loss.py) and read from config by
        # `scripts/regenerate_sample_report.py`, while the PIPELINE silently
        # used the dataclass default of 28 and ignored any site.toml value.
        # A config key nothing reads fails exactly like a correct one.
        default_string_size=int(
            cfg["loss_model"].get("default_string_size", 28)),
    )
    # Loss + summary describe what is DELIVERED. Pricing withheld findings would
    # put a dollar figure on output the platform is not willing to stand behind.
    compute_per_anomaly_loss(withheld, lm)          # still costed for the review queue
    delivered = compute_per_anomaly_loss(delivered, lm)
    classified = delivered + withheld               # analysis/ keeps everything
    # 🔴 The clean-bill sentence requires POSITIVE evidence that the detectors
    # ran. Without it, "no anomalies found" is what a crashed head looks like.
    _complete, _not_run = inspection_completeness(_read_detect_summary(site_dir))
    summary = summarize(delivered, lm,
                        inspection_complete=_complete, heads_not_run=_not_run,
                        # 🔴 A withheld finding is a finding, and an
                        # unscreened class is not a clean one. The whole
                        # coverage dict, not a scalar: one source for the
                        # number, so the lead sentence and the Scope section
                        # can never state different counts. See summarize().
                        coverage=coverage)
    summary["inspection_complete"] = _complete
    summary["heads_not_run"] = _not_run
    summary["coverage"] = coverage
    # 🔑 On the summary, not just in a log line. `loaded` sits beside `matched`
    # so an ORPHANED join — detection_id is a fresh uuid4 every detect run — is
    # visible in the artifact rather than only in whatever console saw the run.
    summary["operator_verdicts"] = verdict_overlay.as_dict()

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
    #
    # The dedup tolerance is derived from the run's RTK status (gap-review
    # C5) rather than always using the hardcoded default — see
    # tnv.cluster.derive_spatial_tolerance_m. tolerance_basis also drives
    # the non-RTK count label stamped into summary.json below.
    clusters, tolerance_basis = _apply_clustering(
        site_dir, cfg, classified, verdicts_matched=verdict_overlay.matched)

    # 3. Write JSON for report.py
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    anomalies_json = analysis_dir / "anomalies.json"
    summary_json = analysis_dir / "summary.json"
    anomalies_json.write_text(
        json.dumps([a.to_dict() for a in classified], indent=2),
        encoding="utf-8",
    )

    # Gap-review C5, item 3: label the anomaly count when its precision
    # depends on the dedup tolerance rather than a real RTK-derived one.
    # "no_rtk" / "mixed" are the tolerance-dependent statuses (see
    # tnv.cluster.derive_spatial_tolerance_m docstring); "rtk" and
    # "rtk_no_accuracy_sample" are genuine RTK fixes so are NOT labelled
    # non-RTK even when the accuracy-based formula couldn't be applied.
    # "unknown" (no detect_summary.json at all — Terra / hand-crafted
    # raw_anomalies.json path) is also left unlabelled: there is no RTK
    # signal to read, so claiming "non-RTK" would be a fabricated claim,
    # not an observed one.
    rtk_status = tolerance_basis.get("rtk_status", "unknown")
    summary["rtk_status"] = rtk_status
    summary["anomaly_count_caveat"] = (
        "non-RTK — tolerance-dependent" if rtk_status in ("no_rtk", "mixed") else None
    )
    # 🔴 PERSIST the count-stability measurement. It is computed inside
    # _apply_clustering and stuffed into `tolerance_basis` — which the audit emitter
    # FLATTENS to its basis string. So the figure was being calculated on every run
    # and then dropped on the floor: no run on disk carried one, which reads as "the
    # measurement has not shipped" rather than "it ships and is discarded". The
    # difference matters because the RTK gate's replacement is blocked on
    # accumulating exactly these numbers.
    #
    # summary.json is the right home: it is what the report, the dashboard and any
    # threshold derivation actually read. Absent stays absent — an empty run has no
    # stability, and a fabricated "0% variation" would read as perfectly stable.
    if tolerance_basis.get("count_stability") is not None:
        summary["count_stability"] = tolerance_basis["count_stability"]

    # 🔴 THE RECORDED CLAIM THE ADJUDICATION CORPUS RESTS ON. `analyze`
    # is where operator verdicts are read, and a verdict's `module_id` is a
    # POSITION IN A GRID that means nothing without the grid it belongs to.
    # `labels_carry_their_grid` (`tnv.claims`, #795/#798) checks both halves --
    # that the stamp is there, and that it still matches the grid this site
    # resolves today, which is what the trainer compares against before it
    # SKIPS a verdict. Measured 2026-09-01: 622 of 1,277 were unstamped, so the
    # guard could not run, and "no verdicts refused" read as "the grids agree"
    # when it meant "nobody asked".
    #
    # ⚠️ WARN, DO NOT BLOCK. The verdicts still describe real modules; what
    # is unsafe is TRAINING on them unexamined, and that is gated in the
    # trainer. Refusing to analyse a flight over a label-hygiene problem would
    # strand a deliverable for a fault in a different pipeline.
    try:
        from tnv.claims import check_all as _check_claims
        _label_claims = [c for c in _check_claims(site_dir)
                         if c.name == "labels_carry_their_grid"]
    except Exception:
        # A crashed checker is not a clean one. Recording nothing here would
        # leave `claim_findings: []` -- indistinguishable from "checked, fine".
        logger.exception("recorded-claims check failed; continuing")
        _label_claims = []
        summary["claim_findings"] = [{
            "claim": "labels_carry_their_grid", "status": "unknown",
            "ok": False, "evidence": {},
            "detail": "the claims check itself raised; the claim is UNKNOWN, "
                      "not established"}]
    if _label_claims:
        summary["claim_findings"] = [
            {"claim": c.name, "status": c.status, "detail": c.detail,
             "ok": c.ok, "evidence": c.evidence}
            for c in _label_claims
        ]
    for _c in _label_claims:
        if _c.status == "refuted":
            logger.warning("claim REFUTED -- %s: %s", _c.name, _c.detail)
        elif not _c.ok:
            # "We could not check" is not "we checked and it is fine".
            logger.info("claim not established -- %s: %s", _c.name, _c.detail)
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
    # 🔴 DELIVERED only. `classified` still holds the withheld findings — they are
    # in analysis/ and the review queue for adjudication — but a customer export
    # must contain nothing the platform will not stand behind.
    primary_only = [a for a in delivered if a.is_cluster_primary]
    exports = export_all(
        delivered,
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


def _read_detect_summary(site_dir: "Path") -> "dict | None":
    """``analysis/detect_summary.json``, or ``None`` when there isn't one.

    ``None`` means the Terra / hand-crafted ``raw_anomalies.json`` path, which
    ran no in-house detector — NOT "the detectors ran and found nothing".
    """
    p = Path(site_dir) / "analysis" / "detect_summary.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


#: Detector heads whose execution this module can positively verify from
#: ``detect_summary.json``. ⚠️ DELIBERATELY SHORT AND HONEST: it is the ONE head
#: that writes a self-identifying block. `by_head_key` and
#: `model_versions_would_have_used` both omit `uniform` entirely, so a reader
#: diffing "ran" against "should have run" cannot see it there.
_VERIFIABLE_HEADS = {"uniform": "module-outage / dead-string detector"}


def inspection_completeness(summary: "dict | None") -> "tuple[bool | None, list[str]]":
    """Did every head this function can check actually execute?

    Returns ``(complete, heads_not_run)``:

    * ``(True, [])``  — every verifiable head ran.
    * ``(False, [...])`` — a head demonstrably did not run; the names are for
      the customer-facing sentence.
    * ``(None, [])`` — no ``detect_summary.json``, so nothing can be
      established. The Terra / hand-crafted ``raw_anomalies.json`` path has no
      in-house detector at all.

    🔴 WHY THIS EXISTS. `tnv.production_loss.summarize` printed "Array is
    performing within expected thermal signature" whenever nothing was
    classified — including when a detector silently contributed nothing. Block
    085 was analysed on 2026-07-30, a day before ``uniform_anomaly.py`` was
    committed; its ``detect_summary.json`` has NO ``uniform_warm`` key and no
    ``uniform_anomaly`` in ``model_versions``. Its zero outages was never a
    measurement, and for a month it read as one.

    ⚠️ ``None`` IS NOT ``True``. The caller must refuse the clean bill on
    ``None`` as firmly as on ``False`` — "we could not establish that we
    looked" is not "we looked and it was fine". This is the same rule
    :func:`tnv.lattice_check.assess_lattice` follows by returning ``None``
    rather than a passing verdict.

    ⚠️ SCOPE. A ``True`` here means *the heads listed in `_VERIFIABLE_HEADS`
    ran*, not *the inspection was complete in every sense*. It cannot see a
    head that produces no self-identifying artifact.
    """
    if not isinstance(summary, dict):
        return None, []
    not_run: list[str] = []
    if "uniform" in _VERIFIABLE_HEADS:
        uw = summary.get("uniform_warm", _ABSENT)
        # ABSENT  -> the head did not exist in the build that produced this run
        # None     -> it was skipped, or its post-pass raised
        # dict     -> it ran, whatever it found
        if not isinstance(uw, dict):
            not_run.append(_VERIFIABLE_HEADS["uniform"])
    return (not not_run), not_run


#: Sentinel so a MISSING key and an explicit ``null`` stay distinguishable —
#: they mean different things (never built vs ran and failed) even though both
#: are "did not run".
_ABSENT = object()


def _read_rtk_info(site_dir: Path) -> dict | None:
    """Read the ``rtk`` block from ``analysis/detect_summary.json``
    (written by :func:`tnv.detect._summarize_rtk`) if present.

    Returns ``None`` on a missing/malformed/keyless summary — the Terra /
    hand-crafted ``raw_anomalies.json`` path has no in-house detector and
    so no per-frame RTK signal was ever captured; the caller
    (:func:`tnv.cluster.derive_spatial_tolerance_m`) treats ``None`` the
    same as ``status="unknown"`` rather than fabricating one.

    The implementation moved to :func:`tnv.cluster.read_rtk_info` when the
    year-over-year panel needed it too; this stays as the module-local name
    the analyze pipeline and its tests already call.
    """
    return read_rtk_info(site_dir)


def _apply_clustering(
    site_dir: Path,
    cfg: dict,
    classified: list[ClassifiedAnomaly],
    verdicts_matched: int = 0,
) -> tuple[list[ClusteredAnomaly], dict]:
    """Cluster *classified* in place + emit
    ``analysis.anomalies_clustered`` (event #35).

    The dedup ``spatial_tolerance_m`` is derived per run from the site's
    RTK status (gap-review C5) via
    :func:`tnv.cluster.derive_spatial_tolerance_m`, reading the ``rtk``
    block :func:`tnv.detect._summarize_rtk` writes into
    ``analysis/detect_summary.json``. A run with no detect_summary.json
    (Terra / hand-crafted path) or no ``rtk`` block falls back to
    :data:`tnv.cluster.NO_RTK_SPATIAL_TOLERANCE_M`, which is numerically
    identical to the pre-C5 hardcoded default — existing fixtures/tests
    without a detect_summary.json see unchanged clustering behaviour.

    Best-effort throughout. Cluster computation is pure-Python; the
    only failure path is the audit emit which is caught + logged.
    The cluster pass itself mutates anomalies in place via
    :func:`tnv.cluster.cluster_anomalies` (stamps cluster_id +
    cluster_size on every record) so the JSON write picks up the
    stamps automatically.

    Returns ``(clusters, tolerance_basis)`` — *clusters* is ``[]`` on a
    clustering failure (matches the pre-C5 contract); *tolerance_basis*
    is always the dict :func:`derive_spatial_tolerance_m` returned (even
    on clustering failure) so ``tnv.analyze.run`` can still stamp the
    non-RTK count label onto ``summary.json``.
    """
    rtk_info = _read_rtk_info(site_dir)
    # Per-site module width (site.toml [array].module_width_m), None -> the
    # platform default, so a site without the key clusters exactly as before.
    spatial_tolerance_m, tolerance_basis = derive_spatial_tolerance_m(
        rtk_info, read_module_width_m(site_dir))

    try:
        clusters = cluster_anomalies(classified, spatial_tolerance_m=spatial_tolerance_m)
    except Exception:  # pragma: no cover — clusterer is pure-Python
        return [], tolerance_basis

    # How far the count moves across this run's position uncertainty. REPORTED, not
    # gated — see tnv/count_stability.py for why the threshold is deliberately not
    # applied in the change that first measures the thing. Best-effort: a reporting
    # statistic must never be able to fail an analyze run.
    #
    # `classified` here is delivered + withheld, every class. assess_count_stability
    # narrows it to the REPORTABLE population itself (D-CS2, 2026-08-12) rather than
    # being handed a pre-filtered list, so the label it stamps and the filter it
    # applied can never disagree. Clustering above still runs over everything — every
    # anomaly needs a cluster_id, including the monitor tier.
    try:
        from tnv.count_stability import assess_count_stability

        stability = assess_count_stability(
            classified,
            tolerance_m=spatial_tolerance_m,
            tolerance_basis=tolerance_basis,
            cluster_fn=cluster_anomalies,
        )
        if stability is not None:
            block = stability.to_dict()
            # 🔑 SELF-IDENTIFYING. Operator verdicts move this population —
            # measured on block 087, 1,551 -> 1,583 (+2%) as 50 findings leave
            # the monitor tier and 18 become Reject-severity. Small, but a
            # stored measurement whose population shifted must SAY so, or a
            # later comparison silently mixes two different populations under
            # one `REPORTABLE_POPULATION` label. Renaming the population would
            # invalidate every prior run for a 2% change; recording the cause
            # does not. (Same hazard the emitter change hit at +49%.)
            block["operator_verdicts_matched"] = verdicts_matched
            tolerance_basis = {**tolerance_basis, "count_stability": block}
    except Exception:
        logger.debug("count-stability assessment skipped", exc_info=True)

    _emit_clustered(site_dir, cfg, classified, clusters, spatial_tolerance_m, tolerance_basis)
    return clusters, tolerance_basis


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
        "criteria), re-run the inspection (`python -m tnv run <site_dir>`)"
        " and the exports will land in deliverable/.\n\n"
        "There is no `tnv analyze` subcommand. This text used to name one,"
        " so the one instruction in this file could not be followed.\n",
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
    spatial_tolerance_m: float,
    tolerance_basis: dict,
) -> None:
    """Best-effort audit emit for ``analysis.anomalies_clustered``.

    *spatial_tolerance_m* + *tolerance_basis* (gap-review C5) are the
    values :func:`tnv.cluster.derive_spatial_tolerance_m` returned for
    this run — carried into ``details`` so compliance can see not just
    the tolerance a run clustered at, but WHY (RTK-accuracy-derived vs
    the non-RTK policy default vs unknown).
    """
    if not clusters:
        return
    cluster_count = len(clusters)
    total_anomalies = len(classified)
    max_cluster_size = max((c.cluster_size for c in clusters), default=0)
    avg_cluster_size = (
        total_anomalies / cluster_count if cluster_count else 0.0
    )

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
                "spatial_tolerance_m": spatial_tolerance_m,
                "tolerance_basis": tolerance_basis.get("tolerance_basis"),
                "rtk_status": tolerance_basis.get("rtk_status"),
                "rtk_pose_count": tolerance_basis.get("pose_count"),
                "aggregate_horizontal_accuracy_m": tolerance_basis.get(
                    "aggregate_horizontal_accuracy_m"
                ),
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
        # 🔴 A run flown on the SAME DATE is not a prior INSPECTION — it is another
        # segment of this one. Block 072 and block 085 each have three site dirs
        # sharing a location_id AND a flight.date, because one block was flown in
        # three passes within the hour. Matching against those would stamp
        # `prior_run_match` on defects seen twice in sixty minutes, and that field
        # reads on a customer report as "also present at the previous inspection" —
        # i.e. a persistent fault. Requiring a strictly earlier date is what makes
        # the label mean what it says.
        current_date = _flight_date(cfg)
        if current_date is not None:
            prior_runs = [
                r for r in prior_runs
                if r.flight_date is not None and r.flight_date < current_date
            ]
        if prior_runs:
            prior_run = prior_runs[-1]

    # Year-over-year matching spans TWO inspections, so the tolerance has to cover
    # both years' position error, not just this one's (RTK-tier scope, PR-1). Falls
    # through to the historical default when either side's RTK signal is unreadable.
    yoy_kwargs: dict = {}
    yoy_basis: dict | None = None
    if prior_run is not None:
        try:
            from .cluster import yoy_tolerance_for_pair

            tol, yoy_basis = yoy_tolerance_for_pair(
                site_dir, prior_run.site_dir)
            yoy_kwargs["spatial_tolerance_m"] = tol
        except Exception:
            # The fallback itself is DESIGNED (see the docstring above), but it used
            # to be invisible: a bare `pass` dropped the run onto the historical 5.0 m
            # default with no log and no record. 5.0 m is ~4 module widths, so a
            # silently-widened tolerance can match this year's fault to the wrong
            # module — and `prior_run_match` reads on a customer report as "also
            # present at the previous inspection".
            #
            # Note derive_spatial_tolerance_m already handles absent/unreadable RTK
            # info by falling back internally, so reaching this handler means a BUG,
            # not a data condition. Warn, do not raise: a tolerance derivation must
            # not take down an analyze run.
            logger.warning(
                "year-over-year tolerance derivation failed; falling back to the "
                "historical default. Matches are being made at a wider tolerance "
                "than this pair of flights warrants.",
                exc_info=True,
            )
            yoy_basis = {"yoy_basis": "historical_default_after_error"}

    stats = tag_repeat_anomalies(classified, prior_run, **yoy_kwargs)
    _emit_repeat_matched(site_dir, cfg, stats, yoy_basis)
    return stats


def _flight_date(cfg: dict):
    """``[flight].date`` as a date, or None when absent/unparseable."""
    from datetime import date as _date
    raw = (cfg.get("flight") or {}).get("date")
    if isinstance(raw, _date):
        return raw
    try:
        from datetime import datetime as _dt
        return _dt.strptime(str(raw), "%Y-%m-%d").date()
    except Exception:
        return None


def _find_repo_root(site_dir: Path) -> Path | None:
    """Walk up from *site_dir* until a ``sites/`` sibling appears."""
    for parent in [site_dir.parent, *site_dir.parents]:
        if (parent / "sites").is_dir():
            return parent
    return None


def _emit_repeat_matched(
    site_dir: Path, cfg: dict, stats: TaggingStats,
    yoy_basis: dict | None = None,
) -> None:
    """Best-effort audit emit. Catches all exceptions so an audit-log
    write failure never breaks the analyze pipeline.

    ``yoy_basis`` is the tolerance provenance from
    :func:`tnv.cluster.derive_yoy_tolerance_m` — both years' RTK status and the
    combined tolerance the match counts were produced at. It was previously computed
    and discarded, which left the audit trail recording HOW MANY anomalies matched
    with no record of the distance threshold that decided it. A match count is not
    interpretable without its tolerance: the same two flights yield very different
    counts at 1.13 m and at 5 m."""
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
                **(yoy_basis or {}),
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
