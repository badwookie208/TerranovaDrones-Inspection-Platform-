from __future__ import annotations

"""Worker thread wrapping :func:`tnv.ingest.audit_folder`.

The audit is reasonably fast (seconds for a typical M3T flight: a few
hundred frames), so this worker does not stream incremental progress —
it emits one ``log`` line on start, runs the audit on the thread, and
emits ``finished_work(IngestReport)`` on success. The wizard page
displays issues / warnings from the returned report.

The audit_folder call is pure Python (exifread + filesystem walk) so
no subprocess / rasterio.open() is involved here. That keeps the
worker simple and easy to test.
"""

from pathlib import Path

from tnv.ingest import IngestReport, audit_folder

from terranova_operator.workers.base import PipelineWorker


class IngestWorker(PipelineWorker):
    def __init__(self, folder: Path, parent=None) -> None:
        super().__init__(parent)
        self._folder = Path(folder)

    def execute(self) -> IngestReport:
        self.emit_log(f"Auditing flight folder: {self._folder}")
        report = audit_folder(self._folder)
        self.emit_log(
            f"Visible: {report.visible_count}, Thermal: {report.thermal_count}, "
            f"Passed: {report.passed}"
        )
        if report.issues:
            for issue in report.issues:
                self.emit_log(f"ISSUE: {issue}")
        if report.warnings:
            for warning in report.warnings:
                self.emit_log(f"WARNING: {warning}")
        return report
