from __future__ import annotations

"""QThread wrapper for the delivery-credential checks.

:func:`tnv.delivery.verify.verify_smtp` and :func:`~tnv.delivery.verify.verify_s3`
open real sockets, so a Verify button that ran them inline would freeze the
settings dialog for however long a mistyped host takes to time out (15 s).
Same :class:`PipelineWorker` pattern as :class:`ShipWorker`, so it inherits
``started_work`` / ``finished_work`` / ``failed`` and the suite's
cleanup-fixture contract.

The verify functions never raise — they return a ``VerifyResult`` describing
the failure — so ``finished_work`` carries both outcomes and ``failed`` fires
only if something genuinely unexpected escapes.
"""

from typing import Callable

from terranova_operator.workers.base import PipelineWorker


class VerifyWorker(PipelineWorker):
    """Run one credential check off the UI thread.

    Takes a zero-argument callable rather than a channel name so the dialog
    can bind whichever check (and whichever draft values) the operator is
    verifying, and so tests can inject a fake without patching a module.

    Signals (inherited):

    * ``started_work`` — before the check runs.
    * ``finished_work(VerifyResult)`` — the outcome, pass or fail.
    * ``failed(exc_type, traceback)`` — only for an unexpected escape.
    """

    def __init__(self, check: Callable[[], object], parent=None) -> None:
        super().__init__(parent)
        self._check = check

    def execute(self):
        return self._check()
