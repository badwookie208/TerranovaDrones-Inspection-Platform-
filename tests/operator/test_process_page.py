from __future__ import annotations

"""Tests for the wizard ProcessPage."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.wizard import (
    PAGE_PROCESS,
    PAGE_SUMMARY,
    STAGE_STATE_DONE,
    STAGE_STATE_PENDING,
    WizardScreen,
)


def _advance_to(wizard, target_id: int, max_steps: int = 12) -> None:
    steps = 0
    while wizard.currentId() != target_id and steps < max_steps:
        wizard.next()
        steps += 1


def _patch_solar_pipeline(monkeypatch):
    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.detect_run",
        lambda site_dir: {"raw_anomalies": 5},
    )
    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.analyze_run",
        lambda site_dir: {"classified": 5},
    )
    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.report_generate",
        lambda site_dir: Path(site_dir) / "deliverable" / "report.pdf",
    )


def test_process_page_disables_run_when_no_site_selected(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    _advance_to(screen.wizard(), PAGE_PROCESS)
    page = screen._process_page
    # No site was picked during navigation, so Run stays disabled.
    assert page._run_btn.isEnabled() is False
    assert page.isComplete() is False


def test_process_page_runs_three_stages_against_synthetic_site(
    qtbot, synthetic_repo, monkeypatch
):
    _patch_solar_pipeline(monkeypatch)
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    # Pick acme + the first acme site so the Process page has a site dir.
    screen.set_initial_customer("acme")
    wiz = screen.wizard()
    wiz.next()  # to CUSTOMER_SITE
    cs_page = wiz.currentPage()
    cs_page._sites_list.setCurrentRow(0)

    _advance_to(wiz, PAGE_PROCESS)
    page = screen._process_page
    assert page._run_btn.isEnabled() is True
    assert all(
        page.stage_state(name) == STAGE_STATE_PENDING
        for name in page._stage_states
    )

    page.start_pipeline()
    qtbot.waitUntil(lambda: page.result() is not None, timeout=5000)

    assert page.isComplete() is True
    assert all(
        page.stage_state(name) == STAGE_STATE_DONE for name in page._stage_states
    )


def test_process_page_records_failure_per_stage(
    qtbot, synthetic_repo, monkeypatch
):
    _patch_solar_pipeline(monkeypatch)

    def _boom(site_dir):
        raise ValueError("synthetic detect failure")

    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.detect_run", _boom
    )

    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wiz = screen.wizard()
    wiz.next()
    wiz.currentPage()._sites_list.setCurrentRow(0)
    _advance_to(wiz, PAGE_PROCESS)
    page = screen._process_page

    page.start_pipeline()
    qtbot.waitUntil(
        lambda: "FAILED" in page._status_label.text(), timeout=5000
    )

    assert page.isComplete() is False
    assert page.stage_state("Detect") == "failed"


def test_process_result_exposed_via_wizard_accessor(
    qtbot, synthetic_repo, monkeypatch
):
    _patch_solar_pipeline(monkeypatch)
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wiz = screen.wizard()
    wiz.next()
    wiz.currentPage()._sites_list.setCurrentRow(0)
    _advance_to(wiz, PAGE_PROCESS)
    page = screen._process_page
    page.start_pipeline()
    qtbot.waitUntil(lambda: screen.process_result() is not None, timeout=5000)
    result = screen.process_result()
    assert set(result.keys()) == {"detect", "analyze", "report"}


def test_summary_page_now_echoes_process_stages(
    qtbot, synthetic_repo, monkeypatch
):
    _patch_solar_pipeline(monkeypatch)
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("acme")
    wiz = screen.wizard()
    wiz.next()
    wiz.currentPage()._sites_list.setCurrentRow(0)
    _advance_to(wiz, PAGE_PROCESS)
    page = screen._process_page
    page.start_pipeline()
    qtbot.waitUntil(lambda: page.result() is not None, timeout=5000)
    # Review + Deliver pages are auto-complete (isComplete returns True);
    # walk through them to reach Summary.
    _advance_to(wiz, PAGE_SUMMARY)
    assert wiz.currentId() == PAGE_SUMMARY
    text = screen._summary_page._summary.text()
    assert "stages=" in text
    assert "detect" in text
