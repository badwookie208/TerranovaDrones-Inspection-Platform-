"""Tests for tnv.site_history — PR α of the YoY trend arc.

Coverage strategy: synthetic ``sites/<id>/site.toml`` fixtures under
tmp_path; exercise every backward-compat path explicitly (explicit
location_id wins; missing key derives from short_id; no date suffix
returns the short_id unchanged; malformed TOML returns None).
The audit emit gets verified by reading the per-site
``analysis/audit_log.jsonl`` after a `list_runs_for_location` call
with `audit_site_dir` set.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import tomli_w

from tnv.site_history import (
    SiteRun,
    derive_location_id_from_short_id,
    list_runs_for_location,
    location_id_from_site_toml,
)


# --------------------------------------------------------------------------- #
# derive_location_id_from_short_id                                             #
# --------------------------------------------------------------------------- #


def test_derive_strips_trailing_date():
    """The pre-arc convention `<location>-<YYYY-MM-DD>` recovers the
    implicit location identity when the date suffix is trimmed."""
    assert (
        derive_location_id_from_short_id("permian-demo-block-a-2026-05-18")
        == "permian-demo-block-a"
    )


def test_derive_unchanged_when_no_date_suffix():
    """Operators may have used a date-free short_id; the short_id
    itself IS the location identity in that case."""
    assert (
        derive_location_id_from_short_id("permian-demo-block-a")
        == "permian-demo-block-a"
    )


def test_derive_only_strips_canonical_iso_date():
    """The trailing-date regex requires exactly `-YYYY-MM-DD`; a
    one-digit month or US-style date (`MM-DD-YYYY`) is NOT stripped.
    Drift guard so a future relaxation of the regex catches review."""
    assert (
        derive_location_id_from_short_id("permian-demo-block-a-2026-5-18")
        == "permian-demo-block-a-2026-5-18"
    )
    assert (
        derive_location_id_from_short_id("permian-demo-block-a-05-18-2026")
        == "permian-demo-block-a-05-18-2026"
    )


def test_derive_strips_only_trailing_date_not_embedded():
    """An embedded date in the slug (followed by more characters)
    must NOT be stripped — only a TRAILING date suffix is the pre-
    arc convention."""
    assert (
        derive_location_id_from_short_id("permian-2026-05-18-block-a")
        == "permian-2026-05-18-block-a"
    )


# --------------------------------------------------------------------------- #
# location_id_from_site_toml                                                   #
# --------------------------------------------------------------------------- #


def _write_site_toml(site_dir: Path, payload: dict) -> Path:
    """Write a synthetic site.toml under site_dir. Returns the path."""
    site_dir.mkdir(parents=True, exist_ok=True)
    p = site_dir / "site.toml"
    with open(p, "wb") as f:
        tomli_w.dump(payload, f)
    return p


def test_location_id_explicit_field_wins(tmp_path):
    """When `[site].location_id` is present + non-empty, it overrides
    any short_id-derived value. Resolved 2026-06-05 Q1 = Option A —
    explicit field is canonical."""
    site_toml = _write_site_toml(
        tmp_path / "sites" / "weird-2030-01-01",
        {
            "site": {
                "short_id": "weird-2030-01-01",
                "location_id": "explicit-stable-name",
            },
        },
    )
    assert (
        location_id_from_site_toml(site_toml)
        == "explicit-stable-name"
    )


def test_location_id_backward_compat_derives_from_short_id(tmp_path):
    """Pre-arc sites have no `location_id`; the fallback strips the
    trailing date suffix from `short_id` (PR #79's missing-key default
    pattern applied to a new field)."""
    site_toml = _write_site_toml(
        tmp_path / "sites" / "acme-block-a-2025-05-18",
        {"site": {"short_id": "acme-block-a-2025-05-18"}},
    )
    assert location_id_from_site_toml(site_toml) == "acme-block-a"


def test_location_id_empty_string_falls_back_to_derived(tmp_path):
    """An explicit but empty `location_id = ""` is treated as missing
    (operator may have hand-edited it; the fallback recovers from the
    short_id). Same defensive posture as PR α's intake_draft empty-
    string handling."""
    site_toml = _write_site_toml(
        tmp_path / "sites" / "acme-block-a-2025-05-18",
        {
            "site": {
                "short_id": "acme-block-a-2025-05-18",
                "location_id": "",
            },
        },
    )
    assert location_id_from_site_toml(site_toml) == "acme-block-a"


def test_location_id_with_kwarg_short_id_override(tmp_path):
    """Caller already has the short_id loaded → can pass it to skip
    the file's own short_id lookup. Useful when the indexer is
    iterating a list of known runs."""
    site_toml = _write_site_toml(
        tmp_path / "sites" / "acme-block-a-2025-05-18",
        {"site": {"name": "Acme Block A"}},  # no short_id in file
    )
    assert (
        location_id_from_site_toml(site_toml, short_id="acme-block-a-2025-05-18")
        == "acme-block-a"
    )


def test_location_id_returns_none_for_missing_file(tmp_path):
    """Missing file → None (best-effort posture; never raises)."""
    assert location_id_from_site_toml(tmp_path / "ghost.toml") is None


def test_location_id_returns_none_for_malformed_toml(tmp_path):
    p = tmp_path / "junk.toml"
    p.write_text("not = toml = at all", encoding="utf-8")
    assert location_id_from_site_toml(p) is None


def test_location_id_returns_none_when_site_block_missing(tmp_path):
    p = tmp_path / "no-site.toml"
    p.write_text("[customer]\nslug = \"acme\"\n", encoding="utf-8")
    assert location_id_from_site_toml(p) is None


def test_location_id_returns_none_when_no_short_id_anywhere(tmp_path):
    """No explicit field, no short_id to derive from → None.
    Defensive: a malformed site.toml shouldn't be matched as 'belongs
    to location'."""
    site_toml = _write_site_toml(
        tmp_path / "sites" / "incomplete",
        {"site": {"name": "Incomplete"}},
    )
    assert location_id_from_site_toml(site_toml) is None


# --------------------------------------------------------------------------- #
# list_runs_for_location                                                       #
# --------------------------------------------------------------------------- #


def _make_run(
    repo_root: Path,
    short_id: str,
    *,
    location_id: str | None = None,
    flight_date: str | None = None,
    customer_slug: str = "acme",
    site_name: str = "Site",
):
    site_dir = repo_root / "sites" / short_id
    payload: dict = {
        "site": {"short_id": short_id, "name": site_name},
        "customer": {"slug": customer_slug},
    }
    if location_id is not None:
        payload["site"]["location_id"] = location_id
    if flight_date is not None:
        payload["flight"] = {"date": flight_date}
    _write_site_toml(site_dir, payload)
    return site_dir


def test_list_runs_groups_by_location_id(tmp_path):
    """Two inspections of the same physical site (different short_ids,
    same location_id) group together."""
    _make_run(
        tmp_path,
        "acme-block-a-2025-05-18",
        location_id="acme-block-a",
        flight_date="2025-05-18",
    )
    _make_run(
        tmp_path,
        "acme-block-a-2026-09-22",
        location_id="acme-block-a",
        flight_date="2026-09-22",
    )
    # Unrelated site at the same location_id is excluded.
    _make_run(
        tmp_path,
        "acme-block-b-2026-09-22",
        location_id="acme-block-b",
        flight_date="2026-09-22",
    )

    runs = list_runs_for_location(tmp_path, "acme-block-a")
    assert [r.short_id for r in runs] == [
        "acme-block-a-2025-05-18",
        "acme-block-a-2026-09-22",
    ]
    assert all(r.location_id == "acme-block-a" for r in runs)


def test_list_runs_sorts_by_flight_date_ascending(tmp_path):
    """Oldest first — YoY computation in PR β walks in chronological
    order so the 'most recent vs prior' comparison reads naturally."""
    _make_run(
        tmp_path, "acme-2026-09-22",
        location_id="acme", flight_date="2026-09-22",
    )
    _make_run(
        tmp_path, "acme-2024-03-01",
        location_id="acme", flight_date="2024-03-01",
    )
    _make_run(
        tmp_path, "acme-2025-05-18",
        location_id="acme", flight_date="2025-05-18",
    )
    runs = list_runs_for_location(tmp_path, "acme")
    assert [r.flight_date for r in runs] == [
        date(2024, 3, 1),
        date(2025, 5, 18),
        date(2026, 9, 22),
    ]


def test_list_runs_handles_missing_flight_date(tmp_path):
    """A site.toml without `[flight].date` still groups, but sorts
    to the end with flight_date=None."""
    _make_run(
        tmp_path, "acme-known-2025-05-18",
        location_id="acme", flight_date="2025-05-18",
    )
    _make_run(
        tmp_path, "acme-unknown-date",
        location_id="acme",
    )
    runs = list_runs_for_location(tmp_path, "acme")
    assert [r.short_id for r in runs] == [
        "acme-known-2025-05-18",
        "acme-unknown-date",
    ]
    assert runs[0].flight_date == date(2025, 5, 18)
    assert runs[1].flight_date is None


def test_list_runs_uses_backward_compat_derivation(tmp_path):
    """A site.toml without `location_id` still groups via the short_id
    derivation. Critical for pre-arc sites that haven't run the
    migration script yet."""
    _make_run(tmp_path, "acme-block-a-2025-05-18", flight_date="2025-05-18")
    _make_run(tmp_path, "acme-block-a-2026-09-22", flight_date="2026-09-22")
    runs = list_runs_for_location(tmp_path, "acme-block-a")
    assert len(runs) == 2


def test_list_runs_returns_empty_when_no_sites_dir(tmp_path):
    """No sites/ directory → empty list, not an error."""
    assert list_runs_for_location(tmp_path, "acme") == []


def test_list_runs_returns_empty_when_no_match(tmp_path):
    _make_run(
        tmp_path, "acme-block-a-2025-05-18",
        location_id="acme-block-a",
    )
    assert list_runs_for_location(tmp_path, "nonexistent") == []


def test_list_runs_skips_non_directory_entries(tmp_path):
    """A stray file in sites/ shouldn't crash the indexer."""
    (tmp_path / "sites").mkdir()
    (tmp_path / "sites" / "stray.txt").write_text("not a site")
    _make_run(
        tmp_path, "acme-block-a-2025-05-18",
        location_id="acme-block-a",
    )
    runs = list_runs_for_location(tmp_path, "acme-block-a")
    assert len(runs) == 1


def test_site_run_carries_customer_slug_and_name(tmp_path):
    _make_run(
        tmp_path,
        "acme-block-a-2025-05-18",
        location_id="acme-block-a",
        flight_date="2025-05-18",
        customer_slug="acme-energy",
        site_name="Acme Block A",
    )
    [run] = list_runs_for_location(tmp_path, "acme-block-a")
    assert run.customer_slug == "acme-energy"
    assert run.site_name == "Acme Block A"


# --------------------------------------------------------------------------- #
# Audit emit (site.run_indexed)                                                #
# --------------------------------------------------------------------------- #


def test_audit_emit_writes_site_run_indexed_event(tmp_path):
    """When `audit_site_dir` is supplied, list_runs_for_location emits
    site.run_indexed to that site's audit_log.jsonl. The trail
    lands in the right audit log for compliance traceability."""
    _make_run(
        tmp_path, "acme-block-a-2025-05-18",
        location_id="acme-block-a", flight_date="2025-05-18",
    )
    _make_run(
        tmp_path, "acme-block-a-2026-09-22",
        location_id="acme-block-a", flight_date="2026-09-22",
    )
    audit_site_dir = tmp_path / "sites" / "acme-block-a-2026-09-22"

    list_runs_for_location(
        tmp_path, "acme-block-a", audit_site_dir=audit_site_dir
    )

    log_path = audit_site_dir / "analysis" / "audit_log.jsonl"
    assert log_path.is_file()
    events = [
        json.loads(line) for line in log_path.read_text().splitlines() if line
    ]
    indexed_events = [
        e for e in events if e.get("event_type") == "site.run_indexed"
    ]
    assert len(indexed_events) == 1
    ev = indexed_events[0]
    assert ev["details"]["location_id"] == "acme-block-a"
    assert ev["details"]["run_count"] == 2
    assert set(ev["details"]["short_ids"]) == {
        "acme-block-a-2025-05-18",
        "acme-block-a-2026-09-22",
    }


def test_no_audit_emit_when_audit_site_dir_omitted(tmp_path):
    """Ad-hoc CLI indexer queries without a site context don't flood
    the audit log. The emit fires only on explicit opt-in via the
    audit_site_dir parameter."""
    _make_run(
        tmp_path, "acme-block-a-2025-05-18",
        location_id="acme-block-a",
    )
    # No audit_site_dir provided.
    list_runs_for_location(tmp_path, "acme-block-a")
    # The site_dir doesn't have an audit log because the emit didn't fire.
    log = (
        tmp_path / "sites" / "acme-block-a-2025-05-18" /
        "analysis" / "audit_log.jsonl"
    )
    assert not log.exists()


# --------------------------------------------------------------------------- #
# Drift guard on the new event type                                            #
# --------------------------------------------------------------------------- #


def test_site_run_indexed_event_type_registered():
    """PR α of the YoY trend arc adds the 29th audit event type.
    KNOWN_EVENT_TYPES validation in audit_log.emit will warn (and
    skip the audit log write) if the name drifts."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "site.run_indexed" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# Demo fixture integration                                                     #
# --------------------------------------------------------------------------- #


def test_demo_fixture_has_location_id_after_migration():
    """The demo site `permian-demo-block-a-2026-05-18` got migrated
    in PR α. Drift guard so a future repo change doesn't silently
    revert the fixture to the pre-arc state (which would break
    PR β/γ/δ tests that rely on the demo for the YoY computation
    fixture)."""
    repo_root = Path(__file__).resolve().parent.parent
    demo_site_toml = (
        repo_root / "sites" / "permian-demo-block-a-2026-05-18" / "site.toml"
    )
    assert (
        location_id_from_site_toml(demo_site_toml)
        == "permian-demo-block-a"
    )
