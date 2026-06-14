"""``python -m tnv.audit_dashboard`` CLI dispatcher.

PR α ships one subcommand: ``query``. PR β adds ``run`` +
``list-queries``. PR γ extends ``query`` + ``run`` with
``--details.<path> <value>`` nested-field filters; PR δ adds the
meta-audit emit. The dispatcher is already plural so future
subcommands are purely additive.

``--details.<path>`` is parsed via a sys.argv pre-pass because
argparse doesn't natively support arbitrary ``--<prefix>.*`` flag
names; see :func:`_extract_details_filters` for the splice.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from tnv._cli_prog import resolve_prog
from tnv.audit_dashboard.outputs import write_csv, write_json
from tnv.audit_dashboard.query import run_query
from tnv.audit_dashboard.saved_queries import SavedQuery, load_queries
from tnv.audit_dashboard.walker import WalkMetadata, walk_sites
from tnv.audit_log import emit_platform_event


#: Stale-tenant warning threshold. Single-tenant queries against a
#: tenant whose audit log hasn't been touched in this many days raise
#: a CLI warning so operators spot abandoned sites in fleet review.
_STALE_TENANT_DAYS = 90


def cli(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(
        prog=resolve_prog("python -m tnv.audit_dashboard"),
        description=(
            "Operator-facing audit-log query surface. Walks "
            "<repo_root>/sites/*/analysis/audit_log.jsonl, applies "
            "tenant isolation + the supplied filters, and writes a "
            "structured result to stdout (or --out)."
        ),
            epilog=(
            "See docs/scoping/audit-dashboard-arc-2026-06-07.md for the\n"
            "arc's roadmap. Planned future surfaces (not yet shipped):\n"
            "  audit_dashboard.query_run meta-audit event (PR delta)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        description=(
            "Run `python -m tnv.audit_dashboard <subcommand> --help` "
            "for the per-subcommand options. Or run with no subcommand "
            "to launch the interactive picker."
        ),
    )

    query_parser = subparsers.add_parser(
        "query",
        help=(
            "Run an ad-hoc cross-site audit-log query and write the "
            "result to stdout (or --out)."
        ),
        description=(
            "Apply key=value filters across every site's "
            "audit_log.jsonl, with tenant isolation enforced by "
            "default. Requires --tenant <slug> OR --cross-tenant; the "
            "v1 CLI does not auto-discover the tenant for safety."
        ),
    )
    _add_query_args(query_parser)

    run_parser = subparsers.add_parser(
        "run",
        help=(
            "Execute a saved query from config/audit_queries.toml "
            "(or customers/<slug>/audit_queries.toml)."
        ),
        description=(
            "Load the saved-query catalog, look up <name>, and run "
            "with the persisted filter values. Pass --customer <slug> "
            "to layer the customer-level catalog on top of the "
            "platform-level one (customer entries shadow platform "
            "entries on name collision)."
        ),
    )
    run_parser.add_argument(
        "name", type=str,
        help="Name of the saved query to run.",
    )
    run_parser.add_argument(
        "--customer", type=str, default=None,
        help=(
            "Customer slug; layers customers/<slug>/audit_queries.toml "
            "on top of the platform catalog."
        ),
    )
    _add_query_args(run_parser, include_filter_args=False)

    list_parser = subparsers.add_parser(
        "list-queries",
        help="Print the saved-query catalog.",
        description=(
            "Walks config/audit_queries.toml + (when --customer is "
            "set) customers/<slug>/audit_queries.toml and prints the "
            "catalog. Customer-level shadows platform-level on name "
            "collision."
        ),
    )
    list_parser.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help="Repository root containing the config/ directory.",
    )
    list_parser.add_argument(
        "--customer", type=str, default=None,
        help="Customer slug; layers the customer catalog on top.",
    )

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    details_filters, residual = _extract_details_filters(raw_argv)

    try:
        args = parser.parse_args(residual)
    except SystemExit as exc:
        # argparse calls parser.error → SystemExit; let it bubble up
        # for the standard CLI behaviour. We catch only so an embedding
        # caller passing argv= can observe the exit code rather than
        # having the process die mid-test.
        raise exc

    args.details_filters = details_filters

    if args.subcommand is None:
        return _run_picker()
    if args.subcommand == "query":
        return _run_query_subcommand(args)
    if args.subcommand == "run":
        return _run_saved_query_subcommand(args)
    if args.subcommand == "list-queries":
        if details_filters:
            print(
                "error: --details.<path> not valid on list-queries.",
                file=sys.stderr,
            )
            return 2
        return _list_queries_subcommand(args)

    parser.error(f"unknown subcommand: {args.subcommand}")
    return 2


def _extract_details_filters(
    argv: list[str],
) -> tuple[dict[str, str], list[str]]:
    """Pre-pass extraction of ``--details.<path> <value>`` flag pairs.

    argparse doesn't support arbitrary ``--<prefix>.*`` flag names
    natively (the action namespace is bound at add_argument time +
    every flag is a fixed string). Scan the raw argv for tokens
    starting with ``--details.`` + take the next token as the value;
    splice both out before handing the residual to argparse.

    Returns ``(filters_dict, residual_argv)``. On repeated paths, the
    last one wins (matches argparse's last-flag-wins convention for
    optional flags).
    """
    filters: dict[str, str] = {}
    residual: list[str] = []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token.startswith("--details."):
            path = token[len("--details."):]
            if not path:
                raise SystemExit(
                    "error: --details. requires a dotted path "
                    "(e.g. --details.blocked true)."
                )
            if i + 1 >= len(argv):
                raise SystemExit(
                    f"error: {token} requires a value."
                )
            filters[path] = argv[i + 1]
            i += 2
            continue
        residual.append(token)
        i += 1
    return filters, residual


def _add_query_args(
    p: argparse.ArgumentParser, *, include_filter_args: bool = True,
) -> None:
    """Add the tenant + output args (always) and the filter args
    (default; ``run`` subcommand sets ``include_filter_args=False``
    since filters come from the saved query)."""
    p.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help=(
            "Repository root containing the sites/ directory. "
            "Defaults to the current working directory."
        ),
    )
    p.add_argument(
        "--tenant", type=str, default=None,
        help=(
            "Tenant slug to filter sites by. Required unless "
            "--cross-tenant is passed."
        ),
    )
    p.add_argument(
        "--cross-tenant", action="store_true",
        help=(
            "Walk every site regardless of tenant. Requires --operator "
            "<slug> so the PR δ meta-audit can attribute the query."
        ),
    )
    p.add_argument(
        "--operator", type=str, default="",
        help=(
            "Operator slug authoring this query. Required with "
            "--cross-tenant. Recorded by the PR δ meta-audit emit."
        ),
    )
    p.add_argument(
        "--format", type=str, default="json", choices=("json", "csv"),
        help=(
            "Output format. JSON is self-describing (carries query + "
            "metadata envelope); CSV is one row per result event with "
            "a stable, alphabetically-sorted column ordering for "
            "diff-clean Excel exports."
        ),
    )
    p.add_argument(
        "--out", type=Path, default=None,
        help=(
            "Write the result to this path instead of stdout. "
            "Parent directories are created."
        ),
    )
    if not include_filter_args:
        return
    p.add_argument(
        "--event-type", type=str, default=None,
        help="Filter to events with this exact event_type.",
    )
    p.add_argument(
        "--domain", type=str, default=None,
        help=(
            "Filter to events in this domain "
            "(methane / solar / substation / agriculture / "
            "frontend / platform)."
        ),
    )
    p.add_argument(
        "--severity-min", type=str, default=None,
        choices=("info", "notice", "warning", "error", "critical"),
        help="Filter to events at or above this severity.",
    )
    p.add_argument(
        "--since", type=str, default=None,
        help=(
            "Filter to events at or after this ISO 8601 timestamp "
            "(date-only like 2026-05-01 is accepted; treated as "
            "midnight UTC)."
        ),
    )


def _run_query_subcommand(args) -> int:
    rc = _validate_tenant_args(args)
    if rc != 0:
        return rc

    since_dt = _resolve_since(args.since)
    if args.since and since_dt is None:
        return 2

    return _execute_and_write(
        repo_root=args.repo_root,
        tenant=args.tenant,
        cross_tenant=args.cross_tenant,
        operator=args.operator,
        event_type=args.event_type,
        domain=args.domain,
        severity_min=args.severity_min,
        since_dt=since_dt,
        since_raw=args.since,
        details_filters=args.details_filters,
        output_format=args.format,
        out_path=args.out,
        query_name=None,
    )


def _run_saved_query_subcommand(args) -> int:
    rc = _validate_tenant_args(args)
    if rc != 0:
        return rc

    catalog = load_queries(args.repo_root, customer_slug=args.customer)
    if args.name not in catalog:
        print(
            f"error: saved query {args.name!r} not found. Run "
            "`python -m tnv.audit_dashboard list-queries` to see the "
            "catalog.",
            file=sys.stderr,
        )
        return 2

    saved = catalog[args.name]
    since_dt = _resolve_since(saved.since)
    if saved.since and since_dt is None:
        print(
            f"error: saved query {args.name!r} has unparseable "
            f"since={saved.since!r}.",
            file=sys.stderr,
        )
        return 2

    # CLI --details.<path> flags overlay the saved query's details
    # (last-flag-wins; the operator can tighten a saved query at run
    # time without editing the TOML).
    merged_details: dict[str, str] = dict(saved.details)
    merged_details.update(args.details_filters)

    return _execute_and_write(
        repo_root=args.repo_root,
        tenant=args.tenant,
        cross_tenant=args.cross_tenant,
        operator=args.operator,
        event_type=saved.event_type,
        domain=saved.domain,
        severity_min=saved.severity_min,
        since_dt=since_dt,
        since_raw=saved.since,
        details_filters=merged_details,
        output_format=args.format,
        out_path=args.out,
        query_name=saved.name,
    )


def _list_queries_subcommand(args) -> int:
    catalog = load_queries(args.repo_root, customer_slug=args.customer)
    if not catalog:
        print(
            "no saved queries found. Define them in "
            "config/audit_queries.toml (or "
            "customers/<slug>/audit_queries.toml when --customer is "
            "set).",
        )
        return 0

    # Sort for diff-clean output across runs.
    for name in sorted(catalog):
        q = catalog[name]
        print(f"{name}  [{q.source}]")
        if q.description:
            print(f"  description    {q.description}")
        if q.event_type:
            print(f"  event_type     {q.event_type}")
        if q.domain:
            print(f"  domain         {q.domain}")
        if q.severity_min:
            print(f"  severity_min   {q.severity_min}")
        if q.since:
            print(f"  since          {q.since}")
        if q.details:
            print(
                "  details        "
                + ", ".join(f"{k}={v}" for k, v in sorted(q.details.items()))
            )
    return 0


def _validate_tenant_args(args) -> int:
    if not args.cross_tenant and not args.tenant:
        print(
            "error: pass --tenant <slug> or --cross-tenant. The v1 CLI "
            "does not auto-discover the tenant; pick one explicitly.",
            file=sys.stderr,
        )
        return 2
    if args.cross_tenant and not args.operator.strip():
        print(
            "error: --cross-tenant requires --operator <slug> so the "
            "meta-audit can attribute the query.",
            file=sys.stderr,
        )
        return 2
    return 0


def _resolve_since(raw: str | None) -> datetime | None:
    if not raw:
        return None
    parsed = _parse_since(raw)
    if parsed is None:
        print(
            f"error: --since {raw!r} is not a parseable ISO 8601 "
            "date/datetime.",
            file=sys.stderr,
        )
    return parsed


def _execute_and_write(
    *,
    repo_root: Path,
    tenant: str | None,
    cross_tenant: bool,
    operator: str,
    event_type: str | None,
    domain: str | None,
    severity_min: str | None,
    since_dt: datetime | None,
    since_raw: str | None,
    details_filters: dict[str, str] | None,
    output_format: str,
    out_path: Path | None,
    query_name: str | None,
) -> int:
    metadata = WalkMetadata()
    aggregated: list[dict] = []
    for walk_result in walk_sites(
        repo_root,
        tenant=tenant,
        cross_tenant=cross_tenant,
        metadata=metadata,
    ):
        aggregated.extend(walk_result.events)

    # Stale-tenant warning (single-tenant queries only — cross-tenant
    # staleness is per-tenant + would over-flag).
    if not cross_tenant and tenant:
        _maybe_warn_stale_tenant(tenant, aggregated)

    filtered = run_query(
        aggregated,
        event_type=event_type,
        domain=domain,
        severity_min=severity_min,
        since=since_dt,
        details_filters=details_filters,
    )

    if output_format == "csv":
        write_csv(events=filtered, out=out_path)
    else:
        write_json(
            events=filtered,
            query={
                "name": query_name,
                "event_type": event_type,
                "domain": domain,
                "severity_min": severity_min,
                "since": since_raw,
                "details": dict(details_filters or {}),
            },
            metadata=metadata,
            cross_tenant=cross_tenant,
            tenant=tenant,
            out=out_path,
        )

    # Meta-audit emit — PR δ. Closes the loop that reading the audit
    # log is itself a compliance-relevant action. Always emits (no
    # `--no-audit` opt-out per Q2 resolution); best-effort wrap so
    # an emit failure never aborts the dashboard run after the
    # operator-facing output has already landed.
    try:
        emit_platform_event(
            repo_root,
            event_type="audit_dashboard.query_run",
            severity="info",
            actor="tnv.audit_dashboard.cli",
            tenant_id=tenant if tenant else "_all",
            details={
                "query_name": query_name or "_adhoc",
                "event_type_filter": event_type,
                "domain_filter": domain,
                "severity_min_filter": severity_min,
                "since_filter": since_raw,
                "details_filters": dict(details_filters or {}),
                "cross_tenant": cross_tenant,
                "tenant_filter": tenant if tenant else "_all",
                "operator": operator,
                "output_format": output_format,
                "result_count": len(filtered),
                "sites_walked": metadata.sites_walked,
                "sites_with_audit_log": metadata.sites_with_audit_log,
                "tenant_mismatch_skipped": metadata.tenant_mismatch_skipped,
            },
        )
    except Exception:  # pragma: no cover — emit is itself defensive
        # emit_platform_event is best-effort by docstring contract;
        # this except is defence-in-depth in case a future refactor
        # ever lets an exception through. Log + continue.
        sys.stderr.write(
            "warning: audit_dashboard.query_run meta-audit emit failed; "
            "dashboard run continues.\n"
        )

    return 0


def _maybe_warn_stale_tenant(tenant: str, events: list[dict]) -> None:
    """Print a CLI warning when the queried tenant's audit log hasn't
    been touched in > _STALE_TENANT_DAYS.

    Empty event list means either a brand-new tenant or one whose
    sites have no audit logs yet — both are non-stale (we'd be
    warning about a noop). Unparseable timestamps are skipped per
    the rest of the engine's best-effort posture.
    """
    if not events:
        return
    latest: datetime | None = None
    for event in events:
        ts_raw = event.get("timestamp_utc")
        if not ts_raw:
            continue
        try:
            ev_ts = datetime.fromisoformat(str(ts_raw))
        except (ValueError, TypeError):
            continue
        if ev_ts.tzinfo is None:
            ev_ts = ev_ts.replace(tzinfo=timezone.utc)
        if latest is None or ev_ts > latest:
            latest = ev_ts
    if latest is None:
        return

    now = datetime.now(timezone.utc)
    age_days = (now - latest).days
    if age_days > _STALE_TENANT_DAYS:
        sys.stderr.write(
            f"warning: tenant {tenant!r} has no audit-log activity in "
            f"the last {age_days} days (last event {latest.isoformat()}). "
            "Sites may be abandoned; verify with the platform owner "
            "before relying on this query for compliance review.\n"
        )


def _parse_since(raw: str) -> datetime | None:
    """Parse the ``--since`` CLI argument.

    Accepts date-only (``2026-05-01``) and full ISO 8601 timestamps.
    Date-only is treated as midnight UTC; naive datetimes are stamped
    UTC. Returns ``None`` on unparseable input so the CLI can fail
    fast with a useful error.
    """
    try:
        out = datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        return None
    if out.tzinfo is None:
        out = out.replace(tzinfo=timezone.utc)
    return out


#: Bare-call picker entries — mirrors PR #135's wizard-level
#: pattern. Each row is (subcommand, summary, next-command hint,
#: walkthrough). A drift-guard test asserts the subcommands here
#: match the argparse subparsers list so a future audit-dashboard
#: feature can't ship without updating the picker.
_PICKER_TABLE: tuple[tuple[str, str, str, str], ...] = (
    (
        "list-queries",
        "Print the saved-query catalog (start here if you don't know "
        "the query schema yet)",
        "python -m tnv.audit_dashboard list-queries",
        "docs/operator/audit-dashboard.md",
    ),
    (
        "query",
        "Run an ad-hoc cross-site audit-log query (requires --tenant "
        "OR --cross-tenant)",
        "python -m tnv.audit_dashboard query --tenant <slug>",
        "docs/operator/audit-dashboard.md",
    ),
    (
        "run",
        "Execute a saved query from config/audit_queries.toml by name",
        "python -m tnv.audit_dashboard run <name> --tenant <slug>",
        "docs/operator/audit-dashboard.md",
    ),
)


def _format_picker_menu() -> str:
    """Render the bare-call decision table.

    Pure function so tests assert on the rendered text without
    touching stdin / stdout.
    """
    lines = ["", "Which audit-dashboard command? Pick by number:", ""]
    for idx, (name, summary, _next_cmd, _walkthrough) in enumerate(
        _PICKER_TABLE, start=1,
    ):
        lines.append(f"  {idx}. {name:<13} - {summary}")
    lines.append("")
    lines.append(
        "See docs/operator/audit-dashboard.md for the full operator "
        "walkthrough."
    )
    lines.append("")
    return "\n".join(lines)


def _resolve_pick(raw: str) -> tuple[str, str, str] | None:
    """Match operator input against the picker table.

    Accepts either a number (``1``..``len(_PICKER_TABLE)``) or a
    case-insensitive subcommand name (``query`` / ``run`` /
    ``list-queries``). Returns ``(subcommand, next_cmd_hint,
    walkthrough)`` or ``None`` if the input doesn't match.
    """
    raw = raw.strip()
    if not raw:
        return None
    if raw.isdigit():
        idx = int(raw)
        if 1 <= idx <= len(_PICKER_TABLE):
            name, _summary, next_cmd, walkthrough = _PICKER_TABLE[idx - 1]
            return name, next_cmd, walkthrough
        return None
    lowered = raw.lower()
    for name, _summary, next_cmd, walkthrough in _PICKER_TABLE:
        if name == lowered:
            return name, next_cmd, walkthrough
    return None


def _run_picker() -> int:
    """Bare-call entrypoint — mirrors wizard cli's picker (PR #135).

    Resolved 2026-06-14 second newcomer polish pass: previously the
    audit-dashboard argparse required a subcommand, so a newcomer
    typing ``tnv audit-dashboard`` (no subcommand) hit "the following
    arguments are required: subcommand" and exited. Now the bare
    call opens an interactive picker mirroring how `tnv wizard` and
    bare `tnv` behave. The picker prints the exact next command for
    the chosen subcommand so the operator copy-pastes verbatim.
    """
    print(_format_picker_menu())
    while True:
        try:
            raw = input("> ")
        except (EOFError, KeyboardInterrupt):
            print("\nno selection; exiting.", file=sys.stderr)
            return 130
        pick = _resolve_pick(raw)
        if pick is None:
            print(
                "invalid pick - type a number 1-{n} or one of: "
                "{names}.".format(
                    n=len(_PICKER_TABLE),
                    names=" / ".join(name for name, *_ in _PICKER_TABLE),
                ),
                file=sys.stderr,
            )
            continue
        _name, next_cmd, walkthrough = pick
        print()
        print(f"Next: {next_cmd}")
        print(f"        (see {walkthrough})")
        return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
