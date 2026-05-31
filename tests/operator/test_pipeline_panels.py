from __future__ import annotations

"""Tests for the standalone pipeline panels (Process / Punchlist /
Deliver) and the intake-screen gating that enables them after the
operator submits."""

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt

from tests.operator.conftest import (
    attach_anomalies,
    attach_deliverable_pdf,
    make_synthetic_customer,
    make_synthetic_site,
)

from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.pipeline_panels.deliver import DeliverPanel
from terranova_operator.screens.pipeline_panels.process import (
    STAGE_STATE_DONE,
    STAGE_STATE_PENDING,
    ProcessPipelinePanel,
)
from terranova_operator.screens.pipeline_panels.punchlist import PunchlistPanel
from terranova_operator.services.intake_draft import IntakeDraft


# ---------------------------------------------------------------------------
# ProcessPipelinePanel
# ---------------------------------------------------------------------------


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


def test_process_panel_disabled_run_button_until_site_set(qtbot, tmp_path):
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    assert panel._run_btn.isEnabled() is False


def test_process_panel_set_site_enables_run(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-x-2026-05-31", name="X", customer_slug="acme"
    )
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-x-2026-05-31", "solar")
    assert panel._run_btn.isEnabled() is True
    # Stage list initialised to solar's three stages.
    assert all(
        panel.stage_state(name) == STAGE_STATE_PENDING
        for name in panel._stage_states
    )
    assert set(panel._stage_states) == {"Detect", "Analyze", "Report"}


def test_process_panel_runs_three_stages_against_synthetic_site(
    qtbot, tmp_path, monkeypatch
):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-run-2026-05-31", name="Run", customer_slug="acme"
    )
    _patch_solar_pipeline(monkeypatch)

    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-run-2026-05-31", "solar")
    panel.start_pipeline()
    qtbot.waitUntil(lambda: panel.result() is not None, timeout=5000)
    assert all(
        panel.stage_state(name) == STAGE_STATE_DONE for name in panel._stage_states
    )


def test_process_panel_records_failure_per_stage(qtbot, tmp_path, monkeypatch):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-fail-2026-05-31", name="Fail", customer_slug="acme"
    )

    def _boom(site_dir):
        raise ValueError("synthetic detect failure")

    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.detect_run", _boom
    )
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-fail-2026-05-31", "solar")
    panel.start_pipeline()
    qtbot.waitUntil(
        lambda: "FAILED" in panel._status_label.text(), timeout=5000
    )
    assert panel.stage_state("Detect") == "failed"


# ---------------------------------------------------------------------------
# PunchlistPanel
# ---------------------------------------------------------------------------


def test_punchlist_panel_empty_until_set_site(qtbot, tmp_path):
    panel = PunchlistPanel(tmp_path)
    qtbot.addWidget(panel)
    assert panel.model().rowCount() == 0


def test_punchlist_panel_loads_anomalies_after_set_site(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-anom-2026-05-31", name="Anom", customer_slug="acme"
    )
    attach_anomalies(site)
    summary = site / "analysis" / "summary.json"
    summary.write_text(
        json.dumps({"high_severity_count": 1, "annual_revenue_loss_usd": 320.0}),
        encoding="utf-8",
    )

    panel = PunchlistPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-anom-2026-05-31", "solar")
    assert panel.model().rowCount() == 3
    assert "3 classified anomalies" in panel._stats_label.text()
    assert "$320" in panel._stats_label.text()


# ---------------------------------------------------------------------------
# DeliverPanel
# ---------------------------------------------------------------------------


def test_deliver_panel_lists_files(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-deliv-2026-05-31", name="Deliv", customer_slug="acme"
    )
    attach_deliverable_pdf(site, name="acme-deliv-2026-05-31")
    (site / "deliverable" / "acme-deliv-2026-05-31-anomalies.kml").write_bytes(
        b"<kml/>"
    )

    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-deliv-2026-05-31", "solar")
    assert panel._files_list.count() == 2
    assert panel._open_btn.isEnabled() is True


def test_deliver_panel_disabled_open_when_no_deliverable(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-fresh-2026-05-31", name="Fresh", customer_slug="acme"
    )
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-fresh-2026-05-31", "solar")
    assert panel._open_btn.isEnabled() is False


def test_deliver_panel_open_invokes_qdesktop_services(
    qtbot, tmp_path, monkeypatch
):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-open-2026-05-31", name="Open", customer_slug="acme"
    )
    attach_deliverable_pdf(site, name="acme-open-2026-05-31")
    captured: list[str] = []
    monkeypatch.setattr(
        "terranova_operator.screens.pipeline_panels.deliver.QDesktopServices.openUrl",
        lambda url: captured.append(url.toString()),
    )
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-open-2026-05-31", "solar")
    panel._open_btn.click()
    assert any("deliverable" in u for u in captured)


# ---------------------------------------------------------------------------
# Intake-screen gating
# ---------------------------------------------------------------------------


def test_pipeline_sub_nav_items_disabled_initially(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    intake_count = screen._intake_panel_count
    for offset in range(len(screen.pipeline_panels())):
        item = screen._sub_nav.item(intake_count + offset)
        assert (item.flags() & Qt.ItemFlag.ItemIsEnabled) == Qt.ItemFlag(0)


def test_submit_enables_pipeline_sub_nav_and_pre_populates_panels(
    qtbot, synthetic_repo, monkeypatch
):
    from terranova_operator.screens.intake_panels.review_submit import (
        ReviewSubmitPanel,
    )

    # Bypass message-box prompts the form might raise.
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.warning",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.critical",
        lambda *a, **kw: None,
    )

    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    seeded = IntakeDraft(
        short_id="acme-gate-2026-05-31",
        vertical="solar",
        customer_slug="acme",
        site_name="Gate",
        capacity_mw=50.0,
    )
    screen.populate_from_draft(seeded)

    review = screen._intake_panels[-1]
    assert isinstance(review, ReviewSubmitPanel)
    review.populate_from_draft(seeded)
    review._on_submit()

    intake_count = screen._intake_panel_count
    for offset, panel in enumerate(screen.pipeline_panels()):
        item = screen._sub_nav.item(intake_count + offset)
        assert (item.flags() & Qt.ItemFlag.ItemIsEnabled) == Qt.ItemFlag.ItemIsEnabled
        assert panel.short_id() == "acme-gate-2026-05-31"
        assert panel.vertical() == "solar"


def test_pipeline_panel_signal_proxied_via_intake_signal(
    qtbot, synthetic_repo, monkeypatch
):
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.warning",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.critical",
        lambda *a, **kw: None,
    )

    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.populate_from_draft(
        IntakeDraft(
            short_id="acme-sig-2026-05-31",
            vertical="solar",
            customer_slug="acme",
        )
    )

    received: list[str] = []
    screen.inspectionSubmitted.connect(received.append)

    from terranova_operator.screens.intake_panels.review_submit import (
        ReviewSubmitPanel,
    )

    review = screen._intake_panels[-1]
    assert isinstance(review, ReviewSubmitPanel)
    review._on_submit()

    assert received == ["acme-sig-2026-05-31"]
