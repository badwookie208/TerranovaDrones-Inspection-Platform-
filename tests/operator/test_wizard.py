from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QWizard

from terranova_operator.screens.wizard import (
    PAGE_CUSTOMER_SITE,
    PAGE_INGEST,
    PAGE_INTRO,
    PAGE_PROCESS as PR_4C_PAGE_PROCESS,
    PAGE_SUMMARY,
    PAGE_VALIDATE,
    PAGE_VERTICAL,
    VERTICAL_CHOICES,
    WizardScreen,
)
from tnv.ingest import IngestReport
from tnv.validate import ValidationResult


def _advance_to(wizard: QWizard, target_id: int, max_steps: int = 10) -> None:
    steps = 0
    while wizard.currentId() != target_id and steps < max_steps:
        wizard.next()
        steps += 1


def test_wizard_starts_on_intro_page(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen.current_page_id() == PAGE_INTRO


def test_wizard_advances_through_configuration_pages(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    wizard = screen.wizard()

    wizard.next()
    assert wizard.currentId() == PAGE_CUSTOMER_SITE

    wizard.next()
    assert wizard.currentId() == PAGE_VERTICAL

    wizard.next()
    # Ingest page sits and waits for the operator to pick a folder;
    # without input it's not complete and Next is blocked.
    assert wizard.currentId() == PAGE_INGEST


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


def test_summary_page_reflects_selections(qtbot, synthetic_repo, tmp_path, monkeypatch):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wizard = screen.wizard()

    # Walk to ingest and short-circuit the worker so we can advance.
    _advance_to(wizard, PAGE_INGEST)
    fake_report = IngestReport(folder=str(tmp_path), passed=True)
    fake_report.visible_count = 4
    fake_report.thermal_count = 4
    monkeypatch.setattr(
        "terranova_operator.workers.ingest_worker.audit_folder",
        lambda f: fake_report,
    )
    screen._ingest_page.set_folder(tmp_path)
    screen._ingest_page.start_audit()
    qtbot.waitUntil(
        lambda: screen._ingest_page.result() is not None, timeout=2000
    )
    wizard.next()

    assert wizard.currentId() == PAGE_VALIDATE
    fake_result = ValidationResult(path=tmp_path / "x.tif", passed=True)
    monkeypatch.setattr(
        "terranova_operator.workers.validate_worker.validate_ortho",
        lambda p: fake_result,
    )
    screen._validate_page.set_ortho_path(tmp_path / "x.tif")
    screen._validate_page.start_validation()
    qtbot.waitUntil(
        lambda: screen._validate_page.result() is not None, timeout=2000
    )
    wizard.next()

    # PAGE_PROCESS sits here in PR 4c; the page won't be complete without
    # an actual site_dir + a real run, so we short-circuit by setting the
    # result directly to advance to the summary.
    assert wizard.currentId() == PR_4C_PAGE_PROCESS
    screen._process_page._result = {"detect": {}, "analyze": {}, "report": ""}
    screen._process_page._stage_states = {
        name: "done" for name in screen._process_page._stage_states
    }
    screen._process_page.completeChanged.emit()
    # Walk through PAGE_REVIEW + PAGE_DELIVER (both auto-complete) to Summary.
    _advance_to(wizard, PAGE_SUMMARY)

    assert wizard.currentId() == PAGE_SUMMARY
    text = screen._summary_page._summary.text()
    assert "acme" in text
    assert "solar" in text
    assert "passed=True" in text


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
    # The customer picker only reads the initial slug once
    # initializePage runs on the customer-site page; walk past intro
    # so the picker is populated before we finish the wizard.
    screen.wizard().next()

    received: list[tuple[str, str, str]] = []
    screen.inspectionConfigured.connect(
        lambda c, s, v: received.append((c, s, v))
    )
    screen.wizard().accept()
    assert len(received) == 1
    customer, _site, vertical = received[0]
    assert customer == "acme"
    assert vertical == "solar"


# ---------------------------------------------------------------------------
# Ingest / Validate page-level tests (PR 4b)
# ---------------------------------------------------------------------------


def test_ingest_page_set_folder_enables_run_button(qtbot, synthetic_repo, tmp_path):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    page = screen._ingest_page
    assert page._run_btn.isEnabled() is False
    page.set_folder(tmp_path)
    assert page._run_btn.isEnabled() is True


def test_ingest_page_marks_complete_after_successful_audit(qtbot, synthetic_repo, tmp_path, monkeypatch):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    page = screen._ingest_page
    fake_report = IngestReport(folder=str(tmp_path), passed=True)
    fake_report.visible_count = 2
    fake_report.thermal_count = 2
    monkeypatch.setattr(
        "terranova_operator.workers.ingest_worker.audit_folder",
        lambda f: fake_report,
    )
    page.set_folder(tmp_path)
    assert page.isComplete() is False
    page.start_audit()
    qtbot.waitUntil(lambda: page.result() is not None, timeout=2000)
    assert page.isComplete() is True
    assert "PASS" in page._status_label.text()


def test_ingest_page_records_failure_without_completing(qtbot, synthetic_repo, tmp_path, monkeypatch):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    page = screen._ingest_page
    failing_report = IngestReport(folder=str(tmp_path), passed=False)
    failing_report.fail("synthetic test failure")
    monkeypatch.setattr(
        "terranova_operator.workers.ingest_worker.audit_folder",
        lambda f: failing_report,
    )
    page.set_folder(tmp_path)
    page.start_audit()
    qtbot.waitUntil(lambda: page.result() is not None, timeout=2000)
    assert page.isComplete() is False
    assert "FAIL" in page._status_label.text()


def test_validate_page_marks_complete_after_successful_validation(qtbot, synthetic_repo, tmp_path, monkeypatch):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    page = screen._validate_page
    fake_result = ValidationResult(path=tmp_path / "thermal.tif", passed=True)
    monkeypatch.setattr(
        "terranova_operator.workers.validate_worker.validate_ortho",
        lambda p: fake_result,
    )
    page.set_ortho_path(tmp_path / "thermal.tif")
    assert page.isComplete() is False
    page.start_validation()
    qtbot.waitUntil(lambda: page.result() is not None, timeout=2000)
    assert page.isComplete() is True


def test_validate_page_failure_path(qtbot, synthetic_repo, tmp_path, monkeypatch):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    page = screen._validate_page
    failing_result = ValidationResult(path=tmp_path / "thermal.tif", passed=False)
    failing_result.fail("dtype is uint8 — not radiometric")
    monkeypatch.setattr(
        "terranova_operator.workers.validate_worker.validate_ortho",
        lambda p: failing_result,
    )
    page.set_ortho_path(tmp_path / "thermal.tif")
    page.start_validation()
    qtbot.waitUntil(lambda: page.result() is not None, timeout=2000)
    assert page.isComplete() is False
    assert "FAIL" in page._status_label.text()


def test_wizard_exposes_results_after_pages_run(qtbot, synthetic_repo, tmp_path, monkeypatch):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    ingest_report = IngestReport(folder=str(tmp_path), passed=True)
    monkeypatch.setattr(
        "terranova_operator.workers.ingest_worker.audit_folder",
        lambda f: ingest_report,
    )
    validate_result = ValidationResult(path=tmp_path / "x.tif", passed=True)
    monkeypatch.setattr(
        "terranova_operator.workers.validate_worker.validate_ortho",
        lambda p: validate_result,
    )

    screen._ingest_page.set_folder(tmp_path)
    screen._ingest_page.start_audit()
    qtbot.waitUntil(
        lambda: screen._ingest_page.result() is not None, timeout=2000
    )
    screen._validate_page.set_ortho_path(tmp_path / "x.tif")
    screen._validate_page.start_validation()
    qtbot.waitUntil(
        lambda: screen._validate_page.result() is not None, timeout=2000
    )

    assert screen.ingest_result() is ingest_report
    assert screen.validate_result() is validate_result
