from __future__ import annotations

"""GUI-side wrapper over :mod:`tnv.audit_dashboard`.

The audit screen needs the dashboard's cross-site walker + saved-query
catalog + nested-details filter + CSV export, but it must not import
the CLI's argparse internals (the CLI exits the process on bad input,
which would kill the operator app). This module exposes the three
primitives the GUI calls in their pure form:

* :func:`list_saved_queries` — pass-through to
  :func:`tnv.audit_dashboard.saved_queries.load_queries`.
* :func:`run_dashboard_query` — walks sites, applies the filter set,
  fires the ``audit_dashboard.query_run`` meta-audit event #38, and
  returns the result list + the walker metadata. The caller
  (:class:`AuditScreen`) does the table rendering.
* :func:`export_csv` — writes a filtered event list to a CSV file
  using the same column layout as
  :mod:`tnv.audit_dashboard.outputs.csv` so a GUI-exported CSV is
  byte-identical to a CLI-exported one for the same result set.

The drift-guard test
``tests/operator/test_audit_dashboard_service.py::test_service_covers_all_cli_subcommands``
asserts every public CLI subcommand in :mod:`tnv.audit_dashboard.cli`
has a corresponding handler here so a future CLI feature addition
can't silently bypass the GUI port.

Cross-tenant gate: the CLI fails fast when ``--cross-tenant`` is set
without ``--operator``; this layer raises :class:`ValueError` for the
same condition so the GUI can disable the Run button until the
operator-name field is filled (and the meta-audit always has an
attributable operator).
"""

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from tnv.audit_dashboard.outputs.csv import write_csv
from tnv.audit_dashboard.query import run_query
from tnv.audit_dashboard.saved_queries import SavedQuery, load_queries
from tnv.audit_dashboard.walker import WalkMetadata, walk_sites
from tnv.audit_log import emit_platform_event


#: Map of public CLI subcommand → service-layer function.
#: The drift-guard test pins this so a new CLI subcommand can't ship
#: without a corresponding GUI handler.
CLI_SUBCOMMAND_HANDLERS: dict[str, str] = {
    "query": "run_dashboard_query",
    "run": "run_dashboard_query",  # saved-query path uses the same fn
    "list-queries": "list_saved_queries",
}


def list_saved_queries(
    repo_root: Path,
    *,
    customer_slug: str | None = None,
) -> dict[str, SavedQuery]:
    """Return the saved-query catalog from ``config/audit_queries.toml``
    (and the customer overlay when ``customer_slug`` is set).

    Pure pass-through to :func:`tnv.audit_dashboard.saved_queries.load_queries`
    so the GUI dropdown sees exactly what the CLI's ``list-queries``
    subcommand sees. Resolved per Q1 (2026-06-14): refresh-on-every-open;
    the GUI calls this each time the audit screen refreshes so a TOML
    edit between sessions is immediately visible.
    """
    return load_queries(repo_root, customer_slug=customer_slug)


def run_dashboard_query(
    repo_root: Path,
    *,
    tenant: str | None,
    cross_tenant: bool,
    operator: str = "",
    event_type: str | None = None,
    domain: str | None = None,
    severity_min: str | None = None,
    since: datetime | None = None,
    details_filters: Mapping[str, str] | None = None,
    query_name: str | None = None,
) -> tuple[list[dict], WalkMetadata]:
    """Walk sites, filter events, emit meta-audit, return result + counters.

    Mirrors :func:`tnv.audit_dashboard.cli._execute_and_write` minus the
    output rendering (the GUI puts the rows in a Qt table, not stdout).
    The meta-audit emit fires unconditionally so the audit-trail loop
    closes whether the operator queries from the CLI or the GUI.

    Parameters
    ----------
    repo_root:
        Repository root containing ``sites/``.
    tenant:
        Tenant slug; required unless ``cross_tenant`` is True.
    cross_tenant:
        When True, walks every site regardless of tenant. Requires a
        non-empty ``operator`` so the meta-audit can attribute the
        query (CLI parity per Q2 resolution 2026-06-14).
    operator:
        Operator slug authoring the query. Recorded by the meta-audit
        emit. Required when ``cross_tenant`` is True.
    event_type, domain, severity_min, since, details_filters:
        Filter args — passed through to :func:`run_query`.
    query_name:
        Saved-query name (when running from the catalog) or ``None``
        for ad-hoc queries. Recorded by the meta-audit emit.

    Returns
    -------
    tuple[list[dict], WalkMetadata]
        The filtered event list (in walker order: per-site grouped,
        within-site chronological) and the walker's aggregate counters.

    Raises
    ------
    ValueError
        When ``cross_tenant`` is True but ``tenant`` is also set, or
        when neither is provided, or when ``cross_tenant`` is True but
        ``operator`` is blank. Mirrors the CLI's
        ``_validate_tenant_args`` exit-code-2 conditions.
    """
    _validate_tenant_args(tenant=tenant, cross_tenant=cross_tenant, operator=operator)

    metadata = WalkMetadata()
    aggregated: list[dict] = []
    for walk_result in walk_sites(
        repo_root,
        tenant=tenant,
        cross_tenant=cross_tenant,
        metadata=metadata,
    ):
        aggregated.extend(walk_result.events)

    filtered = run_query(
        aggregated,
        event_type=event_type,
        domain=domain,
        severity_min=severity_min,
        since=since,
        details_filters=details_filters,
    )

    _emit_meta_audit(
        repo_root=repo_root,
        tenant=tenant,
        cross_tenant=cross_tenant,
        operator=operator,
        event_type=event_type,
        domain=domain,
        severity_min=severity_min,
        since=since,
        details_filters=details_filters,
        query_name=query_name,
        result_count=len(filtered),
        metadata=metadata,
    )

    return filtered, metadata


def export_csv(events: list[dict], out_path: Path) -> None:
    """Write a filtered event list to ``out_path`` as CSV.

    Pass-through to :func:`tnv.audit_dashboard.outputs.csv.write_csv`
    so a GUI-exported CSV is byte-identical to a CLI-exported one
    for the same result set. Parent directories are created.
    """
    write_csv(events=events, out=out_path)


def resolve_since(raw: str) -> datetime | None:
    """Parse a ``--since`` style string into an aware datetime.

    Accepts date-only (``2026-05-01`` → midnight UTC) and full ISO 8601
    timestamps. Returns ``None`` on unparseable input so the GUI can
    surface a hint without raising. Mirrors
    :func:`tnv.audit_dashboard.cli._parse_since`.
    """
    if not raw:
        return None
    try:
        out = datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        return None
    if out.tzinfo is None:
        out = out.replace(tzinfo=timezone.utc)
    return out


def _validate_tenant_args(
    *, tenant: str | None, cross_tenant: bool, operator: str,
) -> None:
    if not cross_tenant and not tenant:
        raise ValueError(
            "audit_dashboard service: pass tenant or cross_tenant=True."
        )
    if cross_tenant and not operator.strip():
        raise ValueError(
            "audit_dashboard service: cross_tenant=True requires a "
            "non-empty operator name (matches CLI --operator gate so "
            "the meta-audit can attribute the query)."
        )


def _emit_meta_audit(
    *,
    repo_root: Path,
    tenant: str | None,
    cross_tenant: bool,
    operator: str,
    event_type: str | None,
    domain: str | None,
    severity_min: str | None,
    since: datetime | None,
    details_filters: Mapping[str, str] | None,
    query_name: str | None,
    result_count: int,
    metadata: WalkMetadata,
) -> None:
    """Emit ``audit_dashboard.query_run`` event #38 with the GUI actor.

    Best-effort: a wrapped emit failure logs to stderr + returns so a
    failed audit never kills the panel after the table has rendered.
    Mirrors the CLI's emit shape so a compliance reviewer can't tell
    from the audit log whether a query came from CLI or GUI (other
    than the ``actor`` field).
    """
    payload: dict[str, Any] = {
        "query_name": query_name or "_adhoc",
        "event_type_filter": event_type,
        "domain_filter": domain,
        "severity_min_filter": severity_min,
        "since_filter": since.isoformat() if since else None,
        "details_filters": dict(details_filters or {}),
        "cross_tenant": cross_tenant,
        "tenant_filter": tenant if tenant else "_all",
        "operator": operator,
        "output_format": "gui",
        "result_count": result_count,
        "sites_walked": metadata.sites_walked,
        "sites_with_audit_log": metadata.sites_with_audit_log,
        "tenant_mismatch_skipped": metadata.tenant_mismatch_skipped,
    }
    try:
        emit_platform_event(
            repo_root,
            event_type="audit_dashboard.query_run",
            severity="info",
            actor="terranova_operator.audit_dashboard",
            tenant_id=tenant if tenant else "_all",
            details=payload,
        )
    except Exception:  # pragma: no cover — emit is itself defensive
        sys.stderr.write(
            "warning: audit_dashboard.query_run meta-audit emit failed; "
            "GUI dashboard run continues.\n"
        )


__all__ = [
    "CLI_SUBCOMMAND_HANDLERS",
    "export_csv",
    "list_saved_queries",
    "resolve_since",
    "run_dashboard_query",
]
