"""``python -m tnv.wizard`` CLI dispatcher.

Ships two subcommands: ``preflight`` (PR α of the operator-wizard
arc, #106) + ``site`` (PR α of the operator-wizard site-arc, this
PR). The dispatcher is plural so future arcs add ``customer`` /
``etc.`` without restructuring.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def cli(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(
        prog="python -m tnv.wizard",
        description=(
            "Operator wizards for guided TOML editing. Each subcommand "
            "walks the operator through a paper-form transcription and "
            "writes the corresponding block back to site.toml atomically. "
            "Closes the audit gap where a forgotten paper form left no "
            "platform-side trace."
        ),
        epilog=(
            "Planned future subcommands (not yet shipped):\n"
            "  customer  Bootstrap a new customers/<slug>/customer.toml —\n"
            "            currently handled by bin/tnv-new-customer.ps1.\n"
            "\n"
            "See docs/scoping/operator-wizard-arc-2026-06-06.md +\n"
            "docs/scoping/operator-wizard-site-arc-2026-06-07.md for the\n"
            "wizard arcs' roadmaps."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="subcommand", required=True,
        title="subcommands",
        description=(
            "Run `python -m tnv.wizard <subcommand> --help` for the "
            "per-subcommand options."
        ),
    )

    preflight_parser = subparsers.add_parser(
        "preflight",
        help="Pre-flight gate wizard — fill the [pre_flight_gate] + "
             "[acquisition] + [flight] blocks from the paper "
             "PRE-FLIGHT-INTAKE form.",
        description=(
            "Walk the operator through the IEC §6.2 acquisition-condition "
            "checklist and write a complete [pre_flight_gate] + "
            "[acquisition] block (plus [flight] when a DJI Pilot 2 KMZ is "
            "supplied) to <site_dir>/site.toml. Refuses to mark the "
            "checklist complete when any IEC threshold fails unless "
            "--allow-noncompliant is passed with a reason. Emits the "
            "`operator.wizard_completed` audit event on a successful run."
        ),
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

    site_parser = subparsers.add_parser(
        "site",
        help=(
            "Site-bootstrap wizard — scaffold a new sites/<id>/ "
            "directory + write the canonical site.toml."
        ),
        description=(
            "Walk the operator through the site.toml schema and "
            "create sites/<short_id>/ + the subdirs the rest of the "
            "pipeline expects. Customer profile is read from "
            "customers/<slug>/customer.toml for the inheritance "
            "cascade; --customer-name alone preserves the ad-hoc / "
            "prospect-site path. Mirrors bin/tnv-new-site.ps1's "
            "parameter shape so existing runbooks port mechanically. "
            "Emits the `operator.wizard_completed` audit event with "
            "wizard_kind=site on a successful run."
        ),
    )
    site_parser.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help=(
            "Repository root containing the sites/ + customers/ "
            "directories. Defaults to the current working directory."
        ),
    )
    site_parser.add_argument(
        "--customer-slug", default="",
        help=(
            "Customer slug under customers/<slug>/. Triggers the "
            "cascade from customer.toml's technical + economics "
            "defaults. Empty string + --customer-name → ad-hoc site."
        ),
    )
    site_parser.add_argument(
        "--customer-name", default="",
        help=(
            "Customer organization name. Required when "
            "--customer-slug is empty; otherwise used as the display "
            "fallback if the customer profile is missing a legal_name."
        ),
    )
    site_parser.add_argument(
        "--site-name", default="",
        help="Site name (e.g. 'Permian Block 3'). Prompted if omitted.",
    )
    site_parser.add_argument(
        "--capacity-mw", type=float, default=0.0,
        help="Site DC capacity in MW. Prompted if omitted.",
    )
    site_parser.add_argument(
        "--flight-date", default="",
        help=(
            "Flight date (YYYY-MM-DD). Defaults to today in the "
            "interactive prompt when omitted."
        ),
    )
    site_parser.add_argument(
        "--legacy-fixture", action="store_true",
        help=(
            "Seed the [pre_flight_gate] block with bypass=true + a "
            "reason. Use for demo / inherited sites that pre-date "
            "the PR #105 pre-flight gate."
        ),
    )

    args = parser.parse_args(argv)

    if args.subcommand == "preflight":
        return _run_preflight(args)
    if args.subcommand == "site":
        return _run_site(args)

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


def _run_site(args) -> int:
    from tnv.audit_log import emit as audit_emit
    from tnv.wizard.site import run_wizard

    if not args.customer_slug and not args.customer_name.strip():
        print(
            "error: pass --customer-slug <slug> (with a customer "
            "profile under customers/<slug>/) OR --customer-name "
            "<name> for an ad-hoc site.",
            file=sys.stderr,
        )
        return 2

    if not args.repo_root.is_dir():
        print(
            f"error: repo-root is not a directory: {args.repo_root}",
            file=sys.stderr,
        )
        return 2

    try:
        result = run_wizard(
            repo_root=args.repo_root,
            customer_slug=args.customer_slug,
            customer_name=args.customer_name,
            site_name=args.site_name,
            capacity_mw=args.capacity_mw,
            flight_date=args.flight_date,
            legacy_fixture=args.legacy_fixture,
            audit_emit=audit_emit,
        )
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nwizard aborted; nothing written.", file=sys.stderr)
        return 130

    if not result.written:
        if result.aborted_reason.startswith("short_id_collision"):
            print(
                f"\nerror: {result.aborted_reason[len('short_id_collision: '):]}",
                file=sys.stderr,
            )
            return 2
        if result.aborted_reason == "confirm_declined":
            print(
                "\nwizard aborted at confirm prompt; nothing written.",
                file=sys.stderr,
            )
            return 1
        print(
            f"\nwizard exited without writing: {result.aborted_reason}",
            file=sys.stderr,
        )
        return 1

    print(f"\nwrote {result.site_toml_path}")
    print(f"  short_id    = {result.short_id}")
    print(f"  location_id = {result.location_id}")
    print(f"  subdirs     = {len(result.subdirs_created)} created")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
