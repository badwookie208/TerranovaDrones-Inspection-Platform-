"""A verdict may cross a CONTENT-only grid change — and only three ways at once.

🔴 WHY. `CROP_GRID_VERSION` 1.1.0 -> 1.2.0 moved MODULE_CROP_DEPTH_INSET_FRAC
0.06 -> 0.09. #728 measured module count and `module_key` BIT-IDENTICAL at
0.12 / 0.06 / 0.00, so the inset cannot re-point a label — it changes only how
much of the module the crop shows. Refusing all 1,425 verdicts would discard
368 that provably still describe their crop; carrying all of them would assert
validity for 180 whose defect is now outside it.

⚠️ EVERY TEST HERE IS A REFUSAL EXCEPT ONE. The carry is a narrow exception to
a guard that exists because a mis-joined verdict is a wrong class on a real
finding, silently.
"""
from __future__ import annotations

import pytest

from tnv.verdicts import (
    CONTENT_ONLY_GRID_TRANSITIONS,
    may_carry_across_grid,
)

TAIL = "+dims:1.002x2.008+gsd:0.8940+gap:0.0100"
V11 = "cropgrid-1.1.0" + TAIL
V12 = "cropgrid-1.2.0" + TAIL
STAMPED = {"verdict": "confirmed", "content_invariant_through": "1.2.0"}


def test_all_three_conditions_together_carry():
    assert may_carry_across_grid(V11, V12, STAMPED) is True


# --------------------------------------------------------------------------
# each condition alone is enough to refuse
# --------------------------------------------------------------------------
def test_an_UNDECLARED_transition_refuses():
    """⭐ The table fails closed: a future bump refuses until someone adds it
    deliberately, with evidence that it did not move `index_in_row`."""
    assert ("1.2.0", "1.3.0") not in CONTENT_ONLY_GRID_TRANSITIONS
    assert may_carry_across_grid(
        V12, "cropgrid-1.3.0" + TAIL,
        {"content_invariant_through": "1.3.0"}) is False


def test_a_DIMS_change_refuses_even_on_a_declared_transition():
    """dims / gsd / gap move which module gets `index_in_row`. No content
    argument survives an identity change."""
    other = "cropgrid-1.2.0+dims:1.130x2.280+gsd:0.8940+gap:0.0100"
    assert may_carry_across_grid(V11, other, STAMPED) is False


def test_a_GSD_change_refuses():
    other = "cropgrid-1.2.0+dims:1.002x2.008+gsd:1.0000+gap:0.0100"
    assert may_carry_across_grid(V11, other, STAMPED) is False


def test_an_UNSTAMPED_adjudication_refuses():
    """The stamp is the per-verdict proof. Without it the transition being
    content-only says nothing about THIS verdict."""
    assert may_carry_across_grid(V11, V12, {"verdict": "confirmed"}) is False


def test_a_stamp_for_a_DIFFERENT_semver_refuses():
    """⭐ A stamp cannot be reused across a later bump — it names the version it
    was proven for."""
    assert may_carry_across_grid(
        V11, V12, {"content_invariant_through": "1.1.0"}) is False


def test_absent_versions_do_not_carry():
    assert may_carry_across_grid(None, V12, STAMPED) is False
    assert may_carry_across_grid(V11, None, STAMPED) is False
    assert may_carry_across_grid(None, None, STAMPED) is False


def test_the_same_version_is_not_a_carry():
    """An exact match joins through `_same_crop_grid`; this predicate is only
    for genuine differences and must not claim the easy case."""
    assert may_carry_across_grid(V12, V12, STAMPED) is False


# --------------------------------------------------------------------------
# the band the stamper proves against
# --------------------------------------------------------------------------
def test_the_retained_band_matches_the_shipped_inset():
    import importlib.util

    from ml.inference.solar.thermal.module_crops import MODULE_CROP_DEPTH_INSET_FRAC

    spec = importlib.util.spec_from_file_location(
        "stamper", "scripts/stamp_content_invariant_adjudications.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    pair = ("1.1.0", "1.2.0")
    before, after = m.TRANSITION_GEOMETRY[pair]
    assert after == MODULE_CROP_DEPTH_INSET_FRAC, (
        "the declared transition geometry no longer matches the shipped inset")
    lo, hi = m.retained_band(before, after)
    assert 8.0 < lo < 9.5 and 246.0 < hi < 247.5


def test_a_crop_that_GREW_is_refused_rather_than_assumed_safe():
    """A deeper crop shows everything the old one did, so nothing is lost — but
    that is a different argument and this script does not make it."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "stamper", "scripts/stamp_content_invariant_adjudications.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    with pytest.raises(ValueError, match="(?i)shrank"):
        m.retained_band(0.09, 0.06)


def test_a_carried_verdict_is_counted_separately():
    """A carry rests on a stamp made earlier, not on the versions agreeing now.
    It must never be invisible inside `matched`."""
    from tnv.verdicts import VerdictOverlay

    assert hasattr(VerdictOverlay(), "carried_across_grid")
