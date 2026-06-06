"""Qt smoke tests for the AI assistant panel — PR β'' of the
adaptive-assistant arc.

Skips when PySide6 / pytestqt isn't installed (matches the pattern
the existing operator panel tests use). Coverage:
- Panel can be instantiated without a site bound.
- set_site rebuilds context + refreshes button enablement.
- Explain button enables only when calibration events exist.
- Explain click on a no-events site renders "no warnings" without
  burning a backend call.
- Explain click against a routed-to-unavailable backend (BCSI →
  UnavailableClient) renders the unavailable state + the
  diagnostic block.
- Audit events #32 + #33 fire on every explain click.
- Toggle button shows/hides the card.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.ai_assistant_panel import AIAssistantPanel
from tnv.audit_log import emit as audit_emit


def _read_audit_events(site_dir: Path) -> list[dict]:
    path = site_dir / "analysis" / "audit_log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _seed_site(
    tmp_path: Path, *, short_id: str = "acme-x-2026-06-06",
    vertical: str = "solar", customer_slug: str = "acme",
) -> Path:
    site_dir = tmp_path / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "site.toml").write_text(
        f'[site]\nshort_id = "{short_id}"\nname = "Test"\n'
        f'[identity]\nvertical = "{vertical}"\n'
        f'[customer]\nslug = "{customer_slug}"\n'
        f'[flight]\ndate = "2026-06-06"\n',
        encoding="utf-8",
    )
    (tmp_path / "customers" / customer_slug).mkdir(parents=True, exist_ok=True)
    return site_dir


def _seed_iec_warning(site_dir: Path) -> None:
    audit_emit(
        site_dir=site_dir, event_type="calibration.iec_validity_warning",
        severity="warning", tenant_id="acme", site_id=site_dir.name,
        mission_id="", domain="solar", actor="test",
        details={"field": "emissivity", "fallback_source": "iec_default"},
    )


# --------------------------------------------------------------------------- #
# Construction + initial state                                                 #
# --------------------------------------------------------------------------- #


def test_panel_instantiates_without_site(qtbot):
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    assert panel.is_collapsed() is True
    assert panel._explain_btn.isEnabled() is False
    assert panel.last_response() is None


def test_panel_toggle_shows_card(qtbot):
    """Toggle button flips the card's explicit hidden flag + the
    collapsed state. Use isHidden() rather than isVisible() because
    the test runs headless (parent never shown), so isVisible() is
    always False regardless of the explicit setVisible flag."""
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    assert panel.is_collapsed() is True
    assert panel._card.isHidden() is True
    panel._toggle_btn.click()
    assert panel.is_collapsed() is False
    assert panel._card.isHidden() is False
    panel._toggle_btn.click()
    assert panel.is_collapsed() is True
    assert panel._card.isHidden() is True


# --------------------------------------------------------------------------- #
# set_site                                                                     #
# --------------------------------------------------------------------------- #


def test_set_site_with_no_events_disables_explain_button(qtbot, tmp_path):
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path)
    panel.set_site(site_dir, repo_root=tmp_path)
    assert panel._explain_btn.isEnabled() is False


def test_set_site_with_events_enables_explain_button(qtbot, tmp_path):
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path)
    _seed_iec_warning(site_dir)
    panel.set_site(site_dir, repo_root=tmp_path)
    assert panel._explain_btn.isEnabled() is True


def test_set_site_none_resets_state(qtbot, tmp_path):
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path)
    _seed_iec_warning(site_dir)
    panel.set_site(site_dir, repo_root=tmp_path)
    assert panel._explain_btn.isEnabled() is True
    panel.set_site(None)
    assert panel._explain_btn.isEnabled() is False


# --------------------------------------------------------------------------- #
# Explain click                                                                #
# --------------------------------------------------------------------------- #


def test_explain_click_with_no_events_does_not_emit_audit(qtbot, tmp_path):
    """No calibration events → no backend call + no audit emit
    (request is None at the context level so the panel short-circuits
    before get_client_for)."""
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path)
    panel.set_site(site_dir, repo_root=tmp_path)
    panel.explain_calibration_warnings()
    events = [e for e in _read_audit_events(site_dir) if
              e["event_type"].startswith("ai_assistance.")]
    assert events == []
    assert panel.last_response() is None


def test_explain_click_bcsi_routes_to_unavailable(qtbot, tmp_path):
    """Substation site (vertical=substation → BCSI) routes to
    UnavailableClient(backend_not_yet_wired) per Q1. Panel renders
    the unavailable state + the diagnostic block; audit events
    #32 + #33 still fire."""
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path, vertical="substation")
    _seed_iec_warning(site_dir)
    panel.set_site(site_dir, repo_root=tmp_path)
    panel.explain_calibration_warnings()
    response = panel.last_response()
    assert response is not None
    assert response.unavailable is True
    assert response.reason == "backend_not_yet_wired"
    # Diagnostic block is populated.
    assert "Diagnostic" in panel._diagnostic_label.text()
    # Audit events fired.
    events = _read_audit_events(site_dir)
    query_events = [e for e in events if e["event_type"] == "ai_assistance.query"]
    response_events = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(query_events) == 1
    assert len(response_events) == 1
    assert query_events[0]["details"]["surface"] == "operator_calibration_narrator"
    assert query_events[0]["details"]["role"] == "operator"
    assert query_events[0]["details"]["sensitivity_class"] == "BCSI"
    assert response_events[0]["details"]["unavailable_reason"] == "backend_not_yet_wired"


def test_explain_click_solar_no_api_key_routes_to_unavailable(
    qtbot, tmp_path, monkeypatch,
):
    """Solar site (farmer_confidential) + tenant_dir present but no
    cloud_service.enabled → UnavailableClient(tenant_not_opted_in)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path)
    _seed_iec_warning(site_dir)
    panel.set_site(site_dir, repo_root=tmp_path)
    panel.explain_calibration_warnings()
    response = panel.last_response()
    assert response is not None
    assert response.unavailable is True
    assert response.reason == "tenant_not_opted_in"


def test_explain_emits_finished_signal(qtbot, tmp_path):
    panel = AIAssistantPanel()
    qtbot.addWidget(panel)
    site_dir = _seed_site(tmp_path, vertical="substation")
    _seed_iec_warning(site_dir)
    panel.set_site(site_dir, repo_root=tmp_path)
    with qtbot.waitSignal(panel.explainFinished, timeout=2000) as blocker:
        panel.explain_calibration_warnings()
    response = blocker.args[0]
    assert response is not None
    assert response.unavailable is True
