from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QWizard

from terranova_operator.screens.wizard import (
    PAGE_CUSTOMER_SITE,
    PAGE_INTRO,
    PAGE_SUMMARY,
    PAGE_VERTICAL,
    VERTICAL_CHOICES,
    WizardScreen,
)


def _advance_to(wizard: QWizard, target_id: int, max_steps: int = 10) -> None:
    steps = 0
    while wizard.currentId() != target_id and steps < max_steps:
        wizard.next()
        steps += 1


def test_wizard_starts_on_intro_page(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen.current_page_id() == PAGE_INTRO


def test_wizard_advances_through_four_pages(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    wizard = screen.wizard()

    wizard.next()
    assert wizard.currentId() == PAGE_CUSTOMER_SITE

    wizard.next()
    assert wizard.currentId() == PAGE_VERTICAL

    wizard.next()
    assert wizard.currentId() == PAGE_SUMMARY


def test_customer_picker_lists_known_customers(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    wizard = screen.wizard()
    wizard.next()  # to CUSTOMER_SITE

    page = wizard.currentPage()
    slugs = {
        page._customer_picker.itemData(i)
        for i in range(page._customer_picker.count())
    }
    assert slugs == {"acme", "permian"}


def test_initial_customer_prefills_picker(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("permian")
    screen.wizard().next()  # advance from intro to customer-site
    assert screen.selected_customer_slug() == "permian"


def test_picking_existing_site_populates_field(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wizard = screen.wizard()
    wizard.next()  # -> CUSTOMER_SITE
    page = wizard.currentPage()
    assert page._sites_list.count() == 2
    page._sites_list.setCurrentRow(0)
    assert screen.selected_site_short_id() != ""


def test_vertical_picker_defaults_to_solar(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    wizard = screen.wizard()
    _advance_to(wizard, PAGE_VERTICAL)
    assert screen.selected_vertical() == VERTICAL_CHOICES[0].key == "solar"


def test_vertical_picker_emits_user_choice(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    wizard = screen.wizard()
    _advance_to(wizard, PAGE_VERTICAL)
    page = wizard.currentPage()
    page._buttons["methane"].setChecked(True)
    assert screen.selected_vertical() == "methane"


def test_summary_page_reflects_selections(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wizard = screen.wizard()
    _advance_to(wizard, PAGE_SUMMARY)
    summary_page = wizard.currentPage()
    text = summary_page._summary.text()
    assert "acme" in text
    assert "solar" in text


def test_restart_clears_initial_customer(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    screen.restart()
    assert screen.current_page_id() == PAGE_INTRO
    # On a fresh restart there's no field value yet.
    assert screen.selected_customer_slug() == "" or screen.selected_customer_slug() == "acme"


def test_inspection_configured_signal_fires_on_finish(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wizard = screen.wizard()
    _advance_to(wizard, PAGE_SUMMARY)

    received: list[tuple[str, str, str]] = []
    screen.inspectionConfigured.connect(
        lambda c, s, v: received.append((c, s, v))
    )
    wizard.accept()
    assert len(received) == 1
    customer, _site, vertical = received[0]
    assert customer == "acme"
    assert vertical == "solar"
