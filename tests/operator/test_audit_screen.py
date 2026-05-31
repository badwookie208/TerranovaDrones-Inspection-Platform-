from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tnv.audit_log import emit

from tests.operator.conftest import (
    make_synthetic_customer,
    make_synthetic_site,
)

from terranova_operator.screens.audit import AuditScreen


def _emit(site_dir, *, event_type, severity, domain):
    emit(
        site_dir,
        event_type=event_type,
        severity=severity,
        tenant_id="t1",
        site_id=site_dir.name,
        mission_id="m1",
        domain=domain,
        actor="test",
        details={"k": "v"},
    )


@pytest.fixture
def repo_with_audit_log(tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-1-2026-03-15", name="Acme 1", customer_slug="acme",
    )
    _emit(site, event_type="pipeline.run_started", severity="info", domain="solar")
    _emit(site, event_type="pipeline.run_completed", severity="info", domain="solar")
    _emit(site, event_type="pipeline.run_failed", severity="error", domain="solar")
    return tmp_path


def test_screen_loads_sites_into_picker(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    # (no site selected) entry + 1 site
    assert screen._site_picker.count() == 2


def test_no_site_selected_shows_empty_table(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 0


def test_selecting_site_loads_events(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    assert screen.model().rowCount() == 3


def test_event_type_filter_narrows_results(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    for i in range(screen._event_filter.count()):
        if screen._event_filter.itemData(i) == "pipeline.run_failed":
            screen._event_filter.setCurrentIndex(i)
            break
    assert screen.model().rowCount() == 1


def test_severity_min_filter_narrows_results(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    for i in range(screen._severity_filter.count()):
        if screen._severity_filter.itemData(i) == "warning":
            screen._severity_filter.setCurrentIndex(i)
            break
    # Only the error event should remain.
    assert screen.model().rowCount() == 1


def test_refresh_button_rereads_log(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    initial = screen.model().rowCount()
    site = repo_with_audit_log / "sites" / "acme-1-2026-03-15"
    _emit(site, event_type="pipeline.run_started", severity="info", domain="solar")
    screen._refresh_btn.click()
    assert screen.model().rowCount() == initial + 1


def test_filter_combos_populated_from_validators(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    # Includes the (any) entry plus every known event type.
    from terranova_operator.services.audit import (
        KNOWN_EVENT_TYPES,
        VALID_DOMAINS,
    )
    assert screen._event_filter.count() == 1 + len(KNOWN_EVENT_TYPES)
    assert screen._domain_filter.count() == 1 + len(VALID_DOMAINS)
