"""Tests for tnv.yoy.tagger — PR γ of the YoY trend arc.

Coverage:
- ClassifiedAnomaly schema extension (`prior_run_match` field +
  derived `is_repeat` property; backward-compat with anomalies.json
  written before this PR).
- tag_repeat_anomalies mutation semantics: repeats get stamped; new
  anomalies stay None; first-inspection path returns empty stats.
- TaggingStats payload carries the right counts (worsening +
  improving + same + new + resolved).
- Integration with tnv.analyze.run: end-to-end write of
  anomalies.json with stamped fields when a prior run exists at the
  same location_id.
- XLSX 🔁 marker rendering.
- audit event drift guard.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import tomli_w

from tnv.classify import ClassifiedAnomaly
from tnv.site_history import SiteRun
from tnv.yoy.tagger import TaggingStats, tag_repeat_anomalies


def _classified(
    id_: str,
    *,
    address: str = "INV-03 / STR-12",
    severity: str = "High",
    class_slug: str = "string_outage",
    class_name: str = "String / combiner outage",
    lat: float = 32.1,
    lon: float = -102.5,
) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=id_,
        lat=lat,
        lon=lon,
        delta_t_c=-11.2,
        class_slug=class_slug,
        class_name=class_name,
        severity=severity,
        confidence=0.9,
        recommended_action="check",
        production_derate=0.5,
        address=address,
    )


# --------------------------------------------------------------------------- #
# ClassifiedAnomaly schema extension                                           #
# --------------------------------------------------------------------------- #


def test_classified_anomaly_prior_run_match_defaults_to_none():
    """Backward-compat — every ClassifiedAnomaly construction that
    pre-dates this PR (without supplying prior_run_match) yields a
    None default. Matches PR #79's review_state pattern."""
    a = _classified("A-001")
    assert a.prior_run_match is None
    assert a.is_repeat is False


def test_classified_anomaly_is_repeat_property_tracks_field():
    """The derived property maps non-None field -> True; renderers
    use this so a future schema change only updates one place."""
    a = _classified("A-001")
    assert a.is_repeat is False
    a.prior_run_match = {
        "prior_short_id": "acme-2025-05-18",
        "prior_anomaly_id": "P-1",
        "prior_severity": "Medium",
        "delta_direction": "worsening",
        "match_method": "address",
    }
    assert a.is_repeat is True


def test_classified_anomaly_to_dict_roundtrips_prior_run_match():
    """The asdict-based to_dict survives the JSON round-trip cleanly
    — `prior_run_match` flows into the dict + (PR δ later) back into
    a ClassifiedAnomaly from disk."""
    a = _classified("A-001")
    a.prior_run_match = {"prior_short_id": "x"}
    d = a.to_dict()
    assert d["prior_run_match"] == {"prior_short_id": "x"}


# --------------------------------------------------------------------------- #
# tag_repeat_anomalies — first-inspection path                                 #
# --------------------------------------------------------------------------- #


def test_tag_repeat_anomalies_first_inspection_returns_empty_stats():
    """No prior run → no anomaly tagged + match_count=0 + new_count
    equals the full current list. Compliance can count
    'ran the matcher, no priors yet' runs directly."""
    current = [_classified("C-1"), _classified("C-2")]
    stats = tag_repeat_anomalies(current, None)

    assert stats.prior_short_id is None
    assert stats.prior_flight_date_iso is None
    assert stats.match_count == 0
    assert stats.new_count == 2
    assert stats.resolved_count == 0
    # None of the current anomalies got a prior_run_match.
    assert all(a.prior_run_match is None for a in current)


# --------------------------------------------------------------------------- #
# tag_repeat_anomalies — two-run happy path                                    #
# --------------------------------------------------------------------------- #


def _write_prior_run(
    repo_root: Path,
    short_id: str,
    flight_date: date,
    *,
    anomalies: list[dict],
) -> SiteRun:
    site_dir = repo_root / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps(anomalies), encoding="utf-8"
    )
    return SiteRun(
        location_id="acme-block-a",
        short_id=short_id,
        site_dir=site_dir,
        flight_date=flight_date,
        customer_slug="acme",
        site_name="Acme Block A",
    )


def test_tag_repeat_anomalies_stamps_repeat_via_exact_address(tmp_path):
    """Exact-address match across runs: the current anomaly gets a
    prior_run_match dict with all five payload fields populated."""
    prior = _write_prior_run(
        tmp_path,
        "acme-block-a-2025-05-18",
        date(2025, 5, 18),
        anomalies=[
            {
                "id": "P-1",
                "lat": 32.1,
                "lon": -102.5,
                "address": "INV-03 / STR-12",
                "class_slug": "string_outage",
                "severity": "Medium",
            }
        ],
    )
    current = [_classified("C-1", address="INV-03 / STR-12", severity="High")]

    stats = tag_repeat_anomalies(current, prior)

    assert current[0].prior_run_match is not None
    assert current[0].prior_run_match["prior_short_id"] == "acme-block-a-2025-05-18"
    assert current[0].prior_run_match["prior_anomaly_id"] == "P-1"
    assert current[0].prior_run_match["prior_severity"] == "Medium"
    assert current[0].prior_run_match["delta_direction"] == "worsening"
    assert current[0].prior_run_match["match_method"] == "address"
    assert current[0].is_repeat is True

    assert stats.match_count == 1
    assert stats.worsening_count == 1
    assert stats.improving_count == 0
    assert stats.same_count == 0
    assert stats.new_count == 0
    assert stats.resolved_count == 0


def test_tag_repeat_anomalies_new_anomaly_stays_unstamped(tmp_path):
    """An anomaly with no prior counterpart keeps prior_run_match=None
    so the renderer treats it as new."""
    prior = _write_prior_run(
        tmp_path,
        "acme-block-a-2025-05-18",
        date(2025, 5, 18),
        anomalies=[
            {
                "id": "P-1",
                "lat": 32.0,
                "lon": -102.0,
                "address": "INV-03 / STR-12",
                "class_slug": "x",
                "severity": "High",
            }
        ],
    )
    # Current has a totally different address + a far-away position
    # — exact-address match fails AND spatial fallback fails.
    current = [
        _classified("C-1", address="INV-99 / STR-99", lat=32.5, lon=-102.5)
    ]
    stats = tag_repeat_anomalies(current, prior)

    assert current[0].prior_run_match is None
    assert current[0].is_repeat is False
    assert stats.match_count == 0
    assert stats.new_count == 1
    assert stats.resolved_count == 1


def test_tag_repeat_anomalies_counts_severity_directions(tmp_path):
    """Three repeats with worsening / improving / same severity all
    count toward the right TaggingStats buckets."""
    prior = _write_prior_run(
        tmp_path,
        "acme-block-a-2025-05-18",
        date(2025, 5, 18),
        anomalies=[
            {"id": "P-1", "lat": 32.1, "lon": -102.5, "address": "X1", "class_slug": "x", "severity": "Medium"},
            {"id": "P-2", "lat": 32.2, "lon": -102.6, "address": "X2", "class_slug": "x", "severity": "High"},
            {"id": "P-3", "lat": 32.3, "lon": -102.7, "address": "X3", "class_slug": "x", "severity": "Medium"},
        ],
    )
    current = [
        _classified("C-1", address="X1", severity="High", lat=32.1, lon=-102.5),    # worsening
        _classified("C-2", address="X2", severity="Low", lat=32.2, lon=-102.6),     # improving
        _classified("C-3", address="X3", severity="Medium", lat=32.3, lon=-102.7),  # same
    ]

    stats = tag_repeat_anomalies(current, prior)

    assert stats.match_count == 3
    assert stats.worsening_count == 1
    assert stats.improving_count == 1
    assert stats.same_count == 1


def test_tag_repeat_anomalies_flight_date_iso_format(tmp_path):
    """prior_flight_date_iso uses ISO-format so the audit-log payload
    is uniform across runs (no localised datetime strings)."""
    prior = _write_prior_run(
        tmp_path,
        "acme-2025-05-18",
        date(2025, 5, 18),
        anomalies=[],
    )
    stats = tag_repeat_anomalies([], prior)
    assert stats.prior_flight_date_iso == "2025-05-18"


def test_tag_repeat_anomalies_handles_prior_without_flight_date(tmp_path):
    """SiteRun with flight_date=None still works; the payload field
    stays None rather than raising."""
    site_dir = tmp_path / "sites" / "acme-undated"
    (site_dir / "analysis").mkdir(parents=True)
    (site_dir / "analysis" / "anomalies.json").write_text("[]", encoding="utf-8")
    prior = SiteRun(
        location_id="x",
        short_id="acme-undated",
        site_dir=site_dir,
        flight_date=None,
        customer_slug="acme",
        site_name="undated",
    )
    stats = tag_repeat_anomalies([], prior)
    assert stats.prior_flight_date_iso is None


# --------------------------------------------------------------------------- #
# Audit event drift guard                                                      #
# --------------------------------------------------------------------------- #


def test_analysis_repeat_anomalies_matched_event_registered():
    """PR γ adds the 30th audit event. KNOWN_EVENT_TYPES validation
    in audit_log.emit will warn (and skip the write) if the name
    drifts."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "analysis.repeat_anomalies_matched" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# XLSX 🔁 marker rendering                                                     #
# --------------------------------------------------------------------------- #


def test_xlsx_repeat_marker_renders_for_tagged_anomaly(tmp_path):
    """End-to-end: an anomaly with prior_run_match set renders 🔁 in
    the new XLSX "Repeat" column; an untagged anomaly leaves the cell
    empty. Field crews can sort/filter on this column."""
    from openpyxl import load_workbook

    from tnv.punchlist import export_xlsx

    a_repeat = _classified("A-001")
    a_repeat.prior_run_match = {
        "prior_short_id": "acme-2025-05-18",
        "prior_anomaly_id": "P-1",
        "prior_severity": "Medium",
        "delta_direction": "worsening",
        "match_method": "address",
    }
    a_new = _classified("A-002", address="INV-04 / STR-01")
    out = export_xlsx([a_repeat, a_new], tmp_path / "x.xlsx")

    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    # Header at index 1 is "Repeat" per the PR γ insert.
    assert rows[0][1] == "Repeat"
    # Data rows — both are High by default; either order is fine.
    repeat_markers = {r[0]: r[1] for r in rows[1:]}
    assert repeat_markers["A-001"] == "🔁"
    assert repeat_markers["A-002"] in ("", None)


# --------------------------------------------------------------------------- #
# tnv.analyze.run end-to-end with prior at the same location_id                #
# --------------------------------------------------------------------------- #


def _seed_site(
    repo_root: Path,
    short_id: str,
    *,
    location_id: str,
    flight_date: str,
    raw_anomalies: list[dict],
) -> Path:
    """Build a full site directory under repo_root with site.toml +
    raw_anomalies.json. tnv.analyze.run can be invoked against the
    returned path."""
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
        },
        "customer": {"slug": "acme"},
        "flight": {"date": flight_date},
        "loss_model": {
            "module_w_dc": 550,
            "specific_yield_kwh_per_kw": 2000,
            "tariff_usd_per_kwh": 0.08,
        },
        # PR #105: pre-flight gate bypass for synthetic test fixtures.
        "pre_flight_gate": {
            "bypass": True,
            "bypass_reason": "synthetic test fixture; no flight conducted",
        },
    }
    with open(site_dir / "site.toml", "wb") as f:
        tomli_w.dump(site_toml, f)
    return site_dir


def _write_prior_anomalies_json(site_dir: Path, anomalies: list[dict]) -> None:
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps(anomalies), encoding="utf-8"
    )


def test_analyze_run_stamps_prior_run_match_on_repeat_anomaly(tmp_path):
    """End-to-end: a prior inspection at the same location_id exists
    on disk; analyze runs on the current inspection; the resulting
    anomalies.json carries prior_run_match on matching anomalies."""
    from tnv import analyze as analyze_mod

    # Prior run.
    _seed_site(
        tmp_path,
        "acme-block-a-2025-05-18",
        location_id="acme-block-a",
        flight_date="2025-05-18",
        raw_anomalies=[],  # raw doesn't matter for prior; we hand-craft anomalies.json
    )
    _write_prior_anomalies_json(
        tmp_path / "sites" / "acme-block-a-2025-05-18",
        [
            {
                "id": "P-1",
                "lat": 32.1054,
                "lon": -102.5891,
                "address": "INV-03 / STR-12",
                "class_slug": "string_outage",
                "severity": "Medium",
            }
        ],
    )

    # Current run — raw anomaly at the same address.
    current_dir = _seed_site(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[
            {
                "id": "A-001",
                "lat": 32.1054,
                "lon": -102.5891,
                "delta_t_c": -11.2,
                "inverter_id": "INV-03",
                "string_id": "STR-12",
                "pattern_hints": ["string_uniform"],
            }
        ],
    )

    analyze_mod.run(current_dir)

    anomalies_json = current_dir / "analysis" / "anomalies.json"
    written = json.loads(anomalies_json.read_text(encoding="utf-8"))
    assert len(written) == 1
    match = written[0]["prior_run_match"]
    assert match is not None
    assert match["prior_short_id"] == "acme-block-a-2025-05-18"
    assert match["delta_direction"] in ("worsening", "improving", "same")


def test_analyze_run_emits_audit_event_on_first_inspection(tmp_path):
    """First inspection path: no prior runs → analyze still emits
    analysis.repeat_anomalies_matched with match_count=0 + prior
    short_id=null."""
    from tnv import analyze as analyze_mod

    current_dir = _seed_site(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[
            {
                "id": "A-001",
                "lat": 32.1054,
                "lon": -102.5891,
                "delta_t_c": -11.2,
                "inverter_id": "INV-03",
                "string_id": "STR-12",
                "pattern_hints": ["string_uniform"],
            }
        ],
    )

    analyze_mod.run(current_dir)

    audit_path = current_dir / "analysis" / "audit_log.jsonl"
    assert audit_path.exists()
    events = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    matched = [
        e for e in events if e["event_type"] == "analysis.repeat_anomalies_matched"
    ]
    assert len(matched) == 1
    assert matched[0]["details"]["match_count"] == 0
    assert matched[0]["details"]["prior_short_id"] is None
    # The single new anomaly is reflected in new_count.
    assert matched[0]["details"]["new_count"] == 1


def test_analyze_run_skips_current_run_from_prior_pool(tmp_path):
    """The current run's own anomalies.json (if present from a prior
    analyze invocation) must NOT be picked as the prior — that would
    self-match the inspection against itself. PR γ filters by short_id
    before picking a prior."""
    from tnv import analyze as analyze_mod

    current_dir = _seed_site(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
        raw_anomalies=[
            {
                "id": "A-001",
                "lat": 32.1054,
                "lon": -102.5891,
                "delta_t_c": -11.2,
                "inverter_id": "INV-03",
                "string_id": "STR-12",
                "pattern_hints": ["string_uniform"],
            }
        ],
    )
    # Seed a prior-version anomalies.json (left over from a prior
    # analyze run of this same site).
    _write_prior_anomalies_json(
        current_dir,
        [
            {
                "id": "STALE",
                "lat": 32.1054,
                "lon": -102.5891,
                "address": "INV-03 / STR-12",
                "class_slug": "string_outage",
                "severity": "High",
            }
        ],
    )

    analyze_mod.run(current_dir)

    written = json.loads(
        (current_dir / "analysis" / "anomalies.json").read_text(encoding="utf-8")
    )
    # No prior_run_match — the only "prior" was the current run itself,
    # which the filter rejects.
    assert written[0]["prior_run_match"] is None
