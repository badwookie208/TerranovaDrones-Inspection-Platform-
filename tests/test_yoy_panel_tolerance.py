"""The year-over-year PANEL must match at the tolerance the two flights'
own RTK accuracy warrants, not the historical hardcoded 5.0 m.

Background. A deliverable computes the year-over-year relationship in two
independent places:

* ``tag_repeat_anomalies`` (driven by :mod:`tnv.analyze`) stamps
  ``prior_run_match`` onto each anomaly — the per-anomaly
  "(Repeat from YYYY-MM-DD)" line.
* ``compute_yoy`` (driven by ``build_yoy_report_for_render``) produces the
  panel's repeat / new / resolved counts on the PDF and customer portal.

Only the first was made RTK-aware when the RTK tier was scoped. The panel
kept matching at 5.0 m — ~4x the 1.13 m module pitch — so the two halves of
the SAME document could disagree about whether a defect is a repeat.

These tests pin the behaviour, not just the plumbing: the separations used
below are asserted to fall INSIDE the band between the derived tolerance and
the old default, so a test that stops discriminating fails loudly rather than
passing for free.
"""
from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import pytest

from tnv.cluster import yoy_tolerance_for_pair
from tnv.site_history import SiteRun
from tnv.yoy import compute_yoy
from tnv.yoy.anomaly_matcher import _haversine_m

# Metres per degree of latitude — good to ~0.1% at these latitudes, and the
# tests assert the realised separation rather than trusting this constant.
_M_PER_DEG_LAT = 111_320.0

_HISTORICAL_M = 5.0
_BASE_LAT = 32.10
_BASE_LON = -102.58

_RTK_BLOCK = {
    "status": "rtk",
    "aggregate_horizontal_accuracy_m": 0.02,
    "pose_count": 100,
    "rtk_fix_count": 100,
    "no_fix_count": 0,
    "accuracy_sample_count": 100,
}


def _anom(id_: str, address: str, *, lat: float, lon: float) -> dict:
    return {
        "id": id_,
        "lat": lat,
        "lon": lon,
        "address": address,
        "class_slug": "string_outage",
        "class_name": "string_outage",
        "severity": "High",
    }


def _site_run(tmp_path: Path, short_id: str, flight_date: date) -> SiteRun:
    site_dir = tmp_path / "sites" / short_id
    site_dir.mkdir(parents=True, exist_ok=True)
    return SiteRun(
        location_id="test-location",
        short_id=short_id,
        site_dir=site_dir,
        flight_date=flight_date,
        customer_slug="acme",
        site_name="Test Site",
    )


def _write_outputs(site_dir: Path, *, anomalies: list[dict], rtk: dict | None) -> None:
    analysis = site_dir / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    (analysis / "anomalies.json").write_text(json.dumps(anomalies), encoding="utf-8")
    (analysis / "summary.json").write_text(
        json.dumps({"anomaly_count": len(anomalies), "affected_kw": 1.0,
                    "p1_recoverable_annual_usd": 100.0}),
        encoding="utf-8",
    )
    if rtk is not None:
        (analysis / "detect_summary.json").write_text(
            json.dumps({"rtk": rtk}), encoding="utf-8"
        )


def _pair(tmp_path: Path, *, separation_m: float, rtk: dict | None):
    """Two runs whose single anomalies sit *separation_m* apart with
    DIFFERENT addresses, so only the spatial fallback can match them."""
    offset_deg = separation_m / _M_PER_DEG_LAT
    current = _site_run(tmp_path, "acme-block-a-2026-05-18", date(2026, 5, 18))
    prior = _site_run(tmp_path, "acme-block-a-2025-05-18", date(2025, 5, 18))
    _write_outputs(
        current.site_dir,
        anomalies=[_anom("C-1", "INV-03 / STR-12", lat=_BASE_LAT, lon=_BASE_LON)],
        rtk=rtk,
    )
    _write_outputs(
        prior.site_dir,
        anomalies=[_anom("P-1", "INV-03 / STR-13",
                         lat=_BASE_LAT + offset_deg, lon=_BASE_LON)],
        rtk=rtk,
    )
    realised = _haversine_m(_BASE_LAT, _BASE_LON, _BASE_LAT + offset_deg, _BASE_LON)
    return current, prior, realised


# --------------------------------------------------------------------------- #
# The behavioural test — a neighbouring module is NOT a repeat                 #
# --------------------------------------------------------------------------- #


def test_panel_does_not_call_a_neighbouring_module_a_repeat(tmp_path):
    """Two defects 4 m apart at different addresses are NOT the same defect.

    4 m is ~3.5 module widths. The old 5.0 m default matched them, which
    prints "also present at the previous inspection" against a module that
    had no prior finding.
    """
    current, prior, realised = _pair(tmp_path, separation_m=4.0, rtk=None)

    derived, _ = yoy_tolerance_for_pair(current.site_dir, prior.site_dir)
    # The test only means something if the separation discriminates between
    # the two tolerances. Assert that, don't assume it.
    assert derived < realised < _HISTORICAL_M, (
        f"separation {realised:.2f} m no longer sits between the derived "
        f"tolerance {derived:.2f} m and the historical {_HISTORICAL_M} m"
    )

    report = compute_yoy(current, [prior])
    assert report.repeat_anomalies == []
    assert len(report.new_anomalies) == 1
    assert len(report.resolved_anomalies) == 1


def test_the_old_default_would_have_matched_them(tmp_path):
    """Control: the same pair DOES match at 5.0 m.

    Without this, the test above could pass because the matcher never
    matches anything — it would be green against a broken matcher.
    """
    current, prior, _ = _pair(tmp_path, separation_m=4.0, rtk=None)
    report = compute_yoy(current, [prior], spatial_tolerance_m=_HISTORICAL_M)
    assert len(report.repeat_anomalies) == 1
    assert report.new_anomalies == []
    assert report.resolved_anomalies == []


def test_same_module_across_years_still_matches(tmp_path):
    """The tightened tolerance must not break the case it exists to serve:
    the SAME module, seen twice, with two flights' position error between."""
    current, prior, realised = _pair(tmp_path, separation_m=1.0, rtk=None)
    derived, _ = yoy_tolerance_for_pair(current.site_dir, prior.site_dir)
    assert realised < derived
    report = compute_yoy(current, [prior])
    assert len(report.repeat_anomalies) == 1


# --------------------------------------------------------------------------- #
# Derivation reads the RTK data                                                #
# --------------------------------------------------------------------------- #


def test_rtk_pair_derives_a_tighter_tolerance_than_a_non_rtk_pair(tmp_path):
    """Proves the derivation reads detect_summary.json rather than
    returning a constant that merely happens to differ from 5.0."""
    rtk_cur, rtk_pri, _ = _pair(tmp_path / "rtk", separation_m=1.0, rtk=_RTK_BLOCK)
    non_cur, non_pri, _ = _pair(tmp_path / "non", separation_m=1.0, rtk=None)

    rtk_tol, _ = yoy_tolerance_for_pair(rtk_cur.site_dir, rtk_pri.site_dir)
    non_tol, _ = yoy_tolerance_for_pair(non_cur.site_dir, non_pri.site_dir)

    assert rtk_tol < non_tol < _HISTORICAL_M


def test_explicit_tolerance_still_overrides_the_derivation(tmp_path):
    """An explicit float is honoured — the derivation is the default, not a
    mandate, so a caller investigating a fleet with re-cabling events can
    still widen it deliberately."""
    current, prior, _ = _pair(tmp_path, separation_m=4.0, rtk=None)
    assert len(compute_yoy(current, [prior], spatial_tolerance_m=10.0).repeat_anomalies) == 1
    assert compute_yoy(current, [prior], spatial_tolerance_m=0.5).repeat_anomalies == []


# --------------------------------------------------------------------------- #
# The two consumers must agree                                                 #
# --------------------------------------------------------------------------- #


def test_analyze_and_panel_derive_the_same_tolerance(tmp_path):
    """The anti-drift test. Both YoY consumers must resolve the same pair of
    inspections to the same distance — that they did NOT is the whole bug.

    Asserts they route through one function rather than two that agree today
    and drift tomorrow.
    """
    import tnv.analyze as analyze
    import tnv.yoy.yoy as yoy_mod

    current, prior, _ = _pair(tmp_path, separation_m=4.0, rtk=_RTK_BLOCK)

    # analyze's view of the same pair
    analyze_tol, _ = yoy_tolerance_for_pair(current.site_dir, prior.site_dir)

    captured: dict = {}
    real_match = yoy_mod.match_anomalies

    def _capture(cur, pri, *, spatial_tolerance_m):
        captured["tolerance"] = spatial_tolerance_m
        return real_match(cur, pri, spatial_tolerance_m=spatial_tolerance_m)

    yoy_mod.match_anomalies = _capture
    try:
        compute_yoy(current, [prior])
    finally:
        yoy_mod.match_anomalies = real_match

    assert captured["tolerance"] == analyze_tol
    # and it is emphatically not the old default
    assert captured["tolerance"] != _HISTORICAL_M
    # analyze reads RTK through the same helper the panel now uses
    assert analyze._read_rtk_info(current.site_dir) == _RTK_BLOCK


# --------------------------------------------------------------------------- #
# The fallback is loud                                                         #
# --------------------------------------------------------------------------- #


def test_derivation_failure_warns_rather_than_silently_widening(tmp_path, caplog,
                                                               monkeypatch):
    """A derivation that raises must fall back AND say so.

    The fallback value is the wide historical default, so a silent fallback
    is indistinguishable from the bug this change fixes.
    """
    import tnv.cluster as cluster_mod

    current, prior, _ = _pair(tmp_path, separation_m=4.0, rtk=None)

    def _boom(*_a, **_k):
        raise RuntimeError("derivation exploded")

    monkeypatch.setattr(cluster_mod, "yoy_tolerance_for_pair", _boom)

    with caplog.at_level(logging.WARNING, logger="tnv.yoy.yoy"):
        report = compute_yoy(current, [prior])

    # fell back to the wide default, so the pair matches again
    assert len(report.repeat_anomalies) == 1
    assert any("tolerance derivation failed" in r.message for r in caplog.records), (
        "the fallback to a wider tolerance was not logged"
    )


def test_first_inspection_needs_no_derivation(tmp_path):
    """No prior run → no pair → the derivation must not run or raise."""
    current, _prior, _ = _pair(tmp_path, separation_m=4.0, rtk=None)
    report = compute_yoy(current, [])
    assert report.is_first_inspection is True
