"""Tests for tnv.cluster — anomaly clustering for the XLSX punchlist
de-dup (highest-ROI unscoped customer-value item from the 2026-06-05
three-perspective evaluation).

Coverage:
- ClassifiedAnomaly schema extension (cluster_id / cluster_size +
  is_cluster_primary property; backward-compat with pre-cluster
  anomalies.json).
- cluster_anomalies algorithm: within-class union-find by haversine;
  cross-class isolation; singleton case; primary selection rule
  (severity → kw_affected → id).
- Spatial tolerance boundary behaviour.
- In-place stamping: input anomalies receive cluster_id +
  cluster_size after the call.
- is_cluster_primary_dict predicate (raw-dict surface).
- tnv.analyze.run integration: cluster pass runs after repeat
  tagging; XLSX de-dups; anomalies.json keeps all records; audit
  event #35 fires.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import tomli_w

from tnv.classify import ClassifiedAnomaly
from tnv.cluster import (
    DEFAULT_SPATIAL_TOLERANCE_M,
    MODULE_WIDTH_M,
    NO_RTK_SPATIAL_TOLERANCE_M,
    RTK_TOLERANCE_ACCURACY_MULTIPLIER,
    ClusteredAnomaly,
    cluster_anomalies,
    derive_spatial_tolerance_m,
    is_cluster_primary_dict,
)


def _anomaly(
    id_: str, *, lat: float, lon: float,
    class_slug: str = "string_outage",
    severity: str = "High",
    kw_affected: float = 1.0,
) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=id_,
        lat=lat,
        lon=lon,
        delta_t_c=-11.0,
        class_slug=class_slug,
        class_name=f"Class {class_slug}",
        severity=severity,
        confidence=0.9,
        recommended_action="check",
        production_derate=0.5,
        address=f"INV-03 / STR-12 / MOD-{id_}",
        kw_affected=kw_affected,
    )


# --------------------------------------------------------------------------- #
# Schema extension                                                             #
# --------------------------------------------------------------------------- #


def test_classified_anomaly_defaults_to_singleton_state():
    """Backward-compat — every pre-cluster ClassifiedAnomaly has
    cluster_id=None, cluster_size=1, is_cluster_primary=True."""
    a = _anomaly("A-001", lat=32.1, lon=-102.5)
    assert a.cluster_id is None
    assert a.cluster_size == 1
    assert a.is_cluster_primary is True


def test_classified_anomaly_is_cluster_primary_when_id_matches():
    a = _anomaly("A-001", lat=32.1, lon=-102.5)
    a.cluster_id = "A-001"
    a.cluster_size = 3
    assert a.is_cluster_primary is True


def test_classified_anomaly_is_not_cluster_primary_when_id_differs():
    a = _anomaly("A-002", lat=32.1, lon=-102.5)
    a.cluster_id = "A-001"  # primary is A-001; this is a constituent
    a.cluster_size = 3
    assert a.is_cluster_primary is False


def test_classified_anomaly_to_dict_carries_cluster_fields():
    a = _anomaly("A-001", lat=32.1, lon=-102.5)
    a.cluster_id = "A-001"
    a.cluster_size = 2
    d = a.to_dict()
    assert d["cluster_id"] == "A-001"
    assert d["cluster_size"] == 2


# --------------------------------------------------------------------------- #
# cluster_anomalies — algorithm correctness                                    #
# --------------------------------------------------------------------------- #


def test_empty_input_returns_empty():
    assert cluster_anomalies([]) == []


def test_singleton_anomaly_becomes_singleton_cluster():
    a = _anomaly("A-001", lat=32.1, lon=-102.5)
    clusters = cluster_anomalies([a])
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster.cluster_size == 1
    assert cluster.primary is a
    assert cluster.cluster_id == "A-001"
    # Stamped in place.
    assert a.cluster_id == "A-001"
    assert a.cluster_size == 1


def test_two_co_located_same_class_anomalies_merge():
    """Adjacent-frame observations (~1m apart) within tolerance →
    single cluster."""
    a1 = _anomaly("A-001", lat=32.1, lon=-102.5)
    a2 = _anomaly("A-002", lat=32.1, lon=-102.50001)  # ~1m east
    clusters = cluster_anomalies([a1, a2])
    assert len(clusters) == 1
    assert clusters[0].cluster_size == 2
    # Both anomalies share the same cluster_id (the primary's id).
    assert a1.cluster_id == a2.cluster_id


def test_distant_anomalies_stay_separate():
    """Anomalies > tolerance apart form distinct clusters."""
    a1 = _anomaly("A-001", lat=32.1, lon=-102.5)
    a2 = _anomaly("A-002", lat=32.2, lon=-102.5)  # ~11km away
    clusters = cluster_anomalies([a1, a2])
    assert len(clusters) == 2
    assert all(c.cluster_size == 1 for c in clusters)


def test_cross_class_isolation():
    """Same position + different classes → distinct clusters (a
    bypass diode hit and a soiling spot at the same module are
    distinct defects)."""
    a1 = _anomaly("A-001", lat=32.1, lon=-102.5, class_slug="bypass_diode")
    a2 = _anomaly("A-002", lat=32.1, lon=-102.5, class_slug="soiling")
    clusters = cluster_anomalies([a1, a2])
    assert len(clusters) == 2
    assert {c.primary.class_slug for c in clusters} == {"bypass_diode", "soiling"}


def test_six_adjacent_frames_collapse_to_one_cluster():
    """The evaluation's framing: a single missed bypass diode hit
    across 6 adjacent frames becomes ONE cluster after the pass."""
    anomalies = [
        _anomaly(f"A-{i:03d}", lat=32.1, lon=-102.5 + i * 0.000001)
        for i in range(6)
    ]
    clusters = cluster_anomalies(anomalies)
    assert len(clusters) == 1
    assert clusters[0].cluster_size == 6


# --------------------------------------------------------------------------- #
# Primary selection rule                                                       #
# --------------------------------------------------------------------------- #


def test_primary_selection_prefers_worst_severity():
    """Highest severity wins. Medium loses to High."""
    a_med = _anomaly("A-med", lat=32.1, lon=-102.5, severity="Medium")
    a_high = _anomaly("A-high", lat=32.1, lon=-102.50001, severity="High")
    clusters = cluster_anomalies([a_med, a_high])
    assert len(clusters) == 1
    assert clusters[0].primary is a_high


def test_primary_selection_tiebreaks_on_kw_affected():
    """Severity tie → largest kw_affected wins."""
    a_small = _anomaly("A-small", lat=32.1, lon=-102.5,
                        severity="High", kw_affected=1.0)
    a_big = _anomaly("A-big", lat=32.1, lon=-102.50001,
                      severity="High", kw_affected=10.0)
    clusters = cluster_anomalies([a_small, a_big])
    assert clusters[0].primary is a_big


def test_primary_selection_final_tiebreak_on_id_for_determinism():
    """Severity + kw_affected tied → lexicographically smallest id
    wins. Critical for stable cluster_ids across re-runs."""
    a_z = _anomaly("Z-001", lat=32.1, lon=-102.5, severity="High", kw_affected=5.0)
    a_a = _anomaly("A-001", lat=32.1, lon=-102.50001, severity="High", kw_affected=5.0)
    clusters = cluster_anomalies([a_z, a_a])
    assert clusters[0].primary is a_a


# --------------------------------------------------------------------------- #
# Spatial tolerance boundary                                                   #
# --------------------------------------------------------------------------- #


def test_spatial_tolerance_boundary_within():
    """Two anomalies ~1.5m apart with tolerance=2.0 → merge."""
    a1 = _anomaly("A-001", lat=32.0, lon=-102.0)
    # ~1.5m at this latitude
    a2 = _anomaly("A-002", lat=32.0000135, lon=-102.0)
    clusters = cluster_anomalies([a1, a2], spatial_tolerance_m=2.0)
    assert len(clusters) == 1


def test_spatial_tolerance_boundary_outside():
    """Two anomalies ~3m apart with tolerance=2.0 → stay separate."""
    a1 = _anomaly("A-001", lat=32.0, lon=-102.0)
    a2 = _anomaly("A-002", lat=32.000027, lon=-102.0)  # ~3m
    clusters = cluster_anomalies([a1, a2], spatial_tolerance_m=2.0)
    assert len(clusters) == 2


def test_tighter_tolerance_isolates_more_clusters():
    """Same input under tighter tolerance → more (smaller)
    clusters."""
    anomalies = [
        _anomaly("A-001", lat=32.0, lon=-102.0),
        _anomaly("A-002", lat=32.0000135, lon=-102.0),  # ~1.5m
    ]
    coarse = cluster_anomalies(list(anomalies), spatial_tolerance_m=2.0)
    fine = cluster_anomalies(list(anomalies), spatial_tolerance_m=0.5)
    assert len(coarse) == 1
    assert len(fine) == 2


# --------------------------------------------------------------------------- #
# derive_spatial_tolerance_m (gap-review C5)                                   #
# --------------------------------------------------------------------------- #


def test_derive_tolerance_none_rtk_info_falls_back_to_no_rtk_default():
    """No detect_summary.json at all (Terra / hand-crafted path) →
    unknown status, no fabricated accuracy, no-RTK default tolerance."""
    tolerance, basis = derive_spatial_tolerance_m(None)
    assert tolerance == NO_RTK_SPATIAL_TOLERANCE_M
    assert basis["tolerance_basis"] == "unknown"
    assert basis["rtk_status"] == "unknown"
    assert basis["aggregate_horizontal_accuracy_m"] is None


def test_derive_tolerance_empty_dict_falls_back_to_no_rtk_default():
    tolerance, basis = derive_spatial_tolerance_m({})
    assert tolerance == NO_RTK_SPATIAL_TOLERANCE_M
    assert basis["tolerance_basis"] == "unknown"


def test_derive_tolerance_no_rtk_status_uses_named_no_rtk_constant():
    """status='no_rtk' (rtk_absent_acknowledged run) → the NEW named
    constant, not a re-derivation — and it equals today's historical
    default so behaviour on existing non-RTK fixtures is unchanged."""
    rtk_info = {
        "status": "no_rtk",
        "pose_count": 1973,
        "rtk_fix_count": 0,
        "no_fix_count": 1973,
        "accuracy_sample_count": 0,
        "aggregate_horizontal_accuracy_m": None,
    }
    tolerance, basis = derive_spatial_tolerance_m(rtk_info)
    assert tolerance == NO_RTK_SPATIAL_TOLERANCE_M
    assert NO_RTK_SPATIAL_TOLERANCE_M == DEFAULT_SPATIAL_TOLERANCE_M
    assert basis["tolerance_basis"] == "no_rtk"
    assert basis["rtk_status"] == "no_rtk"
    assert basis["pose_count"] == 1973


def test_derive_tolerance_mixed_status_treated_as_no_rtk():
    """Some frames fixed, some not → can't claim RTK accuracy for the
    whole run; conservatively treated as no_rtk."""
    rtk_info = {
        "status": "mixed",
        "pose_count": 100,
        "rtk_fix_count": 60,
        "no_fix_count": 40,
        "accuracy_sample_count": 60,
        "aggregate_horizontal_accuracy_m": 0.02,
    }
    tolerance, basis = derive_spatial_tolerance_m(rtk_info)
    assert tolerance == NO_RTK_SPATIAL_TOLERANCE_M
    assert basis["tolerance_basis"] == "no_rtk"
    assert basis["rtk_status"] == "mixed"


def test_derive_tolerance_rtk_status_uses_accuracy_formula():
    """status='rtk' with a real accuracy sample → the
    max(MODULE_WIDTH_M, k * accuracy) formula, not the no-RTK default."""
    rtk_info = {
        "status": "rtk",
        "pose_count": 500,
        "rtk_fix_count": 500,
        "no_fix_count": 0,
        "accuracy_sample_count": 500,
        "aggregate_horizontal_accuracy_m": 0.03,  # 3 cm — sub-module-width
    }
    tolerance, basis = derive_spatial_tolerance_m(rtk_info)
    expected = max(MODULE_WIDTH_M, RTK_TOLERANCE_ACCURACY_MULTIPLIER * 0.03)
    assert tolerance == expected
    # 3cm accuracy is well under the module-width floor, so the floor wins.
    assert tolerance == MODULE_WIDTH_M
    assert basis["tolerance_basis"] == "rtk"
    assert basis["rtk_status"] == "rtk"
    assert basis["aggregate_horizontal_accuracy_m"] == 0.03


def test_derive_tolerance_rtk_status_sloppy_accuracy_exceeds_module_floor():
    """A sloppier (but still RTK-fixed) receiver — accuracy large enough
    that k*accuracy exceeds the module-width floor — the formula, not the
    floor, wins."""
    rtk_info = {
        "status": "rtk",
        "pose_count": 10,
        "rtk_fix_count": 10,
        "no_fix_count": 0,
        "accuracy_sample_count": 10,
        "aggregate_horizontal_accuracy_m": 1.0,  # 1 m — sloppy for RTK
    }
    tolerance, basis = derive_spatial_tolerance_m(rtk_info)
    assert tolerance == RTK_TOLERANCE_ACCURACY_MULTIPLIER * 1.0
    assert tolerance > MODULE_WIDTH_M
    assert basis["tolerance_basis"] == "rtk"


def test_derive_tolerance_rtk_status_without_accuracy_sample_falls_back():
    """RTK-fixed but the receiver never populated RtkStdLon — no number
    to plug into the formula. Falls back to the no-RTK default WITHOUT
    fabricating an accuracy, and is distinguishable (rtk_no_accuracy_sample)
    from an actual non-RTK run."""
    rtk_info = {
        "status": "rtk",
        "pose_count": 50,
        "rtk_fix_count": 50,
        "no_fix_count": 0,
        "accuracy_sample_count": 0,
        "aggregate_horizontal_accuracy_m": None,
    }
    tolerance, basis = derive_spatial_tolerance_m(rtk_info)
    assert tolerance == NO_RTK_SPATIAL_TOLERANCE_M
    assert basis["tolerance_basis"] == "rtk_no_accuracy_sample"
    assert basis["rtk_status"] == "rtk"


def test_derive_tolerance_malformed_rtk_info_degrades_gracefully():
    """Never raises — a malformed rtk_info degrades to the no-RTK
    default rather than propagating into the best-effort clustering
    pass."""
    tolerance, basis = derive_spatial_tolerance_m({
        "status": "rtk",
        "aggregate_horizontal_accuracy_m": "not-a-number",
    })
    assert tolerance == NO_RTK_SPATIAL_TOLERANCE_M
    assert basis["tolerance_basis"] == "unknown"


def test_cluster_anomalies_accepts_rtk_derived_tolerance():
    """An RTK run's derived (tight) tolerance actually changes clustering
    behaviour end-to-end through cluster_anomalies — not just returned by
    derive_spatial_tolerance_m and ignored."""
    rtk_info = {
        "status": "rtk",
        "pose_count": 2,
        "rtk_fix_count": 2,
        "no_fix_count": 0,
        "accuracy_sample_count": 2,
        "aggregate_horizontal_accuracy_m": 0.02,
    }
    tolerance, _ = derive_spatial_tolerance_m(rtk_info)
    a1 = _anomaly("A-001", lat=32.0, lon=-102.0)
    a2 = _anomaly("A-002", lat=32.000027, lon=-102.0)  # ~3m apart
    clusters = cluster_anomalies([a1, a2], spatial_tolerance_m=tolerance)
    # 3m > MODULE_WIDTH_M (~1.13m) tolerance → stays separate, unlike the
    # 2.0m no-RTK default which would have merged these two.
    assert len(clusters) == 2


# --------------------------------------------------------------------------- #
# is_cluster_primary_dict (raw-dict surface)                                   #
# --------------------------------------------------------------------------- #


def test_is_cluster_primary_dict_true_when_no_cluster_id():
    """Backward-compat: pre-cluster anomaly.json records lack
    cluster_id → treated as primary."""
    assert is_cluster_primary_dict({"id": "A-001"}) is True


def test_is_cluster_primary_dict_true_when_cluster_id_matches_id():
    assert is_cluster_primary_dict({
        "id": "A-001", "cluster_id": "A-001",
    }) is True


def test_is_cluster_primary_dict_false_when_cluster_id_differs():
    assert is_cluster_primary_dict({
        "id": "A-002", "cluster_id": "A-001",
    }) is False


def test_is_cluster_primary_dict_handles_null_cluster_id():
    """JSON null round-trips as None; still treated as primary."""
    assert is_cluster_primary_dict({"id": "A-001", "cluster_id": None}) is True


# --------------------------------------------------------------------------- #
# Integration with tnv.analyze.run                                             #
# --------------------------------------------------------------------------- #


def _seed_site(
    repo_root: Path,
    short_id: str,
    *,
    location_id: str = "acme-block-a",
    flight_date: str = "2026-06-06",
    raw_anomalies: list[dict],
) -> Path:
    """Minimal site fixture matching the YoY tagger test pattern."""
    site_dir = repo_root / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "raw_anomalies.json").write_text(
        json.dumps(raw_anomalies), encoding="utf-8"
    )
    site_toml = {
        "site": {
            "short_id": short_id,
            "location_id": location_id,
            "name": "Test",
            "capacity_mw": 75.0,
        },
        "customer": {"slug": "acme"},
        "flight": {"date": flight_date},
        "loss_model": {
            "module_w_dc": 550,
            "specific_yield_kwh_per_kw": 2000,
            "tariff_usd_per_kwh": 0.08,
        },
        # PR #105: pre-flight gate bypass for synthetic test fixtures.
        "pre_flight_gate": {
            "bypass": True,
            "bypass_reason": "synthetic test fixture; no flight conducted",
        },
    }
    with open(site_dir / "site.toml", "wb") as f:
        tomli_w.dump(site_toml, f)
    return site_dir


def test_analyze_run_clusters_adjacent_anomalies(tmp_path):
    """End-to-end: 6 raw anomalies at the same module position
    cluster into one XLSX line item. anomalies.json keeps all 6
    records with cluster_id stamped."""
    from tnv import analyze as analyze_mod
    from openpyxl import load_workbook

    raws = [
        {
            "id": f"A-{i:03d}",
            "lat": 32.1054,
            "lon": -102.5891 + i * 0.000001,  # ~10cm steps
            "delta_t_c": -11.2,
            "inverter_id": "INV-03",
            "string_id": "STR-12",
            "pattern_hints": ["substring"],
        }
        for i in range(6)
    ]
    site_dir = _seed_site(tmp_path, "acme-2026-06-06", raw_anomalies=raws)
    result = analyze_mod.run(site_dir)

    # anomalies.json carries all 6 records with the same cluster_id.
    written = json.loads(
        Path(result["anomalies_json"]).read_text(encoding="utf-8")
    )
    assert len(written) == 6
    cluster_ids = {r["cluster_id"] for r in written}
    assert len(cluster_ids) == 1
    assert all(r["cluster_size"] == 6 for r in written)

    # XLSX has ONE data row (the primary).
    ws = load_workbook(result["exports"]["xlsx"]).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    assert len(data_rows) == 1
    # Cluster size column shows 6.
    assert data_rows[0][2] == 6


def test_analyze_run_emits_anomalies_clustered_event(tmp_path):
    """The analysis.anomalies_clustered (#35) audit event fires
    once per analyze run that touches anomalies."""
    from tnv import analyze as analyze_mod

    raws = [
        {
            "id": "A-001",
            "lat": 32.1054, "lon": -102.5891,
            "delta_t_c": -11.2,
            "inverter_id": "INV-03", "string_id": "STR-12",
            "pattern_hints": ["substring"],
        },
    ]
    site_dir = _seed_site(tmp_path, "acme-2026-06-06", raw_anomalies=raws)
    analyze_mod.run(site_dir)

    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    events = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    clustered = [e for e in events if e["event_type"] == "analysis.anomalies_clustered"]
    assert len(clustered) == 1
    details = clustered[0]["details"]
    assert details["cluster_count"] == 1
    assert details["total_anomalies"] == 1
    assert details["dedupped_anomaly_count"] == 1
    assert details["max_cluster_size"] == 1
    assert details["spatial_tolerance_m"] == DEFAULT_SPATIAL_TOLERANCE_M


def test_analysis_anomalies_clustered_in_known_event_types():
    """Drift guard: event #35 must stay in the registry."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "analysis.anomalies_clustered" in KNOWN_EVENT_TYPES
