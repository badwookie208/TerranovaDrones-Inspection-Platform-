"""Tests for the shadow-mode comparison core (``tnv/shadow.py``).

Terra is the reference set; the in-house detector is the thing under test. These
lock the matching semantics (one-to-one greedy nearest within tolerance), the
undefined-rate handling (``None``, never a misleading 0.0), and the ΔT-agreement
maths.

Distance intuition for the fixtures: 1e-5° latitude ≈ 1.11 m, so 3e-5° ≈ 3.34 m
(inside a 5 m band, outside a 2 m band) and 1e-3° ≈ 111 m (far).
"""

from __future__ import annotations

import pytest

from tnv.classify import RawAnomaly
from tnv.shadow import (
    DEFAULT_TOLERANCE_M,
    MatchedPair,
    ShadowComparison,
    compare_detections,
)


def _a(id_: str, lat: float, lon: float, dt: float | None = 10.0) -> RawAnomaly:
    # dt=None models a non-thermal Terra defect (string outage / soiling) that
    # carries no ΔT. RawAnomaly is a plain dataclass, so None constructs fine.
    return RawAnomaly(id=id_, lat=lat, lon=lon, delta_t_c=dt)


# --------------------------------------------------------------------------- #
# Matching semantics                                                          #
# --------------------------------------------------------------------------- #

def test_identical_sets_all_match_and_rates_are_one():
    pts = [_a("i1", 31.9, -102.1), _a("i2", 31.90010, -102.10010)]
    terra = [_a("t1", 31.9, -102.1), _a("t2", 31.90010, -102.10010)]

    r = compare_detections(pts, terra)

    assert r.n_matched == 2
    assert r.only_in_house == [] and r.only_terra == []
    assert r.precision_vs_terra == 1.0
    assert r.recall_vs_terra == 1.0
    assert r.f1_vs_terra == 1.0


def test_fully_disjoint_sets_match_nothing():
    ih = [_a("i1", 31.9, -102.1)]
    terra = [_a("t1", 31.901, -102.101)]  # ~111 m away → outside default 5 m

    r = compare_detections(ih, terra)

    assert r.n_matched == 0
    assert r.only_in_house == ["i1"]
    assert r.only_terra == ["t1"]
    assert r.precision_vs_terra == 0.0
    assert r.recall_vs_terra == 0.0
    assert r.f1_vs_terra is None  # p + r == 0


def test_partial_overlap_counts_and_rates():
    # i1/t1 coincide; i2 is a Terra-uncorroborated in-house detection; t2 is a
    # Terra anomaly the in-house detector missed.
    ih = [_a("i1", 31.9, -102.1), _a("i2", 31.95, -102.2)]
    terra = [_a("t1", 31.9, -102.1), _a("t2", 31.80, -102.0)]

    r = compare_detections(ih, terra)

    assert r.n_matched == 1
    assert r.only_in_house == ["i2"]
    assert r.only_terra == ["t2"]
    assert r.precision_vs_terra == 0.5
    assert r.recall_vs_terra == 0.5
    assert r.f1_vs_terra == 0.5


def test_greedy_one_to_one_nearest_wins():
    # Two in-house detections both within tolerance of a single Terra anomaly.
    # The nearer one claims it; the other is left as only_in_house — never a
    # double match.
    terra = [_a("t1", 31.9, -102.1)]
    ih = [
        _a("near", 31.9, -102.1),        # distance 0
        _a("far", 31.90002, -102.1),     # ~2.2 m, still within 5 m
    ]

    r = compare_detections(ih, terra)

    assert r.n_matched == 1
    assert r.matched[0].in_house_id == "near"
    assert r.only_in_house == ["far"]
    assert r.only_terra == []


def test_tolerance_boundary_includes_and_excludes():
    ih = [_a("i1", 31.90003, -102.1)]     # ~3.34 m north of t1
    terra = [_a("t1", 31.9, -102.1)]

    assert compare_detections(ih, terra, tolerance_m=5.0).n_matched == 1
    assert compare_detections(ih, terra, tolerance_m=2.0).n_matched == 0


def test_nonpositive_tolerance_rejected():
    with pytest.raises(ValueError):
        compare_detections([], [], tolerance_m=0)
    with pytest.raises(ValueError):
        compare_detections([], [], tolerance_m=-1.0)


# --------------------------------------------------------------------------- #
# Undefined rates → None, never a misleading 0.0                              #
# --------------------------------------------------------------------------- #

def test_empty_in_house_precision_undefined_recall_zero():
    r = compare_detections([], [_a("t1", 31.9, -102.1)])
    assert r.n_matched == 0
    assert r.precision_vs_terra is None       # nothing predicted → undefined
    assert r.recall_vs_terra == 0.0
    assert r.f1_vs_terra is None
    assert r.only_terra == ["t1"]


def test_empty_terra_recall_undefined_precision_zero():
    r = compare_detections([_a("i1", 31.9, -102.1)], [])
    assert r.precision_vs_terra == 0.0
    assert r.recall_vs_terra is None
    assert r.f1_vs_terra is None
    assert r.only_in_house == ["i1"]


def test_both_empty_all_undefined():
    r = compare_detections([], [])
    assert r.n_in_house == 0 and r.n_terra == 0 and r.n_matched == 0
    assert r.precision_vs_terra is None
    assert r.recall_vs_terra is None
    assert r.delta_t_mae is None
    assert r.delta_t_bias is None


# --------------------------------------------------------------------------- #
# ΔT agreement                                                                #
# --------------------------------------------------------------------------- #

def test_delta_t_mae_and_bias_on_matched_pairs():
    # Two coincident pairs; in-house reads consistently 2 °C hotter than Terra.
    ih = [_a("i1", 31.9, -102.1, dt=12.0), _a("i2", 31.91, -102.11, dt=8.0)]
    terra = [_a("t1", 31.9, -102.1, dt=10.0), _a("t2", 31.91, -102.11, dt=6.0)]

    r = compare_detections(ih, terra)

    assert r.n_matched == 2
    assert r.delta_t_mae == pytest.approx(2.0)   # |12-10|, |8-6| → mean 2.0
    assert r.delta_t_bias == pytest.approx(2.0)  # signed, consistent +2 offset


def test_delta_t_bias_signed_cancels():
    # One pair +3, one pair -3 → MAE 3, bias 0 (offsets cancel).
    ih = [_a("i1", 31.9, -102.1, dt=13.0), _a("i2", 31.91, -102.11, dt=7.0)]
    terra = [_a("t1", 31.9, -102.1, dt=10.0), _a("t2", 31.91, -102.11, dt=10.0)]

    r = compare_detections(ih, terra)

    assert r.delta_t_mae == pytest.approx(3.0)
    assert r.delta_t_bias == pytest.approx(0.0)


def test_matched_pair_abs_error_property():
    p = MatchedPair("i", "t", 1.0, delta_t_in_house=9.0, delta_t_terra=12.5)
    assert p.delta_t_abs_error == pytest.approx(3.5)
    assert p.delta_t_comparable is True


# --------------------------------------------------------------------------- #
# Optional ΔT (Terra non-thermal defects carry no ΔT)                         #
# --------------------------------------------------------------------------- #

def test_missing_terra_delta_t_matches_spatially_but_skips_delta_stats():
    # A non-thermal Terra defect (dt=None) at the same spot as an in-house
    # detection still MATCHES (matching is spatial) but is excluded from the ΔT
    # aggregates — no fabricated 0.0 pollutes MAE/bias.
    ih = [_a("i1", 31.9, -102.1, dt=12.0), _a("i2", 31.91, -102.11, dt=8.0)]
    terra = [_a("t1", 31.9, -102.1, dt=None), _a("t2", 31.91, -102.11, dt=6.0)]

    r = compare_detections(ih, terra)

    assert r.n_matched == 2            # both matched spatially
    assert r.n_delta_comparable == 1   # only the second pair has ΔT on both sides
    assert r.delta_t_mae == pytest.approx(2.0)   # |8-6|, the None pair skipped
    assert r.delta_t_bias == pytest.approx(2.0)
    # The matched pair with a missing Terra ΔT reports None, not 0.
    m1 = next(m for m in r.matched if m.terra_id == "t1")
    assert m1.delta_t_terra is None
    assert m1.delta_t_abs_error is None
    assert m1.delta_t_comparable is False


def test_all_matched_pairs_missing_delta_t_yields_none_aggregates():
    ih = [_a("i1", 31.9, -102.1, dt=12.0)]
    terra = [_a("t1", 31.9, -102.1, dt=None)]

    r = compare_detections(ih, terra)

    assert r.n_matched == 1
    assert r.n_delta_comparable == 0
    assert r.delta_t_mae is None
    assert r.delta_t_bias is None


def test_non_thermal_terra_defect_counts_as_only_terra_when_unmatched():
    # A far-away non-thermal Terra defect is a normal only_terra miss.
    ih = [_a("i1", 31.9, -102.1, dt=12.0)]
    terra = [_a("t1", 31.80, -102.0, dt=None)]  # ~11 km away

    r = compare_detections(ih, terra)

    assert r.n_matched == 0
    assert r.only_terra == ["t1"]
    assert r.recall_vs_terra == 0.0


def test_to_dict_reports_delta_comparable_and_null_delta():
    ih = [_a("i1", 31.9, -102.1, dt=12.0)]
    terra = [_a("t1", 31.9, -102.1, dt=None)]
    d = compare_detections(ih, terra).to_dict()

    assert d["counts"]["matched"] == 1
    assert d["counts"]["delta_comparable"] == 0
    assert d["agreement_vs_terra"]["delta_t_mae"] is None
    assert d["matched"][0]["delta_t_terra"] is None
    assert d["matched"][0]["delta_t_abs_error"] is None


# --------------------------------------------------------------------------- #
# Serialisation                                                               #
# --------------------------------------------------------------------------- #

def test_to_dict_shape_and_null_passthrough():
    r = compare_detections([], [_a("t1", 31.9, -102.1)])
    d = r.to_dict()

    assert d["tolerance_m"] == DEFAULT_TOLERANCE_M
    assert d["counts"] == {
        "in_house": 0, "terra": 1, "matched": 0, "delta_comparable": 0,
        "only_in_house": 0, "only_terra": 1,
    }
    # Undefined precision serialises as JSON null, not 0.
    assert d["agreement_vs_terra"]["precision"] is None
    assert d["agreement_vs_terra"]["recall"] == 0.0
    assert d["only_terra"] == ["t1"]
    assert d["matched"] == []


def test_to_dict_matched_entries_carry_delta_t():
    ih = [_a("i1", 31.9, -102.1, dt=12.0)]
    terra = [_a("t1", 31.9, -102.1, dt=10.0)]
    d = compare_detections(ih, terra).to_dict()

    assert len(d["matched"]) == 1
    m = d["matched"][0]
    assert m["in_house_id"] == "i1" and m["terra_id"] == "t1"
    assert m["delta_t_in_house"] == 12.0 and m["delta_t_terra"] == 10.0
    assert m["delta_t_abs_error"] == 2.0
    assert m["distance_m"] == 0.0


def test_result_is_frozen():
    r = compare_detections([], [])
    with pytest.raises(Exception):
        r.n_in_house = 5  # type: ignore[misc]
    assert isinstance(r, ShadowComparison)
