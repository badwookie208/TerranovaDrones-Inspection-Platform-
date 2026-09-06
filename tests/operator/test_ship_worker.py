from __future__ import annotations

"""Tests for ShipWorker.

Uses the sync-start fixture pattern from PR #76 — ``ShipWorker.start``
is monkeypatched to ``QTimer.singleShot(0, self.run)`` so no native
thread spawns. The signal sequence (started_work → finished_work or
failed) is identical because :meth:`PipelineWorker.run` is pure
Python.

``tnv.delivery.ship.ship`` is mocked at module level so the test
never hits boto3 / smtplib.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QTimer

from terranova_operator.workers.ship_worker import ShipWorker


@pytest.fixture(autouse=True)
def _sync_ship_worker_start(monkeypatch):
    """Same recipe as test_process_worker.py — dispatch run()
    synchronously via QTimer instead of spawning an OS thread."""
    def _sync_start(self) -> None:
        QTimer.singleShot(0, self.run)

    monkeypatch.setattr(ShipWorker, "start", _sync_start)


@pytest.fixture
def mock_ship_call(monkeypatch):
    """Replace tnv.delivery.ship.ship at the call-site
    (terranova_operator.workers.ship_worker imports it inside
    execute() so the patch has to target that import path)."""
    captured: dict = {}

    def _fake_ship(
        site_dir,
        customer_dir,
        *,
        channel,
        pre_flight_checklist_completed,
        sensitivity_class,
        actor,
    ):
        captured["site_dir"] = site_dir
        captured["customer_dir"] = customer_dir
        captured["channel"] = channel
        captured["pre_flight_checklist_completed"] = pre_flight_checklist_completed
        captured["sensitivity_class"] = sensitivity_class
        captured["actor"] = actor
        return SimpleNamespace(
            channel=channel,
            upload=None,
            email=None,
            artifacts=(),
            customer_slug="acme",
            sensitivity_class=sensitivity_class,
            egress_timestamp_utc="2026-06-04T18:00:00Z",
        )

    # The import inside execute() resolves to tnv.delivery.ship.ship.
    import tnv.delivery.ship as ship_module
    monkeypatch.setattr(ship_module, "ship", _fake_ship)
    return captured


def test_worker_calls_ship_with_constructor_args(
    qtbot, tmp_path: Path, mock_ship_call
):
    site = tmp_path / "sites" / "acme-2026-06-15"
    cust = tmp_path / "customers" / "acme"
    site.mkdir(parents=True)
    cust.mkdir(parents=True)

    worker = ShipWorker(
        site,
        cust,
        channel="signed_link",
        pre_flight_checklist_completed=True,
        sensitivity_class="farmer_confidential",
        actor="operator:alice",
    )
    with qtbot.waitSignal(worker.finished_work, timeout=2000):
        worker.start()

    assert mock_ship_call["site_dir"] == site
    assert mock_ship_call["customer_dir"] == cust
    assert mock_ship_call["channel"] == "signed_link"
    assert mock_ship_call["pre_flight_checklist_completed"] is True
    assert mock_ship_call["sensitivity_class"] == "farmer_confidential"
    assert mock_ship_call["actor"] == "operator:alice"


def test_worker_emits_finished_with_ship_result(
    qtbot, tmp_path: Path, mock_ship_call
):
    worker = ShipWorker(
        tmp_path,
        tmp_path,
        channel="email",
        pre_flight_checklist_completed=True,
        sensitivity_class="farmer_confidential",
        actor="operator:bob",
    )
    with qtbot.waitSignal(worker.finished_work, timeout=2000) as blocker:
        worker.start()
    result = blocker.args[0]
    assert result.channel == "email"


def test_worker_emits_failed_on_ship_exception(
    qtbot, tmp_path: Path, monkeypatch
):
    import tnv.delivery.ship as ship_module

    def _boom(*args, **kwargs):
        raise ValueError("simulated config gap")

    monkeypatch.setattr(ship_module, "ship", _boom)

    worker = ShipWorker(
        tmp_path,
        tmp_path,
        channel="signed_link",
        pre_flight_checklist_completed=True,
        sensitivity_class="farmer_confidential",
        actor="operator:test",
    )
    with qtbot.waitSignal(worker.failed, timeout=2000) as blocker:
        worker.start()
    exc_type, message, traceback_text = blocker.args
    assert exc_type == "ValueError"
    assert "simulated config gap" in traceback_text
