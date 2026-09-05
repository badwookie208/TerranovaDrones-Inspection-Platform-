"""The population a holdout is drawn from decides what its numbers mean.

🔴 Two populations sit inside `anomalies.json` that are NOT detector
output, and sampling them makes any precision figure a statement about
something other than the detector. Both were found by review on 2026-09-04 and
both are measured on block 087.

**Rows an operator created.** 294 of 4,497 reportable rows carry
`class_source: "inspector"` — they are in the reportable tier because a human
reclassified them out of `warm_cell_monitor`. They adjudicate "real" because
being adjudicated real is how they got in. In the first draw, 39 were
inspector-sourced and 38 already carried a verdict, and they were the ENTIRE
apparent enrichment:

    the 112 pre-labelled members     n=112   real 50.9%
      class_source == inspector      n= 38   real 100.0%
      class_source == model          n= 74   real  25.7%

25.7% is indistinguishable from the 29.6% the 2026-08-19 memo measured. And the
1,551-row population that 29.6% came from carries `class_source: None` on every
row — comparing the two without this exclusion compares a detector against a
detector with a human in it.

**Rows above the radiometric ceiling.** 237 of 4,497 peak above 85 °C, to a
maximum of 235.9 °C, while the 396 operator-confirmed defects top out at
113.5 °C.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "draw_evaluation_holdout",
    Path(__file__).resolve().parents[1] / "scripts" / "draw_evaluation_holdout.py")
draw_mod = importlib.util.module_from_spec(_SPEC)
sys.modules["draw_evaluation_holdout"] = draw_mod
_SPEC.loader.exec_module(draw_mod)


def _row(i, **over):
    r = {"id": f"a{i}", "severity": "Medium-High",
         "class_slug": "single_cell_hotspot", "class_source": "model",
         "delta_t_c": 12.0, "module_id": f"m{i}"}
    r.update(over)
    return r


def test_operator_created_rows_are_excluded_from_the_estimator():
    """They adjudicate 'real' because being adjudicated real is how they got
    into the population. Counting them measures the operator."""
    rows = [_row(0), _row(1, class_source="inspector"), _row(2)]
    pop, ex = draw_mod.population(rows, {})
    assert [r["id"] for r in pop] == ["a0", "a2"]
    assert ex["inspector_created"] == ["a1"]


def test_rows_above_the_radiometric_ceiling_are_excluded():
    """235.9 °C is not a module. The ceiling is relative (ΔT), so the NUC
    sawtooth and the weather swing that killed the absolute 85 °C rail both
    cancel."""
    rows = [_row(0, delta_t_c=34.9), _row(1, delta_t_c=35.0),
            _row(2, delta_t_c=63.0)]
    pop, ex = draw_mod.population(rows, {})
    assert [r["id"] for r in pop] == ["a0"]
    assert ex["above_radiometric_ceiling"] == ["a1", "a2"]


def test_the_excluded_rows_are_NAMED_so_they_can_be_ROUTED_not_dropped():
    """⛔ A finding above the ceiling is either a fire risk or a glint, and
    nothing here can say which. Excluding it from the estimator is a
    measurement decision; making it disappear would be a safety one, and this
    module has no standing to make that.

    The 2026-09-04 sizing: at 35 K the rail withholds 169 of 4,497 and costs 3
    of 396 operator-confirmed defects (40.5, 45.7 and 63.0 K) — so it is
    explicitly NOT free, and a review agent's "0 confirmed lost" was wrong.
    """
    rows = [_row(0), _row(1, delta_t_c=50.0), _row(2, class_source="inspector")]
    _pop, ex = draw_mod.population(rows, {})
    assert ex["above_radiometric_ceiling"] == ["a1"], "the id must be recoverable"
    assert ex["inspector_created"] == ["a2"]


def test_a_missing_delta_t_is_NOT_a_ceiling_crossing():
    """⚠️ The failure path must not produce the value that means
    'suspicious'. An unmeasured excess would otherwise withhold every finding
    whose ΔT failed to compute."""
    rows = [_row(0, delta_t_c=None)]
    pop, ex = draw_mod.population(rows, {})
    assert [r["id"] for r in pop] == ["a0"]
    assert ex["above_radiometric_ceiling"] == []


def test_the_monitor_tier_is_still_excluded():
    """The deliverable never prints it; sampling it would put half the labels
    on a class no customer sees."""
    rows = [_row(0), _row(1, class_slug="warm_cell_monitor"),
            _row(2, severity="Reject")]
    pop, ex = draw_mod.population(rows, {})
    assert [r["id"] for r in pop] == ["a0"]
    assert ex["monitor_or_reject"] == 2


def test_the_ceiling_constant_is_the_ONE_in_the_inference_layer():
    """Two copies of a threshold drift. The script must not carry its own."""
    from ml.inference.solar.thermal.crop_thumbnails import (
        RADIOMETRIC_CEILING_EXCESS_K)
    assert draw_mod._CEILING_K is RADIOMETRIC_CEILING_EXCESS_K


def test_the_draw_is_reproducible_from_the_seed_and_the_population_hash(tmp_path):
    """⭐ What makes "re-run it to check the sample was not curated" true.

    `random.Random(seed).sample` depends on the population's ORDER, and the run
    fingerprint records the detect run but not the row list. Two runs with
    identical stamps and a different order draw a different sample.
    """
    rows = [_row(i) for i in range(50)]
    h1 = draw_mod._sha256_ids(rows)
    h2 = draw_mod._sha256_ids(list(rows))
    assert h1 == h2
    # A reordering the fingerprint could not otherwise see.
    assert draw_mod._sha256_ids(rows[::-1]) != h1


def test_the_hash_cannot_be_forged_by_splitting_an_id():
    """A separator, so ("ab","c") and ("a","bc") are different populations."""
    a = draw_mod._sha256_ids([{"id": "ab"}, {"id": "c"}])
    b = draw_mod._sha256_ids([{"id": "a"}, {"id": "bc"}])
    assert a != b
