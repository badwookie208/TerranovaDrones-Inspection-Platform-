from __future__ import annotations

"""Base class for QThread workers that wrap tnv/ pipeline calls.

Every long-running tnv operation that the operator HMI surfaces runs
on a :class:`PipelineWorker` subclass; the wizard page connects the
worker's signals to its progress bar / log area / Next-button gate
and never blocks the UI thread on disk I/O, EXIF reads, or
rasterio.open() calls.

Subclass contract
-----------------

A subclass implements :meth:`PipelineWorker.execute`, which is the
unit of work that runs on the background thread. The base class:

* Emits :attr:`started` immediately when the thread enters ``run()``.
* Catches every ``Exception`` from :meth:`execute` and emits
  :attr:`failed` with the exception type and the formatted traceback;
  the worker never lets a tnv-side error crash the UI thread.
* Emits :attr:`finished` exactly once on success with the result
  returned by :meth:`execute`.

Cancellation is cooperative: :meth:`cancel` flips an internal flag;
subclasses that have multiple internal stages call
:meth:`should_cancel` between them and exit early via
``raise PipelineCancelled`` (which the base class catches and emits
as :attr:`cancelled`).

Why QThread vs QRunnable / QThreadPool
--------------------------------------

The wizard wants one worker per page, addressable, individually
cancellable, with stage-grained signals. QThread + signals is the
natural fit for that. QRunnable+QThreadPool would mean threading the
result back through QMetaObject.invokeMethod or a custom event;
QThread already exposes the lifecycle we need.
"""

import traceback
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal


class PipelineCancelled(Exception):
    """Raised by a subclass's :meth:`execute` to terminate cooperatively
    after seeing :meth:`PipelineWorker.should_cancel` return True."""


class PipelineWorker(QThread):
    started_work = Signal()
    progress = Signal(int)
    log = Signal(str)
    finished_work = Signal(object)
    #: ``(exc_type, message, traceback_text)``.
    #:
    #: 🔴 `message` IS `str(exc)` AND IT USED TO BE THROWN AWAY. Only the
    #: type name and the traceback were emitted, so the presenter could
    #: only match a four-entry table and everything else became
    #: "This step didn't finish. Try again." -- advice to retry an
    #: operation that could never succeed, while the raise site had
    #: already written the actionable sentence.
    #:
    #: ⛔ The presenter still shows the message VERBATIM only for
    #: `tnv.errors.OperatorFacingError`. Carrying it is not the same as
    #: displaying it, and the no-traceback rule is unchanged.
    failed = Signal(str, str, str)
    cancelled = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cancel_requested: bool = False

    def cancel(self) -> None:
        """Request cooperative cancellation. Subclasses that loop must
        call :meth:`should_cancel` at safe checkpoints and raise
        :class:`PipelineCancelled` to actually stop."""
        self._cancel_requested = True

    def should_cancel(self) -> bool:
        return self._cancel_requested

    def emit_log(self, message: str) -> None:
        self.log.emit(message)

    def emit_progress(self, percent: int) -> None:
        self.progress.emit(max(0, min(100, int(percent))))

    def execute(self) -> Any:
        raise NotImplementedError("PipelineWorker subclasses must implement execute()")

    def run(self) -> None:
        self.started_work.emit()
        try:
            result = self.execute()
        except PipelineCancelled:
            self.cancelled.emit()
            return
        except Exception as exc:
            self.failed.emit(
                type(exc).__name__, str(exc), traceback.format_exc()
            )
            return
        self.finished_work.emit(result)
