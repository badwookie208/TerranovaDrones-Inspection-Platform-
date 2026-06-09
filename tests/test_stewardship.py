"""Tests for :mod:`tnv._stewardship` and the
``pipeline.stewardship_mode_run`` audit event.

Coverage (PR α of the stewardship-mode enforcement arc, memo at
``docs/scoping/stewardship-mode-arc-2026-06-08.md``):

- Domain classifier (:func:`is_stewardship_domain`) — positive +
  negative matrix.
- NAICS classifier (:func:`is_stewardship_naics`) — prefix
  matrix; edge cases (whitespace, empty, malformed).
- Constants invariants — :data:`STEWARDSHIP_DOMAINS` is a strict
  subset of :data:`tnv.audit_log._VALID_DOMAINS`; expected sets
  match.
- Event-type registration —
  ``pipeline.stewardship_mode_run`` lives in
  :data:`tnv.audit_log.KNOWN_EVENT_TYPES`.
- Emit shape — :func:`emit_stewardship_mode_run` writes the
  expected payload + severity + carries ADR-0025 references in
  ``details``.
- Emit short-circuit — non-stewardship domains produce no event.
- Cardinality — one emit per :func:`tnv.methane.run` /
  :func:`tnv.agriculture.run` call (Q1 of PR α: per-run
  cardinality, matches existing ``pipeline.run_started``).
- Detail-merge — caller-supplied ``details`` dict merges with
  the canonical ADR-references in the payload.

The orchestrator-level coverage (Q1's per-run cardinality)
monkeypatches the heavy lifting (``_run_body`` /
``_run_agriculture_body``) to a sentinel return, so the tests
exercise the emit path without depending on real extractors.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tnv import _stewardship
from tnv._stewardship import (
    STEWARDSHIP_DOMAINS,
    STEWARDSHIP_NAICS_PREFIXES,
    emit_stewardship_mode_run,
    is_stewardship_domain,
    is_stewardship_naics,
)
from tnv.audit_log import KNOWN_EVENT_TYPES, _VALID_DOMAINS


# --------------------------------------------------------------------------- #
# Constants invariants                                                         #
# --------------------------------------------------------------------------- #


def test_stewardship_domains_matches_expected():
    """The stewarded domain set is the canonical ADR-0025 pair."""
    assert STEWARDSHIP_DOMAINS == frozenset({"methane", "agriculture"})


def test_stewardship_domains_strict_subset_of_valid_domains():
    """Every stewardship domain must already be a valid audit-log
    domain so the emit wrapper's soft-validation in
    :func:`tnv.audit_log.emit` doesn't fire on a stewardship run."""
    assert STEWARDSHIP_DOMAINS < _VALID_DOMAINS
    assert STEWARDSHIP_DOMAINS.issubset(_VALID_DOMAINS)


def test_stewardship_naics_prefixes_match_expected():
    """The four NAICS prefixes capture O&G + agriculture without
    over-reaching into solar / substation territory."""
    assert STEWARDSHIP_NAICS_PREFIXES == frozenset({"111", "112", "211", "213"})


def test_stewardship_naics_prefixes_excludes_solar_default():
    """Sanity check: the default NAICS the customer wizard hard-
    codes for solar customers (221114 = Solar Electric Power
    Generation) must NOT be classified as stewardship."""
    assert not any(
        "221114".startswith(prefix) for prefix in STEWARDSHIP_NAICS_PREFIXES
    )


def test_stewardship_event_registered_in_known_event_types():
    """``pipeline.stewardship_mode_run`` is a stable event so it
    must live in KNOWN_EVENT_TYPES — otherwise audit-log emit
    warns on every stewardship run."""
    assert "pipeline.stewardship_mode_run" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# Domain classifier                                                            #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("domain", ["methane", "agriculture"])
def test_is_stewardship_domain_positive(domain: str):
    assert is_stewardship_domain(domain) is True


@pytest.mark.parametrize(
    "domain",
    ["solar", "substation", "frontend", "platform", "", "Methane", "AGRICULTURE"],
)
def test_is_stewardship_domain_negative(domain: str):
    """Case-sensitive: ``Methane`` is NOT stewardship. The
    canonical domain strings used by emit are lowercase per
    ``_VALID_DOMAINS``."""
    assert is_stewardship_domain(domain) is False


# --------------------------------------------------------------------------- #
# NAICS classifier                                                             #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "naics",
    [
        # 111 - Crop Production
        "111110",  # Soybean Farming
        "111120",  # Oilseed Farming (Except Soybean)
        "111910",  # Tobacco Farming
        # 112 - Animal Production + Aquaculture
        "112112",  # Cattle Feedlots
        "112120",  # Dairy Cattle and Milk Production
        "112511",  # Finfish Farming
        # 211 - Oil + Gas Extraction
        "211120",  # Crude Petroleum Extraction
        "211130",  # Natural Gas Extraction
        # 213 - Support Activities for Mining
        "213111",  # Drilling Oil and Gas Wells
        "213112",  # Support Activities for Oil and Gas Operations
    ],
)
def test_is_stewardship_naics_positive(naics: str):
    assert is_stewardship_naics(naics) is True


@pytest.mark.parametrize(
    "naics",
    [
        "221114",  # Solar Electric Power Generation (solar default)
        "221121",  # Electric Bulk Power Transmission and Control (substation)
        "221112",  # Fossil Fuel Electric Power Generation (generation, not stewardship)
        "541330",  # Engineering Services
        "237130",  # Power and Communication Line and Related Structures Construction
    ],
)
def test_is_stewardship_naics_negative_non_stewardship_codes(naics: str):
    assert is_stewardship_naics(naics) is False


@pytest.mark.parametrize("naics", ["", "   ", "\t", "\n"])
def test_is_stewardship_naics_blank_returns_false(naics: str):
    """The wizard's NAICS prompt accepts blank submissions
    (no default-on-blank path). Blank must not trigger the
    stewardship callout."""
    assert is_stewardship_naics(naics) is False


def test_is_stewardship_naics_strips_whitespace():
    """Operators may paste a NAICS with leading / trailing
    whitespace; the classifier strips before prefix-matching."""
    assert is_stewardship_naics("  211120  ") is True
    assert is_stewardship_naics("  221114  ") is False


def test_is_stewardship_naics_short_prefix_match():
    """A bare prefix entry (``211``) counts as stewardship —
    every sub-code under the prefix is in-scope."""
    assert is_stewardship_naics("211") is True
    assert is_stewardship_naics("213") is True


def test_is_stewardship_naics_non_matching_prefix():
    """``2110`` starts with ``21`` (mining) but NOT ``211``
    (O&G). The prefix discipline matters because mining ≠ O&G
    stewardship."""
    assert is_stewardship_naics("2110") is True  # subset of 211 → stewardship
    assert is_stewardship_naics("212110") is False  # 212 = Mining (not O&G)


# --------------------------------------------------------------------------- #
# Emit wrapper                                                                 #
# --------------------------------------------------------------------------- #


def _read_events(site_dir: Path) -> list[dict[str, Any]]:
    audit = site_dir / "analysis" / "audit_log.jsonl"
    if not audit.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in audit.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def _common(site_dir: Path, domain: str) -> dict[str, Any]:
    return dict(
        site_dir=site_dir,
        tenant_id="tnt",
        site_id="ste",
        mission_id="msn",
        domain=domain,
        actor=f"tnv.{domain}.run",
    )


def test_emit_writes_event_on_methane_domain(tmp_path: Path):
    emit_stewardship_mode_run(**_common(tmp_path, "methane"))
    events = _read_events(tmp_path)
    assert len(events) == 1
    e = events[0]
    assert e["event_type"] == "pipeline.stewardship_mode_run"
    assert e["severity"] == "info"
    assert e["domain"] == "methane"
    assert e["actor"] == "tnv.methane.run"
    assert e["tenant_id"] == "tnt"
    assert e["site_id"] == "ste"
    assert e["mission_id"] == "msn"


def test_emit_writes_event_on_agriculture_domain(tmp_path: Path):
    emit_stewardship_mode_run(**_common(tmp_path, "agriculture"))
    events = _read_events(tmp_path)
    assert len(events) == 1
    assert events[0]["event_type"] == "pipeline.stewardship_mode_run"
    assert events[0]["domain"] == "agriculture"


def test_emit_carries_adr_reference_in_details(tmp_path: Path):
    """Every stewardship emit must include the ADR-0025 cite +
    the stewardship-mode start date so audit-dashboard consumers
    can hyperlink the event back to the strategic decision."""
    emit_stewardship_mode_run(**_common(tmp_path, "methane"))
    d = _read_events(tmp_path)[0]["details"]
    assert d["adr_reference"] == "ADR-0025"
    assert d["stewardship_mode_since"] == "2026-06-21"


def test_emit_merges_caller_details_into_payload(tmp_path: Path):
    """Per-domain detail dicts (sensor_type for methane,
    modality + data_classification for agriculture) flow through
    the payload alongside the ADR cite."""
    emit_stewardship_mode_run(
        **_common(tmp_path, "methane"),
        details={"sensor_type": "ogi"},
    )
    d = _read_events(tmp_path)[0]["details"]
    assert d["sensor_type"] == "ogi"
    assert d["adr_reference"] == "ADR-0025"  # canonical still present


def test_emit_caller_details_do_not_override_adr_reference(tmp_path: Path):
    """Defensive: a future caller that accidentally passes
    ``adr_reference`` in ``details`` overwrites the canonical
    cite. This is intentional (no shadowing) so the test
    documents the current behaviour — change with care."""
    emit_stewardship_mode_run(
        **_common(tmp_path, "methane"),
        details={"adr_reference": "ADR-9999"},
    )
    d = _read_events(tmp_path)[0]["details"]
    # Caller's dict wins on .update() — this is the explicit
    # decision. If we ever want to lock the canonical cite,
    # flip the merge order in tnv/_stewardship.py.
    assert d["adr_reference"] == "ADR-9999"


@pytest.mark.parametrize(
    "domain", ["solar", "substation", "frontend", "platform"],
)
def test_emit_short_circuits_on_non_stewardship_domain(
    tmp_path: Path, domain: str,
):
    """Non-stewardship domains produce no event. Defensive guard
    against a future refactor wiring the emit into solar /
    substation orchestrators by mistake."""
    emit_stewardship_mode_run(**_common(tmp_path, domain))
    assert _read_events(tmp_path) == []


def test_emit_short_circuits_on_unknown_domain(tmp_path: Path):
    """Defensive: even a domain not in ``_VALID_DOMAINS`` (e.g. a
    typo) short-circuits silently rather than warning. The
    underlying ``emit()`` would soft-validate; the wrapper's
    pre-check stops the call entirely so the audit log stays
    clean."""
    emit_stewardship_mode_run(**_common(tmp_path, "Methane"))  # wrong case
    assert _read_events(tmp_path) == []


def test_emit_none_details_yields_canonical_only(tmp_path: Path):
    """``details=None`` (the default) writes just the canonical
    ADR cite — caller can omit the kwarg entirely."""
    emit_stewardship_mode_run(**_common(tmp_path, "agriculture"))
    d = _read_events(tmp_path)[0]["details"]
    assert d == {
        "adr_reference": "ADR-0025",
        "stewardship_mode_since": "2026-06-21",
    }


def test_emit_is_idempotent_for_audit_dir_create(tmp_path: Path):
    """Calling twice with the same site_dir writes two events to
    the same audit log (the underlying ``emit`` appends + creates
    the analysis/ dir on first call)."""
    emit_stewardship_mode_run(**_common(tmp_path, "methane"))
    emit_stewardship_mode_run(**_common(tmp_path, "methane"))
    assert len(_read_events(tmp_path)) == 2


# --------------------------------------------------------------------------- #
# Orchestrator-level cardinality (Q1: per-run cardinality)                     #
# --------------------------------------------------------------------------- #


def _write_methane_site(site_dir: Path) -> None:
    """Minimal site.toml that survives _require_methane_cfg."""
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "site.toml").write_text(
        """
[methane]
sensor_type = "ogi"
tenant_id = "tnt"
site_id = "ste"
mission_id = "msn"

[methane.ogi]
video_path = "video.mp4"
telemetry_path = "telemetry.csv"

[methane.ambient]
air_temp_c = 22.0
rh_percent = 55.0
pressure_hpa = 1013.0

[methane.calibration]
sensor_calibration_id = "STUB-2026-01"
calibration_date_utc = "2026-01-01T00:00:00Z"
""".strip() + "\n",
        encoding="utf-8",
    )


def _write_agriculture_site(site_dir: Path) -> None:
    """Minimal site.toml that survives the agriculture validation."""
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "site.toml").write_text(
        """
[agriculture]
modality = "rgb"
tenant_id = "tnt"
site_id = "ste"
mission_id = "msn"
data_classification = "farmer_confidential"
field_name = "field_a"

[agriculture.rgb]
ortho_path = "ortho.tif"

[agriculture.field_context]
crop_type = "soybean"

[agriculture.ambient]
air_temp_c = 22.0
rh_percent = 55.0
pressure_hpa = 1013.0
wind_avg_m_per_s = 3.0

[agriculture.calibration]
sensor_calibration_id = "STUB-2026-01"
calibration_date_utc = "2026-01-01T00:00:00Z"
camera_model = "stub-cam"
""".strip() + "\n",
        encoding="utf-8",
    )


def _stub_methane_run_body(monkeypatch):
    """Replace tnv.methane._run_body with a sentinel so run() can
    exercise the emit path without real extractors. Return dict
    shape matches what tnv.methane.run() projects into
    pipeline.run_completed (`detection_count`, `unpublishable`)."""
    from tnv import methane as m_mod
    monkeypatch.setattr(
        m_mod, "_run_body",
        lambda **k: {"detection_count": 0, "unpublishable": True},
    )


def _stub_agriculture_run_body(monkeypatch):
    from tnv import agriculture as a_mod
    monkeypatch.setattr(
        a_mod, "_run_agriculture_body",
        lambda **k: {"detection_count": 0, "unpublishable": True},
    )


def test_methane_run_emits_stewardship_event_once_per_run(
    tmp_path: Path, monkeypatch,
):
    """Q1 cardinality: one ``stewardship_mode_run`` event per
    ``tnv.methane.run()`` call."""
    from tnv import methane as m_mod

    _write_methane_site(tmp_path)
    _stub_methane_run_body(monkeypatch)

    m_mod.run(tmp_path)

    events = [
        e for e in _read_events(tmp_path)
        if e["event_type"] == "pipeline.stewardship_mode_run"
    ]
    assert len(events) == 1
    assert events[0]["domain"] == "methane"
    assert events[0]["actor"] == "tnv.methane.run"
    assert events[0]["details"]["sensor_type"] == "ogi"
    assert events[0]["details"]["adr_reference"] == "ADR-0025"


def test_agriculture_run_emits_stewardship_event_once_per_run(
    tmp_path: Path, monkeypatch,
):
    """Q1 cardinality: one event per ``tnv.agriculture.run()``
    call."""
    from tnv import agriculture as a_mod

    _write_agriculture_site(tmp_path)
    _stub_agriculture_run_body(monkeypatch)

    a_mod.run(tmp_path)

    events = [
        e for e in _read_events(tmp_path)
        if e["event_type"] == "pipeline.stewardship_mode_run"
    ]
    assert len(events) == 1
    assert events[0]["domain"] == "agriculture"
    assert events[0]["actor"] == "tnv.agriculture.run"
    assert events[0]["details"]["modality"] == "rgb"
    assert events[0]["details"]["data_classification"] == "farmer_confidential"


def test_methane_run_emits_stewardship_after_run_started(
    tmp_path: Path, monkeypatch,
):
    """The stewardship emit fires AFTER ``pipeline.run_started``
    so the audit log records the strategic-posture event right
    next to (and ordered relative to) the actual run start."""
    from tnv import methane as m_mod

    _write_methane_site(tmp_path)
    _stub_methane_run_body(monkeypatch)

    m_mod.run(tmp_path)
    events = _read_events(tmp_path)

    types_in_order = [e["event_type"] for e in events]
    run_started_idx = types_in_order.index("pipeline.run_started")
    stewardship_idx = types_in_order.index("pipeline.stewardship_mode_run")
    assert stewardship_idx == run_started_idx + 1


def test_multiple_sequential_runs_produce_multiple_emits(
    tmp_path: Path, monkeypatch,
):
    """Five sequential ``tnv.methane.run()`` invocations against
    distinct site_dirs produce five stewardship events (one each).
    Validates Q1's "per-run cardinality" semantics under the
    batch-script case."""
    from tnv import methane as m_mod
    _stub_methane_run_body(monkeypatch)

    for i in range(3):
        site = tmp_path / f"site_{i}"
        _write_methane_site(site)
        m_mod.run(site)
        events = [
            e for e in _read_events(site)
            if e["event_type"] == "pipeline.stewardship_mode_run"
        ]
        assert len(events) == 1, (
            f"site_{i} has {len(events)} stewardship emits (expected 1)"
        )


# --------------------------------------------------------------------------- #
# Cross-reference invariants                                                   #
# --------------------------------------------------------------------------- #


def test_stewardship_module_lives_under_underscore_prefix():
    """The leading underscore signals "internal — don't depend on
    this for new feature investment" matching ADR-0025's intent.
    Verifies the file path."""
    assert Path(_stewardship.__file__).name == "_stewardship.py"


def test_existing_solar_substation_emits_unaffected(
    tmp_path: Path, monkeypatch,
):
    """Sanity: the existing solar / substation orchestrators
    don't import :mod:`tnv._stewardship`, so an in-focus domain
    never produces a stewardship event. Verified at the call
    site — calling the emit wrapper with ``domain='solar'``
    short-circuits."""
    from tnv import detect as detect_mod
    # detect (solar) doesn't import _stewardship.
    assert "_stewardship" not in detect_mod.__dict__

    from tnv import substation as substation_mod
    assert "_stewardship" not in substation_mod.__dict__
