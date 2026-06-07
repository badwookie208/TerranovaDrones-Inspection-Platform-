"""``python -m tnv.wizard`` CLI dispatcher.

PR α ships one subcommand: ``preflight``. The dispatcher is
already plural so future arcs add ``site`` / ``customer`` / etc.
without restructuring.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tnv.wizard",
        description="Operator wizards for guided TOML editing.",
    )
    subparsers = parser.add_subparsers(
        dest="subcommand", required=True,
        title="subcommands",
    )

    preflight_parser = subparsers.add_parser(
        "preflight",
        help="Pre-flight gate wizard — fill the [pre_flight_gate] + "
             "[acquisition] blocks from the paper PRE-FLIGHT-INTAKE form.",
    )
    preflight_parser.add_argument(
        "site_dir", type=Path,
        help="Site directory (must contain site.toml).",
    )
    preflight_parser.add_argument(
        "--allow-noncompliant",
        action="store_true",
        help="Permit the wizard to mark the checklist complete even when "
             "IEC §6.2 thresholds fail. Requires --bypass-reason.",
    )
    preflight_parser.add_argument(
        "--bypass-reason",
        default="",
        help="Why the IEC §6.2 override was authorized. Required with "
             "--allow-noncompliant; recorded to the audit log.",
    )

    args = parser.parse_args(argv)

    if args.subcommand == "preflight":
        return _run_preflight(args)

    parser.error(f"unknown subcommand: {args.subcommand}")
    return 2


def _run_preflight(args) -> int:
    from tnv.audit_log import emit as audit_emit
    from tnv.wizard.preflight import run_wizard

    if args.allow_noncompliant and not args.bypass_reason.strip():
        print(
            "error: --allow-noncompliant requires --bypass-reason",
            file=sys.stderr,
        )
        return 2

    if not args.site_dir.is_dir():
        print(
            f"error: site_dir is not a directory: {args.site_dir}",
            file=sys.stderr,
        )
        return 2

    try:
        result = run_wizard(
            args.site_dir,
            allow_noncompliant=args.allow_noncompliant,
            bypass_reason=args.bypass_reason,
            audit_emit=audit_emit,
        )
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nwizard aborted; nothing written.", file=sys.stderr)
        return 130

    if not result.written:
        print(
            "\nSTOP: do not fly — IEC §6.2 thresholds not satisfied.",
            file=sys.stderr,
        )
        for failure in result.iec_validation.failures:
            print(f"  - {failure}", file=sys.stderr)
        print(
            "\nTo proceed anyway (e.g. winter capacity check; non-PV-grade "
            "inspection), re-run with:\n  --allow-noncompliant --bypass-reason "
            "\"<why the override is authorized>\"",
            file=sys.stderr,
        )
        return 1

    print(f"\nwrote {len(result.fields_written)} field(s) to {result.site_toml_path}")
    for field_name in result.fields_written:
        print(f"  - {field_name}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
