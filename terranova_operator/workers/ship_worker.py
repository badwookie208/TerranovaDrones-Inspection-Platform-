from __future__ import annotations

"""QThread wrapper for :func:`tnv.delivery.ship.ship`.

The shipping call is real-network (boto3 upload + smtplib send) so
it must not block the UI thread. Same pattern :class:`ProcessWorker`
uses — :class:`PipelineWorker` base gives us ``started_work`` /
``finished_work`` / ``failed`` for free, plus the cleanup-fixture
contract for the test suite (sync-start under PR #76).
"""

from pathlib import Path

from terranova_operator.workers.base import PipelineWorker


class ShipWorker(PipelineWorker):
    """Background worker that runs :func:`tnv.delivery.ship.ship`.

    Signals (all inherited from :class:`PipelineWorker`):

    * ``started_work`` — emitted right before the shipping call.
    * ``finished_work(ShipResult)`` — on success.
    * ``failed(exc_type, traceback)`` — on any error from the
      shipping stack (boto3, smtplib, missing customer.toml, etc.).
      ``ship()`` is strict-mode so real send failures land here.
    """

    def __init__(
        self,
        site_dir: Path,
        customer_dir: Path,
        *,
        channel: str,
        pre_flight_checklist_completed: bool,
        sensitivity_class: str,
        actor: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._site_dir = Path(site_dir)
        self._customer_dir = Path(customer_dir)
        self._channel = channel
        self._pre_flight = pre_flight_checklist_completed
        self._sensitivity_class = sensitivity_class
        self._actor = actor

    def execute(self):
        # Late import keeps boto3 out of the operator import graph
        # until the operator actually clicks Ship — startup is faster
        # and the dep is only required at egress time.
        from tnv.delivery.ship import ship

        return ship(
            self._site_dir,
            self._customer_dir,
            channel=self._channel,
            pre_flight_checklist_completed=self._pre_flight,
            sensitivity_class=self._sensitivity_class,
            actor=self._actor,
        )
