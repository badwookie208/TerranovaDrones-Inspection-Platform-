"""An unmeasured wind must not report as a conformant one.

🔴 WHAT IT REPLACED. Both wind rows read::

    wind_avg = acq.get("wind_avg_m_per_s", 0)
    "measured": f"{wind_avg} m/s",
    "passed": wind_avg <= wind_avg_max,

An absent reading became ``0``, was printed under a column headed *measured*,
and ``0 <= 4.0`` PASSED — a value nobody measured, reported as measured, passing
an IEC conformance check. Same for gust.

⭐ **WHY THIS ONE SURVIVED WHILE ITS NEIGHBOURS WERE FIXED.** The sign of the
comparison decides the failure direction:

===========================  =====================  ==========================
row                          check                  missing -> 0
===========================  =====================  ==========================
Irradiance                   ``>= 600``             0 >= 600 -> fails closed
Reflected apparent temp      ``!= 0``               -> fails closed
Wind average                 ``<= 4.0``             0 <= 4.0 -> **PASSED**
Wind gust                    ``<= 8.0``             0 <= 8.0 -> **PASSED**
===========================  =====================  ==========================

The two rows deliberately built to fail closed are both MINIMUM thresholds;
missing-as-zero fails them for free. Wind is a MAXIMUM threshold, so the same
zero is the best possible score. **A "must be below X" check treats absent data
as a perfect result.**

⚠️ Stricter than emissivity ON PURPOSE. IEC TS 62446-3 only requires the camera
to SUPPORT an emissivity setting, so an unrecorded emissivity still passes
(#590). It REQUIRES wind to be measured, so an unrecorded wind is a genuine
non-conformance.

🔑 **0 m/s is a real measurement** — dead calm — so "absent" and "zero" must stay
distinguishable. That is the whole reason ``.get(key, 0)`` was wrong, and the
case most likely to be broken by a future "simplification".
"""
from __future__ import annotations

import pytest

from tnv.report import _build_conditions_table

AVG = "Wind speed (average)"
GUST = "Wind gust"


def _rows(acq: dict, tmp_path) -> dict:
    table = _build_conditions_table({"acquisition": acq}, tmp_path)
    return {r["parameter"]: r for r in table}


# --------------------------------------------------------------------------- #
# ⭐ Absent must FAIL, not pass                                                 #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("parameter", [AVG, GUST])
def test_an_unrecorded_wind_fails_closed(parameter, tmp_path):
    """🔴 THE BUG. This used to render "0 m/s / PASS"."""
    row = _rows({}, tmp_path)[parameter]
    assert row["measured"] == "Not recorded"
    assert row["passed"] is False
    assert "0 m/s" not in row["measured"]


@pytest.mark.parametrize("parameter,key", [(AVG, "wind_avg_m_per_s"),
                                           (GUST, "wind_gust_m_per_s")])
@pytest.mark.parametrize("junk", [None, "", "n/a", "calm", [], {}, True, False])
def test_junk_is_not_recorded_rather_than_coerced(parameter, key, junk, tmp_path):
    """⚠️ A value that fails to parse must not become 0.0 and PASS — that is the
    original bug wearing a different hat. Booleans included: ``True`` is a valid
    float in Python and would score 1.0 m/s."""
    row = _rows({key: junk}, tmp_path)[parameter]
    assert row["measured"] == "Not recorded"
    assert row["passed"] is False


# --------------------------------------------------------------------------- #
# ⭐ ...but a measured calm is still a measurement                              #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("parameter,key", [(AVG, "wind_avg_m_per_s"),
                                           (GUST, "wind_gust_m_per_s")])
def test_a_measured_zero_passes_and_is_reported_as_measured(parameter, key, tmp_path):
    """🔑 THE TRAP IN THE FIX. Dead calm is a real reading and the ideal
    condition for thermography. Conflating it with "absent" — which the old
    ``.get(key, 0)`` did in the other direction — would now FAIL a perfectly
    good flight."""
    row = _rows({key: 0.0}, tmp_path)[parameter]
    assert row["measured"] == "0.0 m/s"
    assert row["passed"] is True


def test_absent_and_measured_zero_are_distinguishable(tmp_path):
    """Guards the guard: if these two ever render the same, every assertion
    above could pass while the distinction the fix exists for was gone."""
    absent = _rows({}, tmp_path)[AVG]
    calm = _rows({"wind_avg_m_per_s": 0.0}, tmp_path)[AVG]
    assert absent["measured"] != calm["measured"]
    assert absent["passed"] is not calm["passed"]


# --------------------------------------------------------------------------- #
# The threshold still works                                                    #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("value,expected", [(2.4, True), (4.0, True), (4.1, False)])
def test_the_average_threshold_still_discriminates(value, expected, tmp_path):
    row = _rows({"wind_avg_m_per_s": value}, tmp_path)[AVG]
    assert row["passed"] is expected
    assert row["measured"] == f"{value} m/s"


@pytest.mark.parametrize("value,expected", [(5.1, True), (8.0, True), (8.1, False)])
def test_the_gust_threshold_still_discriminates(value, expected, tmp_path):
    row = _rows({"wind_gust_m_per_s": value}, tmp_path)[GUST]
    assert row["passed"] is expected


def test_a_string_number_is_accepted_like_the_other_rows(tmp_path):
    """A hand-edited site.toml may quote the number. `resolve_emissivity`
    accepts that, so these rows do too — consistency beats a second convention."""
    row = _rows({"wind_avg_m_per_s": "2.4"}, tmp_path)[AVG]
    assert row["passed"] is True
    assert row["measured"] == "2.4 m/s"


def test_the_two_wind_rows_are_independent(tmp_path):
    """One recorded and one absent must not be merged into a single verdict."""
    rows = _rows({"wind_avg_m_per_s": 2.4}, tmp_path)
    assert rows[AVG]["passed"] is True
    assert rows[GUST]["passed"] is False
    assert rows[GUST]["measured"] == "Not recorded"


# --------------------------------------------------------------------------- #
# The neighbours that were already right must stay right                       #
# --------------------------------------------------------------------------- #


def test_the_minimum_threshold_rows_still_fail_closed(tmp_path):
    """⭐ The contrast that explains the whole finding: these two fail closed on
    a missing value because they are MINIMUM thresholds. If a future change
    flips one to a maximum, it inherits the wind bug."""
    rows = _rows({}, tmp_path)
    assert rows["Irradiance (plane of array)"]["passed"] is False
    assert rows["Reflected apparent temperature"]["passed"] is False
