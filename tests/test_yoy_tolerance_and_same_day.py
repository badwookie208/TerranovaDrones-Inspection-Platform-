"""RTK-tier PR-1: year-over-year matching spans two inspections, and a same-day
segment is not a prior inspection.

Two defects fixed together because the tolerance work is meaningless while the
matcher is comparing a flight against another pass of itself.
"""
from __future__ import annotations

from datetime import date

import pytest

from tnv.analyze import _flight_date
from tnv.cluster import MODULE_WIDTH_M, derive_yoy_tolerance_m

RTK_TIGHT = {"status": "rtk", "pose_count": 2000, "aggregate_horizontal_accuracy_m": 0.02}
RTK_LOOSE = {"status": "rtk", "pose_count": 2000, "aggregate_horizontal_accuracy_m": 0.9}
NO_RTK = {"status": "no_rtk", "pose_count": 2000}


# --------------------------------------------------------------------------
# The two-inspection tolerance
# --------------------------------------------------------------------------

def test_two_rtk_years_are_far_tighter_than_the_old_hardcoded_default():
    """The whole point of the RTK tier: per-module year-over-year tracking.

    5.0 m spans ~4.4 modules at 1.13 m pitch, so the old default could not tell a
    module from its neighbours across years.
    """
    tol, _ = derive_yoy_tolerance_m(RTK_TIGHT, RTK_TIGHT)
    assert tol < 2.0
    assert tol / MODULE_WIDTH_M < 2.0        # under two modules
    assert tol < 5.0                         # strictly better than the old default


def test_two_non_rtk_years_are_looser_than_two_rtk_years():
    rtk, _ = derive_yoy_tolerance_m(RTK_TIGHT, RTK_TIGHT)
    non, _ = derive_yoy_tolerance_m(NO_RTK, NO_RTK)
    assert non > rtk


@pytest.mark.parametrize("a,b", [(RTK_TIGHT, NO_RTK), (NO_RTK, RTK_TIGHT)])
def test_a_mixed_pair_never_claims_the_better_year(a, b):
    """🔴 The scope's explicit requirement.

    Selling per-module YoY on a customer's first RTK flight, when last year was
    consumer GPS, would be selling something the data cannot support.
    """
    mixed, _ = derive_yoy_tolerance_m(a, b)
    both_good, _ = derive_yoy_tolerance_m(RTK_TIGHT, RTK_TIGHT)
    assert mixed > both_good


def test_quadrature_is_never_tighter_than_the_worse_year():
    """sqrt(a²+b²) >= max(a,b) — the degrade-to-the-looser guarantee, structurally."""
    for a, b in ((RTK_TIGHT, NO_RTK), (NO_RTK, NO_RTK), (RTK_LOOSE, RTK_TIGHT)):
        combined, _ = derive_yoy_tolerance_m(a, b)
        ta, _ = derive_yoy_tolerance_m(a, a)
        tb, _ = derive_yoy_tolerance_m(b, b)
        assert combined >= max(ta, tb) / 2 ** 0.5   # each single-year value is a*sqrt2


def test_never_tighter_than_one_module():
    """Two perfect receivers must still match the same module to itself."""
    perfect = {"status": "rtk", "pose_count": 10, "aggregate_horizontal_accuracy_m": 0.001}
    tol, _ = derive_yoy_tolerance_m(perfect, perfect)
    assert tol >= MODULE_WIDTH_M


def test_basis_records_both_years():
    """Compliance has to see which years' accuracy produced the number."""
    _, basis = derive_yoy_tolerance_m(RTK_TIGHT, NO_RTK)
    assert basis["current_rtk_status"] == "rtk"
    assert basis["prior_rtk_status"] == "no_rtk"
    assert basis["yoy_basis"] == "quadrature_of_both_inspections"


@pytest.mark.parametrize("bad", [None, {}, {"status": "unknown"}, "garbage"])
def test_unreadable_rtk_info_degrades_rather_than_raising(bad):
    tol, _ = derive_yoy_tolerance_m(bad, NO_RTK)
    assert tol > 0


# --------------------------------------------------------------------------
# The same-day guard
# --------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ({"flight": {"date": "2026-07-31"}}, date(2026, 7, 31)),
    ({"flight": {"date": date(2026, 7, 31)}}, date(2026, 7, 31)),
    ({"flight": {}}, None),
    ({}, None),
    ({"flight": {"date": "not-a-date"}}, None),
])
def test_flight_date_parsing(raw, expected):
    assert _flight_date(raw) == expected


def _drive_apply_repeat_tagging(monkeypatch, tmp_path, runs, current_date="2026-07-31"):
    """Run the REAL _apply_repeat_tagging and capture which prior run it chose.

    An earlier version of these tests re-implemented the filter inline and so
    passed even with the guard removed. This drives the actual code path.
    """
    import tnv.analyze as az

    (tmp_path / "sites").mkdir()
    site_dir = tmp_path / "sites" / "blk-current"
    site_dir.mkdir()
    (site_dir / "site.toml").write_text("", encoding="utf-8")

    captured = {}
    monkeypatch.setattr(az, "location_id_from_site_toml", lambda *a, **k: "loc-1")
    monkeypatch.setattr(az, "list_runs_for_location", lambda *a, **k: runs)
    monkeypatch.setattr(az, "_emit_repeat_matched", lambda *a, **k: None)
    monkeypatch.setattr(az, "_read_rtk_info", lambda *a, **k: None)

    def fake_tag(classified, prior_run, **kw):
        captured["prior_run"] = prior_run
        captured["kwargs"] = kw
        return None          # return value is not asserted on
    monkeypatch.setattr(az, "tag_repeat_anomalies", fake_tag)

    cfg = {"site": {"short_id": "blk-current"}, "flight": {"date": current_date}}
    az._apply_repeat_tagging(site_dir, cfg, [])
    return captured


def _run(short_id, d, tmp_path):
    from types import SimpleNamespace
    return SimpleNamespace(short_id=short_id, flight_date=d,
                           site_dir=tmp_path / "sites" / short_id)


def test_same_day_segments_are_excluded_from_prior_runs(monkeypatch, tmp_path):
    """🔴 Block 072 is three passes in one hour sharing a location_id AND a date.

    Matching against those would stamp prior_run_match on defects seen twice in
    sixty minutes — which reads on a customer report as a persistent fault.
    """
    runs = [_run("blk-seg2", date(2026, 7, 31), tmp_path),
            _run("blk-seg3", date(2026, 7, 31), tmp_path)]
    got = _drive_apply_repeat_tagging(monkeypatch, tmp_path, runs)
    assert got["prior_run"] is None, "a same-day segment was treated as a prior inspection"


def test_a_genuinely_earlier_inspection_is_still_matched(monkeypatch, tmp_path):
    """The guard must not disable year-over-year entirely."""
    runs = [_run("blk-seg2", date(2026, 7, 31), tmp_path),
            _run("blk-lastyear", date(2025, 7, 30), tmp_path)]
    got = _drive_apply_repeat_tagging(monkeypatch, tmp_path, runs)
    assert got["prior_run"] is not None
    assert got["prior_run"].short_id == "blk-lastyear"


def test_a_run_with_no_parseable_date_is_not_treated_as_prior(monkeypatch, tmp_path):
    runs = [_run("blk-undated", None, tmp_path)]
    got = _drive_apply_repeat_tagging(monkeypatch, tmp_path, runs)
    assert got["prior_run"] is None


def test_the_yoy_tolerance_is_passed_to_the_matcher(monkeypatch, tmp_path):
    """The derived two-inspection tolerance must actually reach tag_repeat_anomalies."""
    runs = [_run("blk-lastyear", date(2025, 7, 30), tmp_path)]
    got = _drive_apply_repeat_tagging(monkeypatch, tmp_path, runs)
    assert "spatial_tolerance_m" in got["kwargs"]
    assert got["kwargs"]["spatial_tolerance_m"] > 0
