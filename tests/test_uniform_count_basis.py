"""A degraded module count must not be quoted like a measurement.

🔴 THE BUG (D1, scoped in docs/scoping/uniform-count-fallback-2026-08-10.md).
`UniformAnomaly.n_distinct_modules` ended:

    if not mods or any(m.frame_id is None for m in mods):
        return len(mods)          # the OBSERVATION count

The module's own block-072 measurement puts the observation count **2.3x
higher** than the distinct count, and it multiplies `module_outage` at
`production_derate = 1.0` — the most expensive class the platform detects. So
the fallback over-billed, in the opposite direction to the same docstring's rule
that *"under-stating a loss estimate is the safe direction"*.

⚠️ LATENT, NOT LIVE: the production extractor stamps `raw_sha256`, so
`frame_key` resolves and the fallback does not fire today. Same shape as #606 —
unreachable until a planned change arms it, which is exactly when nobody will be
looking.

⭐ The fix prefers `n_modules_from_extent`, the INDEPENDENT physical estimate
that agrees with the distinct count to 1.4% in aggregate and errs by
UNDER-counting. And a degraded count is BRACKETED rather than quoted, reusing
the `affected_module_count_max` machinery that already exists.
"""
from __future__ import annotations

import pytest

from ml.inference.solar.thermal.uniform_anomaly import (
    ModuleObservation,
    UniformAnomaly,
)

#: ~1.0 m of latitude per module short-edge; enough spread that `extent_m`
#: resolves to a sensible module count.
_DEG_PER_M = 1.0 / 111_320.0


def _obs(i: int, frame: str | None) -> ModuleObservation:
    return ModuleObservation(
        lat=32.0 + i * _DEG_PER_M, lon=-102.0,
        median_temp_c=55.0, frame_order=i, frame_id=frame,
    )


def _anom(frames: list[str | None]) -> UniformAnomaly:
    return UniformAnomaly(modules=[_obs(i, f) for i, f in enumerate(frames)],
                          mean_excess_k=6.0)


# --------------------------------------------------------------------------- #
# ⭐ The fallback must not be the observation count                             #
# --------------------------------------------------------------------------- #


def test_a_missing_frame_id_no_longer_returns_the_observation_count():
    """🔴 THE REGRESSION PIN. 12 observations of far fewer real modules."""
    a = _anom(["f1"] * 6 + [None] * 6)
    assert a.n_distinct_modules != len(a.modules)
    assert a.count_basis == "extent"


def test_the_stand_in_is_lower_than_the_observation_count():
    """The whole point: it must err toward UNDER-stating the loss, which is the
    direction this module's own docstring calls safe."""
    a = _anom(["f1"] * 8 + [None] * 8)
    assert a.n_distinct_modules < len(a.modules)


def test_frame_identity_intact_still_uses_the_exact_per_frame_count():
    """Unchanged behaviour on the path that actually runs in production."""
    a = _anom(["f1", "f1", "f1", "f2", "f2"])
    assert a.count_basis == "distinct"
    assert a.n_distinct_modules == 3      # the most resolved in any ONE frame


def test_one_missing_frame_id_degrades_the_whole_group():
    """⚠️ `any()` is all-or-nothing, deliberately — a partial frame map cannot
    be trusted to dedupe. Pinned so the behaviour is a decision, not a surprise."""
    a = _anom(["f1"] * 9 + [None])
    assert a.count_basis != "distinct"


# --------------------------------------------------------------------------- #
# count_basis reports PROVENANCE, which a bare int cannot                      #
# --------------------------------------------------------------------------- #


def test_count_basis_reports_every_state():
    assert _anom([]).count_basis == "empty"
    assert _anom(["f1", "f1"]).count_basis == "distinct"
    assert _anom(["f1", None]).count_basis == "extent"


def test_observation_is_the_last_resort_only():
    """With no frame ids AND no spatial extent, nothing better is knowable —
    but that case must be reachable only when extent genuinely fails."""
    stacked = UniformAnomaly(
        modules=[ModuleObservation(lat=32.0, lon=-102.0, median_temp_c=55.0,
                                   frame_order=i, frame_id=None)
                 for i in range(4)],
        mean_excess_k=6.0,
    )
    assert stacked.n_modules_from_extent == 0      # zero spread -> no estimate
    assert stacked.count_basis == "observation"
    assert stacked.n_distinct_modules == 4


def test_an_empty_group_counts_zero_not_crash():
    a = _anom([])
    assert a.n_distinct_modules == 0


# --------------------------------------------------------------------------- #
# Guards the guard                                                             #
# --------------------------------------------------------------------------- #


def test_the_two_counts_actually_differ_on_this_fixture():
    """🔑 If the extent estimate happened to equal the observation count here,
    every assertion above would pass while testing nothing. Pin that the
    fixture exercises a real difference."""
    a = _anom(["f1"] * 6 + [None] * 6)
    assert a.n_modules_from_extent > 0
    assert a.n_modules_from_extent != len(a.modules)
