from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tests.operator.conftest import make_synthetic_customer

from terranova_operator.screens.customer_form import CustomerFormDialog
from terranova_operator.services.customer_write import (
    customer_toml_path,
    load_payload,
)


def test_form_opens_in_create_mode(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert dialog.is_create_mode()
    assert dialog._slug.isReadOnly() is False
    assert dialog.windowTitle() == "New customer"


def test_legal_name_auto_derives_slug_in_create_mode(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._legal_name.setText("Acme Energy Holdings")
    assert dialog._slug.text() == "acme-energy-holdings"


def test_user_edit_freezes_slug_auto_derivation(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._legal_name.setText("Acme Energy")
    # Simulate the user editing the slug manually.
    dialog._slug.setText("my-acme")
    dialog._on_slug_user_edited("my-acme")
    dialog._legal_name.setText("Acme Energy Holdings, LLC")
    assert dialog._slug.text() == "my-acme"


def test_save_writes_customer_toml(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._legal_name.setText("Save Path Co")
    dialog._total_capacity_mw.setValue(150.0)
    dialog._inspection_cadence.setCurrentIndex(1)  # semi-annual

    received: list[str] = []
    dialog.customerSaved.connect(received.append)
    dialog._on_save()

    assert received == ["save-path-co"]
    payload = load_payload(tmp_path, "save-path-co")
    assert payload is not None
    assert payload.legal_name == "Save Path Co"
    assert payload.total_capacity_mw == 150.0
    assert payload.inspection_cadence == "semi-annual"


def test_save_blocks_when_legal_name_missing(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._on_save()
    assert "Legal name is required" in dialog._status_label.text()
    assert not customer_toml_path(tmp_path, "").is_file()


def test_save_blocks_when_slug_collides_in_create(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._legal_name.setText("Acme Original")
    # Slug auto-derives to "acme-original"; rewrite to collide.
    dialog._slug.setText("acme")
    dialog._on_save()
    assert "already exists" in dialog._status_label.text()


def test_edit_mode_locks_slug_and_loads_existing(qtbot, tmp_path):
    make_synthetic_customer(
        tmp_path,
        "acme",
        trade_name="Acme Energy",
        legal_name="Acme Holdings LLC",
        total_capacity_mw=200.0,
    )
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="acme")
    qtbot.addWidget(dialog)
    assert not dialog.is_create_mode()
    assert dialog._slug.isReadOnly() is True
    assert dialog._legal_name.text() == "Acme Holdings LLC"
    assert dialog._trade_name.text() == "Acme Energy"
    assert dialog._total_capacity_mw.value() == 200.0


def test_edit_saves_back_with_updates(qtbot, tmp_path):
    make_synthetic_customer(
        tmp_path, "acme", legal_name="Original Name", total_capacity_mw=100.0
    )
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="acme")
    qtbot.addWidget(dialog)
    dialog._legal_name.setText("Updated Name")
    dialog._on_save()

    payload = load_payload(tmp_path, "acme")
    assert payload is not None
    assert payload.legal_name == "Updated Name"


# ---------------------------------------------------------------------------
# Activity tab
# ---------------------------------------------------------------------------


def test_activity_tab_present_in_both_modes(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    titles = [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())]
    assert "Activity" in titles


def test_activity_tab_empty_state_in_create_mode(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert "Save first" in dialog._activity_intro.text()
    assert dialog._activity_table.rowCount() == 0


def test_activity_tab_populates_from_audit_log_in_edit_mode(
    qtbot, tmp_path
):
    from terranova_operator.services.customer_write import save_customer, CustomerPayload

    # Save twice → one create + one edit event in the audit log.
    save_customer(
        tmp_path, CustomerPayload(slug="acme", legal_name="Original Name")
    )
    save_customer(
        tmp_path,
        CustomerPayload(slug="acme", legal_name="Renamed", total_capacity_mw=42.0),
    )

    dialog = CustomerFormDialog(tmp_path, slug_to_edit="acme")
    qtbot.addWidget(dialog)
    assert dialog._activity_table.rowCount() == 2
    # Most-recent first → row 0 is the edit, row 1 is the create.
    assert dialog._activity_table.item(0, 1).text() == "customer.edited"
    assert dialog._activity_table.item(1, 1).text() == "customer.created"
    # Path label shows the audit-log file path.
    assert "audit_log.jsonl" in dialog._activity_path_label.text()
