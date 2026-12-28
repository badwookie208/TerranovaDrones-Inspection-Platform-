from __future__ import annotations

"""Tests for the standalone pipeline panels (Process / Punchlist /
Deliver) and the intake-screen gating that enables them after the
operator submits."""

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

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


# ---------------------------------------------------------------------------
# Stewardship callout — newcomer-GUI polish 2026-06-14
#
# Process panel mirrors the customer-form NAICS callout shipped in
# PR #143 — when an operator opens a methane / agriculture site and
# is about to click Run, the inline `ValidationHintWidget` surfaces
# `STEWARDSHIP_CALLOUT_TEXT` (ADR-0025 advisory). Solar + substation
# verticals leave the hint hidden.
# ---------------------------------------------------------------------------


def test_process_panel_no_stewardship_hint_initially(qtbot, tmp_path):
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    assert panel._stewardship_hint.is_visible() is False


@pytest.mark.parametrize("vertical", ["methane", "agriculture"])
def test_process_panel_stewardship_hint_fires_for_methane_and_agriculture(
    qtbot, tmp_path, vertical,
):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, f"acme-{vertical}-2026-05-31", name=vertical.title(),
        customer_slug="acme",
    )
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site(f"acme-{vertical}-2026-05-31", vertical)
    assert panel._stewardship_hint.is_visible() is True
    assert "stewardship mode" in panel._stewardship_hint.text()


@pytest.mark.parametrize("vertical", ["solar", "substation"])
def test_process_panel_no_stewardship_hint_for_in_focus_verticals(
    qtbot, tmp_path, vertical,
):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, f"acme-{vertical}-2026-05-31", name=vertical.title(),
        customer_slug="acme",
    )
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site(f"acme-{vertical}-2026-05-31", vertical)
    assert panel._stewardship_hint.is_visible() is False


def test_process_panel_stewardship_hint_clears_on_vertical_switch(
    qtbot, tmp_path,
):
    """Defensive check: an operator switching from a methane site
    back to a solar site within the same screen lifetime should see
    the hint clear, not linger from the prior session."""
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-methane-2026-05-31", name="M", customer_slug="acme",
    )
    make_synthetic_site(
        tmp_path, "acme-solar-2026-05-31", name="S", customer_slug="acme",
    )
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-methane-2026-05-31", "methane")
    assert panel._stewardship_hint.is_visible() is True
    panel.set_site("acme-solar-2026-05-31", "solar")
    assert panel._stewardship_hint.is_visible() is False


def test_process_panel_stewardship_hint_uses_canonical_text(qtbot, tmp_path):
    """Drift-guard: the GUI process panel hint text must match
    `STEWARDSHIP_CALLOUT_TEXT` verbatim so a future wording edit to
    the constant propagates to all three surfaces (CLI wizard,
    customer-form NAICS callout, process panel)."""
    from tnv._stewardship import STEWARDSHIP_CALLOUT_TEXT
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-methane-2026-05-31", name="M", customer_slug="acme",
    )
    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-methane-2026-05-31", "methane")
    assert panel._stewardship_hint.text() == STEWARDSHIP_CALLOUT_TEXT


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
        lambda: "Failed" in panel._status_label.text(), timeout=5000
    )
    assert panel.stage_state("Detect") == "failed"
    # C6: the operator sees plain language + a next action, NEVER a traceback.
    log_text = panel._log.toPlainText()
    assert "Traceback" not in log_text
    assert "synthetic detect failure" not in log_text  # the raw exception message
    assert "This step didn't finish." in log_text  # generic plain-language headline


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
# DeliverPanel — Ship to customer (PR #77)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _delivery_credentials_configured(monkeypatch):
    """Treat delivery credentials as configured for the tests below.

    Gap-review C2 added a third Ship gate — the selected channel's
    credentials must exist — on top of deliverable-exists and
    checklist-ticked. These tests are about the checklist and channel
    gating, and would otherwise fail for a reason they aren't testing (the
    machine running the suite has no SMTP configured).

    The credential gate has its own coverage in
    tests/operator/test_deliver_panel_preflight.py, including that it
    genuinely blocks Ship — so pinning it open here weakens nothing.
    """
    from tnv.delivery import credentials

    monkeypatch.setattr(
        credentials,
        "delivery_readiness",
        lambda channel: credentials.ChannelReadiness(
            channel=channel, ready=True, missing=(), summary="",
        ),
    )


def test_ship_button_disabled_until_deliverable_and_checklist(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-ship-2026-05-31", name="Ship", customer_slug="acme"
    )
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-ship-2026-05-31", "solar")
    # No deliverable yet → disabled regardless of checklist.
    assert panel.is_ship_button_enabled() is False
    panel._checklist_check.setChecked(True)
    assert panel.is_ship_button_enabled() is False

    # Add a deliverable file.
    attach_deliverable_pdf(site, name="acme-ship-2026-05-31")
    panel.refresh()
    # Deliverable exists + checklist on → enabled.
    assert panel.is_ship_button_enabled() is True


def test_ship_button_disabled_when_checklist_unticked_after_deliverable(
    qtbot, tmp_path
):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-ship2-2026-05-31", name="Ship2", customer_slug="acme"
    )
    attach_deliverable_pdf(site, name="acme-ship2-2026-05-31")
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-ship2-2026-05-31", "solar")
    assert panel.is_ship_button_enabled() is False  # checklist still off
    panel._checklist_check.setChecked(True)
    assert panel.is_ship_button_enabled() is True
    panel._checklist_check.setChecked(False)
    assert panel.is_ship_button_enabled() is False


def test_ship_default_channel_is_signed_link(qtbot, tmp_path):
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    assert panel._channel_signed_link.isChecked() is True
    assert panel._channel_email.isChecked() is False


def test_ship_click_warns_when_customer_record_missing(
    qtbot, tmp_path, monkeypatch
):
    """site.toml has no [customer].slug → ship click pops a warning
    instead of spawning a worker."""
    make_synthetic_site(
        tmp_path, "orphan-2026-05-31", name="Orphan", customer_slug=""
    )
    site = tmp_path / "sites" / "orphan-2026-05-31"
    attach_deliverable_pdf(site, name="orphan-2026-05-31")

    warnings: list[str] = []
    monkeypatch.setattr(
        "terranova_operator.screens.pipeline_panels.deliver.QMessageBox.warning",
        lambda *args, **kwargs: warnings.append(args[1] if len(args) > 1 else ""),
    )
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("orphan-2026-05-31", "solar")
    panel._checklist_check.setChecked(True)
    panel._ship_btn.click()
    assert len(warnings) == 1
    # No worker spun up because we short-circuited.
    assert panel._ship_worker is None


def test_ship_click_constructs_worker_with_expected_args(
    qtbot, tmp_path, monkeypatch
):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-ship3-2026-05-31", name="S3", customer_slug="acme"
    )
    attach_deliverable_pdf(site, name="acme-ship3-2026-05-31")

    captured: dict = {}

    # Replace the ShipWorker constructor at import-site so the click
    # handler builds a recording fake instead of a real worker. The
    # fake exposes the same start() the panel calls.
    import terranova_operator.screens.pipeline_panels.deliver as deliver_mod

    class _FakeWorker:
        def __init__(self, *args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs
            from PySide6.QtCore import QObject, Signal
            self.finished_work = _FakeSignal()
            self.failed = _FakeSignal()
            self.started_called = False

        def start(self):
            self.started_called = True

    class _FakeSignal:
        def connect(self, _slot):
            pass

    monkeypatch.setattr(deliver_mod, "ShipWorker", _FakeWorker)

    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-ship3-2026-05-31", "solar")
    panel._checklist_check.setChecked(True)
    panel._channel_signed_link.setChecked(True)
    panel._ship_btn.click()

    args = captured.get("args", ())
    kwargs = captured.get("kwargs", {})
    assert args[0] == site
    assert args[1] == tmp_path / "customers" / "acme"
    assert kwargs.get("channel") == "signed_link"
    assert kwargs.get("pre_flight_checklist_completed") is True
    assert kwargs.get("sensitivity_class") == "farmer_confidential"
    assert kwargs.get("actor", "").startswith("operator:")
    assert panel._ship_worker is not None and panel._ship_worker.started_called


def test_sensitivity_default_for_substation_is_bcsi(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-sub-2026-05-31", name="Sub", customer_slug="acme"
    )
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-sub-2026-05-31", "substation")
    assert panel._sensitivity_combo.currentData() == "BCSI"


def test_sensitivity_default_for_methane_is_ceii(qtbot, tmp_path):
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("orphan-methane-2026-05-31", "methane")
    assert panel._sensitivity_combo.currentData() == "CEII"


def test_sensitivity_default_for_solar_and_agriculture_is_farmer_confidential(
    qtbot, tmp_path
):
    for vertical in ("solar", "agriculture", "unknown-vertical"):
        panel = DeliverPanel(tmp_path)
        qtbot.addWidget(panel)
        panel.set_site(f"site-{vertical}-2026-05-31", vertical)
        assert panel._sensitivity_combo.currentData() == "farmer_confidential", (
            f"unexpected default for {vertical}"
        )


def test_sensitivity_combo_carries_all_five_dlp_choices(qtbot, tmp_path):
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    values = [
        panel._sensitivity_combo.itemData(i)
        for i in range(panel._sensitivity_combo.count())
    ]
    assert values == [
        "public",
        "farmer_confidential",
        "BCSI",
        "CEII",
        "pseudonymised",
    ]


def test_operator_override_passes_through_to_worker(
    qtbot, tmp_path, monkeypatch
):
    """Operator picks CEII for what would have defaulted to
    BCSI — the override flows into the ShipWorker."""
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-override-2026-05-31", name="Ov", customer_slug="acme"
    )
    attach_deliverable_pdf(site, name="acme-override-2026-05-31")

    captured: dict = {}
    import terranova_operator.screens.pipeline_panels.deliver as deliver_mod

    class _FakeWorker:
        def __init__(self, *args, **kwargs):
            captured["sensitivity_class"] = kwargs.get("sensitivity_class")
            self.finished_work = _FakeSignal()
            self.failed = _FakeSignal()

        def start(self):
            pass

    class _FakeSignal:
        def connect(self, _slot):
            pass

    monkeypatch.setattr(deliver_mod, "ShipWorker", _FakeWorker)

    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-override-2026-05-31", "substation")
    assert panel._sensitivity_combo.currentData() == "BCSI"
    # Operator overrides:
    for idx in range(panel._sensitivity_combo.count()):
        if panel._sensitivity_combo.itemData(idx) == "CEII":
            panel._sensitivity_combo.setCurrentIndex(idx)
            break
    panel._checklist_check.setChecked(True)
    panel._ship_btn.click()
    assert captured["sensitivity_class"] == "CEII"


def test_ship_click_routes_to_email_channel_when_selected(
    qtbot, tmp_path, monkeypatch
):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-ship4-2026-05-31", name="S4", customer_slug="acme"
    )
    attach_deliverable_pdf(site, name="acme-ship4-2026-05-31")

    captured: dict = {}
    import terranova_operator.screens.pipeline_panels.deliver as deliver_mod

    class _FakeWorker:
        def __init__(self, *args, **kwargs):
            captured["channel"] = kwargs.get("channel")
            self.finished_work = _FakeSignal()
            self.failed = _FakeSignal()

        def start(self):
            pass

    class _FakeSignal:
        def connect(self, _slot):
            pass

    monkeypatch.setattr(deliver_mod, "ShipWorker", _FakeWorker)

    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-ship4-2026-05-31", "solar")
    panel._channel_email.setChecked(True)
    panel._checklist_check.setChecked(True)
    panel._ship_btn.click()

    assert captured["channel"] == "email"


def test_ship_failed_surfaces_plain_language_not_traceback(
    qtbot, tmp_path, monkeypatch
):
    """C6: a ship failure shows a plain-language headline + next action in the
    dialog, never the raw traceback or exception message."""
    import terranova_operator.screens.pipeline_panels.deliver as deliver_mod

    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-fail-2026-05-31", name="F", customer_slug="acme"
    )
    captured: dict = {}
    monkeypatch.setattr(
        deliver_mod.QMessageBox,
        "critical",
        lambda *a, **k: captured.update(title=a[1], text=a[2]),
    )
    panel = DeliverPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-fail-2026-05-31", "solar")
    panel._on_ship_failed(
        "PermissionError",
        # str(exc) — carried on the signal since 2026-09-06, but deliberately
        # NOT shown verbatim: only OperatorFacingError is. This case proves the
        # allowlist holds for an ordinary exception, so `Errno 13` below still
        # must not reach the operator.
        "[Errno 13] Permission denied: 'out.pdf'",
        'Traceback (most recent call last):\n'
        '  File "ship.py", line 1, in ship\n'
        "PermissionError: [Errno 13] Permission denied: 'out.pdf'",
    )
    text = captured["text"]
    assert "Traceback" not in text
    assert "Errno 13" not in text  # the raw exception message is not surfaced
    assert "couldn't be opened" in text  # mapped PermissionError guidance
    assert "Ship failed:" in panel._ship_status_label.text()
    assert "Traceback" not in panel._ship_status_label.text()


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
    # Submit also runs the [acquisition] plausibility check now, and these seeded
    # drafts carry the zeroed defaults it is built to catch. Accept both dialogs so
    # these tests keep testing the sub-nav wiring; the check itself is covered in
    # test_intake_acquisition_check.py.
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.question",
        lambda *a, **kw: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.information",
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
    # Submit also runs the [acquisition] plausibility check now, and these seeded
    # drafts carry the zeroed defaults it is built to catch. Accept both dialogs so
    # these tests keep testing the sub-nav wiring; the check itself is covered in
    # test_intake_acquisition_check.py.
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.question",
        lambda *a, **kw: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.information",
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


def test_process_panel_shows_detects_coverage_warning(qtbot, tmp_path, monkeypatch):
    """Detect writes the warning into detect_summary.json and carries on; the
    panel has to put it in front of the operator (2026-12-28: nothing did)."""
    import json

    make_synthetic_customer(tmp_path, "acme")
    make_synthetic_site(
        tmp_path, "acme-run-2026-05-31", name="Run", customer_slug="acme"
    )
    _patch_solar_pipeline(monkeypatch)

    def _detect(site_dir):
        (Path(site_dir) / "analysis").mkdir(parents=True, exist_ok=True)
        (Path(site_dir) / "analysis" / "detect_summary.json").write_text(
            json.dumps({"coverage": {
                "panel_area_fraction_median": 0.067,
                "expected_panel_area_fraction": 0.3369,
                "measured_over_expected": 0.199,
                "coverage_warning": "panel fill 0.067 is 0.20x the 0.337 expected",
            }}),
            encoding="utf-8",
        )
        return {"raw_anomalies": 5}

    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.detect_run", _detect
    )

    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("acme-run-2026-05-31", "solar")
    panel.start_pipeline()
    qtbot.waitUntil(lambda: panel.result() is not None, timeout=5000)

    notice = panel.coverage_notice_text()
    assert notice is not None and "may be missing" in notice
    assert notice in panel._log.toPlainText()
    assert panel._status_label.text().startswith("Pipeline complete.")
    assert "Coverage warning" in panel._status_label.text()
