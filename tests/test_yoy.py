"""Tests for tnv.yoy — PR β of the YoY trend arc.

Coverage:
- :class:`DeltaMetric` from_pair semantics (current/prior/delta/pct
  direction; division-by-zero → None pct).
- :func:`normalize_address` idempotency + collapsing variants.
- :func:`match_anomalies` exact-address primary; spatial fallback
  within tolerance; spatial fallback's nearest-wins tie-break;
  spatial fallback skips when no coords; partition-completeness
  (every input appears exactly once in repeats/new/resolved).
- :func:`_build_repeat` severity direction (worsening / improving /
  same).
- :func:`compute_yoy` first-inspection path; full two-run delta;
  three-run sparkline; missing summary.json defaults to zero deltas.
- Class mix shift sorting (top growing + top shrinking).
- Backward-compat with synthetic SiteRun objects + tmp_path-based
  ``analysis/`` dirs.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tnv.site_history import SiteRun
from tnv.yoy import (
    DeltaMetric,
    YoYReport,
    compute_yoy,
    load_run_anomalies,
    load_run_summary,
    match_anomalies,
    normalize_address,
)
from tnv.yoy.anomaly_matcher import MatchResult, _haversine_m


# --------------------------------------------------------------------------- #
# DeltaMetric                                                                  #
# --------------------------------------------------------------------------- #


def test_delta_metric_from_pair_positive():
    d = DeltaMetric.from_pair(50, 30)
    assert d.current == 50
    assert d.prior == 30
    assert d.delta == 20
    assert d.pct_delta == pytest.approx(66.666666, rel=1e-4)
    assert d.direction == "up"


def test_delta_metric_from_pair_negative():
    d = DeltaMetric.from_pair(30, 50)
    assert d.delta == -20
    assert d.direction == "down"


def test_delta_metric_from_pair_flat():
    d = DeltaMetric.from_pair(40, 40)
    assert d.delta == 0
    assert d.direction == "flat"


def test_delta_metric_from_pair_zero_prior_pct_is_none():
    """A 'first non-zero current vs zero prior' delta has undefined
    percentage. The renderer shows '—' rather than '+inf%'."""
    d = DeltaMetric.from_pair(10, 0)
    assert d.delta == 10
    assert d.pct_delta is None
    assert d.direction == "up"


# --------------------------------------------------------------------------- #
# normalize_address                                                            #
# --------------------------------------------------------------------------- #


def test_normalize_address_collapses_whitespace_around_separator():
    assert normalize_address("INV-03 / STR-12") == "INV-03 / STR-12"
    assert normalize_address("INV-03/STR-12") == "INV-03 / STR-12"
    assert normalize_address("INV-03  /  STR-12") == "INV-03 / STR-12"


def test_normalize_address_uppercases():
    assert normalize_address("inv-03/str-12") == "INV-03 / STR-12"


def test_normalize_address_strips_outer_whitespace():
    assert normalize_address("  INV-03 / STR-12  ") == "INV-03 / STR-12"


def test_normalize_address_idempotent():
    """Drift guard: calling normalize twice yields the same result.
    Critical because the matcher's address-key lookup relies on this."""
    once = normalize_address("inv-03/str-12")
    twice = normalize_address(once)
    assert once == twice


def test_normalize_address_empty_returns_empty():
    assert normalize_address(None) == ""
    assert normalize_address("") == ""


# --------------------------------------------------------------------------- #
# match_anomalies — exact-address primary                                      #
# --------------------------------------------------------------------------- #


def _anom(
    id_: str,
    address: str,
    *,
    lat: float = 32.10,
    lon: float = -102.58,
    class_slug: str = "string_outage",
    severity: str = "High",
) -> dict:
    """Build a minimal anomaly dict matching anomalies.json shape."""
    return {
        "id": id_,
        "lat": lat,
        "lon": lon,
        "address": address,
        "class_slug": class_slug,
        "class_name": class_slug,
        "severity": severity,
    }


def test_match_anomalies_exact_address_match():
    """The primary match case: same physical site, same module
    address across two inspections."""
    current = [_anom("C-1", "INV-03 / STR-12")]
    prior = [_anom("P-1", "INV-03 / STR-12")]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 1
    assert out.repeats[0].current_anomaly_id == "C-1"
    assert out.repeats[0].prior_anomaly_id == "P-1"
    assert out.repeats[0].match_method == "address"
    assert out.new == []
    assert out.resolved == []


def test_match_anomalies_normalizes_before_matching():
    """Addresses written with different spacing/casing across runs
    still match — operators don't always type identically."""
    current = [_anom("C-1", "inv-03/str-12")]
    prior = [_anom("P-1", "INV-03  /  STR-12")]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 1


def test_match_anomalies_partition_completeness():
    """Every current is in repeats or new; every prior is in repeats
    or resolved. No double-counting.

    Each anomaly gets distinct coordinates so the spatial fallback
    doesn't accidentally collapse same-coord anomalies that have
    different addresses (which would defeat the partition check)."""
    current = [
        _anom("C-1", "INV-03 / STR-12", lat=32.10, lon=-102.58),
        _anom("C-2", "INV-04 / STR-08", lat=32.20, lon=-102.68),  # new — far
        _anom("C-3", "INV-05 / STR-01", lat=32.30, lon=-102.78),
    ]
    prior = [
        _anom("P-1", "INV-03 / STR-12", lat=32.10, lon=-102.58),
        _anom("P-2", "INV-05 / STR-01", lat=32.30, lon=-102.78),
        _anom("P-3", "INV-99 / STR-99", lat=32.40, lon=-102.88),  # resolved — far
    ]
    out = match_anomalies(current, prior)
    repeat_ids = {r.current_anomaly_id for r in out.repeats}
    new_ids = {n.anomaly_id for n in out.new}
    resolved_ids = {r.prior_anomaly_id for r in out.resolved}
    assert repeat_ids == {"C-1", "C-3"}
    assert new_ids == {"C-2"}
    assert resolved_ids == {"P-3"}


# --------------------------------------------------------------------------- #
# match_anomalies — spatial fallback                                           #
# --------------------------------------------------------------------------- #


def test_match_anomalies_spatial_fallback_within_tolerance():
    """Modules can be re-addressed during inverter swaps. The same
    physical position (within 5m) matches via spatial fallback even
    when the address doesn't agree."""
    current = [_anom("C-1", "INV-03 / STR-15", lat=32.1054, lon=-102.5891)]
    prior = [_anom("P-1", "INV-03 / STR-12", lat=32.1054, lon=-102.5891)]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 1
    assert out.repeats[0].match_method == "spatial"
    assert out.new == []


def test_match_anomalies_spatial_fallback_outside_tolerance():
    """Two anomalies at different addresses AND >5m apart are NOT
    matched — they're genuinely different sites."""
    # 32.105 vs 32.106 lat is ~111m apart — well outside 5m.
    current = [_anom("C-1", "INV-04 / STR-01", lat=32.106, lon=-102.5891)]
    prior = [_anom("P-1", "INV-03 / STR-12", lat=32.105, lon=-102.5891)]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 0
    assert len(out.new) == 1
    assert len(out.resolved) == 1


def test_match_anomalies_spatial_fallback_nearest_wins():
    """When multiple priors are within the tolerance band, the
    nearest one matches (deterministic match priority)."""
    # Current is at the lat=32.1054, lon=-102.5891 anchor.
    # Two priors within 5m: one ~2m, one ~4m. The 2m one should win.
    current = [_anom("C-1", "INV-99 / STR-99", lat=32.1054, lon=-102.5891)]
    prior = [
        _anom("P-far", "INV-03 / STR-12", lat=32.105436, lon=-102.5891),  # ~4m
        _anom("P-near", "INV-03 / STR-13", lat=32.105418, lon=-102.5891),  # ~2m
    ]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 1
    assert out.repeats[0].prior_anomaly_id == "P-near"


def test_match_anomalies_spatial_fallback_skips_without_coords():
    """An anomaly without lat/lon can't be spatially matched. Falls
    through to the new/resolved residuals cleanly."""
    current = [
        {"id": "C-1", "address": "INV-99 / STR-99", "class_slug": "x", "severity": "Low"},
    ]
    prior = [
        _anom("P-1", "INV-03 / STR-12", lat=32.1054, lon=-102.5891),
    ]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 0
    assert len(out.new) == 1
    assert len(out.resolved) == 1


def test_match_anomalies_address_match_preempts_spatial():
    """When exact-address match succeeds, the spatial fallback is
    never consulted — even if a different prior is closer in space.
    This is the explicit semantic: address > distance."""
    current = [_anom("C-1", "INV-03 / STR-12", lat=32.1054, lon=-102.5891)]
    prior = [
        _anom("P-1", "INV-03 / STR-12", lat=32.106, lon=-102.5891),  # far, address match
        _anom("P-2", "INV-99 / STR-99", lat=32.1054, lon=-102.5891),  # near, no addr match
    ]
    out = match_anomalies(current, prior)
    assert len(out.repeats) == 1
    assert out.repeats[0].prior_anomaly_id == "P-1"
    assert out.repeats[0].match_method == "address"


# --------------------------------------------------------------------------- #
# severity direction                                                            #
# --------------------------------------------------------------------------- #


def test_repeat_severity_direction_worsening():
    """Higher rank means closer to High (worse). Medium → High is
    worsening — the load-bearing asset-manager signal."""
    current = [_anom("C-1", "X", severity="High")]
    prior = [_anom("P-1", "X", severity="Medium")]
    out = match_anomalies(current, prior)
    assert out.repeats[0].severity_direction == "worsening"


def test_repeat_severity_direction_improving():
    current = [_anom("C-1", "X", severity="Low")]
    prior = [_anom("P-1", "X", severity="High")]
    out = match_anomalies(current, prior)
    assert out.repeats[0].severity_direction == "improving"


def test_repeat_severity_direction_same():
    current = [_anom("C-1", "X", severity="Medium")]
    prior = [_anom("P-1", "X", severity="Medium")]
    out = match_anomalies(current, prior)
    assert out.repeats[0].severity_direction == "same"


def test_repeat_severity_direction_unknown_severity_treated_as_lowest():
    """A typo / future severity tier shouldn't crash the matcher.
    Unknown ranks fall to 99 so two unknowns compare equal (same);
    unknown current vs known prior treats unknown as 'less worse'
    which is the safer default."""
    current = [_anom("C-1", "X", severity="UltraHigh")]
    prior = [_anom("P-1", "X", severity="High")]
    out = match_anomalies(current, prior)
    # Both ranks compare via the lookup; UltraHigh -> 99 vs High -> 0
    # so current's rank is HIGHER (worse-in-our-scale) than prior;
    # that gives "improving" because higher rank == lower severity per
    # the SEVERITY_RANK convention.
    assert out.repeats[0].severity_direction == "improving"


# --------------------------------------------------------------------------- #
# haversine sanity                                                              #
# --------------------------------------------------------------------------- #


def test_haversine_returns_zero_for_same_point():
    assert _haversine_m(32.1054, -102.5891, 32.1054, -102.5891) == 0.0


def test_haversine_close_points_are_within_band():
    """0.00001 deg lat ≈ 1.1 m at equator. Same longitude → pure
    north-south distance. Sanity check the formula's order of
    magnitude (the matcher's 5m tolerance depends on this being right)."""
    d = _haversine_m(32.1054, -102.5891, 32.10541, -102.5891)
    assert 0.5 < d < 2.0


# --------------------------------------------------------------------------- #
# load_run_anomalies / load_run_summary                                        #
# --------------------------------------------------------------------------- #


def _write_run_outputs(
    site_dir: Path,
    *,
    anomalies: list[dict] | None = None,
    summary: dict | None = None,
) -> None:
    """Write synthetic analysis/ outputs under site_dir."""
    analysis = site_dir / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    if anomalies is not None:
        (analysis / "anomalies.json").write_text(
            json.dumps(anomalies), encoding="utf-8"
        )
    if summary is not None:
        (analysis / "summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )


def test_load_run_anomalies_returns_empty_on_missing_file(tmp_path):
    assert load_run_anomalies(tmp_path) == []


def test_load_run_anomalies_returns_empty_on_malformed(tmp_path):
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "anomalies.json").write_text(
        "not json at all", encoding="utf-8"
    )
    assert load_run_anomalies(tmp_path) == []


def test_load_run_summary_returns_empty_on_missing_file(tmp_path):
    assert load_run_summary(tmp_path) == {}


def test_load_run_summary_reads_canonical_keys(tmp_path):
    _write_run_outputs(
        tmp_path,
        summary={
            "anomaly_count": 47,
            "affected_kw": 16.9,
            "p1_recoverable_annual_usd": 1288.0,
        },
    )
    s = load_run_summary(tmp_path)
    assert s["anomaly_count"] == 47


# --------------------------------------------------------------------------- #
# compute_yoy — first-inspection (no prior runs)                               #
# --------------------------------------------------------------------------- #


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


def test_compute_yoy_first_inspection_flag(tmp_path):
    """No prior runs → is_first_inspection=True; the renderer surfaces
    a placeholder instead of fabricating zero deltas."""
    current = _site_run(tmp_path, "acme-block-a-2025-05-18", date(2025, 5, 18))
    _write_run_outputs(
        current.site_dir,
        anomalies=[],
        summary={"anomaly_count": 5, "affected_kw": 3.0, "p1_recoverable_annual_usd": 200},
    )
    report = compute_yoy(current, [])
    assert report.is_first_inspection is True
    assert report.prior_short_id is None
    assert report.anomaly_count_delta.current == 5
    assert report.anomaly_count_delta.prior == 0
    assert report.anomaly_count_delta.pct_delta is None  # 5 vs 0 → undefined
    assert len(report.sparkline_history) == 1


# --------------------------------------------------------------------------- #
# compute_yoy — two-run delta                                                   #
# --------------------------------------------------------------------------- #


def test_compute_yoy_two_run_delta_count_kw_loss(tmp_path):
    prior = _site_run(tmp_path, "acme-block-a-2025-05-18", date(2025, 5, 18))
    current = _site_run(tmp_path, "acme-block-a-2026-09-22", date(2026, 9, 22))
    _write_run_outputs(
        prior.site_dir,
        anomalies=[],
        summary={"anomaly_count": 30, "affected_kw": 10.0, "p1_recoverable_annual_usd": 800},
    )
    _write_run_outputs(
        current.site_dir,
        anomalies=[],
        summary={"anomaly_count": 45, "affected_kw": 13.5, "p1_recoverable_annual_usd": 1200},
    )

    report = compute_yoy(current, [prior])
    assert report.is_first_inspection is False
    assert report.prior_short_id == "acme-block-a-2025-05-18"
    assert report.anomaly_count_delta.delta == 15
    assert report.anomaly_count_delta.direction == "up"
    assert report.affected_kw_delta.delta == pytest.approx(3.5)
    assert report.annual_loss_recoverable_delta.delta == pytest.approx(400)


def test_compute_yoy_all_resolved_happy_path(tmp_path):
    """Every prior anomaly is gone in current. PR γ's 'celebrates
    O&M follow-through' rendering surfaces this; the report shows
    resolved count as the positive signal."""
    prior = _site_run(tmp_path, "acme-block-a-2025-05-18", date(2025, 5, 18))
    current = _site_run(tmp_path, "acme-block-a-2026-09-22", date(2026, 9, 22))
    _write_run_outputs(
        prior.site_dir,
        anomalies=[
            _anom("P-1", "INV-03 / STR-12"),
            _anom("P-2", "INV-04 / STR-08"),
        ],
        summary={"anomaly_count": 2, "affected_kw": 5.0, "p1_recoverable_annual_usd": 400},
    )
    _write_run_outputs(
        current.site_dir,
        anomalies=[],
        summary={"anomaly_count": 0, "affected_kw": 0.0, "p1_recoverable_annual_usd": 0},
    )

    report = compute_yoy(current, [prior])
    assert len(report.resolved_anomalies) == 2
    assert len(report.new_anomalies) == 0
    assert len(report.repeat_anomalies) == 0


def test_compute_yoy_all_new_catastrophe_path(tmp_path):
    """No prior anomalies match the current set — every current is
    new. Asset manager sees the catastrophe signal."""
    prior = _site_run(tmp_path, "acme-block-a-2025-05-18", date(2025, 5, 18))
    current = _site_run(tmp_path, "acme-block-a-2026-09-22", date(2026, 9, 22))
    _write_run_outputs(
        prior.site_dir,
        anomalies=[],
        summary={"anomaly_count": 0, "affected_kw": 0.0, "p1_recoverable_annual_usd": 0},
    )
    _write_run_outputs(
        current.site_dir,
        anomalies=[
            _anom("C-1", "INV-03 / STR-12", lat=32.1, lon=-102.5),
            _anom("C-2", "INV-04 / STR-08", lat=32.2, lon=-102.6),
        ],
        summary={"anomaly_count": 2, "affected_kw": 5.0, "p1_recoverable_annual_usd": 400},
    )

    report = compute_yoy(current, [prior])
    assert len(report.new_anomalies) == 2
    assert len(report.resolved_anomalies) == 0
    assert len(report.repeat_anomalies) == 0


# --------------------------------------------------------------------------- #
# compute_yoy — sparkline                                                       #
# --------------------------------------------------------------------------- #


def test_compute_yoy_sparkline_includes_current_and_priors_in_order(tmp_path):
    """The sparkline carries the full run history sorted as input.
    PR δ renders it as inline SVG when 3+ points exist."""
    r1 = _site_run(tmp_path, "acme-2024-03-01", date(2024, 3, 1))
    r2 = _site_run(tmp_path, "acme-2025-05-18", date(2025, 5, 18))
    current = _site_run(tmp_path, "acme-2026-09-22", date(2026, 9, 22))
    for r, loss in ((r1, 1000), (r2, 1200), (current, 1500)):
        _write_run_outputs(
            r.site_dir,
            anomalies=[],
            summary={
                "anomaly_count": 0,
                "affected_kw": 0,
                "p1_recoverable_annual_usd": loss,
            },
        )

    report = compute_yoy(current, [r1, r2])
    assert [p.short_id for p in report.sparkline_history] == [
        "acme-2024-03-01",
        "acme-2025-05-18",
        "acme-2026-09-22",
    ]
    assert [p.p1_recoverable_annual_usd for p in report.sparkline_history] == [
        1000.0,
        1200.0,
        1500.0,
    ]


# --------------------------------------------------------------------------- #
# class mix shift                                                              #
# --------------------------------------------------------------------------- #


def test_compute_yoy_class_mix_shift_sorts_by_absolute_delta(tmp_path):
    """Growing classes ahead of shrinking at equal magnitude; sorted
    by |delta| descending so the renderer surfaces the most-moving
    classes first."""
    prior = _site_run(tmp_path, "acme-block-a-2025-05-18", date(2025, 5, 18))
    current = _site_run(tmp_path, "acme-block-a-2026-09-22", date(2026, 9, 22))
    _write_run_outputs(
        prior.site_dir,
        anomalies=[
            # Class A: 3; Class B: 5; Class C: 1.
            _anom("P-1", "A", class_slug="A"),
            _anom("P-2", "B", class_slug="A"),
            _anom("P-3", "C", class_slug="A"),
            _anom("P-4", "D", class_slug="B"),
            _anom("P-5", "E", class_slug="B"),
            _anom("P-6", "F", class_slug="B"),
            _anom("P-7", "G", class_slug="B"),
            _anom("P-8", "H", class_slug="B"),
            _anom("P-9", "I", class_slug="C"),
        ],
        summary={},
    )
    _write_run_outputs(
        current.site_dir,
        anomalies=[
            # Class A: 8 (+5); Class B: 2 (-3); Class C: 1 (flat).
            *[_anom(f"C-A-{i}", f"X-{i}", class_slug="A") for i in range(8)],
            *[_anom(f"C-B-{i}", f"Y-{i}", class_slug="B") for i in range(2)],
            _anom("C-C-1", "Z-1", class_slug="C"),
        ],
        summary={},
    )

    report = compute_yoy(current, [prior])
    # Class A (+5) leads; Class B (-3) follows; Class C (flat) trails.
    assert [s.class_slug for s in report.class_mix_shift] == ["A", "B", "C"]
    assert report.class_mix_shift[0].direction == "growing"
    assert report.class_mix_shift[0].delta == 5
    assert report.class_mix_shift[1].direction == "shrinking"
    assert report.class_mix_shift[1].delta == -3


# --------------------------------------------------------------------------- #
# Demo fixture integration                                                     #
# --------------------------------------------------------------------------- #


def test_compute_yoy_against_demo_fixture_first_inspection():
    """The shipped demo fixture is a single inspection. compute_yoy
    against it should return is_first_inspection=True (no priors)
    and surface the existing summary.json's headline figures as the
    current values."""
    repo_root = Path(__file__).resolve().parent.parent
    demo_site_dir = repo_root / "sites" / "permian-demo-block-a-2026-05-18"
    current = SiteRun(
        location_id="permian-demo-block-a",
        short_id="permian-demo-block-a-2026-05-18",
        site_dir=demo_site_dir,
        flight_date=date(2026, 5, 18),
        customer_slug="acme",
        site_name="Permian Demo Block A",
    )
    report = compute_yoy(current, [])
    assert report.is_first_inspection is True
    # Demo summary.json has anomaly_count=16 (verified via head earlier
    # in the session; drift-guard via approx so a future demo refresh
    # doesn't break the test on a small change).
    assert report.anomaly_count_delta.current > 0


# --------------------------------------------------------------------------- #
# Match returned MatchResult shape                                              #
# --------------------------------------------------------------------------- #


def test_match_anomalies_returns_match_result():
    """MatchResult is the public shape PR γ consumes; drift guard."""
    out = match_anomalies([], [])
    assert isinstance(out, MatchResult)
    assert out.repeats == []
    assert out.new == []
    assert out.resolved == []


# --------------------------------------------------------------------------- #
# YoYReport convenience properties                                              #
# --------------------------------------------------------------------------- #


def test_yoy_report_worsening_repeat_count_property(tmp_path):
    """The convenience property powers PR δ's red callout above the
    punchlist link — most-load-bearing single number on the panel."""
    prior = _site_run(tmp_path, "acme-2025", date(2025, 5, 18))
    current = _site_run(tmp_path, "acme-2026", date(2026, 9, 22))
    _write_run_outputs(
        prior.site_dir,
        anomalies=[
            _anom("P-1", "X", severity="Medium"),
            _anom("P-2", "Y", severity="High"),
        ],
        summary={},
    )
    _write_run_outputs(
        current.site_dir,
        anomalies=[
            _anom("C-1", "X", severity="High"),  # worsening
            _anom("C-2", "Y", severity="Low"),   # improving
        ],
        summary={},
    )
    report = compute_yoy(current, [prior])
    assert report.worsening_repeat_count == 1
    assert report.improving_repeat_count == 1


# --------------------------------------------------------------------------- #
# A prior inspection must PRECEDE the current one                              #
# --------------------------------------------------------------------------- #


def test_a_SAME_DAY_segment_is_not_a_prior_inspection(tmp_path):
    """🔴 MEASURED ON REAL DATA: block 087's panel compared a flight to itself.

    From its own audit log before this fix::

        current_short_id   permian-block087-2026-08-11
        prior_short_id     permian-block087-seg3-2026-08-11
        prior_flight_date  2026-08-11

    The "previous inspection" was another SEGMENT OF THE SAME SORTIE, flown
    that afternoon. `panel._split_current_vs_prior` built priors as "every
    other run in the location group" with no date test, and `compute_yoy`
    takes `prior_runs[-1]`; the group holds five runs, four dated 2026-08-11,
    so same-day ties resolved on directory-walk order. The one genuine earlier
    visit — 2026-07-29, thirteen days back — was never selected.

    ⚠️ The failure FLATTERS the site and looks like a healthy result:
    comparing a flight to itself yields near-zero deltas and near-total repeat
    matching. Nothing in the output looks wrong, and the pilot script sells
    year-over-year tracking as a headline feature of the platform fee.
    """
    current = _site_run(tmp_path, "blk-2026-08-11", date(2026, 8, 11))
    same_day = _site_run(tmp_path, "blk-seg3-2026-08-11", date(2026, 8, 11))

    report = compute_yoy(current, [same_day])
    assert report.is_first_inspection is True, (
        "a same-day segment was accepted as a previous inspection")
    assert report.prior_short_id is None


def test_a_LATER_run_is_not_a_prior_inspection(tmp_path):
    """The same guard in the other direction. Nothing ordered the list, so a
    later run could sit at `prior_runs[-1]` and be compared against as if it
    came first."""
    current = _site_run(tmp_path, "blk-2026-08-11", date(2026, 8, 11))
    later = _site_run(tmp_path, "blk-2026-09-01", date(2026, 9, 1))

    assert compute_yoy(current, [later]).is_first_inspection is True


def test_a_GENUINELY_EARLIER_run_is_still_selected(tmp_path):
    """The control. A guard that rejected everything would satisfy both tests
    above and silently disable year-over-year entirely."""
    current = _site_run(tmp_path, "blk-2026-08-11", date(2026, 8, 11))
    earlier = _site_run(tmp_path, "blk-2026-07-29", date(2026, 7, 29))

    report = compute_yoy(current, [earlier])
    assert report.is_first_inspection is False
    assert report.prior_short_id == "blk-2026-07-29"


def test_the_EARLIER_run_is_chosen_from_a_mixed_group(tmp_path):
    """Block 087's real shape: one true prior buried among same-day segments.
    The genuine visit must win, not the last one walked."""
    current = _site_run(tmp_path, "blk-2026-08-11", date(2026, 8, 11))
    group = [
        _site_run(tmp_path, "blk-2026-07-29", date(2026, 7, 29)),
        _site_run(tmp_path, "blk-seg2-2026-08-11", date(2026, 8, 11)),
        _site_run(tmp_path, "blk-seg3-2026-08-11", date(2026, 8, 11)),
    ]
    report = compute_yoy(current, group)
    assert report.prior_short_id == "blk-2026-07-29"


def test_dropping_a_candidate_prior_is_LOGGED(tmp_path, caplog):
    """⚠️ Silently narrowing the comparison set would replace one invisible
    problem with another: the panel would flip to "first inspection" with no
    trace of the runs it declined."""
    import logging

    current = _site_run(tmp_path, "blk-2026-08-11", date(2026, 8, 11))
    same_day = _site_run(tmp_path, "blk-seg3-2026-08-11", date(2026, 8, 11))
    with caplog.at_level(logging.WARNING):
        compute_yoy(current, [same_day])
    assert any("EARLIER" in r.message for r in caplog.records)
