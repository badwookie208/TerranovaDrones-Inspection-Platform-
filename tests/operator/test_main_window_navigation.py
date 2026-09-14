from __future__ import annotations

"""End-to-end navigation tests for :class:`MainWindow`.

These tests exercise the three-hop signal chain that connects the
Customers tab → Sites tab → New Inspection tab:

  CustomersScreen.customerSelected
    -> MainWindow._goto_sites_for
       -> SitesScreen.select_customer + nav setCurrentRow

  SitesScreen.newInspectionRequested
    -> MainWindow._goto_wizard
       -> InspectionIntakeScreen.set_initial_customer
          -> CustomerSitePanel.set_customer_slug

Individual hops are covered by the per-screen suites
(test_customers_screen.py, test_sites_screen.py,
test_inspection_intake_screen.py). This module is the integration
test that ensures **a refactor at any link in the chain trips a
guard at MainWindow construction time** rather than silently
breaking the operator's primary navigation gesture.

The window is constructed against the real repo (no synthetic
fixture) so the tests also serve as a smoke check that the on-disk
customer / site state continues to drive the GUI correctly.
"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.app import build_app, build_main_window


REPO_ROOT = Path(__file__).resolve().parents[2]


def _build_window(qtbot):
    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)
    return window


def test_window_builds_with_intake_at_wizard_slot(qtbot):
    """Smoke: the operator GUI builds against the real repo without
    blowing up on customer / site discovery."""
    window = _build_window(qtbot)
    intake = window.wizard_screen
    # 7: Customer & Site, Operator, Flight data, DJI Terra exports,
    # Acquisition conditions, Field tablet, Review & Submit.
    assert len(intake._intake_panels) == 7
    assert len(intake.pipeline_panels()) == 5  # Run inspection + Process/Punchlist/Review queue/Deliver


def test_customers_double_click_navigates_to_sites_with_customer_selected(
    qtbot,
):
    window = _build_window(qtbot)

    # Pick the first customer the on-disk customers/ tree returns.
    customer_model = window.customers_screen.model()
    if customer_model.rowCount() == 0:
        pytest.skip("no real customers on disk to drive the integration test")
    chosen_slug = customer_model.data(customer_model.index(0, 1))  # COLUMN_SLUG

    window.customers_screen.customerSelected.emit(chosen_slug)

    # MainWindow._stack_index_by_id maps "sites" to row 1.
    assert window._nav.currentRow() == window._stack_index_by_id["sites"]
    assert window.sites_screen.selected_customer_slug() == chosen_slug


def test_sites_new_inspection_jumps_to_intake_with_customer_prefilled(
    qtbot,
):
    window = _build_window(qtbot)

    customer_model = window.customers_screen.model()
    if customer_model.rowCount() == 0:
        pytest.skip("no real customers on disk to drive the integration test")
    chosen_slug = customer_model.data(customer_model.index(0, 1))

    window.sites_screen.newInspectionRequested.emit(chosen_slug)

    intake = window.wizard_screen
    cs_panel = intake._intake_panels[0]
    assert window._nav.currentRow() == window._stack_index_by_id["wizard"]
    assert intake.current_section_index() == 0  # Customer & Site
    assert cs_panel._customer_picker.currentData() == chosen_slug


def test_new_inspection_preserves_other_intake_panel_state(qtbot):
    window = _build_window(qtbot)

    customer_model = window.customers_screen.model()
    if customer_model.rowCount() == 0:
        pytest.skip("no real customers on disk to drive the integration test")
    chosen_slug = customer_model.data(customer_model.index(0, 1))

    intake = window.wizard_screen
    operator_panel = intake._intake_panels[1]
    operator_panel._pilot_edit.setText("Martinez, J.")
    operator_panel._flight_date_edit.setText("2026-06-01")

    window.sites_screen.newInspectionRequested.emit(chosen_slug)

    # The narrow prefill must not have stomped on the operator panel.
    assert operator_panel._pilot_edit.text() == "Martinez, J."
    assert operator_panel._flight_date_edit.text() == "2026-06-01"


def test_full_chain_customers_to_sites_to_intake(qtbot):
    """The three-hop chain exercised together — closest to what the
    operator actually does (double-click in Customers → Sites tab →
    click New inspection… → Intake)."""
    window = _build_window(qtbot)

    customer_model = window.customers_screen.model()
    if customer_model.rowCount() == 0:
        pytest.skip("no real customers on disk to drive the integration test")
    chosen_slug = customer_model.data(customer_model.index(0, 1))

    # 1. Customers double-click → Sites tab.
    window.customers_screen.customerSelected.emit(chosen_slug)
    assert window._nav.currentRow() == window._stack_index_by_id["sites"]

    # 2. Sites "New inspection…" → New Inspection tab with prefill.
    window.sites_screen.newInspectionRequested.emit(chosen_slug)
    intake = window.wizard_screen
    cs_panel = intake._intake_panels[0]
    assert window._nav.currentRow() == window._stack_index_by_id["wizard"]
    assert intake.current_section_index() == 0
    assert cs_panel._customer_picker.currentData() == chosen_slug
