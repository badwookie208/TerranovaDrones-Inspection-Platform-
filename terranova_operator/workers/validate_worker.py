from __future__ import annotations

"""Worker thread wrapping :func:`tnv.validate.validate_ortho`.

``validate_ortho`` opens the GeoTIFF via rasterio and inspects bands /
dtype / temperature distribution. The actual numpy / rasterio work is
small (a single windowed read) but I/O latency on first open can be
hundreds of milliseconds on slow disks, so it runs off the UI thread.
"""

from pathlib import Path

from tnv.validate import ValidationResult, validate_ortho

from terranova_operator.workers.base import PipelineWorker


class ValidateWorker(PipelineWorker):
    def __init__(self, ortho_path: Path, parent=None) -> None:
        super().__init__(parent)
        self._ortho_path = Path(ortho_path)

    def execute(self) -> ValidationResult:
        self.emit_log(f"Validating radiometric ortho: {self._ortho_path}")
        result = validate_ortho(self._ortho_path)
        self.emit_log(f"Result: {'PASS' if result.passed else 'FAIL'}")
        if result.issues:
            for issue in result.issues:
                self.emit_log(f"ISSUE: {issue}")
        if result.warnings:
            for warning in result.warnings:
                self.emit_log(f"WARNING: {warning}")
        return result
