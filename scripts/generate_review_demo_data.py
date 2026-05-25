from __future__ import annotations

"""
Generate plausible demo detection JSON files for the review UI smoke-test.

Writes to:
    sites/demo-review-2026-05-22/analysis/methane_detections.json
    sites/demo-review-2026-05-22/analysis/methane_summary.json
    sites/demo-review-2026-05-22/analysis/methane_review.json
    sites/demo-review-2026-05-22/analysis/solar_detections.json
    sites/demo-review-2026-05-22/analysis/detect_summary.json
    sites/demo-review-2026-05-22/analysis/solar_review.json
    sites/demo-review-2026-05-22/analysis/substation_detections.json
    sites/demo-review-2026-05-22/analysis/substation_summary.json
    sites/demo-review-2026-05-22/analysis/substation_review.json
    sites/demo-review-2026-05-22/analysis/agriculture_detections.json
    sites/demo-review-2026-05-22/analysis/agriculture_summary.json
    sites/demo-review-2026-05-22/analysis/agriculture_review.json

Records are constructed via the real dataclass constructors and serialised via
to_dict() so that field names match the locked schema exactly.

Review-state sidecars: ~30% approved, ~10% rejected, the rest are implicit
pending (no entry in the sidecar). Reviewer is "demo-operator" and timestamps
are consistent with the detection created_at_utc.

Run:
    python scripts/generate_review_demo_data.py
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Repo root on sys.path so the ml/tnv packages resolve.
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from shapely.geometry import Point, Polygon

# Domain record imports (the ONLY place the generator touches ml/).
from ml.inference.oil_gas.methane.record import MethaneDetection
from ml.inference.solar.thermal.record import SolarDetection
from ml.inference.substation.record import SubstationDetection
from ml.inference.agriculture.record import AgricultureDetection

# ---------------------------------------------------------------------------
# Common site identifiers and centroid anchor
# ---------------------------------------------------------------------------
TENANT_ID = "terranova-demo"
SITE_ID = "demo-review-2026-05-22"
MISSION_ID = "mission-demo-001"

# Midland TX — UTM 14N convention, WGS84 centroid anchor
BASE_LAT = 32.0
BASE_LON = -102.1

# 50 m in decimal degrees ≈ 0.00045° lat, 0.00054° lon at this latitude
HALF_DEG_LAT = 0.00045 / 2
HALF_DEG_LON = 0.00054 / 2


def _box(lat: float, lon: float) -> Polygon:
    """50 m × 50 m WGS84 bounding polygon centred on (lat, lon)."""
    return Polygon([
        (lon - HALF_DEG_LON, lat - HALF_DEG_LAT),
        (lon + HALF_DEG_LON, lat - HALF_DEG_LAT),
        (lon + HALF_DEG_LON, lat + HALF_DEG_LAT),
        (lon - HALF_DEG_LON, lat + HALF_DEG_LAT),
        (lon - HALF_DEG_LON, lat - HALF_DEG_LAT),
    ])


def _offset(i: int, step: float = 0.001) -> tuple[float, float]:
    """Return (lat_offset, lon_offset) for detection index i."""
    row = i // 4
    col = i % 4
    return BASE_LAT + row * step, BASE_LON + col * step


def _ts(i: int = 0) -> datetime:
    """Return a plausible created_at_utc datetime."""
    return datetime(2026, 5, 22, 10 + i, 0, 0, tzinfo=timezone.utc)


_PROV_BASE = {
    "tenant_id": TENANT_ID,
    "site_id": SITE_ID,
    "mission_id": MISSION_ID,
    "extractor_version": "ogi_extractor-0.1.0-candidate",
    "data_classification": "farmer_confidential",
}


# ---------------------------------------------------------------------------
# Methane
# ---------------------------------------------------------------------------

def _build_methane_detections() -> list[dict]:
    specs = [
        # (regulatory_class, leak_rate_kg_hr, confidence)
        ("super_emitter", 145.3, 0.91),
        ("high",          42.7,  0.82),
        ("medium",        12.4,  0.68),
        ("low",           3.1,   0.54),
        ("below_threshold", 0.04, 0.38),
    ]
    records = []
    for i, (reg_class, leak_rate, conf) in enumerate(specs):
        lat, lon = _offset(i)
        prov = {
            **_PROV_BASE,
            "extractor_version": "ogi_extractor-0.1.0-candidate",
            "source": "ogi",
        }
        rec = MethaneDetection(
            tenant_id=TENANT_ID,
            mission_id=MISSION_ID,
            site_id=SITE_ID,
            sensor_type="ogi",
            geometry=_box(lat, lon),
            confidence=conf,
            model_version="ogi_plume_unet-0.1.0-candidate",
            extraction_provenance=prov,
            crs="EPSG:4326",
            estimated_leak_rate_kg_hr=leak_rate,
            regulatory_class=reg_class,
            created_at_utc=_ts(i),
        )
        records.append(rec.to_dict())
    return records


def _build_methane_summary(detections: list[dict]) -> dict:
    by_reg = {}
    for d in detections:
        k = d.get("regulatory_class") or "unclassified"
        by_reg[k] = by_reg.get(k, 0) + 1
    model_versions = sorted({d["model_version"] for d in detections})
    return {
        "detection_count": len(detections),
        "total_extractions": 8,
        "by_sensor_type": {"ogi": len(detections)},
        "by_regulatory_class": by_reg,
        "extractor_versions": ["ogi_extractor-0.1.0-candidate"],
        "model_versions": model_versions,
        "model_version_would_have_used": "ogi_plume_unet-0.1.0-candidate",
        "tenant_id": TENANT_ID,
        "site_id": SITE_ID,
        "mission_id": MISSION_ID,
        "unpublishable": True,
        "unpublishable_reasons": [
            "Non-production model version(s) in detections: ['ogi_plume_unet-0.1.0-candidate']. "
            "Only -prod model versions may be delivered to customers.",
            "Non-production extractor version(s): ['ogi_extractor-0.1.0-candidate']. "
            "Upgrade to a production extractor before delivering results.",
        ],
        "quality_flags": [],
        "any_blocking_gate_fired": False,
        "completed_at_utc": "2026-05-22T12:00:00+00:00",
    }


# ---------------------------------------------------------------------------
# Solar
# ---------------------------------------------------------------------------

def _build_solar_detections() -> list[dict]:
    specs = [
        # (head_key,  pattern_hint,      delta_t_c, confidence)
        ("hotspot",  "single_cell",     18.5,  0.88),
        ("hotspot",  "hotspot_cluster", 22.3,  0.79),
        ("hotspot",  "full_module",     14.1,  0.65),
        ("pattern",  "full_string",     11.9,  0.72),
        ("pattern",  "sub_string",       8.4,  0.61),
        ("pattern",  "linear",           6.2,  0.55),
        ("soiling",  "random",          -1.8,  0.47),
        ("soiling",  "random",          -0.9,  0.33),
    ]
    records = []
    for i, (head_key, pattern_hint, delta_t_c, conf) in enumerate(specs):
        lat, lon = _offset(i, step=0.0008)
        prov = {
            **_PROV_BASE,
            "extractor_version": "solar_extractor-0.2.0-candidate",
            "source_type": "rjpeg_frame",
        }
        rec = SolarDetection(
            tenant_id=TENANT_ID,
            mission_id=MISSION_ID,
            site_id=SITE_ID,
            source_type="rjpeg_frame",
            geometry=_box(lat, lon),
            delta_t_c=delta_t_c,
            confidence=conf,
            pattern_hint=pattern_hint,
            model_version="hotspot_unet-0.2.0-candidate",
            head_key=head_key,
            extraction_provenance=prov,
            crs="EPSG:4326",
            peak_temp_c=BASE_LAT + delta_t_c,   # plausible absolute temp
            baseline_temp_c=float(BASE_LAT),
            module_id=f"M-{i + 1:04d}",
            inverter_id=f"INV-{(i // 4) + 1}",
            string_id=f"STR-{(i // 2) + 1}",
            created_at_utc=_ts(i),
        )
        records.append(rec.to_dict())
    return records


def _build_solar_summary(detections: list[dict]) -> dict:
    by_head: dict[str, int] = {}
    by_pattern: dict[str, int] = {}
    for d in detections:
        k = d.get("head_key", "unknown")
        by_head[k] = by_head.get(k, 0) + 1
        p = d.get("pattern_hint", "unknown")
        by_pattern[p] = by_pattern.get(p, 0) + 1
    model_versions = sorted({d["model_version"] for d in detections})
    return {
        "detection_count": len(detections),
        "raw_anomaly_count": len(detections),
        "total_extractions": 12,
        "by_head_key": {
            "hotspot": by_head.get("hotspot", 0),
            "pattern": by_head.get("pattern", 0),
            "soiling": by_head.get("soiling", 0),
        },
        "by_pattern_hint": by_pattern,
        "extractor_versions": ["solar_extractor-0.2.0-candidate"],
        "model_versions": model_versions,
        "model_versions_would_have_used": {
            "hotspot": "hotspot_unet-0.2.0-candidate",
            "pattern": "pattern_cnn-0.1.0-candidate",
            "soiling": "soiling_head-0.1.0-candidate",
        },
        "tenant_id": TENANT_ID,
        "site_id": SITE_ID,
        "mission_id": MISSION_ID,
        "unpublishable": True,
        "unpublishable_reasons": [
            "Non-production model version(s) in detections: ['hotspot_unet-0.2.0-candidate']. "
            "Only -prod model versions may be delivered to customers.",
            "Non-production extractor version(s): ['solar_extractor-0.2.0-candidate']. "
            "Upgrade to a production extractor before delivering results.",
        ],
        "quality_flags": [],
        "any_blocking_gate_fired": False,
        "completed_at_utc": "2026-05-22T12:05:00+00:00",
    }


# ---------------------------------------------------------------------------
# Substation
# ---------------------------------------------------------------------------

def _build_substation_detections() -> list[dict]:
    specs = [
        # (component_class,       component_material, head_key,         severity_tier, peak_temp_c, delta_t_phase_c, delta_t_ambient_c, conf)
        ("bushing",              "porcelain",         "thermal_anomaly", "critical",    98.4,        45.2,           62.1,  0.93),
        ("transformer_radiator", "steel",             "thermal_anomaly", "major",       72.1,        22.8,           38.4,  0.81),
        ("breaker",              "oil_insulated",     "thermal_anomaly", "minor",       54.3,        11.2,           21.0,  0.67),
        ("insulator",            "porcelain",         "corona",          "monitor",     None,        None,           None,  0.74),
        ("conductor",            "aluminum",          "thermal_anomaly", "none",        41.8,         3.1,           10.5,  0.52),
        ("ct_pt",                "epoxy",             "component",       None,          None,        None,           None,  0.61),
    ]
    records = []
    for i, (comp_class, comp_mat, head_key, sev_tier, peak_t, dt_phase, dt_amb, conf) in enumerate(specs):
        lat, lon = _offset(i, step=0.0006)
        prov = {
            **_PROV_BASE,
            "extractor_version": "substation_extractor-0.1.0-candidate",
            "modality": "thermal_radiometric",
        }
        rec = SubstationDetection(
            tenant_id=TENANT_ID,
            mission_id=MISSION_ID,
            site_id=SITE_ID,
            modality="thermal_radiometric",
            bay_id=f"Bay {i + 1} / 138kV / Breaker {i + 1}-{i + 3}",
            bay_name=f"Bay {i + 1}",
            voltage_level_kv=138.0,
            component_class=comp_class,
            component_material=comp_mat,
            geometry=_box(lat, lon),
            confidence=conf,
            nerc_cip_classification="public",
            model_version="component_classifier-0.1.0-candidate",
            head_key=head_key,
            extraction_provenance=prov,
            peak_temp_c=peak_t,
            phase_reference_temp_c=(peak_t - dt_phase) if dt_phase is not None and peak_t is not None else None,
            delta_t_phase_c=dt_phase,
            delta_t_ambient_c=dt_amb,
            discharge_intensity=(0.72 if head_key == "corona" else None),
            severity_tier=sev_tier,
            crs="EPSG:4326",
            created_at_utc=_ts(i),
        )
        records.append(rec.to_dict())
    return records


def _build_substation_summary(detections: list[dict]) -> dict:
    by_modality: dict[str, int] = {}
    by_head: dict[str, int] = {}
    by_comp: dict[str, int] = {}
    by_tier: dict[str, int] = {}
    by_nerc: dict[str, int] = {}
    for d in detections:
        k = d.get("modality", "unknown")
        by_modality[k] = by_modality.get(k, 0) + 1
        h = d.get("head_key", "unknown")
        by_head[h] = by_head.get(h, 0) + 1
        c = d.get("component_class", "unknown")
        by_comp[c] = by_comp.get(c, 0) + 1
        t = d.get("severity_tier") or "unclassified"
        by_tier[t] = by_tier.get(t, 0) + 1
        n = d.get("nerc_cip_classification", "unknown")
        by_nerc[n] = by_nerc.get(n, 0) + 1
    model_versions = sorted({d["model_version"] for d in detections})
    return {
        "detection_count": len(detections),
        "total_extractions": 10,
        "any_blocking_gate_fired": False,
        "by_modality": by_modality,
        "by_head_key": by_head,
        "by_component_class": by_comp,
        "by_severity_tier": by_tier,
        "by_nerc_cip_classification": by_nerc,
        "extractor_versions": ["substation_extractor-0.1.0-candidate"],
        "model_versions": model_versions,
        "model_versions_would_have_used": {
            "component": "component_classifier-0.1.0-candidate",
            "thermal_anomaly": "component_classifier-0.1.0-candidate",
            "corona": "component_classifier-0.1.0-candidate",
            "vegetation": "component_classifier-0.1.0-candidate",
        },
        "tenant_id": TENANT_ID,
        "site_id": SITE_ID,
        "mission_id": MISSION_ID,
        "modality": "thermal_radiometric",
        "unpublishable": True,
        "unpublishable_reasons": [
            "Non-production model version(s) in detections: ['component_classifier-0.1.0-candidate']. "
            "Only -prod model versions may be delivered to customers.",
            "Non-production extractor version(s): ['substation_extractor-0.1.0-candidate']. "
            "Upgrade to a production extractor before delivering results.",
        ],
        "quality_flags": [],
        "completed_at_utc": "2026-05-22T12:10:00+00:00",
    }


# ---------------------------------------------------------------------------
# Agriculture
# ---------------------------------------------------------------------------

def _build_agriculture_detections() -> list[dict]:
    specs = [
        # (vigor_class, mean_ndvi, ndvi_deficit, severity, conf)
        ("low",    0.28, -0.31, "high",    0.87),
        ("low",    0.31, -0.28, "high",    0.75),
        ("medium", 0.52, -0.07, "medium",  0.63),
        ("high",   0.71,  0.12, "none",    0.81),
        ("none",   0.19, -0.40, "high",    0.59),
    ]
    records = []
    for i, (vigor, ndvi, ndvi_def, severity, conf) in enumerate(specs):
        lat, lon = _offset(i, step=0.0012)
        prov = {
            **_PROV_BASE,
            "extractor_version": "ag_extractor-0.1.0-candidate",
            "modality": "multispectral",
            "data_classification": "farmer_confidential",
        }
        rec = AgricultureDetection(
            tenant_id=TENANT_ID,
            mission_id=MISSION_ID,
            site_id=SITE_ID,
            modality="multispectral",
            crop_type="corn",
            geometry=_box(lat, lon),
            head_key="crop_stress",
            confidence=conf,
            data_classification="farmer_confidential",
            model_version="crop_stress_segmenter-0.1.0-candidate",
            extraction_provenance=prov,
            field_name="Field A",
            growth_stage_bbch=65,
            growth_stage_label="flowering",
            crs="EPSG:4326",
            area_acres=2.3 + i * 0.4,
            vigor_class=vigor,
            mean_ndvi=ndvi,
            mean_ndre=ndvi * 0.9,
            ndvi_deficit_vs_field_median=ndvi_def,
            severity=severity,
            created_at_utc=_ts(i),
        )
        records.append(rec.to_dict())
    return records


def _build_agriculture_summary(detections: list[dict]) -> dict:
    by_head: dict[str, int] = {}
    by_vigor: dict[str, int] = {}
    by_weed: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_data_class: dict[str, int] = {}
    for d in detections:
        h = d.get("head_key", "unknown")
        by_head[h] = by_head.get(h, 0) + 1
        v = d.get("vigor_class") or "none"
        by_vigor[v] = by_vigor.get(v, 0) + 1
        w = d.get("weed_class") or "none"
        by_weed[w] = by_weed.get(w, 0) + 1
        s = d.get("severity") or "none"
        by_severity[s] = by_severity.get(s, 0) + 1
        dc = d.get("data_classification", "unknown")
        by_data_class[dc] = by_data_class.get(dc, 0) + 1
    model_versions = sorted({d["model_version"] for d in detections})
    return {
        "detection_count": len(detections),
        "total_extractions": 7,
        "any_blocking_gate_fired": False,
        "modality": "multispectral",
        "by_head_key": by_head,
        "by_vigor_class": by_vigor,
        "by_weed_class": by_weed,
        "by_severity": by_severity,
        "by_data_classification": by_data_class,
        "total_plant_count": 0,
        "total_area_acres_scanned": round(sum(d.get("area_acres") or 0.0 for d in detections), 4),
        "extractor_versions": ["ag_extractor-0.1.0-candidate"],
        "model_versions": model_versions,
        "model_versions_would_have_used": {
            "crop_stress": "crop_stress_segmenter-0.1.0-candidate",
            "plant_count": "plant_count_counter-0.1.0-candidate",
            "weed": "weed_classifier-0.1.0-candidate",
        },
        "tenant_id": TENANT_ID,
        "site_id": SITE_ID,
        "mission_id": MISSION_ID,
        "field_name": "Field A",
        "crop_type": "corn",
        "growth_stage_bbch": 65,
        "growth_stage_label": "flowering",
        "unpublishable": True,
        "unpublishable_reasons": [
            "Non-production model version(s) in detections: ['crop_stress_segmenter-0.1.0-candidate']. "
            "Only -prod model versions may be delivered to customers.",
            "Non-production extractor version(s): ['ag_extractor-0.1.0-candidate']. "
            "Upgrade to a production extractor before delivering results.",
        ],
        "quality_flags": [],
        "row_geometry_supplied": False,
        "completed_at_utc": "2026-05-22T12:15:00+00:00",
    }


# ---------------------------------------------------------------------------
# Review-state sidecar generator
# ---------------------------------------------------------------------------

_DEMO_REVIEWER = "demo-operator"
_REVIEW_SCHEMA_VERSION = 1


def _build_review_sidecar(
    detections: list[dict],
    summary: dict,
) -> dict:
    """
    Build a _review.json sidecar for the given detections.

    Assignment:
      - First 30% (rounded) of detections by index → "approved"
      - Next 10% (rounded) → "rejected"
      - Remainder → no entry (implicit "pending")

    Timestamps are derived from each detection's created_at_utc to ensure
    the sidecar looks plausibly consistent with the detection data.

    The detection JSON files are NOT modified by this function.
    """
    n = len(detections)
    n_approved = max(1, round(n * 0.30))
    n_rejected = max(1, round(n * 0.10))

    states: dict[str, dict] = {}

    for i, det in enumerate(detections):
        det_id = det.get("detection_id", "")
        if not det_id:
            continue

        # Derive a plausible review timestamp: detection time + 1 hour.
        created_raw = det.get("created_at_utc", "2026-05-22T10:00:00+00:00")
        try:
            created_dt = datetime.fromisoformat(str(created_raw).replace("Z", "+00:00"))
        except ValueError:
            created_dt = datetime(2026, 5, 22, 10, 0, 0, tzinfo=timezone.utc)
        reviewed_dt = created_dt.replace(hour=min(created_dt.hour + 1, 23))
        reviewed_at = reviewed_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        if i < n_approved:
            states[det_id] = {
                "status": "approved",
                "reviewer": _DEMO_REVIEWER,
                "reviewed_at_utc": reviewed_at,
                "notes": "Confirmed defect — included in customer report.",
                "history": [],
            }
        elif i < n_approved + n_rejected:
            # Rejected detections get a single prior "pending" history entry
            # to demonstrate the history-accumulation feature.
            pending_at = created_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            states[det_id] = {
                "status": "rejected",
                "reviewer": _DEMO_REVIEWER,
                "reviewed_at_utc": reviewed_at,
                "notes": "False positive — background thermal variation only.",
                "history": [
                    {
                        "status": "pending",
                        "reviewer": "",
                        "reviewed_at_utc": pending_at,
                        "notes": "",
                    }
                ],
            }
        # else: no entry → implicit "pending"

    return {
        "site_id": summary.get("site_id", ""),
        "tenant_id": summary.get("tenant_id", ""),
        "mission_id": summary.get("mission_id", ""),
        "schema_version": _REVIEW_SCHEMA_VERSION,
        "states": states,
    }


def _write_review_sidecar(
    analysis_dir: Path,
    domain: str,
    detections: list[dict],
    summary: dict,
) -> None:
    """Write the sidecar review JSON for a domain. Atomic: tmp then os.replace."""
    doc = _build_review_sidecar(detections, summary)
    sidecar_path = analysis_dir / f"{domain}_review.json"
    tmp_path = sidecar_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(doc, indent=2, sort_keys=False), encoding="utf-8")
    os.replace(tmp_path, sidecar_path)
    n_approved = sum(1 for v in doc["states"].values() if v["status"] == "approved")
    n_rejected = sum(1 for v in doc["states"].values() if v["status"] == "rejected")
    n_pending = len(detections) - n_approved - n_rejected
    print(
        f"Wrote {domain}_review.json: {n_approved} approved, "
        f"{n_rejected} rejected, {n_pending} pending (implicit)."
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    site_dir = _REPO_ROOT / "sites" / "demo-review-2026-05-22"
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    # -- Methane --
    methane_dets = _build_methane_detections()
    (analysis_dir / "methane_detections.json").write_text(
        json.dumps(methane_dets, indent=2, default=str), encoding="utf-8"
    )
    methane_sum = _build_methane_summary(methane_dets)
    (analysis_dir / "methane_summary.json").write_text(
        json.dumps(methane_sum, indent=2), encoding="utf-8"
    )
    print(f"Wrote {len(methane_dets)} methane detections.")
    _write_review_sidecar(analysis_dir, "methane", methane_dets, methane_sum)

    # -- Solar --
    solar_dets = _build_solar_detections()
    (analysis_dir / "solar_detections.json").write_text(
        json.dumps(solar_dets, indent=2, default=str), encoding="utf-8"
    )
    solar_sum = _build_solar_summary(solar_dets)
    # Solar summary file is detect_summary.json (matches tnv/detect.py convention).
    (analysis_dir / "detect_summary.json").write_text(
        json.dumps(solar_sum, indent=2), encoding="utf-8"
    )
    print(f"Wrote {len(solar_dets)} solar detections.")
    _write_review_sidecar(analysis_dir, "solar", solar_dets, solar_sum)

    # -- Substation --
    sub_dets = _build_substation_detections()
    (analysis_dir / "substation_detections.json").write_text(
        json.dumps(sub_dets, indent=2, default=str), encoding="utf-8"
    )
    sub_sum = _build_substation_summary(sub_dets)
    (analysis_dir / "substation_summary.json").write_text(
        json.dumps(sub_sum, indent=2), encoding="utf-8"
    )
    print(f"Wrote {len(sub_dets)} substation detections.")
    _write_review_sidecar(analysis_dir, "substation", sub_dets, sub_sum)

    # -- Agriculture --
    ag_dets = _build_agriculture_detections()
    (analysis_dir / "agriculture_detections.json").write_text(
        json.dumps(ag_dets, indent=2, default=str), encoding="utf-8"
    )
    ag_sum = _build_agriculture_summary(ag_dets)
    (analysis_dir / "agriculture_summary.json").write_text(
        json.dumps(ag_sum, indent=2), encoding="utf-8"
    )
    print(f"Wrote {len(ag_dets)} agriculture detections.")
    _write_review_sidecar(analysis_dir, "agriculture", ag_dets, ag_sum)

    print(f"\nDemo data written to: {analysis_dir}")


if __name__ == "__main__":
    main()
