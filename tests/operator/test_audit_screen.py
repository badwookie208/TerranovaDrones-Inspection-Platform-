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


# ---------------------------------------------------------------------------
# Auto-tail behavior
# ---------------------------------------------------------------------------


def test_autotail_off_by_default(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    assert screen.auto_tail_enabled() is False
    assert screen._watcher.files() == []


def test_autotail_on_adds_watch_for_selected_site(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    paths = screen._watcher.files()
    assert len(paths) == 1
    assert paths[0].endswith("audit_log.jsonl")


def test_autotail_off_removes_watch(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    assert screen._watcher.files() != []
    screen.set_auto_tail(False)
    assert screen._watcher.files() == []


def test_autotail_picks_up_new_event_after_refresh_trigger(
    qtbot, repo_with_audit_log
):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    initial = screen.model().rowCount()

    site = repo_with_audit_log / "sites" / "acme-1-2026-03-15"
    _emit(site, event_type="pipeline.run_completed", severity="info", domain="solar")

    # On Windows the QFileSystemWatcher signal is platform-dependent and
    # can lag; simulate the path the production code takes when the
    # timer fires (refresh_from_autotail) so the test exercises the
    # auto-tail wiring deterministically.
    screen._refresh_from_autotail()
    assert screen.model().rowCount() == initial + 1


def test_autotail_watch_moves_when_site_changes(
    qtbot, repo_with_audit_log
):
    # Add a second site with its own audit log so we can verify the watcher swaps.
    second = make_synthetic_site(
        repo_with_audit_log,
        "acme-2-2026-04-20",
        name="Acme 2",
        customer_slug="acme",
    )
    _emit(second, event_type="pipeline.run_started", severity="info", domain="solar")

    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    first_paths = list(screen._watcher.files())
    assert any("acme-1-2026-03-15" in p for p in first_paths)

    screen.select_site("acme-2-2026-04-20")
    second_paths = list(screen._watcher.files())
    assert any("acme-2-2026-04-20" in p for p in second_paths)
    assert not any("acme-1-2026-03-15" in p for p in second_paths)


def test_autotail_status_label_marker(qtbot, repo_with_audit_log):
    screen = AuditScreen(repo_root=repo_with_audit_log)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    assert "auto-tail on" in screen._status.text()
    screen.set_auto_tail(False)
    assert "auto-tail on" not in screen._status.text()
