"""``python -m tnv.audit_dashboard`` entry point."""
from __future__ import annotations

from tnv.audit_dashboard.cli import cli


if __name__ == "__main__":
    raise SystemExit(cli())
