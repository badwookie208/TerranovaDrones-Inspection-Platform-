from __future__ import annotations

"""Tests for tnv.label_mapping — the IEC ↔ gold-set vocabulary translation.

Pure logic (no I/O, no frame data) — de-risks the future queue→gold-set append by
making the vocabulary gap explicit and measured now.
"""

from tnv.label_mapping import (
    GOLD_SET_CLASSES,
    IEC_TO_GOLD_SET,
    is_trainable_iec_class,
    map_iec_to_gold_set,
    unmapped_iec_classes,
)


def test_the_three_clean_mappings():
    assert map_iec_to_gold_set("single_cell_hotspot") == "single_cell"
    assert map_iec_to_gold_set("multi_cell_hotspot") == "multi_cell"
    assert map_iec_to_gold_set("bypass_diode") == "diode"


def test_mapped_targets_are_gold_set_classes():
    assert set(IEC_TO_GOLD_SET.values()) <= set(GOLD_SET_CLASSES)


def test_unmappable_classes_return_none():
    for slug in ("pid", "soiling", "module_outage", "string_outage",
                 "junction_box", "vegetation_shading", "unclassified"):
        assert map_iec_to_gold_set(slug) is None
        assert is_trainable_iec_class(slug) is False


def test_warm_cell_monitor_is_deliberately_not_a_training_target():
    """🔴 It must never be mapped to ``single_cell``.

    A monitor finding is a warm cell measured BELOW the IEC single-cell floor
    (2.2-8.4 K on block 072). Feeding it in as a ``single_cell`` label would teach
    the head that sub-floor texture is a reportable hotspot — creating the exact
    over-calling the floor exists to prevent, from labels the standard says are
    not that class. Absent from the map is the correct state; this test exists so
    a later 'completeness' pass has to argue with it rather than fill the gap.
    """
    assert map_iec_to_gold_set("warm_cell_monitor") is None
    assert is_trainable_iec_class("warm_cell_monitor") is False


def test_none_and_empty_are_unmappable():
    assert map_iec_to_gold_set(None) is None
    assert map_iec_to_gold_set("") is None
    assert is_trainable_iec_class(None) is False


def test_is_trainable_true_only_for_mapped():
    assert is_trainable_iec_class("bypass_diode") is True
    assert is_trainable_iec_class("pid") is False


def test_unmapped_iec_classes_derived_from_config():
    # Reads config/iec_thresholds.toml [anomaly_classes] — the real IEC classes with
    # no gold-set target. The three mapped ones must NOT appear; known-unmapped ones must.
    unmapped = unmapped_iec_classes()
    assert "single_cell_hotspot" not in unmapped
    assert "multi_cell_hotspot" not in unmapped
    assert "bypass_diode" not in unmapped
    assert "pid" in unmapped
    assert "soiling" in unmapped
    # Every unmapped slug genuinely has no mapping (self-consistent with the map).
    assert all(map_iec_to_gold_set(s) is None for s in unmapped)
