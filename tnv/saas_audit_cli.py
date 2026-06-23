"""``tnv saas-audit`` — query the SaaS backend audit_log table.

This is the operator-facing surface for the audit log emitted by
`terranova/backend/app/middleware/audit.py` (PR α of the audit-logging
arc; see `docs/scoping/audit-logging-arc-2026-06-23.md`). It is NOT
the per-site JSONL audit logger at ``tnv.audit_log`` — those are two
distinct surfaces with the same word in their names:

- ``tnv audit-dashboard`` queries operator-side JSONL files (drone
  flight events, ingest, ship). Module: ``tnv.audit_dashboard``.
- ``tnv saas-audit`` (this file) queries the SaaS backend's
  ``audit_log`` table (customer-app API mutations).

Subcommands (mirror the audit-arc memo's plan):
- ``tail [--n 50]`` — most recent N entries
- ``query --since <ts> --until <ts> [--resource-type T] [--action A] [--format json|csv]``
- ``show --id <bigserial-id>`` — single-entry drill-down

Configuration (env vars):
- ``TERRANOVA_API_URL`` — backend base URL (default ``http://localhost:8000``)
- ``TERRANOVA_API_TOKEN`` — Bearer token for the ``Authorization`` header.
  In dev mode this is ``dev-<email>``; in prod it's the operator's Clerk JWT.

Stdlib-only — no httpx / requests / pydantic dependency in tnv.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from tnv._cli_prog import resolve_prog


_DEFAULT_API_URL = "http://localhost:8000"
_DEFAULT_TAIL_N = 50


def _api_base() -> str:
    return os.environ.get("TERRANOVA_API_URL", _DEFAULT_API_URL).rstrip("/")


def _api_token() -> str | None:
    return os.environ.get("TERRANOVA_API_TOKEN")


def _http_get(path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    """GET <api_base><path>?params... with Authorization. Returns parsed JSON.

    Raises:
        SystemExit on auth missing / network failure / non-2xx response,
        with a human-readable message printed to stderr. The caller's
        rc is propagated.
    """
    token = _api_token()
    if not token:
        sys.stderr.write(
            "error: TERRANOVA_API_TOKEN not set. Export it before running\n"
            "       `tnv saas-audit ...`. In dev mode use `dev-<email>`;\n"
            "       in prod use your Clerk JWT.\n"
        )
        raise SystemExit(2)

    qs = "?" + urllib.parse.urlencode(params) if params else ""
    url = f"{_api_base()}{path}{qs}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        sys.stderr.write(
            f"error: backend returned {e.code} {e.reason}\n"
            f"       url: {url}\n"
        )
        try:
            sys.stderr.write(f"       body: {e.read().decode('utf-8', 'replace')}\n")
        except Exception:
            pass
        raise SystemExit(1) from e
    except urllib.error.URLError as e:
        sys.stderr.write(
            f"error: could not reach backend at {url}\n"
            f"       {e.reason}\n"
            "       Check TERRANOVA_API_URL and that the server is running.\n"
        )
        raise SystemExit(1) from e
    return json.loads(body)


def _emit(items: list[dict], fmt: str) -> None:
    """Write items to stdout in the chosen format. Default is JSON."""
    if fmt == "csv":
        if not items:
            return
        # Use the first item's keys as the column order — entries are
        # uniform (always emitted by the same middleware).
        cols = list(items[0].keys())
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for item in items:
            row = {k: ("" if v is None else json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in item.items()}
            w.writerow(row)
        sys.stdout.write(buf.getvalue())
    else:
        # Pretty JSON; one object per top-level entry.
        sys.stdout.write(json.dumps(items, indent=2, default=str) + "\n")


def _cmd_tail(args: argparse.Namespace) -> int:
    body = _http_get("/api/v1/audit-log", {"limit": str(args.n)})
    _emit(body["items"], args.format)
    return 0


def _cmd_query(args: argparse.Namespace) -> int:
    params: dict[str, str] = {"limit": str(args.limit)}
    if args.since:
        params["since"] = args.since
    if args.until:
        params["until"] = args.until
    if args.resource_type:
        params["resource_type"] = args.resource_type
    if args.action:
        params["action"] = args.action
    body = _http_get("/api/v1/audit-log", params)
    _emit(body["items"], args.format)
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    entry = _http_get(f"/api/v1/audit-log/{args.id}")
    sys.stdout.write(json.dumps(entry, indent=2, default=str) + "\n")
    return 0


def _picker() -> int:
    """Bare-call interactive picker mirroring `tnv wizard` / `tnv audit-dashboard`."""
    entries = [
        ("tail", "Most recent N entries (default 50)"),
        ("query", "Filter by time range / resource type / action"),
        ("show", "Drill down on one entry by id"),
    ]
    sys.stdout.write(
        "tnv saas-audit — query the SaaS backend audit_log table.\n"
        "Pick a subcommand:\n"
    )
    for idx, (name, summary) in enumerate(entries, start=1):
        sys.stdout.write(f"  {idx}. {name:8s}  {summary}\n")
    sys.stdout.write(
        "\nRe-run with the chosen subcommand, e.g. `tnv saas-audit tail`.\n"
        "Pass --help to any subcommand for its options.\n"
    )
    return 0


def cli(argv: list[str] | None = None) -> int:
    # Bare-call → picker (don't run argparse, which would error on missing
    # subcommand). Match the launcher's `--help` short-circuit pattern.
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        return _picker()
    if argv[0] in ("-h", "--help"):
        pass  # let argparse handle it

    parser = argparse.ArgumentParser(
        prog=resolve_prog("python -m tnv saas_audit_cli"),
        description=(
            "Query the SaaS backend audit_log table. NOT the per-site "
            "JSONL audit logger — see `tnv audit-dashboard` for that."
        ),
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    p_tail = subparsers.add_parser("tail", help="Most recent N entries.")
    p_tail.add_argument("--n", type=int, default=_DEFAULT_TAIL_N, help="How many entries (default 50, max 500).")
    p_tail.add_argument("--format", choices=("json", "csv"), default="json")

    p_query = subparsers.add_parser("query", help="Filter by time / resource / action.")
    p_query.add_argument("--since", help="ISO datetime lower bound (inclusive), e.g. 2026-06-01T00:00:00Z.")
    p_query.add_argument("--until", help="ISO datetime upper bound (inclusive).")
    p_query.add_argument("--resource-type", help="e.g. site, defect, inspection.")
    p_query.add_argument("--action", help="e.g. create, update, delete.")
    p_query.add_argument("--limit", type=int, default=_DEFAULT_TAIL_N, help="Page size (default 50, max 500).")
    p_query.add_argument("--format", choices=("json", "csv"), default="json")

    p_show = subparsers.add_parser("show", help="Drill down by audit entry id.")
    p_show.add_argument("--id", type=int, required=True, help="The BIGSERIAL id from `tnv saas-audit tail`.")

    args = parser.parse_args(argv)

    if args.subcommand == "tail":
        return _cmd_tail(args)
    if args.subcommand == "query":
        return _cmd_query(args)
    if args.subcommand == "show":
        return _cmd_show(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
