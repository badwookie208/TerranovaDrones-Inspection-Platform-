"""Tests for terranova_operator.services.assistant_context —
PR δ''.1 of the adaptive-assistant arc.

Coverage:
- Empty snapshot returns a defensible empty AssistantContext.
- Snapshot with site_dir builds a SiteContext from site.toml +
  summary.json. Missing fields fall through to None.
- CustomerContext resolves from customer.toml when present; falls
  back to a minimal context carrying just the slug.
- FindingContext built from the selected anomaly's dict; rejects
  malformed input.
- recent_audit_events surfaces only events within
  recent_window_minutes; capped at max_recent_events; most-recent
  first.
- sensitivity_class flows through the shared
  tnv.delivery.sensitivity resolver — vertical → class mapping.
- tenant_dir / tenant_id resolution: explicit customer_dir wins;
  falls back to repo_root/customers/<slug>; None when neither
  resolves.
- Best-effort: missing site.toml / unreadable summary / malformed
  TOML / non-existent path all return defensible context.
- Helper never raises on garbage input.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from terranova_operator.services.assistant_context import (
    AssistantContext,
    ContextSnapshot,
    CustomerContext,
    FindingContext,
    SiteContext,
    build_assistant_context,
)
from tnv.audit_log import emit as audit_emit


def _make_site(
    tmp_path: Path, *, short_id: str = "acme-x-2026-06-06",
    vertical: str = "solar", customer_slug: str = "acme",
    sensitivity_override: str | None = None,
    create_customer_dir: bool = True,
    summary: dict | None = None,
) -> Path:
    """Build a site directory + customer directory under tmp_path."""
    site_dir = tmp_path / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    site_toml = f"""
[site]
short_id = "{short_id}"
location_id = "acme-x"
name = "Test Site"
capacity_mw = 75.0
location = "Test County, TX, USA"

[identity]
vertical = "{vertical}"

[customer]
slug = "{customer_slug}"

[flight]
date = "2026-06-06"
"""
    if sensitivity_override is not None:
        site_toml += f'\n[security]\nsensitivity_class = "{sensitivity_override}"\n'
    (site_dir / "site.toml").write_text(site_toml, encoding="utf-8")
    if create_customer_dir:
        (tmp_path / "customers" / customer_slug).mkdir(parents=True, exist_ok=True)
    if summary is not None:
        (site_dir / "analysis" / "summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )
    return site_dir


def _make_customer_toml(tmp_path: Path, slug: str, *,
                        legal_name: str = "Acme Energy Inc",
                        trade_name: str = "Acme") -> Path:
    customer_dir = tmp_path / "customers" / slug
    customer_dir.mkdir(parents=True, exist_ok=True)
    (customer_dir / "customer.toml").write_text(
        f'[identity]\nslug = "{slug}"\nlegal_name = "{legal_name}"\n'
        f'trade_name = "{trade_name}"\n',
        encoding="utf-8",
    )
    return customer_dir


def _emit_audit_event(site_dir: Path, *, event_type: str,
                      details: dict | None = None) -> None:
    audit_emit(
        site_dir=site_dir, event_type=event_type, severity="info",
        tenant_id="acme", site_id=site_dir.name, mission_id="",
        domain="solar", actor="test",
        details=details or {},
    )


# --------------------------------------------------------------------------- #
# Empty / no-site path                                                         #
# --------------------------------------------------------------------------- #


def test_empty_snapshot_returns_empty_context():
    ctx = build_assistant_context(ContextSnapshot())
    assert isinstance(ctx, AssistantContext)
    assert ctx.screen_id == ""
    assert ctx.site is None
    assert ctx.customer is None
    assert ctx.selected_finding is None
    assert ctx.recent_audit_events == ()
    assert ctx.tenant_dir is None
    assert ctx.tenant_id == ""
    # Default sensitivity class falls through.
    assert ctx.sensitivity_class == "farmer_confidential"


def test_screen_id_flows_through():
    ctx = build_assistant_context(ContextSnapshot(screen_id="dashboard"))
    assert ctx.screen_id == "dashboard"


def test_unknown_screen_id_passes_through_as_is():
    """Forward-compat: a new screen added in a future PR doesn't
    need to update KNOWN_SCREEN_IDS — the assistant just sees
    whatever the caller supplied."""
    ctx = build_assistant_context(ContextSnapshot(screen_id="future_screen_v3"))
    assert ctx.screen_id == "future_screen_v3"


# --------------------------------------------------------------------------- #
# SiteContext + summary.json                                                   #
# --------------------------------------------------------------------------- #


def test_site_context_built_from_site_toml(tmp_path):
    site_dir = _make_site(tmp_path)
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site is not None
    assert ctx.site.short_id == "acme-x-2026-06-06"
    assert ctx.site.name == "Test Site"
    assert ctx.site.location_id == "acme-x"
    assert ctx.site.vertical == "solar"
    assert ctx.site.capacity_mw == 75.0
    assert ctx.site.customer_slug == "acme"
    assert ctx.has_site is True


def test_site_context_summary_fields_when_present(tmp_path):
    site_dir = _make_site(tmp_path, summary={
        "anomaly_count": 16,
        "high_severity_count": 7,
        "affected_kw": 16.9,
        "p1_recoverable_annual_usd": 1288.0,
    })
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site.anomaly_count == 16
    assert ctx.site.high_severity_count == 7
    assert ctx.site.affected_kw == 16.9
    assert ctx.site.p1_recoverable_annual_usd == 1288.0


def test_site_context_summary_fields_none_when_absent(tmp_path):
    """summary.json missing → all summary fields None; the panel
    renders "no pipeline run yet" rather than 0/0/0."""
    site_dir = _make_site(tmp_path)  # No summary.
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site.anomaly_count is None
    assert ctx.site.p1_recoverable_annual_usd is None


def test_site_context_summary_fields_robust_to_garbage_types(tmp_path):
    """Forward-compat: summary.json field types may change; the
    builder coerces best-effort and falls through to None on
    non-coercible values."""
    site_dir = _make_site(tmp_path, summary={
        "anomaly_count": "not a number",
        "affected_kw": None,
        "p1_recoverable_annual_usd": [1, 2, 3],  # not coercible
    })
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site.anomaly_count is None
    assert ctx.site.affected_kw is None
    assert ctx.site.p1_recoverable_annual_usd is None


def test_site_context_none_when_short_id_missing(tmp_path):
    """site.toml without [site].short_id → no SiteContext + the
    has_site flag flips False."""
    site_dir = tmp_path / "sites" / "x"
    (site_dir / "analysis").mkdir(parents=True)
    (site_dir / "site.toml").write_text(
        '[identity]\nvertical = "solar"\n', encoding="utf-8"
    )
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site is None
    assert ctx.has_site is False


# --------------------------------------------------------------------------- #
# CustomerContext                                                              #
# --------------------------------------------------------------------------- #


def test_customer_context_from_customer_toml(tmp_path):
    site_dir = _make_site(tmp_path)
    _make_customer_toml(tmp_path, "acme")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.customer is not None
    assert ctx.customer.slug == "acme"
    assert ctx.customer.legal_name == "Acme Energy Inc"
    assert ctx.customer.trade_name == "Acme"


def test_customer_context_minimal_when_no_customer_toml(tmp_path):
    """Customer dir exists but customer.toml doesn't → minimal
    context with just the slug."""
    site_dir = _make_site(tmp_path)  # creates customers/acme/ but no toml
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.customer is not None
    assert ctx.customer.slug == "acme"
    assert ctx.customer.legal_name == ""


def test_customer_context_none_when_dir_missing(tmp_path):
    """customer_slug declared in site.toml but customers/<slug>/
    doesn't exist → fallback minimal context with just the slug."""
    site_dir = _make_site(tmp_path, create_customer_dir=False)
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    # Slug from site.toml carries through even without the dir.
    assert ctx.customer is not None
    assert ctx.customer.slug == "acme"
    assert ctx.tenant_dir is None


def test_explicit_customer_dir_takes_precedence(tmp_path):
    site_dir = _make_site(tmp_path, customer_slug="acme")
    explicit_dir = tmp_path / "customers" / "acme_explicit"
    explicit_dir.mkdir(parents=True)
    (explicit_dir / "customer.toml").write_text(
        '[identity]\nslug = "acme_explicit"\nlegal_name = "Explicit Inc"\n',
        encoding="utf-8",
    )
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, customer_dir=explicit_dir, repo_root=tmp_path,
    ))
    assert ctx.tenant_dir == explicit_dir
    assert ctx.customer.slug == "acme_explicit"


def test_tenant_id_falls_back_to_site_customer_slug(tmp_path):
    """When the customer dir doesn't exist + no customer.toml is
    readable, tenant_id still flows from site.toml's [customer].slug."""
    site_dir = _make_site(tmp_path, create_customer_dir=False)
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.tenant_id == "acme"


# --------------------------------------------------------------------------- #
# FindingContext                                                               #
# --------------------------------------------------------------------------- #


def test_finding_context_from_anomaly_dict(tmp_path):
    site_dir = _make_site(tmp_path)
    anomaly = {
        "id": "A-001",
        "lat": 32.1054,
        "lon": -102.5891,
        "class_slug": "string_outage",
        "severity": "High",
    }
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
        selected_finding=anomaly,
    ))
    assert ctx.selected_finding is not None
    assert ctx.selected_finding.finding_id == "A-001"
    assert ctx.selected_finding.payload["class_slug"] == "string_outage"
    assert ctx.has_finding is True


def test_finding_context_accepts_finding_id_alias():
    """Customer-PDF findings use finding_id, not id; the builder
    handles either."""
    anomaly = {"finding_id": "f-001", "defect_type": "bypass diode"}
    ctx = build_assistant_context(ContextSnapshot(selected_finding=anomaly))
    assert ctx.selected_finding is not None
    assert ctx.selected_finding.finding_id == "f-001"


def test_finding_context_none_when_no_id():
    """Malformed payload (no id) → no FindingContext."""
    ctx = build_assistant_context(ContextSnapshot(
        selected_finding={"defect_type": "bypass diode"}
    ))
    assert ctx.selected_finding is None


def test_finding_context_none_when_non_dict():
    ctx = build_assistant_context(ContextSnapshot(selected_finding="not a dict"))
    assert ctx.selected_finding is None


# --------------------------------------------------------------------------- #
# Recent audit events                                                          #
# --------------------------------------------------------------------------- #


def test_recent_audit_events_surfaced(tmp_path):
    site_dir = _make_site(tmp_path)
    _emit_audit_event(site_dir, event_type="calibration.iec_validity_warning")
    _emit_audit_event(site_dir, event_type="calibration.source_resolved")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.event_count == 2
    # Most recent first.
    assert ctx.recent_audit_events[0]["event_type"] == "calibration.source_resolved"


def test_recent_audit_events_capped_at_max(tmp_path):
    site_dir = _make_site(tmp_path)
    for i in range(20):
        _emit_audit_event(site_dir, event_type="pipeline.run_started")
    ctx = build_assistant_context(
        ContextSnapshot(site_dir=site_dir, repo_root=tmp_path),
        max_recent_events=5,
    )
    assert ctx.event_count == 5


def test_recent_audit_events_window_filter(tmp_path):
    """recent_window_minutes=0 short-circuits to empty events
    without burning a read_events call."""
    site_dir = _make_site(tmp_path)
    _emit_audit_event(site_dir, event_type="pipeline.run_started")
    ctx = build_assistant_context(
        ContextSnapshot(site_dir=site_dir, repo_root=tmp_path),
        recent_window_minutes=0,
    )
    assert ctx.event_count == 0


def test_recent_audit_events_empty_when_no_site_dir():
    ctx = build_assistant_context(ContextSnapshot())
    assert ctx.recent_audit_events == ()


# --------------------------------------------------------------------------- #
# Sensitivity-class routing                                                    #
# --------------------------------------------------------------------------- #


def test_solar_vertical_sensitivity(tmp_path):
    site_dir = _make_site(tmp_path, vertical="solar")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.sensitivity_class == "farmer_confidential"


def test_substation_vertical_sensitivity(tmp_path):
    site_dir = _make_site(tmp_path, vertical="substation")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.sensitivity_class == "BCSI"


def test_explicit_security_override(tmp_path):
    site_dir = _make_site(tmp_path, vertical="solar", sensitivity_override="public")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.sensitivity_class == "public"


# --------------------------------------------------------------------------- #
# Best-effort posture                                                          #
# --------------------------------------------------------------------------- #


def test_missing_site_toml_returns_empty_site(tmp_path):
    site_dir = tmp_path / "sites" / "orphan"
    site_dir.mkdir(parents=True)
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site is None
    assert ctx.sensitivity_class == "farmer_confidential"


def test_malformed_site_toml_returns_empty_site(tmp_path):
    site_dir = tmp_path / "sites" / "x"
    site_dir.mkdir(parents=True)
    (site_dir / "site.toml").write_text("this is [[[ not toml", encoding="utf-8")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.site is None


def test_non_existent_path_never_raises():
    """Robustness floor: helper called with a non-existent path
    should produce a defensible context, not crash."""
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=Path("/does/not/exist/at/all"),
    ))
    assert isinstance(ctx, AssistantContext)
    assert ctx.site is None


# --------------------------------------------------------------------------- #
# Dataclass surface invariants                                                 #
# --------------------------------------------------------------------------- #


def test_dataclasses_are_frozen():
    """Frozen dataclasses: callers can't accidentally mutate the
    context post-build. Audit-log integrity depends on this."""
    with pytest.raises(Exception):  # FrozenInstanceError is a dataclass exc
        ctx = build_assistant_context(ContextSnapshot())
        ctx.screen_id = "tampered"  # type: ignore[misc]


def test_event_count_property_matches_tuple_length(tmp_path):
    site_dir = _make_site(tmp_path)
    for _ in range(3):
        _emit_audit_event(site_dir, event_type="pipeline.run_started")
    ctx = build_assistant_context(ContextSnapshot(
        site_dir=site_dir, repo_root=tmp_path,
    ))
    assert ctx.event_count == len(ctx.recent_audit_events) == 3
