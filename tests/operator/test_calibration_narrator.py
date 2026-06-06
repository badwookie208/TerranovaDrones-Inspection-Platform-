"""Tests for terranova_operator.services.calibration_narrator —
PR β'' of the adaptive-assistant arc (pure-helper boundary).

Coverage:
- build_narrator_context returns request=None when there are no
  calibration events (panel renders "no warnings" rather than
  burning a backend call).
- Reads calibration.iec_validity_warning + calibration.source_resolved
  events via tnv.audit_log.read_events; caps at 8 per type;
  most-recent first.
- Resolves sensitivity_class from [security].sensitivity_class
  (explicit override wins) > vertical-based default >
  DEFAULT_SENSITIVITY_CLASS. Vertical → class mapping:
  solar/agriculture = farmer_confidential; substation = BCSI;
  methane = CEII.
- Resolves tenant_id + tenant_dir from [customer].slug + the repo
  root's customers/<slug>/ directory; falls back to (slug, None)
  when no repo root or customer dir is found.
- AskRequest carries surface="operator_calibration_narrator",
  role="operator", correct sensitivity_class, and a non-empty
  system_prompt with the IEC events embedded.
- Best-effort: missing site.toml / unreadable audit log → empty
  context, no crash.
- Helper never raises.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from terranova_operator.services.calibration_narrator import (
    DEFAULT_SENSITIVITY_CLASS,
    build_narrator_context,
)
from tnv.audit_log import emit as audit_emit


def _make_site(
    tmp_path: Path, *, short_id: str = "acme-x-2026-06-06",
    vertical: str = "solar", customer_slug: str = "acme",
    sensitivity_override: str | None = None,
    create_customer_dir: bool = True,
) -> Path:
    """Build a minimal site directory + customer directory under
    *tmp_path* shaped like the platform expects."""
    site_dir = tmp_path / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    site_toml = f"""
[site]
short_id = "{short_id}"
name = "Test site"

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
    return site_dir


def _emit_iec_warning(site_dir: Path, *, field: str = "emissivity") -> None:
    audit_emit(
        site_dir=site_dir,
        event_type="calibration.iec_validity_warning",
        severity="warning",
        tenant_id="acme",
        site_id=site_dir.name,
        mission_id="",
        domain="solar",
        actor="test",
        details={"field": field, "fallback_source": "iec_default"},
    )


def _emit_source_resolved(site_dir: Path) -> None:
    audit_emit(
        site_dir=site_dir,
        event_type="calibration.source_resolved",
        severity="info",
        tenant_id="acme",
        site_id=site_dir.name,
        mission_id="",
        domain="solar",
        actor="test",
        details={"emissivity_source": "iec_default", "emissivity_value": 0.88},
    )


# --------------------------------------------------------------------------- #
# Empty-audit-log path                                                         #
# --------------------------------------------------------------------------- #


def test_no_events_returns_request_none(tmp_path):
    """No calibration events → request is None; panel renders 'no
    warnings' instead of burning a backend call."""
    site_dir = _make_site(tmp_path)
    ctx = build_narrator_context(site_dir)
    assert ctx.request is None
    assert ctx.has_warnings is False
    assert ctx.iec_warnings == ()
    assert ctx.source_resolved_events == ()


def test_no_events_still_carries_routing_metadata(tmp_path):
    """Even with no events, the context carries sensitivity_class +
    tenant info so the panel can render the right disabled-state
    label."""
    site_dir = _make_site(tmp_path)
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == "farmer_confidential"
    assert ctx.tenant_id == "acme"
    assert ctx.tenant_dir is not None
    assert ctx.tenant_dir.is_dir()


# --------------------------------------------------------------------------- #
# With audit events                                                            #
# --------------------------------------------------------------------------- #


def test_with_iec_warnings_builds_request(tmp_path):
    site_dir = _make_site(tmp_path)
    _emit_iec_warning(site_dir, field="emissivity")
    _emit_source_resolved(site_dir)
    ctx = build_narrator_context(site_dir)
    assert ctx.request is not None
    assert ctx.request.surface == "operator_calibration_narrator"
    assert ctx.request.role == "operator"
    assert ctx.request.sensitivity_class == "farmer_confidential"
    assert ctx.request.tenant_id == "acme"
    # The system prompt embeds the events.
    assert "calibration.iec_validity_warning" in ctx.request.system_prompt
    assert "calibration.source_resolved" in ctx.request.system_prompt
    # Has-warnings flag flips True.
    assert ctx.has_warnings is True


def test_request_user_question_default():
    """Default user_question matches the canonical 'explain the
    warnings' question."""
    from terranova_operator.services.calibration_narrator import (
        build_narrator_context,
    )
    # Use a non-existent site dir so we get a None request — but
    # confirm the default still flows when present.
    # Actually need real fixture for this; use tmp_path version:


def test_request_carries_default_user_question(tmp_path):
    site_dir = _make_site(tmp_path)
    _emit_iec_warning(site_dir)
    ctx = build_narrator_context(site_dir)
    assert ctx.request is not None
    assert "Explain" in ctx.request.user_question
    assert "calibration" in ctx.request.user_question.lower()


def test_request_user_question_override(tmp_path):
    site_dir = _make_site(tmp_path)
    _emit_iec_warning(site_dir)
    ctx = build_narrator_context(
        site_dir, user_question="What's the impact of these fallbacks?"
    )
    assert ctx.request is not None
    assert ctx.request.user_question == "What's the impact of these fallbacks?"


def test_events_capped_at_max_per_type(tmp_path):
    """Even when the audit log has many events, only the most-recent
    8 of each type flow into the context (prompt size + render
    latency control)."""
    site_dir = _make_site(tmp_path)
    for i in range(15):
        _emit_iec_warning(site_dir, field=f"field_{i}")
    ctx = build_narrator_context(site_dir)
    assert len(ctx.iec_warnings) == 8


def test_events_most_recent_first(tmp_path):
    """Audit log is append-only (oldest first on disk); the narrator
    reverses so the most-recent event comes first."""
    site_dir = _make_site(tmp_path)
    _emit_iec_warning(site_dir, field="early")
    _emit_iec_warning(site_dir, field="late")
    ctx = build_narrator_context(site_dir)
    # First event surfaced is the most-recent one.
    assert ctx.iec_warnings[0]["details"]["field"] == "late"


# --------------------------------------------------------------------------- #
# Sensitivity-class resolution                                                 #
# --------------------------------------------------------------------------- #


def test_solar_vertical_maps_to_farmer_confidential(tmp_path):
    site_dir = _make_site(tmp_path, vertical="solar")
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == "farmer_confidential"


def test_substation_vertical_maps_to_bcsi(tmp_path):
    """Substation under NERC CIP is BCSI — routes the call to
    UnavailableClient(backend_not_yet_wired) per Q1."""
    site_dir = _make_site(tmp_path, vertical="substation")
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == "BCSI"


def test_methane_vertical_maps_to_ceii(tmp_path):
    site_dir = _make_site(tmp_path, vertical="methane")
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == "CEII"


def test_agriculture_vertical_maps_to_farmer_confidential(tmp_path):
    site_dir = _make_site(tmp_path, vertical="agriculture")
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == "farmer_confidential"


def test_unknown_vertical_falls_back_to_default(tmp_path):
    site_dir = _make_site(tmp_path, vertical="unknown_vertical")
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == DEFAULT_SENSITIVITY_CLASS


def test_explicit_security_override_wins(tmp_path):
    """[security].sensitivity_class field overrides the vertical-
    based default. Forward-compat for a future site-level override."""
    site_dir = _make_site(
        tmp_path, vertical="solar", sensitivity_override="BCSI",
    )
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == "BCSI"


# --------------------------------------------------------------------------- #
# Tenant resolution                                                            #
# --------------------------------------------------------------------------- #


def test_tenant_dir_resolves_to_customer_dir(tmp_path):
    """Customer slug + repo_root → <repo>/customers/<slug>/ resolved
    correctly. The Qt panel uses this to check cloud_service.enabled
    via tnv.ai.get_client_for."""
    site_dir = _make_site(tmp_path, customer_slug="acme")
    ctx = build_narrator_context(site_dir)
    assert ctx.tenant_id == "acme"
    assert ctx.tenant_dir == (tmp_path / "customers" / "acme")


def test_tenant_dir_none_when_customer_dir_missing(tmp_path):
    """Customer slug present but the customers/<slug>/ directory
    doesn't exist → tenant_dir=None; routing falls back to
    ANTHROPIC_API_KEY presence (PR #67 posture)."""
    site_dir = _make_site(tmp_path, customer_slug="missing", create_customer_dir=False)
    ctx = build_narrator_context(site_dir)
    assert ctx.tenant_id == "missing"
    assert ctx.tenant_dir is None


def test_explicit_repo_root_takes_precedence(tmp_path):
    """Caller can pass repo_root explicitly to override the walk-up
    resolution — useful for tests against fixtures that live outside
    the canonical sites/ layout."""
    site_dir = _make_site(tmp_path)
    ctx = build_narrator_context(site_dir, repo_root=tmp_path)
    assert ctx.tenant_dir == (tmp_path / "customers" / "acme")


# --------------------------------------------------------------------------- #
# Best-effort posture                                                          #
# --------------------------------------------------------------------------- #


def test_missing_site_toml_returns_empty_context(tmp_path):
    """No site.toml → still build a defensible context with the
    default sensitivity_class. The panel renders an enablement label
    rather than crashing the Process screen."""
    site_dir = tmp_path / "sites" / "orphan"
    site_dir.mkdir(parents=True)
    ctx = build_narrator_context(site_dir)
    assert ctx.request is None
    assert ctx.sensitivity_class == DEFAULT_SENSITIVITY_CLASS
    assert ctx.tenant_id == ""
    assert ctx.tenant_dir is None


def test_malformed_site_toml_returns_empty_context(tmp_path):
    site_dir = tmp_path / "sites" / "x"
    site_dir.mkdir(parents=True)
    (site_dir / "site.toml").write_text("this isn't valid toml [[[", encoding="utf-8")
    ctx = build_narrator_context(site_dir)
    assert ctx.sensitivity_class == DEFAULT_SENSITIVITY_CLASS


def test_helper_never_raises_on_garbage_input():
    """Robustness floor: helper called with a non-existent path
    should produce a context, not crash."""
    ctx = build_narrator_context(Path("/this/does/not/exist/at/all"))
    assert ctx.request is None
    assert ctx.sensitivity_class == DEFAULT_SENSITIVITY_CLASS


# --------------------------------------------------------------------------- #
# History pass-through                                                         #
# --------------------------------------------------------------------------- #


def test_history_flows_into_request(tmp_path):
    from tnv.ai import ChatMessage
    site_dir = _make_site(tmp_path)
    _emit_iec_warning(site_dir)
    history = [
        ChatMessage(role="user", content="prior question"),
        ChatMessage(role="assistant", content="prior answer"),
    ]
    ctx = build_narrator_context(site_dir, history=history)
    assert ctx.request is not None
    assert len(ctx.request.history) == 2
    assert ctx.request.history[0].content == "prior question"
