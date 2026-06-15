from __future__ import annotations

import csv

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tnv.audit_log import emit, read_platform_events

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


# ---------------------------------------------------------------------------
# Dashboard parity — PR α (2026-06-14)
#
# Saved-queries dropdown, cross-tenant toggle + operator gate, nested
# --details.<path> filter rows, CSV export, auto-tail suspension. The
# fixture below adds a [detect] block to the synthetic site so the
# dashboard walker can resolve the tenant_id.
# ---------------------------------------------------------------------------


def _attach_tenant(site_dir, tenant_id: str) -> None:
    """Append a ``[detect]`` block to a synthetic site's site.toml so
    :func:`tnv.audit_dashboard.walker.walk_sites` resolves a tenant
    instead of the ``__unknown__`` sentinel."""
    site_toml = site_dir / "site.toml"
    contents = site_toml.read_text(encoding="utf-8")
    site_toml.write_text(
        contents + f'\n[detect]\ntenant_id = "{tenant_id}"\n',
        encoding="utf-8",
    )


@pytest.fixture
def dashboard_repo(tmp_path):
    """Two tenants, three sites, audit logs already populated."""
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_customer(tmp_path, "permian")

    acme = make_synthetic_site(
        tmp_path, "acme-1-2026-03-15", name="Acme 1", customer_slug="acme",
    )
    _attach_tenant(acme, "acme")
    _emit(acme, event_type="pipeline.run_started", severity="info", domain="solar")
    _emit(acme, event_type="pipeline.run_completed", severity="info", domain="solar")

    permian1 = make_synthetic_site(
        tmp_path, "permian-1-2026-04-20", name="Permian 1",
        customer_slug="permian",
    )
    _attach_tenant(permian1, "permian")
    _emit(permian1, event_type="pipeline.run_failed", severity="error", domain="solar")

    permian2 = make_synthetic_site(
        tmp_path, "permian-2-2026-05-01", name="Permian 2",
        customer_slug="permian",
    )
    _attach_tenant(permian2, "permian")
    _emit(permian2, event_type="pipeline.run_started", severity="info", domain="solar")

    return tmp_path


def _write_saved_queries(repo_root, body: str) -> None:
    config = repo_root / "config"
    config.mkdir(exist_ok=True)
    (config / "audit_queries.toml").write_text(body, encoding="utf-8")


# ----- saved-query dropdown ------------------------------------------------


def test_saved_query_dropdown_has_adhoc_default(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # First item is always the ad-hoc sentinel.
    assert screen._saved_query_combo.itemData(0) == ""
    assert "ad-hoc" in screen._saved_query_combo.itemText(0)


def test_saved_query_dropdown_loads_platform_catalog(qtbot, dashboard_repo):
    _write_saved_queries(
        dashboard_repo,
        """
        [queries.iec-validity-sweep]
        description = "calibration warnings across the fleet"
        event_type = "calibration.iec_validity_warning"
        domain = "solar"
        severity_min = "warning"
        """,
    )
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # ad-hoc + 1 saved query
    assert screen._saved_query_combo.count() == 2
    found_names = {
        screen._saved_query_combo.itemData(i)
        for i in range(screen._saved_query_combo.count())
    }
    assert "iec-validity-sweep" in found_names


def test_saved_query_dropdown_repopulates_on_refresh(qtbot, dashboard_repo):
    """Q1 (2026-06-14): the dropdown refreshes from disk on every
    refresh so a TOML edit between sessions is immediately visible.
    Empty-catalog hint added 2026-06-15: on cold boot with no saved
    queries on disk, the dropdown shows ad-hoc + a disabled
    placeholder pointing operators at the config file."""
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # ad-hoc + empty-catalog placeholder (2 entries).
    assert screen._saved_query_combo.count() == 2

    _write_saved_queries(
        dashboard_repo,
        """
        [queries.recent-warnings]
        description = "warnings in the last week"
        severity_min = "warning"
        """,
    )
    screen._refresh_btn.click()
    # After loading a real query, the placeholder is gone (catalog
    # non-empty); ad-hoc + the one saved query.
    assert screen._saved_query_combo.count() == 2
    found_names = {
        screen._saved_query_combo.itemData(i)
        for i in range(screen._saved_query_combo.count())
    }
    assert "recent-warnings" in found_names


def test_selecting_saved_query_populates_filter_combos(qtbot, dashboard_repo):
    _write_saved_queries(
        dashboard_repo,
        """
        [queries.solar-errors]
        description = "all solar errors"
        domain = "solar"
        severity_min = "error"
        """,
    )
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # Find the saved-query entry by data and select it.
    for i in range(screen._saved_query_combo.count()):
        if screen._saved_query_combo.itemData(i) == "solar-errors":
            screen._saved_query_combo.setCurrentIndex(i)
            break
    assert screen._domain_filter.currentData() == "solar"
    assert screen._severity_filter.currentData() == "error"
    assert screen._active_saved_query is not None
    assert screen._active_saved_query.name == "solar-errors"


# ----- cross-tenant toggle + operator gate ---------------------------------


def test_cross_tenant_off_by_default(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    assert screen._cross_tenant_check.isChecked() is False
    assert screen._operator_edit.isEnabled() is False


def test_cross_tenant_on_enables_operator_field_and_disables_site_picker(
    qtbot, dashboard_repo,
):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._cross_tenant_check.setChecked(True)
    assert screen._operator_edit.isEnabled() is True
    assert screen._site_picker.isEnabled() is False
    assert screen._autotail_check.isEnabled() is False


def test_cross_tenant_disables_refresh_button_until_operator_filled(
    qtbot, dashboard_repo,
):
    """Q2 (2026-06-14): mirror CLI's --operator gate so the
    meta-audit can attribute every cross-tenant query."""
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._cross_tenant_check.setChecked(True)
    assert screen._refresh_btn.isEnabled() is False
    screen._operator_edit.setText("alice")
    assert screen._refresh_btn.isEnabled() is True


def test_cross_tenant_query_walks_every_site(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._cross_tenant_check.setChecked(True)
    screen._operator_edit.setText("alice")
    screen.refresh()
    # 2 acme events + 2 permian events = 4 total
    assert screen.model().rowCount() == 4


def test_cross_tenant_query_emits_meta_audit_with_gui_actor(
    qtbot, dashboard_repo,
):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._cross_tenant_check.setChecked(True)
    screen._operator_edit.setText("alice")
    screen.refresh()

    meta_events = read_platform_events(
        dashboard_repo, event_type="audit_dashboard.query_run",
    )
    # at least one cross-tenant emit from the explicit refresh above
    relevant = [
        m for m in meta_events
        if m["details"].get("cross_tenant") is True
        and m["details"].get("operator") == "alice"
    ]
    assert relevant, "expected at least one cross-tenant meta-audit emit"
    assert relevant[-1]["actor"] == "terranova_operator.audit_dashboard"
    assert relevant[-1]["details"]["output_format"] == "gui"


# ----- nested --details.<path> filter rows ---------------------------------


def test_details_filter_starts_empty(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    assert screen._details_filter_rows == []


def test_add_details_filter_button_appends_row(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._add_details_filter_btn.click()
    screen._add_details_filter_btn.click()
    assert len(screen._details_filter_rows) == 2


def test_remove_details_filter_button_removes_row(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._add_details_filter_btn.click()
    screen._add_details_filter_btn.click()
    _path, _value, remove_btn = screen._details_filter_rows[0]
    remove_btn.click()
    assert len(screen._details_filter_rows) == 1


def test_details_filter_collects_values(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._add_details_filter_btn.click()
    path_edit, value_edit, _ = screen._details_filter_rows[0]
    path_edit.setText("k")
    value_edit.setText("v")
    assert screen._collect_details_filters() == {"k": "v"}


def test_details_filter_skips_blank_paths(qtbot, dashboard_repo):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._add_details_filter_btn.click()
    screen._add_details_filter_btn.click()
    p1, v1, _ = screen._details_filter_rows[0]
    p2, v2, _ = screen._details_filter_rows[1]
    p1.setText("real")
    v1.setText("value")
    # second row left blank — gets skipped
    assert screen._collect_details_filters() == {"real": "value"}


def test_details_filter_narrows_cross_tenant_query(qtbot, dashboard_repo):
    """The synthetic emit sets ``details={'k': 'v'}`` on every event;
    a details filter of ``k=v`` should match all 4, and a non-matching
    filter should drop them all."""
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen._cross_tenant_check.setChecked(True)
    screen._operator_edit.setText("alice")

    # First: no details filter → 4 events.
    screen.refresh()
    assert screen.model().rowCount() == 4

    # Add a filter that matches nothing.
    screen._add_details_filter_btn.click()
    p, v, _ = screen._details_filter_rows[0]
    p.setText("k")
    v.setText("no-match")
    screen.refresh()
    assert screen.model().rowCount() == 0


def test_editing_details_clears_active_saved_query(qtbot, dashboard_repo):
    """A saved-query attribution claims the meta-audit's ``query_name``
    field; once the operator mutates a details row, the query is no
    longer the canonical saved version and the attribution should
    drop back to ad-hoc."""
    _write_saved_queries(
        dashboard_repo,
        """
        [queries.x]
        domain = "solar"
        """,
    )
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    for i in range(screen._saved_query_combo.count()):
        if screen._saved_query_combo.itemData(i) == "x":
            screen._saved_query_combo.setCurrentIndex(i)
            break
    assert screen._active_saved_query is not None

    screen._add_details_filter_btn.click()
    p, v, _ = screen._details_filter_rows[0]
    p.setText("k")
    v.setText("v")
    # _on_details_filter_changed fires on editingFinished; trigger it.
    screen._on_details_filter_changed()
    assert screen._active_saved_query is None
    assert screen._saved_query_combo.currentData() == ""


# ----- CSV export ----------------------------------------------------------


def test_export_csv_round_trip(qtbot, dashboard_repo, tmp_path):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    out = tmp_path / "audit_export.csv"
    written = screen.export_csv_to(out)
    assert written == 2
    with open(out, encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 3  # header + 2 events
    assert "event_type" in rows[0]


def test_export_csv_no_events_writes_header_only(qtbot, dashboard_repo, tmp_path):
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # No site selected → model is empty.
    out = tmp_path / "empty.csv"
    written = screen.export_csv_to(out)
    assert written == 0
    with open(out, encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 1  # header only


# ----- auto-tail interaction with dashboard mode ---------------------------


def test_cross_tenant_clears_watcher(qtbot, dashboard_repo):
    """Cross-tenant spans many files — no single path for the watcher
    to track. Enabling cross-tenant clears the watcher regardless of
    the auto-tail checkbox state."""
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    assert screen._watcher.files() != []

    screen._cross_tenant_check.setChecked(True)
    screen._operator_edit.setText("alice")
    screen.refresh()
    assert screen._watcher.files() == []


def test_cross_tenant_toggles_off_auto_tail_checkbox(qtbot, dashboard_repo):
    """When cross-tenant is enabled, auto-tail should automatically
    flip off so the operator doesn't see a checked-but-no-op marker."""
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    screen.select_site("acme-1-2026-03-15")
    screen.set_auto_tail(True)
    assert screen.auto_tail_enabled() is True

    screen._cross_tenant_check.setChecked(True)
    assert screen.auto_tail_enabled() is False


# ---------------------------------------------------------------------------
# Mode-grouping — newcomer-GUI polish 2026-06-14
#
# The audit screen carries two modes that share the same canvas:
# single-site tail vs cross-tenant dashboard. Pre-polish, all
# controls sat in one row with no visual separation. The polish
# wraps each mode's controls in a `QGroupBox` so the mode boundary
# is visible. Tests below pin the group-box layout so a future
# refactor can't silently flatten the two modes back into one row.
# ---------------------------------------------------------------------------


def test_audit_screen_has_single_site_groupbox(qtbot, dashboard_repo):
    from PySide6.QtWidgets import QGroupBox
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    boxes = screen.findChildren(QGroupBox)
    titles = [b.title() for b in boxes]
    assert "Single-site tail" in titles


def test_audit_screen_has_cross_tenant_dashboard_groupbox(qtbot, dashboard_repo):
    from PySide6.QtWidgets import QGroupBox
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    boxes = screen.findChildren(QGroupBox)
    titles = [b.title() for b in boxes]
    assert "Cross-tenant dashboard" in titles


def test_audit_screen_groupbox_controls_are_grouped_by_mode(
    qtbot, dashboard_repo,
):
    """Drift-guard: the site picker + auto-tail + refresh controls
    must live inside the Single-site groupbox; the saved-query
    combo + cross-tenant + operator + export button must live inside
    the Cross-tenant dashboard groupbox. A future refactor that
    re-parents either set silently violates the mode boundary."""
    from PySide6.QtWidgets import QGroupBox
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)

    single_site = next(
        b for b in screen.findChildren(QGroupBox)
        if b.title() == "Single-site tail"
    )
    dashboard = next(
        b for b in screen.findChildren(QGroupBox)
        if b.title() == "Cross-tenant dashboard"
    )

    # Walk up the parent chain to find the enclosing groupbox.
    def _groupbox_parent(widget):
        cursor = widget.parent()
        while cursor is not None:
            if isinstance(cursor, QGroupBox):
                return cursor
            cursor = cursor.parent()
        return None

    assert _groupbox_parent(screen._site_picker) is single_site
    assert _groupbox_parent(screen._autotail_check) is single_site
    assert _groupbox_parent(screen._refresh_btn) is single_site
    assert _groupbox_parent(screen._saved_query_combo) is dashboard
    assert _groupbox_parent(screen._cross_tenant_check) is dashboard
    assert _groupbox_parent(screen._operator_edit) is dashboard
    assert _groupbox_parent(screen._export_btn) is dashboard


# ---------------------------------------------------------------------------
# Tier 3 GUI probe residuals — added 2026-06-15
# ---------------------------------------------------------------------------


def test_cross_tenant_status_text_updates_on_operator_field(
    qtbot, dashboard_repo,
):
    """Tier 3 probe finding 2026-06-15: pre-polish, the status text
    was set once when cross-tenant flipped on ("enter an operator
    name") and never updated when the operator typed their name. The
    Refresh button enabled but the status still said "enter an
    operator name" — contradicting the button's enabled state.

    Now the status updates in lock-step with the operator field:
    empty → "enter an operator name"; non-empty → "ready (operator:
    <name>). Click Refresh to run the query."
    """
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)

    screen._cross_tenant_check.setChecked(True)
    # Empty operator: status tells the operator what's missing.
    assert "enter an operator name" in screen._status.text()
    assert screen._refresh_btn.isEnabled() is False

    screen._operator_edit.setText("alice")
    # Non-empty operator: button enables AND status reflects readiness.
    assert screen._refresh_btn.isEnabled() is True
    status = screen._status.text()
    assert "enter an operator name" not in status, (
        f"stale status text still says 'enter an operator name': {status!r}"
    )
    assert "alice" in status
    assert "Click Refresh" in status


def test_saved_query_dropdown_empty_catalog_placeholder(qtbot, dashboard_repo):
    """Tier 3 probe finding 2026-06-15: pre-polish, on a fresh checkout
    with no `config/audit_queries.toml`, the saved-query dropdown
    rendered only "(ad-hoc)" — a newcomer couldn't tell saved queries
    were even a feature. Now a disabled placeholder row points at the
    config file."""
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # ad-hoc + placeholder.
    assert screen._saved_query_combo.count() == 2
    placeholder_text = screen._saved_query_combo.itemText(1)
    assert "config/audit_queries.toml" in placeholder_text
    assert "no saved queries" in placeholder_text


def test_saved_query_placeholder_disappears_when_catalog_populated(
    qtbot, dashboard_repo,
):
    """When the operator adds a saved query to the config file, the
    placeholder hint goes away — replaced by the real catalog
    entries."""
    _write_saved_queries(
        dashboard_repo,
        """
        [queries.q1]
        domain = "solar"
        """,
    )
    screen = AuditScreen(repo_root=dashboard_repo)
    qtbot.addWidget(screen)
    # ad-hoc + one real query, no placeholder.
    assert screen._saved_query_combo.count() == 2
    item_texts = {
        screen._saved_query_combo.itemText(i)
        for i in range(screen._saved_query_combo.count())
    }
    assert not any("no saved queries" in t for t in item_texts)
