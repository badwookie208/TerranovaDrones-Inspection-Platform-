"""``python -m tnv.audit_dashboard`` CLI dispatcher.

PR α ships one subcommand: ``query``. PR β adds ``run`` +
``list-queries``; PR γ extends ``query`` with ``--details.<path>``
filters; PR δ adds the meta-audit emit. The dispatcher is already
plural so future subcommands are purely additive.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from tnv.audit_dashboard.outputs import write_json
from tnv.audit_dashboard.query import run_query
from tnv.audit_dashboard.walker import WalkMetadata, walk_sites


def cli(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(
        prog="python -m tnv.audit_dashboard",
        description=(
            "Operator-facing audit-log query surface. Walks "
            "<repo_root>/sites/*/analysis/audit_log.jsonl, applies "
            "tenant isolation + the supplied filters, and writes a "
            "structured result to stdout (or --out)."
        ),
        epilog=(
            "Planned future subcommands (not yet shipped):\n"
            "  run           Execute a saved query from\n"
            "                config/audit_queries.toml (PR beta).\n"
            "  list-queries  Print the saved-query catalog (PR beta).\n"
            "\n"
            "See docs/scoping/audit-dashboard-arc-2026-06-07.md for the\n"
            "arc's roadmap."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="subcommand", required=True,
        title="subcommands",
        description=(
            "Run `python -m tnv.audit_dashboard <subcommand> --help` "
            "for the per-subcommand options."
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

    args = parser.parse_args(argv)

    if args.subcommand == "query":
        return _run_query_subcommand(args)

    parser.error(f"unknown subcommand: {args.subcommand}")
    return 2


def _add_query_args(p: argparse.ArgumentParser) -> None:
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
    p.add_argument(
        "--out", type=Path, default=None,
        help=(
            "Write the JSON result to this path instead of stdout. "
            "Parent directories are created."
        ),
    )


def _run_query_subcommand(args) -> int:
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

    since_dt: datetime | None = None
    if args.since:
        since_dt = _parse_since(args.since)
        if since_dt is None:
            print(
                f"error: --since {args.since!r} is not a parseable ISO "
                "8601 date/datetime.",
                file=sys.stderr,
            )
            return 2

    metadata = WalkMetadata()
    aggregated: list[dict] = []
    for walk_result in walk_sites(
        args.repo_root,
        tenant=args.tenant,
        cross_tenant=args.cross_tenant,
        metadata=metadata,
    ):
        aggregated.extend(walk_result.events)

    filtered = run_query(
        aggregated,
        event_type=args.event_type,
        domain=args.domain,
        severity_min=args.severity_min,
        since=since_dt,
    )

    write_json(
        events=filtered,
        query={
            "event_type": args.event_type,
            "domain": args.domain,
            "severity_min": args.severity_min,
            "since": args.since,
        },
        metadata=metadata,
        cross_tenant=args.cross_tenant,
        tenant=args.tenant,
        out=args.out,
    )
    return 0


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


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
