from __future__ import annotations

"""IEC ↔ gold-set label vocabulary mapping (automation arc, Workstream B — de-risk).

The review-queue adjudication panel (B2) records a **verdict class** in the full
IEC ``[anomaly_classes]`` vocabulary (owner decision 2026-07-21). The eventual
queue→gold-set/corpus append (a later, harder arc — it needs frame reprocessing)
will train against the **gold-set / eval vocabulary** ``{single_cell, multi_cell,
diode}`` (``ml/eval/solar/thermal/gold_set_pixel_eval.py``). Those two vocabularies
do NOT line up: only three IEC classes have a clean target.

This module makes that translation **explicit, tested, and config-anchored** now,
so the vocabulary gap is a known, measured quantity rather than a surprise the
append trips over later. It is pure logic — no I/O, no frame data — so it carries
no dependency on real imagery (which does not yet exist) and cannot be validated
against fiction.

The mapping was established by the 2026-07-21 append-bridge survey (real code +
artifacts inspected), NOT guessed:

* ``single_cell_hotspot`` → ``single_cell``
* ``multi_cell_hotspot``  → ``multi_cell``
* ``bypass_diode``        → ``diode``

Every other IEC class (``string_outage``, ``module_outage``, ``pid``,
``junction_box``, ``soiling``, ``vegetation_shading``, ``unclassified``, …) has
**no** gold-set target: the gold set has no cold-defect / PID / soiling class.
A confirmed adjudication of such a class is a *known gap* — it cannot become a
training label under today's vocabulary and must be surfaced, never silently
dropped. The unmappable set is DERIVED from the live config (any IEC class not in
the map), so a new class added to ``config/iec_thresholds.toml`` is automatically
flagged as needing a decision rather than silently missing.
"""

from pathlib import Path
from typing import Optional

#: The only clean IEC ``class_slug`` → gold-set/eval class translations. Anything
#: not a key here has no training target today (see module docstring).
IEC_TO_GOLD_SET: dict[str, str] = {
    "single_cell_hotspot": "single_cell",
    "multi_cell_hotspot": "multi_cell",
    "bypass_diode": "diode",
}

#: The gold-set / eval vocabulary (the append's future training target).
GOLD_SET_CLASSES: tuple[str, ...] = ("single_cell", "multi_cell", "diode")


def map_iec_to_gold_set(class_slug: Optional[str]) -> Optional[str]:
    """Gold-set class for an IEC ``class_slug``, or ``None`` when it has no target.

    ``None`` in ⇒ ``None`` out (an unclassed confirmation is unmappable too).
    """
    if not class_slug:
        return None
    return IEC_TO_GOLD_SET.get(class_slug)


def is_trainable_iec_class(class_slug: Optional[str]) -> bool:
    """True when a confirmed adjudication of this IEC class could become a training
    label (i.e. it maps to a gold-set class)."""
    return map_iec_to_gold_set(class_slug) is not None


def unmapped_iec_classes(repo_root: Optional[Path] = None) -> list[str]:
    """IEC ``class_slug``s (from the live config) that have NO gold-set target.

    Derived from ``tnv.classify.anomaly_class_catalog`` so the gap tracks the config
    — a class added to ``[anomaly_classes]`` shows up here until it's given a mapping,
    rather than silently going missing. Empty list if the config can't be read.
    """
    try:
        from tnv.classify import anomaly_class_catalog

        catalog = anomaly_class_catalog(repo_root)
    except Exception:
        return []
    return [slug for slug, _label in catalog if slug not in IEC_TO_GOLD_SET]


__all__ = [
    "IEC_TO_GOLD_SET",
    "GOLD_SET_CLASSES",
    "map_iec_to_gold_set",
    "is_trainable_iec_class",
    "unmapped_iec_classes",
]
