"""Operator-facing audit-log query surface (PR α of the audit-log
dashboard arc).

PR α ships the cross-site walker + JSON output + `query` subcommand.
PR β / γ / δ extend the package with saved-query persistence + CSV
output + nested-field filters + a meta-audit event. See
``docs/scoping/audit-dashboard-arc-2026-06-07.md`` for the full plan.

The dashboard is a read-only consumer of the per-site audit log at
``<repo_root>/sites/*/analysis/audit_log.jsonl``. It never emits
events itself in PR α (PR δ adds the ``audit_dashboard.query_run``
meta-audit). Tenant-isolation gate is applied at the walker level
per working-agreement #2 — see :func:`walker.walk_sites`.
"""
from __future__ import annotations

from tnv.audit_dashboard.query import run_query
from tnv.audit_dashboard.saved_queries import SavedQuery, load_queries
from tnv.audit_dashboard.walker import WalkResult, walk_sites

__all__ = [
    "SavedQuery",
    "WalkResult",
    "load_queries",
    "run_query",
    "walk_sites",
]
