"""Output writers for ``tnv.audit_dashboard``.

PR α ships JSON. PR β adds CSV; PR δ may add PDF (deferred per the
memo's Q5 resolution).
"""
from __future__ import annotations

from tnv.audit_dashboard.outputs.csv import write_csv
from tnv.audit_dashboard.outputs.json import write_json

__all__ = ["write_csv", "write_json"]
