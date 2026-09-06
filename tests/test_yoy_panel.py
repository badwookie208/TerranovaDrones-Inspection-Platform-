"""Tests for tnv.yoy.panel — PR δ of the YoY trend arc.

Coverage:
- repeat_from_iso helper (date extraction from prior_short_id;
  None on no-date-suffix, None on None/empty prior_run_match).
- attach_repeat_from_iso decorator (input not mutated; per-anomaly
  repeat_from_iso attached).
- build_sparkline_svg thresholds (empty < 3 points, present at 3+,
  flat-history handling).
- panel_audit_details payload shape (event #31 contract).
- emit_panel_rendered writes analysis.yoy_panel_rendered (best-effort).
- build_yoy_report_for_render: first-inspection path, with-prior path,
  no-location_id path (skips panel cleanly).
- End-to-end render_html: panel section renders when a prior exists at
  the same location_id; first-inspection placeholder shows when no
  prior; per-anomaly Action column gets the "(Repeat from YYYY-MM-DD)"
  suffix on repeat rows.
- End-to-end render_portal: portal HTML carries the YoY card with the
  same content shape as the PDF panel.
- audit event #31 fires from both render_html and render_portal.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import tomli_w

from tnv.yoy.panel import (
    attach_repeat_from_iso,
    build_sparkline_svg,
    build_yoy_report_for_render,
    emit_panel_rendered,
    panel_audit_details,
    repeat_from_iso,
    yoy_template_payload,
)
from tnv.yoy.schema import (
    DeltaMetric,
    SparklinePoint,
    YoYReport,
)


# --------------------------------------------------------------------------- #
# repeat_from_iso pure helper                                                  #
# --------------------------------------------------------------------------- #


def test_repeat_from_iso_extracts_date_suffix():
    assert (
        repeat_from_iso({"prior_short_id": "acme-block-a-2025-05-18"})
        == "2025-05-18"
    )


def test_repeat_from_iso_handles_short_id_with_internal_date_dashes():
    """The regex anchors on $ — internal hyphenated digits don't fool it."""
    assert (
        repeat_from_iso({"prior_short_id": "site-2024-x-9-2025-05-18"})
        == "2025-05-18"
    )


def test_repeat_from_iso_none_when_no_date_suffix():
    """Operator-named short_ids without a date suffix return None;
    the template falls back to '(Repeat from prior inspection)'."""
    assert repeat_from_iso({"prior_short_id": "acme-special-site"}) is None


def test_repeat_from_iso_none_when_prior_run_match_is_none():
    assert repeat_from_iso(None) is None


def test_repeat_from_iso_none_when_prior_short_id_missing():
    assert repeat_from_iso({}) is None
    assert repeat_from_iso({"prior_short_id": ""}) is None
    assert repeat_from_iso({"prior_short_id": None}) is None


def test_repeat_from_iso_rejects_non_dict_input():
    assert repeat_from_iso("not-a-dict") is None


# --------------------------------------------------------------------------- #
# attach_repeat_from_iso                                                       #
# --------------------------------------------------------------------------- #


def test_attach_repeat_from_iso_decorates_repeat_rows_only():
    anomalies = [
        {"id": "A-001", "prior_run_match": {"prior_short_id": "x-2025-05-18"}},
        {"id": "A-002", "prior_run_match": None},
        {"id": "A-003"},  # missing prior_run_match key entirely
    ]
    decorated = attach_repeat_from_iso(anomalies)
    assert decorated[0]["repeat_from_iso"] == "2025-05-18"
    assert decorated[1]["repeat_from_iso"] is None
    assert decorated[2]["repeat_from_iso"] is None


def test_attach_repeat_from_iso_does_not_mutate_input():
    anomalies = [{"id": "A-001", "prior_run_match": {"prior_short_id": "x-2025-05-18"}}]
    attach_repeat_from_iso(anomalies)
    assert "repeat_from_iso" not in anomalies[0]


# --------------------------------------------------------------------------- #
# build_sparkline_svg threshold + structure                                    #
# --------------------------------------------------------------------------- #


def _sparkline_point(date_iso: str, usd: float) -> SparklinePoint:
    return SparklinePoint(
        flight_date=date.fromisoformat(date_iso),
        short_id=f"site-{date_iso}",
        p1_recoverable_annual_usd=usd,
    )


def test_build_sparkline_svg_empty_below_threshold():
    """1-run and 2-run cases skip the sparkline per arc memo Q5."""
    assert build_sparkline_svg([]) == ""
    assert build_sparkline_svg([_sparkline_point("2025-01-01", 1000.0)]) == ""
    assert (
        build_sparkline_svg(
            [
                _sparkline_point("2025-01-01", 1000.0),
                _sparkline_point("2025-06-01", 2000.0),
            ]
        )
        == ""
    )


def test_build_sparkline_svg_present_at_three_points():
    svg = build_sparkline_svg(
        [
            _sparkline_point("2024-01-01", 1000.0),
            _sparkline_point("2025-01-01", 2000.0),
            _sparkline_point("2026-01-01", 1500.0),
        ]
    )
    assert svg.startswith("<svg")
    assert "<polyline" in svg
    # Three points → three <circle> elements.
    assert svg.count("<circle") == 3


def test_build_sparkline_svg_flat_history_renders_mid_line():
    """A perfectly-flat history is itself a signal (zero degradation).
    The sparkline collapses to a horizontal mid-line — still rendered."""
    svg = build_sparkline_svg(
        [
            _sparkline_point("2024-01-01", 1500.0),
            _sparkline_point("2025-01-01", 1500.0),
            _sparkline_point("2026-01-01", 1500.0),
        ]
    )
    assert svg.startswith("<svg")
    assert "<polyline" in svg


# --------------------------------------------------------------------------- #
# panel_audit_details shape                                                    #
# --------------------------------------------------------------------------- #


def _yoy_report_for_payload_test(is_first: bool = False) -> YoYReport:
    return YoYReport(
        current_short_id="acme-2026-09-22",
        current_flight_date=date(2026, 9, 22),
        prior_short_id=None if is_first else "acme-2025-05-18",
        prior_flight_date=None if is_first else date(2025, 5, 18),
        is_first_inspection=is_first,
        anomaly_count_delta=DeltaMetric.from_pair(47, 0 if is_first else 53),
        affected_kw_delta=DeltaMetric.from_pair(120.0, 0.0 if is_first else 140.0),
        annual_loss_recoverable_delta=DeltaMetric.from_pair(
            8000.0, 0.0 if is_first else 9200.0
        ),
    )


def test_panel_audit_details_carries_full_event_31_contract():
    yoy = _yoy_report_for_payload_test()
    details = panel_audit_details(yoy, "pdf_report")
    expected_keys = {
        "panel_kind",
        "is_first_inspection",
        "current_short_id",
        "current_flight_date_iso",
        "prior_short_id",
        "prior_flight_date_iso",
        "anomaly_count_delta",
        "affected_kw_delta",
        "annual_loss_recoverable_delta",
        "worsening_repeat_count",
        "improving_repeat_count",
        "repeat_match_count",
        "new_anomaly_count",
        "resolved_anomaly_count",
        "class_mix_shift_count",
        "sparkline_point_count",
    }
    assert set(details.keys()) == expected_keys
    assert details["panel_kind"] == "pdf_report"
    assert details["current_short_id"] == "acme-2026-09-22"
    assert details["current_flight_date_iso"] == "2026-09-22"
    assert details["prior_flight_date_iso"] == "2025-05-18"
    # 47 vs 53 → delta = -6
    assert details["anomaly_count_delta"] == -6


def test_panel_audit_details_first_inspection_carries_null_priors():
    yoy = _yoy_report_for_payload_test(is_first=True)
    details = panel_audit_details(yoy, "customer_portal")
    assert details["is_first_inspection"] is True
    assert details["prior_short_id"] is None
    assert details["prior_flight_date_iso"] is None
    assert details["panel_kind"] == "customer_portal"


# --------------------------------------------------------------------------- #
# yoy_template_payload                                                         #
# --------------------------------------------------------------------------- #


def test_yoy_template_payload_returns_none_pair_when_input_is_none():
    payload, svg = yoy_template_payload(None)
    assert payload is None
    assert svg == ""


def test_yoy_template_payload_dict_shape_matches_template():
    yoy = _yoy_report_for_payload_test()
    payload, svg = yoy_template_payload(yoy)
    # Template touches these top-level keys; missing any of them
    # would surface as an undefined-attribute render error.
    for key in (
        "is_first_inspection",
        "current_short_id",
        "current_flight_date_iso",
        "prior_short_id",
        "prior_flight_date_iso",
        "anomaly_count_delta",
        "affected_kw_delta",
        "annual_loss_recoverable_delta",
        "class_mix_growing",
        "class_mix_shrinking",
        "worsening_repeat_count",
        "improving_repeat_count",
        "repeat_match_count",
        "new_anomaly_count",
        "resolved_anomaly_count",
        "sparkline_point_count",
    ):
        assert key in payload, f"missing key {key!r} from template payload"
    for key in ("current", "prior", "delta", "pct_delta", "direction"):
        assert key in payload["anomaly_count_delta"]


# --------------------------------------------------------------------------- #
# emit_panel_rendered audit emit                                               #
# --------------------------------------------------------------------------- #


def test_emit_panel_rendered_writes_event_31(tmp_path):
    yoy = _yoy_report_for_payload_test()
    cfg = {"detect": {"tenant_id": "acme", "site_id": "block-a", "mission_id": "m1"}}
    emit_panel_rendered(tmp_path, cfg, yoy, panel_kind="pdf_report")
    audit_path = tmp_path / "analysis" / "audit_log.jsonl"
    assert audit_path.exists()
    events = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    panels = [e for e in events if e["event_type"] == "analysis.yoy_panel_rendered"]
    assert len(panels) == 1
    assert panels[0]["details"]["panel_kind"] == "pdf_report"
    assert panels[0]["tenant_id"] == "acme"


def test_emit_panel_rendered_does_not_raise_when_audit_log_unwritable(tmp_path, monkeypatch):
    """Best-effort posture: emit never breaks the caller."""
    # Force the audit-log write to raise by pointing site_dir at a file
    # rather than a directory — the mkdir of analysis/ inside will fail.
    file_not_dir = tmp_path / "blocking_file"
    file_not_dir.write_text("x", encoding="utf-8")
    yoy = _yoy_report_for_payload_test()
    cfg = {}
    # Should NOT raise.
    emit_panel_rendered(file_not_dir, cfg, yoy, panel_kind="pdf_report")


# --------------------------------------------------------------------------- #
# build_yoy_report_for_render integration                                      #
# --------------------------------------------------------------------------- #


def _make_site(
    repo_root: Path,
    short_id: str,
    *,
    location_id: str,
    flight_date: str,
    anomaly_count: int = 0,
    p1_recoverable_annual_usd: float = 0.0,
    affected_kw: float = 0.0,
    anomalies_json: list | None = None,
) -> Path:
    site_dir = repo_root / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    site_toml = {
        "site": {
            "short_id": short_id,
            "location_id": location_id,
            "name": "Acme Block A",
            "capacity_mw": 75.0,
        },
        "customer": {"slug": "acme"},
        "flight": {"date": flight_date},
        "loss_model": {
            "module_w_dc": 550,
            "specific_yield_kwh_per_kw": 2000,
            "tariff_usd_per_kwh": 0.08,
        },
    }
    with open(site_dir / "site.toml", "wb") as f:
        tomli_w.dump(site_toml, f)
    (site_dir / "analysis" / "summary.json").write_text(
        json.dumps(
            {
                "anomaly_count": anomaly_count,
                "affected_kw": affected_kw,
                "p1_recoverable_annual_usd": p1_recoverable_annual_usd,
            }
        ),
        encoding="utf-8",
    )
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps(anomalies_json or []), encoding="utf-8"
    )
    return site_dir


def test_build_yoy_report_for_render_first_inspection_path(tmp_path):
    """Only one run exists at the location → first-inspection path,
    the report flags is_first_inspection=True with zero deltas."""
    site_dir = _make_site(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        anomaly_count=47,
        affected_kw=120.0,
        p1_recoverable_annual_usd=8000.0,
    )
    cfg = {
        "site": {"short_id": "acme-block-a-2026-09-22"},
    }
    report = build_yoy_report_for_render(site_dir, cfg)
    assert report is not None
    assert report.is_first_inspection is True
    assert report.prior_short_id is None
    assert report.anomaly_count_delta.current == 47.0
    assert report.anomaly_count_delta.prior == 0.0


def test_build_yoy_report_for_render_with_prior_run(tmp_path):
    """A prior run exists at the same location_id → compute_yoy
    produces a delta against it."""
    _make_site(
        tmp_path,
        "acme-block-a-2025-05-18",
        location_id="acme-block-a",
        flight_date="2025-05-18",
        anomaly_count=53,
        affected_kw=140.0,
        p1_recoverable_annual_usd=9200.0,
    )
    current_dir = _make_site(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        anomaly_count=47,
        affected_kw=120.0,
        p1_recoverable_annual_usd=8000.0,
    )
    cfg = {"site": {"short_id": "acme-block-a-2026-09-22"}}
    report = build_yoy_report_for_render(current_dir, cfg)
    assert report is not None
    assert report.is_first_inspection is False
    assert report.prior_short_id == "acme-block-a-2025-05-18"
    # 47 vs 53 → delta = -6 (improving)
    assert report.anomaly_count_delta.delta == -6
    assert report.anomaly_count_delta.direction == "down"


def test_build_yoy_report_for_render_skips_when_no_repo_root(tmp_path):
    """Site dir living outside a repo_root (no ``sites/`` ancestor)
    returns None — the renderer omits the panel rather than fabricating."""
    isolated = tmp_path / "orphan"
    (isolated / "analysis").mkdir(parents=True, exist_ok=True)
    (isolated / "site.toml").write_text(
        "[site]\nshort_id = \"x\"\nlocation_id = \"y\"\n", encoding="utf-8"
    )
    report = build_yoy_report_for_render(isolated, {"site": {"short_id": "x"}})
    assert report is None


def test_build_yoy_report_for_render_skips_when_location_id_unresolvable(tmp_path):
    """A site.toml without location_id AND without a date-suffixed
    short_id can't be matched against a location — panel is omitted."""
    site_dir = tmp_path / "sites" / "x"
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "site.toml").write_text(
        '[site]\nshort_id = ""\n', encoding="utf-8"
    )
    report = build_yoy_report_for_render(site_dir, {"site": {"short_id": ""}})
    assert report is None


# --------------------------------------------------------------------------- #
# End-to-end render_html: panel + suffix                                       #
# --------------------------------------------------------------------------- #


def _seed_full_site_for_render(
    repo_root: Path, short_id: str, location_id: str, flight_date: str,
    raw_anomalies: list[dict],
) -> Path:
    """Build a site directory with the full shape tnv.analyze.run +
    tnv.report.render_html expect.

    Uses analyze.run to produce summary.json + anomalies.json +
    XLSX exports from the raw_anomalies fixture — same path the
    real platform takes."""
    from tnv import analyze as analyze_mod

    site_dir = repo_root / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "raw_anomalies.json").write_text(
        json.dumps(raw_anomalies), encoding="utf-8"
    )
    site_toml = {
        "site": {
            "short_id": short_id,
            "location_id": location_id,
            "name": "Acme Block A",
            "capacity_mw": 75.0,
            "location": "Test County, TX, USA",
            "crs_local": "EPSG:32613",
        },
        "customer": {"slug": "acme", "name": "Acme Energy", "logo_path": ""},
        "flight": {
            "date": flight_date,
            "pilot": "T. Tester",
            "pilot_credential": "ITC Level II",
            "aircraft": "M3T",
            "altitude_m_agl": 40,
            "thermal_gsd_cm": 4.7,
            "overlap": "80 / 80",
            "photogrammetry": "DJI Terra (radiometric)",
        },
        "loss_model": {
            "module_w_dc": 550,
            "specific_yield_kwh_per_kw": 2000,
            "tariff_usd_per_kwh": 0.08,
            "performance_ratio": 0.83,
        },
        "acquisition": {
            "irradiance_w_per_m2": 920,
            "wind_avg_m_per_s": 2.4,
            "wind_gust_m_per_s": 5.1,
            "reflected_temp_c": -25,
        },
        # PR #105: pre-flight gate bypass for synthetic test fixtures.
        "pre_flight_gate": {
            "bypass": True,
            "bypass_reason": "synthetic test fixture; no flight conducted",
        },
    }
    with open(site_dir / "site.toml", "wb") as f:
        tomli_w.dump(site_toml, f)
    analyze_mod.run(site_dir)
    return site_dir


def _raw_anomaly(
    id_: str, *, lat: float = 32.1054, lon: float = -102.5891,
    inverter_id: str = "INV-03", string_id: str = "STR-12",
    delta_t_c: float = -11.2,
) -> dict:
    return {
        "id": id_,
        "lat": lat,
        "lon": lon,
        "delta_t_c": delta_t_c,
        "inverter_id": inverter_id,
        "string_id": string_id,
        "pattern_hints": ["string_uniform"],
    }


def _set_repo_root_to_tmp(tmp_path: Path, monkeypatch):
    """Make tnv.report's find_repo_root resolve to *tmp_path* so the
    render uses the fixture's site dir + the real templates/. Drops a
    DESIGN.md marker + a copy of the real templates/ directory.

    The real templates/ + assets/ live alongside the repo root; we
    symlink them so the test stays close to production behaviour."""
    import shutil
    from tnv import report as report_mod

    # Locate the real repo root from the imported module path.
    real_root = Path(report_mod.__file__).resolve().parent.parent
    (tmp_path / "DESIGN.md").write_text("# test marker\n", encoding="utf-8")
    # Copy the real templates dir into tmp_path so Jinja2 can load.
    shutil.copytree(real_root / "templates", tmp_path / "templates")
    # find_repo_root walks up from tnv/report.py — we can't change the
    # module's __file__. Instead, monkeypatch find_repo_root to return
    # tmp_path so the renderer reads templates from there + writes
    # deliverables into the fixture.
    monkeypatch.setattr(report_mod, "find_repo_root", lambda: tmp_path)
    # customer_portal.py has its own _find_repo_root — patch it too.
    from tnv import customer_portal as portal_mod
    monkeypatch.setattr(portal_mod, "_find_repo_root", lambda: tmp_path)


def test_render_html_with_prior_run_renders_yoy_panel(tmp_path, monkeypatch):
    """End-to-end: a prior inspection at the same location_id exists;
    render_html produces an HTML report that carries the new "Trend
    vs Prior Inspection" section + the per-anomaly (Repeat from ...)
    suffix on matched rows."""
    _set_repo_root_to_tmp(tmp_path, monkeypatch)
    # Prior run.
    _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2025-05-18",
        location_id="acme-block-a",
        flight_date="2025-05-18",
        raw_anomalies=[_raw_anomaly("P-1")],
    )
    # Current run.
    current_dir = _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[_raw_anomaly("A-001")],
    )

    from tnv.report import render_html
    html_path = render_html(current_dir, generated_at="2026-09-22 12:00")
    html = html_path.read_text(encoding="utf-8")

    assert "Trend vs Prior Inspection" in html
    # The headline panel uses the section heading + a delta row.
    assert "Anomaly count vs prior inspection" in html
    # Per-anomaly suffix renders on the matched row.
    assert "Repeat from 2025-05-18" in html


def test_render_html_first_inspection_renders_placeholder(tmp_path, monkeypatch):
    """End-to-end: only one run at the location → first-inspection
    placeholder shows instead of the panel deltas."""
    _set_repo_root_to_tmp(tmp_path, monkeypatch)
    current_dir = _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[_raw_anomaly("A-001")],
    )
    from tnv.report import render_html
    html_path = render_html(current_dir, generated_at="2026-09-22 12:00")
    html = html_path.read_text(encoding="utf-8")
    assert "Trend vs Prior Inspection" in html
    assert "first inspection of this location" in html
    # Delta panel content does NOT render on the placeholder path.
    assert "Anomaly count vs prior inspection" not in html


def test_render_html_emits_audit_event_31(tmp_path, monkeypatch):
    """End-to-end: render_html fires analysis.yoy_panel_rendered."""
    _set_repo_root_to_tmp(tmp_path, monkeypatch)
    current_dir = _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[_raw_anomaly("A-001")],
    )
    from tnv.report import render_html
    render_html(current_dir, generated_at="2026-09-22 12:00")
    audit_path = current_dir / "analysis" / "audit_log.jsonl"
    events = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    panels = [e for e in events if e["event_type"] == "analysis.yoy_panel_rendered"]
    assert len(panels) == 1
    assert panels[0]["details"]["panel_kind"] == "pdf_report"
    assert panels[0]["details"]["is_first_inspection"] is True


def test_render_portal_with_prior_run_renders_yoy_card(tmp_path, monkeypatch):
    """End-to-end: customer_portal.render_portal renders the YoY card
    mirroring the PDF panel structure when a prior exists."""
    _set_repo_root_to_tmp(tmp_path, monkeypatch)
    _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2025-05-18",
        location_id="acme-block-a",
        flight_date="2025-05-18",
        raw_anomalies=[_raw_anomaly("P-1")],
    )
    current_dir = _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[_raw_anomaly("A-001")],
    )
    from tnv.customer_portal import render_portal
    portal_path = render_portal(current_dir, generated_at="2026-09-22 12:00")
    html = portal_path.read_text(encoding="utf-8")
    assert "Trend vs Prior Inspection" in html
    # Sparkline only appears at 3+ runs → with two runs the value is
    # the delta only.
    assert "anomalies" in html
    # First-inspection placeholder must NOT render with a prior present.
    assert "first inspection of this location" not in html


def test_render_portal_emits_audit_event_31(tmp_path, monkeypatch):
    """End-to-end: customer_portal.render_portal fires
    analysis.yoy_panel_rendered with panel_kind=customer_portal."""
    _set_repo_root_to_tmp(tmp_path, monkeypatch)
    current_dir = _seed_full_site_for_render(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[_raw_anomaly("A-001")],
    )
    from tnv.customer_portal import render_portal
    render_portal(current_dir, generated_at="2026-09-22 12:00")
    audit_path = current_dir / "analysis" / "audit_log.jsonl"
    events = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    panels = [
        e for e in events if e["event_type"] == "analysis.yoy_panel_rendered"
    ]
    assert len(panels) == 1
    assert panels[0]["details"]["panel_kind"] == "customer_portal"


# --------------------------------------------------------------------------- #
# Audit-event drift guard                                                      #
# --------------------------------------------------------------------------- #


def test_analysis_yoy_panel_rendered_in_known_event_types():
    """Drift guard: event #31 must stay in the registry. Updating the
    set without updating test_invariants narrative is the canonical way
    this guard catches a stale audit log surface."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "analysis.yoy_panel_rendered" in KNOWN_EVENT_TYPES


def test_the_panel_layer_filters_priors_ITSELF(tmp_path):
    """⚠️ BOTH layers, pinned separately.

    `compute_yoy` has a backstop that drops non-earlier priors, so removing
    this filter still produces the right ANSWER — which means a test that only
    checks the output cannot see this layer disappear. Mutation testing showed
    exactly that: deleting the filter here left the whole suite green.

    Defence in depth is only depth if each layer is held. `_split_current_vs_prior`
    is what the panel and the audit event read, and `emit_panel_rendered` stamps
    `prior_short_id` from it — so a same-day segment surviving here lands in the
    audit log as a real previous inspection even when the delta maths declines
    it. That is how block 087's log came to record
    `prior_short_id: permian-block087-seg3-2026-08-11`.
    """
    from datetime import date

    from tnv.site_history import SiteRun
    from tnv.yoy.panel import _split_current_vs_prior

    def _run(short_id, d):
        p = tmp_path / "sites" / short_id
        p.mkdir(parents=True, exist_ok=True)
        return SiteRun(location_id="loc", short_id=short_id, site_dir=p,
                       flight_date=d, customer_slug="acme", site_name="S")

    cur = _run("blk-2026-08-11", date(2026, 8, 11))
    runs = [cur,
            _run("blk-seg3-2026-08-11", date(2026, 8, 11)),   # same sortie
            _run("blk-2026-09-01", date(2026, 9, 1)),         # later
            _run("blk-2026-07-29", date(2026, 7, 29))]        # the real prior

    got_cur, priors = _split_current_vs_prior(
        runs, "blk-2026-08-11", cur.site_dir)
    assert got_cur is cur
    assert [p.short_id for p in priors] == ["blk-2026-07-29"], (
        "the panel layer admitted a same-day segment or a later run")


def test_a_prior_with_NO_DATE_is_excluded_not_admitted(tmp_path):
    """⛔ A run whose flight_date cannot be read cannot be SHOWN to be
    earlier. Admitting it would put an unordered comparison in front of a
    customer — the state this guard exists to stop. Losing a prior costs a
    'first inspection' placeholder; admitting a wrong one costs a false trend.
    """
    from datetime import date

    from tnv.site_history import SiteRun
    from tnv.yoy.panel import _split_current_vs_prior

    def _run(short_id, d):
        p = tmp_path / "sites" / short_id
        p.mkdir(parents=True, exist_ok=True)
        return SiteRun(location_id="loc", short_id=short_id, site_dir=p,
                       flight_date=d, customer_slug="acme", site_name="S")

    cur = _run("blk-2026-08-11", date(2026, 8, 11))
    _, priors = _split_current_vs_prior(
        [cur, _run("blk-undated", None)], "blk-2026-08-11", cur.site_dir)
    assert priors == []
