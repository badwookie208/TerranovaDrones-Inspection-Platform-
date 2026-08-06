from __future__ import annotations

"""The report's "Recommended actions" list must label each action with the CLASS's
priority, not its rank in the list.

`priority_actions` built its label as ``f"P{i+1}"`` from the loop index. While the
report happened to carry three classes arriving in severity order, rank and priority
coincided and nothing looked wrong. They are different quantities, and the drift is
in the dangerous direction:

* the most urgent action — a module/string outage, severity High, **P0**, the
  safety / fire-risk tier — printed as **"P1"**;
* every other class printed one tier BELOW its true urgency;
* and once a fourth class existed (the sub-floor monitor tier, 2026-08-05), the list
  emitted **"P4"** — not a tier at all. SEVERITY_TO_PRIORITY spans P0-P3.

Found by rendering a real report and reading it, not by a test.
"""

import pytest

from tnv.classify import ClassifiedAnomaly
from tnv.production_loss import LossModel, summarize


def _anom(idx: int, class_slug: str, class_name: str, severity: str,
          priority: str, kw: float) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=f"a{idx}", lat=32.11, lon=-102.55, delta_t_c=12.0,
        class_slug=class_slug, class_name=class_name, severity=severity,
        confidence=0.9, recommended_action="x", production_derate=0.1,
        address="—", priority=priority, kw_affected=kw,
    )


MODEL = LossModel(module_w_dc=400, specific_yield_kwh_per_kw=1820,
                  tariff_usd_per_kwh=0.035, performance_ratio=0.83)


def _actions(anoms):
    return {a["description"].split(":")[0]: a["priority"]
            for a in summarize(anoms, MODEL)["priority_actions"]}


def test_each_action_carries_its_own_classs_priority():
    """The four-class report that exposed the bug: P0/P1/P2/P3, in that order."""
    labels = _actions([
        _anom(1, "module_outage", "Module outage", "High", "P0", 6.7),
        _anom(2, "single_cell_hotspot", "Single-cell hotspot", "Medium-High", "P1", 0.02),
        _anom(3, "multi_cell_hotspot", "Multi-cell hotspot", "Medium", "P2", 0.04),
        _anom(4, "warm_cell_monitor", "Warm cell below IEC threshold (MONITOR)",
              "Low", "P3", 0.0),
    ])

    assert labels["Module outage"] == "P0"          # was "P1" — the safety tier
    assert labels["Single-cell hotspot"] == "P1"    # was "P2"
    assert labels["Multi-cell hotspot"] == "P2"     # was "P3"
    assert labels["Warm cell below IEC threshold (MONITOR)"] == "P3"   # was "P4"


def test_no_action_is_ever_labelled_outside_P0_P3():
    """P4 is not a tier. A fourth class must not invent one."""
    from tnv.classify import SEVERITY_TO_PRIORITY

    anoms = [
        _anom(1, "module_outage", "Module outage", "High", "P0", 6.7),
        _anom(2, "single_cell_hotspot", "Single-cell hotspot", "Medium-High", "P1", 0.02),
        _anom(3, "multi_cell_hotspot", "Multi-cell hotspot", "Medium", "P2", 0.04),
        _anom(4, "warm_cell_monitor", "Warm cell", "Low", "P3", 0.0),
    ]
    valid = set(SEVERITY_TO_PRIORITY.values())

    for action in summarize(anoms, MODEL)["priority_actions"]:
        assert action["priority"] in valid, action


def test_priority_does_not_depend_on_position_in_the_list():
    """🔴 THE MECHANISM TEST — a single Low class alone is still P3, not 'first'.

    This is what an index-based label cannot do, and it is the shape of the bug:
    the same class must carry the same label whatever else the report contains.
    """
    alone = _actions([_anom(1, "warm_cell_monitor", "Warm cell", "Low", "P3", 0.0)])
    assert alone["Warm cell"] == "P3"

    with_others = _actions([
        _anom(1, "module_outage", "Module outage", "High", "P0", 6.7),
        _anom(2, "warm_cell_monitor", "Warm cell", "Low", "P3", 0.0),
    ])
    assert with_others["Warm cell"] == "P3"


def test_two_classes_of_the_same_severity_share_a_priority():
    """Priority follows severity, so a tie is correct — not two adjacent ranks."""
    labels = _actions([
        _anom(1, "module_outage", "Module outage", "High", "P0", 6.7),
        _anom(2, "string_outage", "String outage", "High", "P0", 3.1),
    ])

    assert labels["Module outage"] == "P0"
    assert labels["String outage"] == "P0"


def test_target_completion_still_tracks_severity():
    """The fix must not disturb the window each action is given."""
    actions = {a["description"].split(":")[0]: a["target_completion"]
               for a in summarize([
                   _anom(1, "module_outage", "Module outage", "High", "P0", 6.7),
                   _anom(2, "warm_cell_monitor", "Warm cell", "Low", "P3", 0.0),
               ], MODEL)["priority_actions"]}

    assert actions["Module outage"] == "within 14 days"
    assert actions["Warm cell"] == "next scheduled maintenance"
