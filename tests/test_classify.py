"""
Unit tests for tnv.classify.

Coverage:
  - Pattern-hint dispatch in PATTERN_TO_CLASS priority order, including the
    reflection_artifact override (latent priority bug; see commit history).
  - ΔT-only fallback ordering: which class wins when ranges overlap.
  - Confidence tiers: 0.95 (hint+in_range), 0.80 (in_range center),
    0.60 (in_range borderline), 0.40 (out of range).
  - Borderline shoulder maths.
  - Address builder permutations.
  - _load_thresholds resolves config from a deep working directory.
  - Graceful skip when a class is missing from the thresholds dict.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tnv.classify import (
    PATTERN_TO_CLASS,
    ClassifiedAnomaly,
    RawAnomaly,
    _build_address,
    _classify_one,
    _confidence_for,
    _is_borderline,
    _load_thresholds,
    classify,
)


# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def thresholds() -> dict:
    """Real iec_thresholds.toml — exercises the same config the platform ships."""
    return _load_thresholds()


def _raw(
    *,
    delta_t_c: float,
    hints: list[str] | None = None,
    aid: str = "a1",
    module_id: str | None = "MOD-08",
    inverter_id: str | None = "INV-03",
    string_id: str | None = "STR-12",
) -> RawAnomaly:
    return RawAnomaly(
        id=aid,
        lat=40.0,
        lon=-105.0,
        delta_t_c=delta_t_c,
        module_id=module_id,
        inverter_id=inverter_id,
        string_id=string_id,
        pattern_hints=hints or [],
    )


# --------------------------------------------------------------------------- #
# classify() smoke                                                             #
# --------------------------------------------------------------------------- #


def test_classify_returns_one_per_raw() -> None:
    raws = [_raw(delta_t_c=25.0, aid=str(i)) for i in range(5)]
    out = classify(raws)
    assert len(out) == 5
    assert all(isinstance(c, ClassifiedAnomaly) for c in out)


def test_classify_empty_list_returns_empty_list() -> None:
    assert classify([]) == []


def test_classify_preserves_input_order() -> None:
    raws = [
        _raw(delta_t_c=22.0, aid="hot"),
        _raw(delta_t_c=-10.0, aid="cold"),
        _raw(delta_t_c=6.0, aid="warm"),
    ]
    out = classify(raws)
    assert [c.id for c in out] == ["hot", "cold", "warm"]


# --------------------------------------------------------------------------- #
# Pattern-hint dispatch — one test per mapped hint                             #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "hint,expected_slug,sample_delta_t,expected_action",
    [
        # The two outage rows sit at -10 K, below the 3 K their class is
        # defined from: the hint assigns the class, and the action is the
        # verification with the class's own action as the conditional.
        ("string_uniform", "string_outage", -10.0,
         "Verify on site; if confirmed: inverter / combiner electrical check; trace open circuit"),
        ("module_uniform", "module_outage", -10.0,
         "Verify on site; if confirmed: check MC4 connectors and module junction box"),
        ("substring", "bypass_diode", 20.0, None),
        ("single_cell", "single_cell_hotspot", 30.0, None),
        ("multi_cell", "multi_cell_hotspot", 15.0, None),
        ("edge_gradient", "pid", 5.0, None),
        ("junction_box", "junction_box", 15.0, None),
        ("soiling", "soiling", 10.0, None),
        ("shadow_match", "vegetation_shading", 10.0, None),
        ("irregular_diffuse", "glass_crack", 6.0, None),
    ],
)
def test_pattern_hint_maps_to_expected_class(
    thresholds: dict, hint: str, expected_slug: str, sample_delta_t: float,
    expected_action: "str | None",
) -> None:
    raw = _raw(delta_t_c=sample_delta_t, hints=[hint])
    out = _classify_one(raw, thresholds)
    assert out.class_slug == expected_slug
    cfg = thresholds["anomaly_classes"][expected_slug]
    assert out.class_name == cfg["label"]
    assert out.severity == cfg["severity"]
    assert out.production_derate == cfg["production_derate"]
    # None = the class's own action, unchanged (the ΔT clears the floor).
    assert out.recommended_action == (expected_action or cfg["default_action"])


def test_unmapped_hint_falls_through_to_delta_t_path(thresholds: dict) -> None:
    """An unknown hint string is ignored; ΔT decides."""
    raw = _raw(delta_t_c=22.0, hints=["this_hint_does_not_exist"])
    out = _classify_one(raw, thresholds)
    # ΔT=22 in fallback order: bypass_diode (15-30) wins.
    assert out.class_slug == "bypass_diode"


# --------------------------------------------------------------------------- #
# Reflection override — latent priority bug                                    #
# --------------------------------------------------------------------------- #


def test_reflection_hint_wins_when_listed_first(thresholds: dict) -> None:
    raw = _raw(delta_t_c=30.0, hints=["angle_dependent", "single_cell"])
    assert _classify_one(raw, thresholds).class_slug == "reflection_artifact"


def test_reflection_hint_wins_when_listed_last(thresholds: dict) -> None:
    """The fix: PATTERN_TO_CLASS priority order overrides user list order."""
    raw = _raw(delta_t_c=30.0, hints=["single_cell", "angle_dependent"])
    assert _classify_one(raw, thresholds).class_slug == "reflection_artifact"


def test_reflection_hint_alone_classifies_regardless_of_delta_t(
    thresholds: dict,
) -> None:
    """reflection_artifact's ΔT range is ±100 so anything legal matches."""
    for delta_t in (-50.0, 0.0, 30.0, 99.0):
        raw = _raw(delta_t_c=delta_t, hints=["angle_dependent"])
        assert _classify_one(raw, thresholds).class_slug == "reflection_artifact"


def test_reflection_artifact_severity_is_reject(thresholds: dict) -> None:
    raw = _raw(delta_t_c=25.0, hints=["angle_dependent"])
    out = _classify_one(raw, thresholds)
    assert out.severity == "Reject"
    assert out.production_derate == 0.0


# --------------------------------------------------------------------------- #
# Hint priority — between two non-reflection hints                             #
# --------------------------------------------------------------------------- #


def test_string_uniform_outranks_substring_when_both_present(
    thresholds: dict,
) -> None:
    """string_uniform appears earlier in PATTERN_TO_CLASS, so it wins."""
    # ΔT=20 fits substring (15-30); ΔT=20 is out of range for string_outage
    # (-25 to -5) but that's fine — hint dispatch routes by class, not range.
    raw = _raw(delta_t_c=20.0, hints=["substring", "string_uniform"])
    out = _classify_one(raw, thresholds)
    assert out.class_slug == "string_outage"


# --------------------------------------------------------------------------- #
# ΔT-only fallback ordering                                                    #
# --------------------------------------------------------------------------- #


def test_fallback_bypass_diode_wins_over_single_cell(thresholds: dict) -> None:
    """ΔT=22 fits bypass_diode (15-30) and single_cell (20-50); bypass first."""
    raw = _raw(delta_t_c=22.0)
    assert _classify_one(raw, thresholds).class_slug == "bypass_diode"


def test_fallback_single_cell_wins_above_bypass_ceiling(thresholds: dict) -> None:
    """ΔT=35 above bypass max (30); single_cell (20-50) wins."""
    raw = _raw(delta_t_c=35.0)
    assert _classify_one(raw, thresholds).class_slug == "single_cell_hotspot"


def test_fallback_multi_cell_wins_below_bypass_floor(thresholds: dict) -> None:
    """ΔT=12 below bypass min (15), below single_cell min (20); multi_cell (10-25)."""
    raw = _raw(delta_t_c=12.0)
    assert _classify_one(raw, thresholds).class_slug == "multi_cell_hotspot"


def test_fallback_pid_wins_in_pid_glass_overlap(thresholds: dict) -> None:
    """ΔT=4 fits pid (2-8) and glass_crack (3-12); pid earlier in fallback."""
    raw = _raw(delta_t_c=4.0)
    assert _classify_one(raw, thresholds).class_slug == "pid"


def test_a_cooler_module_is_not_an_outage(thresholds: dict) -> None:
    """UPDATED 2026-07-31 with the outage sign correction.

    This test used to assert ΔT=-10 -> string_outage, encoding the premise that
    an outage reads COOLER than its neighbours. That is backwards: an
    open-circuit module exports no power, so the ~20% of absorbed irradiance
    that would have left as electricity becomes heat. Measured on four
    operator-confirmed block-072 outages: +5.31 to +8.74 K, none cooler.

    A negative ΔT must therefore NOT be an outage. (Nothing emits one anyway
    since #475 drops colder-than-panel detections, so this is a guard against
    the old premise creeping back rather than a live path.)
    """
    raw = _raw(delta_t_c=-10.0)
    assert _classify_one(raw, thresholds).class_slug not in (
        "string_outage", "module_outage")


def test_outage_classes_are_reachable_only_by_HINT(thresholds: dict) -> None:
    """A consequence of the sign correction worth stating out loud.

    With outage ranges positive (3..25 K), the earlier entries in
    ``fallback_order`` — pid, soiling, multi_cell_hotspot, junction_box — already
    span that band, so the ΔT-ONLY fallback can never reach an outage class.
    Outages are classified from the ``module_uniform`` / ``string_uniform`` HINT,
    which is exactly what the uniform-warm detector emits.

    If that detector ever stops emitting a hint, its findings will silently
    classify as pid or soiling instead — hence this is pinned.
    """
    for dt in (4.0, 5.4, 8.7, 12.0, 20.0):
        assert _classify_one(_raw(delta_t_c=dt), thresholds).class_slug not in (
            "string_outage", "module_outage"), dt
    hinted = _classify_one(
        _raw(delta_t_c=5.4, hints=["module_uniform"]), thresholds)
    assert hinted.class_slug == "module_outage"
    assert hinted.confidence >= 0.9


def test_fallback_unclassified_for_near_zero_delta(thresholds: dict) -> None:
    """ΔT=1 below every fallback class's min; unclassified path."""
    raw = _raw(delta_t_c=1.0)
    out = _classify_one(raw, thresholds)
    assert out.class_slug == "unclassified"
    assert out.severity == "Low"
    assert out.priority == "P3"
    assert out.confidence == 0.3
    assert out.production_derate == 0.0


def test_fallback_unclassified_for_zero_delta(thresholds: dict) -> None:
    raw = _raw(delta_t_c=0.0)
    assert _classify_one(raw, thresholds).class_slug == "unclassified"


# --------------------------------------------------------------------------- #
# Edge boundaries                                                              #
# --------------------------------------------------------------------------- #


def test_inclusive_lower_bound(thresholds: dict) -> None:
    """ΔT exactly at bypass_diode min (15.0) classifies as bypass_diode."""
    raw = _raw(delta_t_c=15.0)
    assert _classify_one(raw, thresholds).class_slug == "bypass_diode"


def test_inclusive_upper_bound(thresholds: dict) -> None:
    """ΔT exactly at bypass_diode max (30.0) still classifies as bypass_diode."""
    raw = _raw(delta_t_c=30.0)
    assert _classify_one(raw, thresholds).class_slug == "bypass_diode"


def test_just_below_lower_bound_falls_through(thresholds: dict) -> None:
    """ΔT=14.99 below bypass min, below single_cell min; multi_cell (10-25)."""
    raw = _raw(delta_t_c=14.99)
    assert _classify_one(raw, thresholds).class_slug == "multi_cell_hotspot"


# --------------------------------------------------------------------------- #
# Confidence tiers                                                             #
# --------------------------------------------------------------------------- #


def test_confidence_hint_plus_in_range_is_95(thresholds: dict) -> None:
    cfg = thresholds["anomaly_classes"]["bypass_diode"]
    raw = _raw(delta_t_c=22.0, hints=["substring"])
    assert _confidence_for(raw, "bypass_diode", True, cfg) == 0.95


def test_confidence_hint_at_border_still_95(thresholds: dict) -> None:
    """Hint corroboration trumps borderline ΔT — operator gets full credit."""
    cfg = thresholds["anomaly_classes"]["bypass_diode"]  # 15-30, shoulder=3
    raw = _raw(delta_t_c=16.0, hints=["substring"])  # 1 °C above min
    assert _confidence_for(raw, "bypass_diode", True, cfg) == 0.95


def test_confidence_no_hint_in_range_center_is_80(thresholds: dict) -> None:
    cfg = thresholds["anomaly_classes"]["bypass_diode"]  # 15-30, center≈22.5
    raw = _raw(delta_t_c=22.5)
    assert _confidence_for(raw, "bypass_diode", True, cfg) == 0.80


def test_confidence_no_hint_in_range_borderline_is_60(thresholds: dict) -> None:
    cfg = thresholds["anomaly_classes"]["bypass_diode"]  # 15-30, shoulder=3
    # 1 °C above min — well inside the 3 °C shoulder.
    raw = _raw(delta_t_c=16.0)
    assert _confidence_for(raw, "bypass_diode", True, cfg) == 0.60


def test_confidence_no_hint_out_of_range_is_40(thresholds: dict) -> None:
    cfg = thresholds["anomaly_classes"]["bypass_diode"]
    raw = _raw(delta_t_c=5.0)
    assert _confidence_for(raw, "bypass_diode", False, cfg) == 0.40


def test_confidence_falls_back_to_80_when_no_class_cfg(thresholds: dict) -> None:
    """class_cfg=None (legacy callers) shouldn't crash; just no borderline check."""
    raw = _raw(delta_t_c=16.0)
    assert _confidence_for(raw, "bypass_diode", True, None) == 0.80


def test_classified_borderline_confidence_through_classify(
    thresholds: dict,
) -> None:
    """End-to-end: a borderline ΔT, no hint, comes out at 0.60."""
    raw = _raw(delta_t_c=16.0)  # bypass_diode (15-30), 1°C above min
    out = _classify_one(raw, thresholds)
    assert out.class_slug == "bypass_diode"
    assert out.confidence == 0.60


# --------------------------------------------------------------------------- #
# _is_borderline math                                                          #
# --------------------------------------------------------------------------- #


def test_is_borderline_low_edge() -> None:
    cfg = {"delta_t_c_min": 15.0, "delta_t_c_max": 30.0}  # width=15, shoulder=3
    assert _is_borderline(15.5, cfg) is True
    assert _is_borderline(17.99, cfg) is True


def test_is_borderline_high_edge() -> None:
    cfg = {"delta_t_c_min": 15.0, "delta_t_c_max": 30.0}
    assert _is_borderline(29.5, cfg) is True
    assert _is_borderline(27.01, cfg) is True


def test_is_borderline_center_is_false() -> None:
    cfg = {"delta_t_c_min": 15.0, "delta_t_c_max": 30.0}
    assert _is_borderline(22.0, cfg) is False
    assert _is_borderline(22.5, cfg) is False


def test_is_borderline_zero_width_is_false() -> None:
    """Degenerate config (min == max) shouldn't divide-by-zero or false-fire."""
    cfg = {"delta_t_c_min": 10.0, "delta_t_c_max": 10.0}
    assert _is_borderline(10.0, cfg) is False


# --------------------------------------------------------------------------- #
# Address builder                                                              #
# --------------------------------------------------------------------------- #


def test_build_address_all_three_parts() -> None:
    raw = _raw(delta_t_c=10.0)
    assert _build_address(raw) == "INV-03 / STR-12 / MOD-08"


def test_build_address_missing_module() -> None:
    raw = _raw(delta_t_c=10.0, module_id=None)
    assert _build_address(raw) == "INV-03 / STR-12"


def test_build_address_only_inverter() -> None:
    raw = _raw(delta_t_c=10.0, module_id=None, string_id=None)
    assert _build_address(raw) == "INV-03"


def test_build_address_none_present() -> None:
    raw = _raw(delta_t_c=10.0, module_id=None, string_id=None, inverter_id=None)
    assert _build_address(raw) == "(unaddressed)"


# --------------------------------------------------------------------------- #
# Output shape                                                                 #
# --------------------------------------------------------------------------- #


def test_classified_anomaly_carries_thumbnails_through(thresholds: dict) -> None:
    raw = RawAnomaly(
        id="t1",
        lat=0.0,
        lon=0.0,
        delta_t_c=25.0,
        rgb_thumbnail="thumbs/rgb/t1.jpg",
        thermal_thumbnail="thumbs/thermal/t1.jpg",
    )
    out = _classify_one(raw, thresholds)
    assert out.rgb_thumbnail == "thumbs/rgb/t1.jpg"
    assert out.thermal_thumbnail == "thumbs/thermal/t1.jpg"


def test_classified_anomaly_to_dict_round_trip(thresholds: dict) -> None:
    raw = _raw(delta_t_c=22.0, hints=["substring"])
    out = _classify_one(raw, thresholds)
    d = out.to_dict()
    assert d["id"] == "a1"
    assert d["class_slug"] == "bypass_diode"
    assert d["severity"] == "High"
    # ⚠️ P3 since 2026-09-10: priority follows FIRE RISK, and a bypassed
    # substring is danger 4 — the diode is doing its job, not burning.
    # `severity` above is unchanged, because the two axes were SPLIT, not
    # swapped: this is still a High-severity class with the third-largest
    # derate.
    assert d["priority"] == "P3"
    assert d["confidence"] == 0.95


def test_classified_anomaly_priority_follows_fire_risk(
    thresholds: dict,
) -> None:
    """⚠️ RENAMED AND REWRITTEN 2026-09-10. Priority used to be
    `SEVERITY_TO_PRIORITY[severity]`, and `severity` is a PRODUCTION quantity —
    so P0, a tier this repo has always labelled "safety / fire risk" in its own
    CSS, was assigned from how much energy a fault costs.

    The owner ranked fire risk explicitly, and it runs the other way at the
    bottom: `bypass_diode` is danger 4 (the diode is doing its job — the
    substring is bypassed, not burning) while carrying the third-largest
    derate. So a diode is now P3 on the fire axis and still expensive on the
    money axis, which is the whole point of separating them.
    """
    raw_diode = _raw(delta_t_c=22.0, hints=["substring"])   # danger_rank 4
    assert _classify_one(raw_diode, thresholds).priority == "P3"

    # ⛔ An UNRANKED class still falls back to severity, and must — nothing can
    # infer a fire risk. `soiling` has no danger_rank and severity Low.
    raw_low = _raw(delta_t_c=10.0, hints=["soiling"])
    assert _classify_one(raw_low, thresholds).priority == "P3"

    # ...and the severity itself is untouched: only the tier moved.
    assert _classify_one(raw_diode, thresholds).severity == "High"


# --------------------------------------------------------------------------- #
# _load_thresholds path resolution                                             #
# --------------------------------------------------------------------------- #


def test_load_thresholds_finds_config_from_repo_root() -> None:
    t = _load_thresholds()
    assert "anomaly_classes" in t
    assert "bypass_diode" in t["anomaly_classes"]


def test_load_thresholds_finds_config_from_arbitrary_cwd(
    tmp_path: Path,
) -> None:
    """Walks parents from tnv/classify.py — independent of os.getcwd()."""
    cwd = os.getcwd()
    try:
        os.chdir(tmp_path)  # cwd entirely outside the repo
        t = _load_thresholds()
        assert "anomaly_classes" in t
    finally:
        os.chdir(cwd)


# --------------------------------------------------------------------------- #
# Defensive: missing class in thresholds                                       #
# --------------------------------------------------------------------------- #


def test_missing_class_in_thresholds_skips_in_fallback(thresholds: dict) -> None:
    """Drop bypass_diode from a synthetic thresholds dict; ΔT=22 should now
    fall through to single_cell_hotspot rather than KeyError."""
    pruned = {
        "anomaly_classes": {
            k: v
            for k, v in thresholds["anomaly_classes"].items()
            if k != "bypass_diode"
        }
    }
    raw = _raw(delta_t_c=22.0)
    out = _classify_one(raw, pruned)
    assert out.class_slug == "single_cell_hotspot"


def test_missing_class_in_thresholds_skips_in_hint_path(thresholds: dict) -> None:
    """A hint pointing at a slug not in thresholds is silently skipped."""
    pruned = {
        "anomaly_classes": {
            k: v
            for k, v in thresholds["anomaly_classes"].items()
            if k != "bypass_diode"
        }
    }
    raw = _raw(delta_t_c=22.0, hints=["substring"])
    out = _classify_one(raw, pruned)
    # No bypass_diode → hint dispatch falls through → fallback picks single_cell.
    assert out.class_slug == "single_cell_hotspot"


def test_all_pattern_to_class_slugs_exist_in_config(thresholds: dict) -> None:
    """Drift guard: every slug PATTERN_TO_CLASS references must exist in the
    shipped iec_thresholds.toml. Catches a renamed/removed class on config bump."""
    classes = thresholds["anomaly_classes"]
    for hint, slug in PATTERN_TO_CLASS.items():
        assert slug in classes, (
            f"PATTERN_TO_CLASS maps {hint!r} -> {slug!r}, but {slug!r} is "
            "missing from config/iec_thresholds.toml [anomaly_classes]"
        )
