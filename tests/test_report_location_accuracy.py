"""The report must state what its coordinates are worth (decision D-CS1).

🔴 IT STATED NEITHER. The report gave a single clustered anomaly count and told
field techs to "walk to the GPS coordinate" — an implied precision claim it never
backed. On a non-RTK flight those coordinates are metre-grade, and the count
moves materially across that band: block 072 clusters to 1,184 at 2.0 m, but
2,257 at 1.0 m and 653 at 3.0 m.

Quoting 1,184 alone is the same shape as every fabricated value this report has
already been cleaned of (#590 emissivity, #608 stabilization, #612 wind) — a
number carrying more confidence than the measurement supports.

⭐ `tnv/customer_pdf/schema.py` has always had `STANDARD_GPS_M` as a first-class
customer-facing tier. The gap was never the concept; the report just never said
which tier applied.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.report import _build_location_accuracy


def _analysis(tmp_path: Path, *, rtk: dict | None) -> Path:
    d = tmp_path / "analysis"
    d.mkdir(parents=True, exist_ok=True)
    if rtk is not None:
        (d / "detect_summary.json").write_text(json.dumps({"rtk": rtk}), encoding="utf-8")
    return d


_STABILITY = {"tolerance_m": 2.0, "band_low_m": 1.0, "band_high_m": 3.0,
              "count_tight": 2257, "count_at_tolerance": 1184, "count_loose": 653}


# --------------------------------------------------------------------------- #
# ⭐ A non-RTK run must SAY it is metre-grade                                   #
# --------------------------------------------------------------------------- #


def test_a_no_rtk_run_is_labelled_standard_gps(tmp_path):
    out = _build_location_accuracy(
        _analysis(tmp_path, rtk={"status": "no_rtk", "pose_count": 1455,
                                 "rtk_fix_count": 0}),
        {"count_stability": _STABILITY})
    assert "Standard GPS" in out["tier"]
    assert "metre-grade" in out["tier"]
    assert "1,455" in out["basis"]      # names the evidence, not just the verdict


def test_an_rtk_run_is_labelled_centimetre_grade(tmp_path):
    out = _build_location_accuracy(
        _analysis(tmp_path, rtk={"status": "rtk_fixed", "pose_count": 900,
                                 "rtk_fix_count": 900,
                                 "aggregate_horizontal_accuracy_m": 0.03}),
        {})
    assert "centimetre-grade" in out["tier"]
    assert "0.03" in out["basis"]


# --------------------------------------------------------------------------- #
# ⭐ The count must be given as a RANGE, never a lone figure                    #
# --------------------------------------------------------------------------- #


def test_the_count_carries_its_spread(tmp_path):
    out = _build_location_accuracy(_analysis(tmp_path, rtk=None),
                                   {"count_stability": _STABILITY})
    assert out["count_at_tolerance"] == 1184
    assert out["count_loose"] == 653 and out["count_tight"] == 2257
    assert out["band_low_m"] == 1.0 and out["band_high_m"] == 3.0


def test_the_spread_is_wide_enough_to_matter_on_real_data(tmp_path):
    """🔑 Guards the guard. If tight == loose the range would be decoration —
    pin that this fixture (block 072's real numbers) shows a real spread, so the
    assertions above are testing something."""
    out = _build_location_accuracy(_analysis(tmp_path, rtk=None),
                                   {"count_stability": _STABILITY})
    assert out["count_tight"] > out["count_at_tolerance"] > out["count_loose"]


# --------------------------------------------------------------------------- #
# Absent data must be OMITTED, never defaulted                                 #
# --------------------------------------------------------------------------- #


def test_nothing_recorded_returns_none_so_the_section_is_omitted(tmp_path):
    """⚠️ A site predating the measurement must not have a tier asserted for it.
    Omission is honest; a default would be a fabricated claim about accuracy."""
    assert _build_location_accuracy(_analysis(tmp_path, rtk=None), {}) is None


def test_stability_alone_still_reports(tmp_path):
    out = _build_location_accuracy(_analysis(tmp_path, rtk=None),
                                   {"count_stability": _STABILITY})
    assert out is not None and "tier" not in out


def test_rtk_alone_still_reports(tmp_path):
    out = _build_location_accuracy(
        _analysis(tmp_path, rtk={"status": "no_rtk", "pose_count": 10,
                                 "rtk_fix_count": 0}), {})
    assert out is not None and "count_at_tolerance" not in out


@pytest.mark.parametrize("junk", ["", None, [], 5])
def test_a_malformed_rtk_block_does_not_invent_a_tier(tmp_path, junk):
    out = _build_location_accuracy(_analysis(tmp_path, rtk=junk),
                                   {"count_stability": _STABILITY})
    assert out is None or "tier" not in out
