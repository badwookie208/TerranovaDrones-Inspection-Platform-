from __future__ import annotations

"""pytest-qt tests for the Review + Deliver wizard pages."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tests.operator.conftest import (
    attach_anomalies,
    attach_deliverable_pdf,
    make_synthetic_customer,
    make_synthetic_site,
)

from terranova_operator.screens.wizard import (
    PAGE_DELIVER,
    PAGE_REVIEW,
    PAGE_SUMMARY,
    WizardScreen,
)


def _advance_to(wizard, target_id: int, max_steps: int = 15) -> None:
    steps = 0
    while wizard.currentId() != target_id and steps < max_steps:
        wizard.next()
        steps += 1


@pytest.fixture
def repo_with_inspection(tmp_path):
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    site = make_synthetic_site(
        tmp_path, "acme-1-2026-03-15", name="Acme 1", customer_slug="acme"
    )
    attach_anomalies(site)
    attach_deliverable_pdf(site, name="acme-1-2026-03-15")
    # Two more deliverable artefacts so the Deliver page list isn't trivially small.
    (site / "deliverable" / "acme-1-2026-03-15-anomalies.kml").write_bytes(b"<kml/>")
    (site / "deliverable" / "acme-1-2026-03-15-anomalies.geojson").write_bytes(
        b'{"type":"FeatureCollection","features":[]}'
    )
    return tmp_path


def _walk_to(screen, page_id, monkeypatch=None):
    wiz = screen.wizard()
    screen.set_initial_customer("acme")
    wiz.next()  # to CUSTOMER_SITE
    wiz.currentPage()._sites_list.setCurrentRow(0)
    _advance_to(wiz, page_id)


def test_review_page_loads_anomalies_from_disk(qtbot, repo_with_inspection):
    screen = WizardScreen(repo_root=repo_with_inspection)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_REVIEW)
    page = screen._review_page
    assert page.model().rowCount() == 3
    assert "3 classified anomalies" in page._stats_label.text()
    assert "P0=1" in page._stats_label.text()


def test_review_page_handles_missing_anomalies_file(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-empty-2026-03-15", name="Empty", customer_slug="acme"
    )
    screen = WizardScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_REVIEW)
    page = screen._review_page
    assert page.model().rowCount() == 0


def test_deliver_page_lists_files(qtbot, repo_with_inspection):
    screen = WizardScreen(repo_root=repo_with_inspection)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_DELIVER)
    page = screen._deliver_page
    assert page._files_list.count() == 3
    assert page._open_btn.isEnabled() is True


def test_deliver_page_disables_open_button_without_deliverable_dir(
    qtbot, tmp_path
):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-no-deliverable-2026-03-15", name="Fresh", customer_slug="acme"
    )
    screen = WizardScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_DELIVER)
    page = screen._deliver_page
    assert page._open_btn.isEnabled() is False


def test_deliver_page_no_site_selected_disables_button(qtbot, synthetic_repo):
    screen = WizardScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    wiz = screen.wizard()
    _advance_to(wiz, PAGE_DELIVER)
    page = screen._deliver_page
    assert page._open_btn.isEnabled() is False
    assert "(none" in page._site_label.text()


def test_open_folder_invokes_qdesktop_services(
    qtbot, repo_with_inspection, monkeypatch
):
    captured: list[str] = []
    monkeypatch.setattr(
        "terranova_operator.screens.wizard.QDesktopServices.openUrl",
        lambda url: captured.append(url.toString()),
    )

    screen = WizardScreen(repo_root=repo_with_inspection)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_DELIVER)
    screen._deliver_page._open_btn.click()
    assert any("deliverable" in u for u in captured)


def test_wizard_review_anomalies_accessor(qtbot, repo_with_inspection):
    screen = WizardScreen(repo_root=repo_with_inspection)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_REVIEW)
    out = screen.review_anomalies()
    assert {a.id for a in out} == {"A001", "A002", "A003"}


def test_wizard_deliverable_dir_accessor(qtbot, repo_with_inspection):
    screen = WizardScreen(repo_root=repo_with_inspection)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_DELIVER)
    deliv = screen.deliverable_dir()
    assert deliv is not None
    assert deliv.name == "deliverable"


def test_summary_page_echoes_review_and_deliver(qtbot, repo_with_inspection):
    screen = WizardScreen(repo_root=repo_with_inspection)
    qtbot.addWidget(screen)
    _walk_to(screen, PAGE_SUMMARY)
    text = screen._summary_page._summary.text()
    assert "anomalies on punchlist" in text
    assert "Deliver:" in text
