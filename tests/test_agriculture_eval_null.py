"""The plant-counter eval must report the null it was missing.

Before 2026-09-07 `eval_agriculture_plant_counter_gwhd_held_out.py` carried
exactly one comparator — `in_distribution_baseline_tile_mae = 1.130` — a
model-vs-**model** comparison. Nothing ever asked whether the head beats
predicting a constant, which is what "does this transfer to a new team?"
reduces to.

⛔ The omission was not innocent. This repo applied a predict-zero null
rigorously to every architecture it wanted to **reject** — see
`training_run_points.json`, `"beat_density_map_baseline": false` — and to none
of the numbers it wanted to **keep**. Measured on the cross-team held-out, the
head scores 1.4783 against a best constant of 1.5381: a margin of 0.06
plants/tile that a domain-clustered bootstrap cannot separate from zero.

Wiring the null into the JSON makes the honest comparison the default one a
reader sees, rather than one they have to think to run.
"""

import importlib.util
from pathlib import Path

import pytest

# ⚠️ ADR-0025 stewardship marker. Agriculture is parked, and this file is new
# investment in a parked domain — so it is reviewable against that decision.
#
# It is defensible on the narrow ground that it REMOVES a claim rather than
# advancing the vertical: the fabricated interval reached customer-facing
# exports, and the correction is owed whether or not agriculture ever
# reactivates. Nothing here brings the pipeline closer to running.
pytestmark = pytest.mark.stewardship



REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "eval_agriculture_plant_counter_gwhd_held_out.py"


@pytest.fixture(scope="module")
def ev():
    spec = importlib.util.spec_from_file_location("_ev", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except SystemExit:
        pass
    return mod


def test_the_script_still_exists_and_loads(ev):
    assert hasattr(ev, "_best_constant")


@pytest.mark.parametrize("values,expected_c,expected_mae", [
    ([2, 2, 2, 2], 2, 0.0),          # a constant series is predicted exactly
    ([0, 1, 2, 3, 4, 5], 2, 1.5),    # MAE-minimising constant is the median
    ([0, 0, 0, 10], 0, 2.5),         # a lone outlier must not drag it
])
def test_best_constant_minimises_mae(ev, values, expected_c, expected_mae):
    c, mae = ev._best_constant(values)
    assert c == expected_c
    assert mae == pytest.approx(expected_mae)


def test_best_constant_really_is_the_best(ev):
    """Search-verified, not assumed.

    The MAE-minimising constant is the median, but the helper reports it by
    integer search so the JSON number is checkable by hand. This asserts the
    search actually found the optimum rather than a nearby value.
    """
    import numpy as np
    values = [0, 1, 1, 2, 3, 3, 3, 7, 9]
    c, mae = ev._best_constant(values)
    for other in range(-2, 12):
        other_mae = float(np.mean([abs(other - v) for v in values]))
        assert mae <= other_mae + 1e-12, (c, mae, other, other_mae)


def test_an_empty_series_does_not_raise(ev):
    """The eval runs over per-domain slices; an empty one must not kill it."""
    import math
    c, mae = ev._best_constant([])
    assert c == 0 and math.isnan(mae)


def test_the_summary_reports_the_null_beside_the_result(ev):
    """The point of the change: a reader must not have to go looking.

    Asserted against the source because building the full summary needs the
    GWHD corpus, which is not in the repo.
    """
    src = SCRIPT.read_text(encoding="utf-8")
    for key in ("best_constant_tile_mae", "best_constant_image_mae",
                "tile_mae_margin_over_constant",
                "image_mae_margin_over_constant"):
        assert f'"{key}"' in src, key
    # And the old lone comparator is still there — this adds a null, it does
    # not remove the in-distribution reference point.
    assert '"in_distribution_baseline_tile_mae"' in src


def test_the_margin_sign_is_documented(ev):
    """A margin whose direction is ambiguous invites the wrong reading.

    At image scale the head is WORSE than the constant, so the sign carries
    the finding and must be unambiguous in the file.
    """
    src = SCRIPT.read_text(encoding="utf-8")
    assert "POSITIVE means the head beats the constant" in src
