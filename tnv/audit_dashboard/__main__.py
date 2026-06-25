"""Audit-dashboard CLI entry point.

Reachable two ways:
  tnv audit-dashboard ...               # operator launcher (preferred)
  python -m tnv.audit_dashboard ...     # direct module invocation (debugging)

Both paths resolve to the same `cli()` dispatcher; the `resolve_prog`
helper picks the right form for `usage:` output via the TNV_CLI_PROG
env var the launcher sets.
"""
from __future__ import annotations

from tnv.audit_dashboard.cli import cli


if __name__ == "__main__":
    raise SystemExit(cli())
