"""Tests for ``tnv.audit_dashboard.walker``.

Covers:
- :func:`walk_sites` per-site iteration order (sorted).
- Tenant-isolation gate when ``cross_tenant=False``.
- Cross-tenant pass-through when ``cross_tenant=True``.
- ``WalkMetadata`` counter accumulation.
- Missing / malformed ``site.toml`` graceful-degrade.
- Sites without an audit log are skipped silently.
- Sites passing the gate but with an empty audit log still yield.
- The ``tenant`` argument is required when ``cross_tenant=False``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.audit_dashboard.walker import WalkMetadata, walk_sites


def _make_site(
    repo_root: Path,
    *,
    short_id: str,
    tenant_id: str | None,
    events: list[dict] | None = None,
    site_toml_text: str | None = None,
) -> Path:
    """Build a ``<repo_root>/sites/<short_id>/`` fixture with the supplied
    tenant + audit-log events. Returns the site directory.

    ``tenant_id=None`` writes no ``[detect]`` block; ``events=None`` writes
    no audit-log file. ``site_toml_text`` overrides the generated TOML.
    """
    site_dir = repo_root / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)

    if site_toml_text is not None:
        (site_dir / "site.toml").write_text(site_toml_text, encoding="utf-8")
    elif tenant_id is not None:
        (site_dir / "site.toml").write_text(
            "[detect]\n"
            f'tenant_id = "{tenant_id}"\n'
            f'site_id = "{short_id}"\n'
            f'mission_id = "{short_id}-mission"\n'
            'source_type = "rjpeg_frame"\n',
            encoding="utf-8",
        )

    if events is not None:
        log = site_dir / "analysis" / "audit_log.jsonl"
        with open(log, "w", encoding="utf-8") as f:
            for ev in events:
                f.write(json.dumps(ev) + "\n")
    return site_dir


def _evt(event_type: str = "pipeline.run_completed", tenant: str = "acme") -> dict:
    return {
        "schema_version": 1,
        "timestamp_utc": "2026-06-07T12:00:00+00:00",
        "event_type": event_type,
        "severity": "info",
        "tenant_id": tenant,
        "site_id": "x",
        "mission_id": "y",
        "domain": "solar",
        "actor": "tnv.detect.run",
        "details": {},
    }


# --------------------------------------------------------------------------- #
# Tenant-isolation gate                                                        #
# --------------------------------------------------------------------------- #


def test_walker_filters_to_supplied_tenant(tmp_path):
    """``cross_tenant=False`` skips sites whose tenant_id doesn't match."""
    _make_site(tmp_path, short_id="acme-east-2026-06-01",
               tenant_id="acme", events=[_evt(tenant="acme")])
    _make_site(tmp_path, short_id="rival-west-2026-06-02",
               tenant_id="rival", events=[_evt(tenant="rival")])

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant="acme", cross_tenant=False, metadata=md,
    ))

    assert len(results) == 1
    assert results[0].tenant_id == "acme"
    assert results[0].events[0]["tenant_id"] == "acme"
    assert md.sites_walked == 2
    assert md.tenant_mismatch_skipped == 1
    assert md.sites_with_audit_log == 1


def test_walker_cross_tenant_yields_every_site(tmp_path):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt(tenant="acme")])
    _make_site(tmp_path, short_id="rival-2026-06-02",
               tenant_id="rival", events=[_evt(tenant="rival")])

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant=None, cross_tenant=True, metadata=md,
    ))

    assert len(results) == 2
    assert {r.tenant_id for r in results} == {"acme", "rival"}
    assert md.tenant_mismatch_skipped == 0


def test_walker_requires_tenant_when_not_cross_tenant(tmp_path):
    with pytest.raises(ValueError, match="tenant is required"):
        list(walk_sites(tmp_path, tenant=None, cross_tenant=False))


# --------------------------------------------------------------------------- #
# Iteration order + missing surfaces                                           #
# --------------------------------------------------------------------------- #


def test_walker_yields_sites_in_sorted_order(tmp_path):
    """Stable diff-clean output requires sorted iteration."""
    for short_id in ("b-2026-06-01", "a-2026-06-01", "c-2026-06-01"):
        _make_site(tmp_path, short_id=short_id, tenant_id="acme",
                   events=[_evt()])

    results = list(walk_sites(tmp_path, tenant="acme", cross_tenant=False))
    assert [r.site_dir.name for r in results] == [
        "a-2026-06-01", "b-2026-06-01", "c-2026-06-01",
    ]


def test_walker_returns_empty_when_sites_dir_missing(tmp_path):
    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant="acme", cross_tenant=False, metadata=md,
    ))
    assert results == []
    assert md.sites_walked == 0


def test_walker_skips_site_without_audit_log(tmp_path):
    """Site directory exists + tenant matches, but no
    ``analysis/audit_log.jsonl`` → walker skips silently. Distinguished
    from the "tenant_mismatch_skipped" counter so the operator can
    spot infrastructure gaps."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=None)
    _make_site(tmp_path, short_id="acme-2026-06-02",
               tenant_id="acme", events=[_evt()])

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant="acme", cross_tenant=False, metadata=md,
    ))
    assert len(results) == 1
    assert results[0].site_dir.name == "acme-2026-06-02"
    assert md.sites_walked == 2
    assert md.sites_with_audit_log == 1
    assert md.tenant_mismatch_skipped == 0


def test_walker_yields_site_with_empty_audit_log(tmp_path):
    """An empty audit_log.jsonl is distinct from a missing one — the
    site participated in the logging infrastructure but recorded no
    events. Yielded so compliance review can see the empty state."""
    site = _make_site(tmp_path, short_id="acme-2026-06-01",
                      tenant_id="acme", events=[])
    assert (site / "analysis" / "audit_log.jsonl").exists()

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant="acme", cross_tenant=False, metadata=md,
    ))
    assert len(results) == 1
    assert results[0].events == []
    assert md.sites_with_audit_log == 1


# --------------------------------------------------------------------------- #
# Site.toml degrade paths                                                      #
# --------------------------------------------------------------------------- #


def test_walker_marks_site_with_missing_site_toml(tmp_path):
    """Site dir + audit log present but no site.toml → tenant_id
    resolves to ``__unknown__`` + the counter increments. Single-tenant
    queries skip the sentinel; cross-tenant queries surface it."""
    site = tmp_path / "sites" / "no-toml-site"
    (site / "analysis").mkdir(parents=True)
    (site / "analysis" / "audit_log.jsonl").write_text(
        json.dumps(_evt()) + "\n", encoding="utf-8",
    )

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant="acme", cross_tenant=False, metadata=md,
    ))
    assert results == []
    assert md.site_toml_missing == 1
    assert md.tenant_mismatch_skipped == 1


def test_walker_yields_missing_toml_site_on_cross_tenant(tmp_path):
    """Cross-tenant queries surface the ``__unknown__`` sentinel so
    the operator can spot sites that are dropping audit events without
    a proper [detect] block."""
    site = tmp_path / "sites" / "no-toml-site"
    (site / "analysis").mkdir(parents=True)
    (site / "analysis" / "audit_log.jsonl").write_text(
        json.dumps(_evt()) + "\n", encoding="utf-8",
    )

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant=None, cross_tenant=True, metadata=md,
    ))
    assert len(results) == 1
    assert results[0].tenant_id == "__unknown__"
    assert md.site_toml_missing == 1


def test_walker_handles_malformed_site_toml(tmp_path):
    """Malformed TOML → tenant_id resolves to ``__unknown__`` + the
    counter increments. Never raises."""
    _make_site(
        tmp_path, short_id="bad-toml-site", tenant_id=None,
        events=[_evt()],
        site_toml_text='[detect\nbroken = "yes"\n',  # missing close bracket
    )

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant=None, cross_tenant=True, metadata=md,
    ))
    assert len(results) == 1
    assert results[0].tenant_id == "__unknown__"
    assert md.site_toml_unreadable == 1


def test_walker_handles_empty_tenant_id(tmp_path):
    """site.toml with ``tenant_id = ""`` → ``__unknown__`` sentinel."""
    _make_site(
        tmp_path, short_id="empty-tenant", tenant_id=None,
        events=[_evt()],
        site_toml_text='[detect]\ntenant_id = ""\n',
    )

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant=None, cross_tenant=True, metadata=md,
    ))
    assert len(results) == 1
    assert results[0].tenant_id == "__unknown__"


def test_walker_skips_non_directory_entries(tmp_path):
    """A stray file inside sites/ should not blow up the walker."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    (tmp_path / "sites" / "README.md").write_text("not a site", encoding="utf-8")

    md = WalkMetadata()
    results = list(walk_sites(
        tmp_path, tenant="acme", cross_tenant=False, metadata=md,
    ))
    assert len(results) == 1
    assert md.sites_walked == 1
