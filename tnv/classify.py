"""
Anomaly classifier per IEC TS 62446-3 Annex B taxonomy.

Takes a list of raw anomaly observations (each with location, delta_t, and
optional shape/context hints) and returns a list of classified Anomaly objects
with class, severity, confidence, and a recommended action.

This is deterministic CV-grade classification (not ML). Class assignment is
driven by signed delta_t plus optional pattern hints. The thresholds come from
config/iec_thresholds.toml so they can be tuned without code changes.

Pattern hints accepted (all optional, lowercase strings):
    "string_uniform"      - entire string uniformly cool (string outage signature)
    "module_uniform"      - one module cool, neighbors normal (module outage)
    "substring"           - 1/3 or 2/3 of module hot (bypass-diode)
    "single_cell"         - single-cell hotspot
    "multi_cell"          - cluster of hot cells
    "edge_gradient"       - hot toward frame edge (PID signature)
    "junction_box"        - localized at j-box location
    "soiling"             - matches RGB ortho deposit
    "shadow_match"        - matches vegetation shadow
    "irregular_diffuse"   - diffuse warm patch, irregular shape (crack/delam)
    "angle_dependent"     - changes with view angle (reflection - false positive)
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional


# Severity → priority label mapping. Salvaged from HelioSight (May 2026)
# per the 2026-05-26 salvage decision. The IEC TS 62446-3 severity strings
# (High / Medium-High / Medium / Low) remain the canonical vocabulary in
# config/iec_thresholds.toml; the P0-P3 labels are a CFO-friendly display
# overlay used in customer-deliverable reports. P0 mirrors HelioSight's
# "safety / fire risk" tier; P1 = significant production loss; P2 = monitor
# + schedule; P3 = defer to scheduled maintenance.
SEVERITY_TO_PRIORITY: dict[str, str] = {
    "High":        "P0",
    "Medium-High": "P1",
    "Medium":      "P2",
    "Low":         "P3",
}


def severity_to_priority(severity: str) -> str:
    """Map IEC TS 62446-3 severity (config/iec_thresholds.toml) to a P0-P3 label.

    Used by the report template + the production-loss summary's by_class
    table for the CFO-facing priority-pill UI. Unknown severities fall
    through to P3 (defer) rather than raising — defensive against future
    config changes that add new severity tiers.
    """
    return SEVERITY_TO_PRIORITY.get(severity, "P3")


# Pattern -> class slug. Most-specific hints first.
PATTERN_TO_CLASS = {
    "angle_dependent":   "reflection_artifact",
    "string_uniform":    "string_outage",
    "module_uniform":    "module_outage",
    "substring":         "bypass_diode",
    "single_cell":       "single_cell_hotspot",
    "multi_cell":        "multi_cell_hotspot",
    "edge_gradient":     "pid",
    "junction_box":      "junction_box",
    "soiling":           "soiling",
    "shadow_match":      "vegetation_shading",
    "irregular_diffuse": "glass_crack",
}


@dataclass
class RawAnomaly:
    """An anomaly observation prior to classification."""
    id: str
    lat: float
    lon: float
    delta_t_c: float                   # Signed: + hotter, - cooler than baseline
    module_id: Optional[str] = None    # E.g. "INV-03/STR-12/MOD-08" if known
    inverter_id: Optional[str] = None
    string_id: Optional[str] = None
    pattern_hints: list[str] = field(default_factory=list)
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None


@dataclass
class ClassifiedAnomaly:
    """An anomaly after classification."""
    id: str
    lat: float
    lon: float
    delta_t_c: float
    class_slug: str
    class_name: str
    severity: str
    confidence: float                  # 0.0 to 1.0
    recommended_action: str
    production_derate: float           # 0..1, fraction of module/string output lost
    address: str                       # Human-readable: "INV-03 / STR-12 / MOD-08"
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None
    kw_affected: float = 0.0           # Filled in by production_loss module
    annual_loss_usd: float = 0.0       # Filled in by production_loss module (per-anomaly $ loss)
    priority: str = "P3"               # Derived from severity via SEVERITY_TO_PRIORITY

    def to_dict(self) -> dict:
        return asdict(self)


def _load_thresholds(repo_root: Optional[Path] = None) -> dict:
    if repo_root is None:
        here = Path(__file__).resolve()
        for p in [here.parent, *here.parents]:
            if (p / "config" / "iec_thresholds.toml").exists():
                repo_root = p
                break
    if repo_root is None:
        raise RuntimeError("Could not locate config/iec_thresholds.toml")
    with open(repo_root / "config" / "iec_thresholds.toml", "rb") as f:
        return tomllib.load(f)


def _build_address(raw: RawAnomaly) -> str:
    parts = [p for p in (raw.inverter_id, raw.string_id, raw.module_id) if p]
    return " / ".join(parts) if parts else "(unaddressed)"


def _confidence_for(raw: RawAnomaly, class_slug: str, in_range: bool) -> float:
    """
    Heuristic confidence:
      - 0.95 if a specific pattern hint matched and delta_t in range
      - 0.80 if only delta_t-based (no pattern hint)
      - 0.60 if delta_t is borderline (within 20% of threshold edges)
      - 0.40 if no pattern hint and delta_t weak
    """
    has_hint = any(PATTERN_TO_CLASS.get(h) == class_slug for h in raw.pattern_hints)
    if has_hint and in_range:
        return 0.95
    if in_range:
        return 0.80
    return 0.40


def _classify_one(raw: RawAnomaly, thresholds: dict) -> ClassifiedAnomaly:
    classes = thresholds["anomaly_classes"]

    # 1. Honor explicit pattern hints in priority order (reflection check first)
    for hint in raw.pattern_hints:
        slug = PATTERN_TO_CLASS.get(hint)
        if slug and slug in classes:
            cfg = classes[slug]
            in_range = cfg["delta_t_c_min"] <= raw.delta_t_c <= cfg["delta_t_c_max"]
            return ClassifiedAnomaly(
                id=raw.id,
                lat=raw.lat,
                lon=raw.lon,
                delta_t_c=raw.delta_t_c,
                class_slug=slug,
                class_name=cfg["label"],
                severity=cfg["severity"],
                confidence=_confidence_for(raw, slug, in_range),
                recommended_action=cfg["default_action"],
                production_derate=cfg["production_derate"],
                address=_build_address(raw),
                rgb_thumbnail=raw.rgb_thumbnail,
                thermal_thumbnail=raw.thermal_thumbnail,
                priority=severity_to_priority(cfg["severity"]),
            )

    # 2. No hints? Fall back to delta_t-based assignment, most-specific first.
    # Order matters: bypass_diode beats single_cell when delta_t in both ranges.
    fallback_order = [
        "bypass_diode",
        "single_cell_hotspot",
        "multi_cell_hotspot",
        "junction_box",
        "pid",
        "glass_crack",
        "soiling",
        "string_outage",
        "module_outage",
    ]
    for slug in fallback_order:
        cfg = classes[slug]
        if cfg["delta_t_c_min"] <= raw.delta_t_c <= cfg["delta_t_c_max"]:
            return ClassifiedAnomaly(
                id=raw.id,
                lat=raw.lat,
                lon=raw.lon,
                delta_t_c=raw.delta_t_c,
                class_slug=slug,
                class_name=cfg["label"],
                severity=cfg["severity"],
                confidence=_confidence_for(raw, slug, True),
                recommended_action=cfg["default_action"],
                production_derate=cfg["production_derate"],
                address=_build_address(raw),
                rgb_thumbnail=raw.rgb_thumbnail,
                thermal_thumbnail=raw.thermal_thumbnail,
                priority=severity_to_priority(cfg["severity"]),
            )

    # 3. Unclassified — low delta_t, no hints. Tag for human review.
    return ClassifiedAnomaly(
        id=raw.id,
        lat=raw.lat,
        lon=raw.lon,
        delta_t_c=raw.delta_t_c,
        class_slug="unclassified",
        class_name="Unclassified anomaly (human review)",
        severity="Low",
        confidence=0.3,
        recommended_action="Manual review of thermal + RGB tile pair",
        production_derate=0.0,
        address=_build_address(raw),
        rgb_thumbnail=raw.rgb_thumbnail,
        thermal_thumbnail=raw.thermal_thumbnail,
        priority=severity_to_priority("Low"),
    )


def classify(raws: list[RawAnomaly]) -> list[ClassifiedAnomaly]:
    thresholds = _load_thresholds()
    return [_classify_one(r, thresholds) for r in raws]
