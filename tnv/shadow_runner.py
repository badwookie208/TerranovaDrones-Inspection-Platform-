"""``tnv shadow`` — run the in-house-vs-Terra shadow comparison on one flight.

Phase 0 of the train-detectors arc, the *runner* that ties the pieces together:

  1. load the in-house detector's anomalies from ``analysis/raw_anomalies.json``
     (produced by a prior ``tnv detect``),
  2. parse DJI Terra's anomalies from a Terra output folder (``tnv.terra_ingest``,
     the operator-side port of the backend parser),
  3. compare them with :func:`tnv.shadow.compare_detections` (Terra as the
     reference oracle),
  4. write ``analysis/shadow_comparison.json`` and emit a
     ``shadow.comparison_written`` audit event.

This surfaces NOTHING to a customer — it is an internal measurement instrument
that tells us how close the (non-``prod``) in-house detector is to Terra. It is
opt-in: a normal ``tnv detect`` / ``tnv analyze`` run does not touch it.

The comparison runs against **all** Terra defects, including non-thermal ones
(string outage, soiling) that carry no ΔT and that the hotspot-only in-house
detector structurally cannot find. Those are honestly counted as ``only_terra``
misses — the record breaks the misses down by defect type and flags how many are
non-thermal, so the recall number is interpretable rather than silently dragged
down by out-of-scope classes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tnv.analyze import _load_raw_anomalies
from tnv.audit_log import emit as _audit_emit
from tnv.classify import RawAnomaly
from tnv.shadow import DEFAULT_TOLERANCE_M, ShadowComparison, compare_detections
from tnv.terra_ingest import parse_defects, scan_terra_folder

#: Written next to ``detect_summary.json`` in the site's ``analysis/`` dir.
SHADOW_COMPARISON_FILENAME = "shadow_comparison.json"


def _terra_to_raw_anomalies(
    defects: list,
) -> tuple[list[RawAnomaly], dict[str, str]]:
    """Adapt Terra ``ParsedDefect`` records to the ``RawAnomaly`` shape the
    comparison core reads, plus an ``id -> terra_type`` map kept aside (RawAnomaly
    has no type field) for the ``only_terra`` breakdown.

    ``id`` is Terra's ``external_id`` when present, else a stable ``terra-{i}``.
    ``delta_t_c`` passes ``delta_temp_c`` through verbatim — ``None`` for
    non-thermal defects — so the core never sees a fabricated ΔT.
    """
    out: list[RawAnomaly] = []
    types: dict[str, str] = {}
    for i, d in enumerate(defects):
        rid = d.external_id if d.external_id else f"terra-{i}"
        out.append(
            RawAnomaly(
                id=rid,
                lat=d.latitude,
                lon=d.longitude,
                delta_t_c=d.delta_temp_c,  # may be None (non-thermal defect)
            )
        )
        types[rid] = d.terra_type or "unknown"
    return out, types


def _read_detect_meta(analysis_dir: Path) -> dict:
    """Best-effort read of ``detect_summary.json`` for the run identity
    (tenant/site/mission) + model versions. Returns ``{}`` if absent/malformed;
    the caller degrades gracefully (skips the audit event, empty model list)."""
    summary_path = analysis_dir / "detect_summary.json"
    try:
        return json.loads(summary_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, OSError):
        return {}


def _emit_comparison_written(
    site_dir: Path,
    meta: dict,
    cmp: ShadowComparison,
    non_thermal_only_terra: int,
) -> None:
    """Emit the ``shadow.comparison_written`` audit event. Best-effort: a missing
    run identity or a logging hiccup must never fail the comparison itself
    (the JSON record is already written by the time this is called)."""
    tenant_id = meta.get("tenant_id")
    site_id = meta.get("site_id")
    mission_id = meta.get("mission_id")
    if not (tenant_id and site_id and mission_id):
        return
    try:
        _audit_emit(
            site_dir=site_dir,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            domain="solar",
            actor="tnv.shadow.run",
            event_type="shadow.comparison_written",
            severity="info",
            details={
                "n_in_house": cmp.n_in_house,
                "n_terra": cmp.n_terra,
                "n_matched": cmp.n_matched,
                "n_delta_comparable": cmp.n_delta_comparable,
                "precision_vs_terra": cmp.precision_vs_terra,
                "recall_vs_terra": cmp.recall_vs_terra,
                "non_thermal_only_terra": non_thermal_only_terra,
                "tolerance_m": cmp.tolerance_m,
            },
        )
    except Exception:  # noqa: BLE001 — audit must never break the run
        pass


def run(
    site_dir: Path | str,
    terra_folder: Path | str,
    *,
    tolerance_m: float = DEFAULT_TOLERANCE_M,
) -> dict:
    """Compare in-house detections against Terra on one flight, write the record.

    :param site_dir: an operator site directory that already has
        ``analysis/raw_anomalies.json`` (run ``tnv detect`` first).
    :param terra_folder: a DJI Terra output folder (``defects.csv`` + orthos).
    :param tolerance_m: spatial match tolerance passed to the comparison core.
    :returns: a small summary dict (also printed by the CLI).
    :raises FileNotFoundError: if the in-house detections or the Terra folder are
        missing (the comparison is meaningless without both).
    """
    site_dir = Path(site_dir)
    analysis_dir = site_dir / "analysis"
    raw_path = analysis_dir / "raw_anomalies.json"
    if not raw_path.is_file():
        raise FileNotFoundError(
            f"No in-house detections at {raw_path}. "
            f"Run `tnv detect {site_dir}` before `tnv shadow`."
        )
    in_house = _load_raw_anomalies(raw_path)

    terra_defects = parse_defects(scan_terra_folder(Path(terra_folder)))
    terra, terra_types = _terra_to_raw_anomalies(terra_defects)

    cmp = compare_detections(in_house, terra, tolerance_m=tolerance_m)

    # Break the Terra-only misses down by defect type, and count how many are
    # non-thermal (no ΔT) — i.e. structurally out of scope for a hotspot detector
    # rather than a genuine miss. Keeps recall interpretable.
    terra_dt = {r.id: r.delta_t_c for r in terra}
    only_terra_by_type: dict[str, int] = {}
    non_thermal_only_terra = 0
    for tid in cmp.only_terra:
        t = terra_types.get(tid, "unknown")
        only_terra_by_type[t] = only_terra_by_type.get(t, 0) + 1
        if terra_dt.get(tid) is None:
            non_thermal_only_terra += 1

    meta = _read_detect_meta(analysis_dir)

    record = {
        **cmp.to_dict(),
        "in_house_model_versions": meta.get("model_versions", []),
        "terra_folder": str(Path(terra_folder)),
        "only_terra_by_type": only_terra_by_type,
        "non_thermal_only_terra": non_thermal_only_terra,
    }

    analysis_dir.mkdir(parents=True, exist_ok=True)
    out_path = analysis_dir / SHADOW_COMPARISON_FILENAME
    out_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    _emit_comparison_written(site_dir, meta, cmp, non_thermal_only_terra)

    return {
        "shadow_comparison_path": str(out_path),
        "n_in_house": cmp.n_in_house,
        "n_terra": cmp.n_terra,
        "n_matched": cmp.n_matched,
        "n_delta_comparable": cmp.n_delta_comparable,
        "precision_vs_terra": cmp.precision_vs_terra,
        "recall_vs_terra": cmp.recall_vs_terra,
        "non_thermal_only_terra": non_thermal_only_terra,
    }


def cli(argv: list[str] | None = None) -> int:
    """``python -m tnv shadow <site_dir> --terra <folder> [--tolerance-m N]``."""
    args = list(sys.argv[1:]) if argv is None else list(argv)
    parser = argparse.ArgumentParser(
        prog="python -m tnv shadow",
        description=(
            "Shadow-compare the in-house detector against DJI Terra on one "
            "flight (internal validation; nothing customer-facing)."
        ),
    )
    parser.add_argument(
        "site_dir",
        type=Path,
        help="Operator site dir with analysis/raw_anomalies.json (run `tnv detect` first).",
    )
    parser.add_argument(
        "--terra",
        dest="terra_folder",
        required=True,
        type=Path,
        help="DJI Terra output folder (defects.csv/.shp + orthomosaics).",
    )
    parser.add_argument(
        "--tolerance-m",
        dest="tolerance_m",
        type=float,
        default=DEFAULT_TOLERANCE_M,
        help=f"Spatial match tolerance in metres (default {DEFAULT_TOLERANCE_M}).",
    )
    ns = parser.parse_args(args)

    result = run(ns.site_dir, ns.terra_folder, tolerance_m=ns.tolerance_m)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
