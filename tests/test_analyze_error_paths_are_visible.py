"""`tnv.analyze`'s two best-effort handlers must actually work, and must be audible.

Both of these are "best-effort" by design — a reporting statistic and a tolerance
derivation must never take down an analyze run. That design is right. What was wrong
is what the handlers *did*:

* the count-stability handler called an **undefined** ``logger``, so the moment it
  fired it raised ``NameError`` out of the very ``except`` meant to contain the
  failure. A guard that converts a swallowed exception into a crash is worse than no
  guard: the stated contract ("a reporting statistic must never be able to fail an
  analyze run") was exactly inverted. Introduced 2026-08-06 in #554 and found
  2026-08-07 — never fired in production because ``assess_count_stability`` had not
  yet raised.
* the year-over-year tolerance handler was a bare ``pass``. The fallback it performs
  is intended, but it happened in silence: no log, and no record of the tolerance the
  match counts were produced at.

⚠️ Both are invisible to ordinary testing, because neither handler runs unless
something upstream raises. They need a fault *injected*, which is what these do.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from tnv import analyze as analyze_mod
from tnv.analyze import run

#: Minimal site that analyze will actually process. Kept local rather than imported
#: from test_analyze: sibling test modules are not importable, and a fixture this
#: small is clearer inline than shared.
_SITE_TOML = """
[site]
name        = "Synthetic"
short_id    = "synth-err"
capacity_mw = 100
location    = "TX"

[customer]
slug      = ""
name      = "Test Customer"
logo_path = ""

[flight]
date              = "2026-05-30"
pilot             = "A. Pilot"
pilot_credential  = "Part 107"
aircraft          = "M3T"
altitude_m_agl    = 40
thermal_gsd_cm    = 4.7
overlap           = "80 / 80"
photogrammetry    = "DJI Terra"

[loss_model]
module_w_dc                  = 400.0
specific_yield_kwh_per_kw    = 1600.0
tariff_usd_per_kwh           = 0.045
performance_ratio            = 0.85

[acquisition]
irradiance_w_per_m2     = 750
wind_avg_m_per_s        = 3.0
wind_gust_m_per_s       = 6.0
reflected_temp_c        = 12

[pre_flight_gate]
bypass        = true
bypass_reason = "synthetic test fixture; no flight conducted"
"""

#: Two anomalies ~25 m apart — enough for the stability assessment to run.
_RAW = [
    {"id": "a-hot", "lat": 31.97582, "lon": -102.07731, "delta_t_c": 22.0,
     "module_id": "MOD-08", "inverter_id": "INV-03", "string_id": "STR-12",
     "pattern_hints": ["substring"]},
    {"id": "a-cold", "lat": 31.97600, "lon": -102.07750, "delta_t_c": -10.0,
     "module_id": None, "inverter_id": "INV-03", "string_id": "STR-13",
     "pattern_hints": ["string_uniform"]},
]


def _make_site(tmp_path: Path) -> Path:
    site_dir = tmp_path / "synthetic-site"
    site_dir.mkdir()
    (site_dir / "analysis").mkdir()
    (site_dir / "site.toml").write_text(_SITE_TOML, encoding="utf-8")
    (site_dir / "analysis" / "raw_anomalies.json").write_text(
        json.dumps(_RAW), encoding="utf-8")
    return site_dir


# --------------------------------------------------------------------------- #
# The count-stability handler                                                  #
# --------------------------------------------------------------------------- #


def test_a_failing_stability_assessment_does_not_take_down_the_run(
        monkeypatch, tmp_path):
    """🔴 THE CRASH. `except Exception: logger.debug(...)` with no `logger` bound
    raises NameError from inside the handler and kills analyze — inverting the
    guarantee the handler exists to provide."""
    import tnv.count_stability as cs_mod

    def _boom(*a, **kw):
        raise ValueError("synthetic failure inside the stability assessment")

    monkeypatch.setattr(cs_mod, "assess_count_stability", _boom)

    result = run(_make_site(tmp_path))          # must not raise

    assert result["summary_json"], (
        "analyze died because its best-effort handler was itself broken"
    )


def test_the_stability_failure_is_logged_not_silent(monkeypatch, tmp_path, caplog):
    """Best-effort is not the same as unrecorded. If the statistic the no-RTK gate
    is blocked on stops being produced, something has to say so."""
    import tnv.count_stability as cs_mod

    def _boom(*a, **kw):
        raise ValueError("synthetic failure")

    monkeypatch.setattr(cs_mod, "assess_count_stability", _boom)

    with caplog.at_level(logging.DEBUG, logger="tnv.analyze"):
        run(_make_site(tmp_path))

    assert any("count-stability" in r.message for r in caplog.records), (
        "the assessment failed and left no trace at all"
    )


def test_a_working_run_still_persists_the_stability_figure(tmp_path):
    """Guards the guard: if the fault injection above were wrong, these tests would
    pass over a stability figure that was never computed in the first place."""
    result = run(_make_site(tmp_path))
    summary = json.loads(Path(result["summary_json"]).read_text(encoding="utf-8"))

    assert summary.get("count_stability") is not None


# --------------------------------------------------------------------------- #
# The year-over-year tolerance handler                                         #
# --------------------------------------------------------------------------- #


def _drive_prior_run_branch(monkeypatch, tmp_path, *, derivation_raises: bool):
    """Force `_apply_repeat_tagging` down its prior-run branch.

    ⚠️ No location has been flown twice yet, so this branch is unreachable with real
    data — which is exactly why its handler went unexercised for so long. A prior run
    is synthesised rather than waiting for a re-flight.
    """
    from datetime import date

    import tnv.cluster as cluster_mod
    from tnv.site_history import SiteRun

    prior_dir = tmp_path / "prior"
    prior_dir.mkdir()
    prior = SiteRun(
        location_id="loc-1", short_id="loc-1-2025-01-01", site_dir=prior_dir,
        flight_date=date(2025, 1, 1), customer_slug="c1", site_name="Prior",
    )
    monkeypatch.setattr(analyze_mod, "list_runs_for_location", lambda *a, **k: [prior])
    monkeypatch.setattr(analyze_mod, "location_id_from_site_toml", lambda *a, **k: "loc-1")
    monkeypatch.setattr(analyze_mod, "_find_repo_root", lambda *a, **k: tmp_path)

    if derivation_raises:
        def _boom(*a, **kw):
            raise RuntimeError("synthetic tolerance-derivation failure")
        monkeypatch.setattr(cluster_mod, "derive_yoy_tolerance_m", _boom)

    captured: dict = {}

    def _fake_tag(classified, prior_run, **kwargs):
        captured["kwargs"] = kwargs
        return analyze_mod.TaggingStats("loc-1-2025-01-01", "2025-01-01",
                                        0, 0, 0, 0, 0, 0)

    monkeypatch.setattr(analyze_mod, "tag_repeat_anomalies", _fake_tag)

    emitted: dict = {}
    monkeypatch.setattr(analyze_mod, "_audit_emit",
                        lambda **kw: emitted.update(kw))

    site_dir = tmp_path / "current"
    site_dir.mkdir()
    cfg = {"site": {"short_id": "loc-1-2026-01-01"},
           "flight": {"date": date(2026, 1, 1)}}
    analyze_mod._apply_repeat_tagging(site_dir, cfg, [])
    return captured, emitted


def test_a_failed_yoy_tolerance_derivation_is_warned_about(
        monkeypatch, tmp_path, caplog):
    """🔴 It used to be a bare `pass`.

    The fallback lands on the historical 5.0 m default — about 4 module widths — so a
    silently-widened tolerance can match this year's fault to the WRONG module, and
    `prior_run_match` reads on a customer report as "also present at the previous
    inspection". The fallback itself is fine; performing it in silence is not.
    """
    with caplog.at_level(logging.WARNING, logger="tnv.analyze"):
        captured, emitted = _drive_prior_run_branch(
            monkeypatch, tmp_path, derivation_raises=True)

    assert any("year-over-year tolerance" in r.message for r in caplog.records), (
        "the run silently widened its matching tolerance and said nothing"
    )
    # It must fall back rather than pass a bogus tolerance through.
    assert "spatial_tolerance_m" not in captured["kwargs"]
    # And the audit trail must say which tolerance the counts came from.
    assert emitted["details"]["yoy_basis"] == "historical_default_after_error"


def test_a_successful_derivation_records_its_basis_in_the_audit(
        monkeypatch, tmp_path):
    """🔴 The basis was computed and DISCARDED (`_basis`), so the audit recorded HOW
    MANY anomalies matched with no record of the distance that decided it. A match
    count is not interpretable without its tolerance — the same two flights give very
    different counts at 1.13 m and at 5 m."""
    captured, emitted = _drive_prior_run_branch(
        monkeypatch, tmp_path, derivation_raises=False)

    assert "spatial_tolerance_m" in captured["kwargs"]

    details = emitted["details"]
    assert details["yoy_basis"] == "quadrature_of_both_inspections"
    assert details["yoy_tolerance_m"] == pytest.approx(
        captured["kwargs"]["spatial_tolerance_m"])
    # Both years' RTK status, because that is what the tolerance was derived from.
    assert "current_rtk_status" in details and "prior_rtk_status" in details
