"""``python -m tnv.wizard`` CLI dispatcher.

Ships four subcommands: ``preflight`` (PR α of the operator-wizard
arc, #106), ``site`` (PR α of the operator-wizard site-arc, #118),
``substation`` (PR α of the operator-wizard substation-arc, #121),
and ``customer`` (PR α of the operator-wizard customer-arc, this
PR). The dispatcher is plural so future arcs add new subcommands
without restructuring.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tnv._cli_prog import resolve_prog
from tnv.errors import OperatorFacingError


def cli(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(
        prog=resolve_prog("python -m tnv.wizard"),
        description=(
            "Operator wizards for guided TOML editing. Each subcommand "
            "walks the operator through a paper-form transcription and "
            "writes the corresponding block back to site.toml atomically. "
            "Closes the audit gap where a forgotten paper form left no "
            "platform-side trace."
        ),
        epilog=(
            "See docs/scoping/operator-wizard-*.md for the wizard\n"
            "arcs' roadmaps. The wizard family now covers all three\n"
            "operator-facing scaffolders (site / substation /\n"
            "customer); bin/tnv-new-*.ps1 scripts stay working under\n"
            "the coexist+deprecate posture."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        description=(
            "Run `python -m tnv.wizard <subcommand> --help` for the "
            "per-subcommand options. Or run with no subcommand to "
            "launch the interactive picker."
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

    commissioning_parser = subparsers.add_parser(
        "commissioning-acceptance",
        help="Record a post-commissioning acceptance flight (IEC 62446-1) — "
             "writes the [commissioning] block to an existing site.toml.",
        description=(
            "Record a post-commissioning acceptance flight into the "
            "[commissioning] block of <site_dir>/site.toml (energization date, "
            "EPC contractor, acceptance conditions). Gates on the IEC 62446-1 "
            "acceptance-thermography prerequisites (energized array + adequate "
            "irradiance); refuses to write on failure unless --allow-noncompliant "
            "is passed with a reason. Emits commissioning.acceptance_started + "
            "commissioning.acceptance_signed_off audit events. The acceptance "
            "GRADE is computed platform-side after ingesting the flight with "
            "`terranova-ingest --commissioning`."
        ),
    )
    commissioning_parser.add_argument(
        "site_dir", type=Path,
        help="Site directory (must contain site.toml).",
    )
    commissioning_parser.add_argument(
        "--allow-noncompliant",
        action="store_true",
        help="Permit the wizard to record the acceptance flight even when the "
             "IEC 62446-1 prerequisites fail. Requires --bypass-reason.",
    )
    commissioning_parser.add_argument(
        "--bypass-reason",
        default="",
        help="Why the acceptance-prerequisite override was authorized. Required "
             "with --allow-noncompliant; recorded to the audit log.",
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

    substation_parser = subparsers.add_parser(
        "substation",
        help=(
            "Substation site-bootstrap wizard — scaffold a new "
            "sites/<id>/ directory + write the substation-flavored "
            "site.toml with the [substation] block + per-modality "
            "dispatch + NERC CIP classification."
        ),
        description=(
            "Walk the operator through the substation site.toml "
            "schema (10 blocks vs solar's 7) and create sites/"
            "<short_id>/ + the subdirs the substation orchestrator "
            "expects. NERC CIP classification field has NO default "
            "in the prompt — operators must type the four-letter "
            "classification verbatim per the platform's 'never "
            "silently classify' intent. Emits the "
            "`operator.wizard_completed` audit event with "
            "wizard_kind=substation on a successful run."
        ),
    )
    substation_parser.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help=(
            "Repository root containing the sites/ + customers/ "
            "directories."
        ),
    )
    substation_parser.add_argument(
        "--customer-slug", default="",
        help=(
            "Customer slug under customers/<slug>/. Reads the "
            "optional [substation_defaults] block for the NERC CIP "
            "default surfaced in the prompt."
        ),
    )
    substation_parser.add_argument(
        "--customer-name", default="",
        help=(
            "Customer organization name. Required when "
            "--customer-slug is empty."
        ),
    )
    substation_parser.add_argument(
        "--site-name", default="",
        help=(
            "Site name (e.g. 'Acme Substation Bay 4'). Prompted "
            "if omitted."
        ),
    )
    substation_parser.add_argument(
        "--bay-id", default="",
        help=(
            "Bay identifier (e.g. 'Bay 4 / 138kV / Breaker 4-3'). "
            "Prompted if omitted."
        ),
    )
    substation_parser.add_argument(
        "--voltage-level-kv", type=float, default=0.0,
        help="Voltage level in kV. Prompted if omitted.",
    )
    substation_parser.add_argument(
        "--modality", default="",
        help=(
            "Substation modality (thermal_radiometric / uv_corona "
            "/ visual_rgb). Prompted with thermal_radiometric as "
            "the default if omitted."
        ),
    )
    substation_parser.add_argument(
        "--flight-date", default="",
        help="Flight date (YYYY-MM-DD). Defaults to today.",
    )
    substation_parser.add_argument(
        "--legacy-fixture", action="store_true",
        help=(
            "Seed the [pre_flight_gate] block with bypass=true + a "
            "reason. Use for demo / inherited substation sites."
        ),
    )

    customer_parser = subparsers.add_parser(
        "customer",
        help=(
            "Customer-onboarding wizard — scaffold a new "
            "customers/<slug>/ directory + write the canonical "
            "customer.toml + auto-generated transcript record from "
            "the paper CUSTOMER-INTAKE.md form."
        ),
        description=(
            "Walk the operator through the ~50 customer.toml fields "
            "(14 blocks) in CUSTOMER-INTAKE.md section order. The "
            "paper form stays canonical (section 10 free-form "
            "context + sign-off + the site-list table don't fit "
            "customer.toml); the wizard writes an auto-generated "
            "transcript record next to customer.toml so the audit "
            "trail for structured-field writes lives alongside the "
            "file. Refuses to overwrite an existing customer dir — "
            "archive manually first. Emits "
            "`operator.wizard_completed` audit event with "
            "wizard_kind=customer on a successful run."
        ),
    )
    customer_parser.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help=(
            "Repository root containing customers/ + "
            "customers/_template/. Defaults to the current working "
            "directory."
        ),
    )
    customer_parser.add_argument(
        "--customer-name", required=True,
        help=(
            "Customer organization name. Used as the legal_name "
            "default + as the source of the auto-derived slug."
        ),
    )
    customer_parser.add_argument(
        "--slug-override", default="",
        help=(
            "Explicit slug; bypasses the auto-derive + confirm "
            "step. Must match ^[a-z0-9-]+$."
        ),
    )
    customer_parser.add_argument(
        "--force", action="store_true",
        help=(
            "PS1 parity flag. The wizard refuses to overwrite an "
            "existing customer dir regardless — archive manually "
            "first."
        ),
    )

    aircraft_parser = subparsers.add_parser(
        "aircraft",
        help=(
            "Aircraft-profile manager — CRUD over "
            "config/aircraft_profiles.toml so the inspection "
            "[acquisition] block's seven calibration fields can "
            "be autofilled per-aircraft instead of re-typed every "
            "flight."
        ),
        description=(
            "PR α of the G7 aircraft-calibration-profile arc. "
            "Five actions: add / list / show / update / "
            "decommission. Bare-call opens an interactive picker. "
            "The GUI (PR β) is the canonical management surface "
            "for fresh-hire operators per the strategic-direction "
            "memo's priority 2; this CLI is the power-user / "
            "scripted secondary path. Emits the three new audit "
            "events (`aircraft_profile.created` / `.updated` / "
            "`.decommissioned`) to <repo_root>/.audit/audit_log.jsonl."
        ),
    )
    aircraft_parser.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help=(
            "Repository root containing (or about to contain) "
            "config/aircraft_profiles.toml. Defaults to the "
            "current working directory."
        ),
    )
    aircraft_parser.add_argument(
        "--action", default="",
        choices=("", "add", "list", "show", "update", "decommission"),
        help=(
            "Action to perform. Empty (default) opens the "
            "interactive picker — use this for a guided workflow. "
            "Pass an explicit action for scripted / re-runnable "
            "use."
        ),
    )
    aircraft_parser.add_argument(
        "--serial", default="",
        help=(
            "Aircraft serial. Pre-populates the serial prompt for "
            "add / update / show / decommission. Ignored by list. "
            "When empty, the wizard asks interactively."
        ),
    )

    args = parser.parse_args(argv)

    if args.subcommand is None:
        return _run_picker()
    if args.subcommand == "preflight":
        return _run_preflight(args)
    if args.subcommand == "commissioning-acceptance":
        return _run_commissioning_acceptance(args)
    if args.subcommand == "site":
        return _run_site(args)
    if args.subcommand == "substation":
        return _run_substation(args)
    if args.subcommand == "customer":
        return _run_customer(args)
    if args.subcommand == "aircraft":
        return _run_aircraft(args)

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
    except OperatorFacingError as exc:
        # Written to be read verbatim (a required answer not given): the
        # message, not a stack.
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


def _run_commissioning_acceptance(args) -> int:
    from tnv.audit_log import emit as audit_emit
    from tnv.wizard.commissioning_acceptance import run_wizard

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
    except OperatorFacingError as exc:
        # Written to be read verbatim (a required answer not given): the
        # message, not a stack.
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nwizard aborted; nothing written.", file=sys.stderr)
        return 130

    if not result.written:
        print(
            "\nSTOP: acceptance prerequisites not satisfied (IEC 62446-1).",
            file=sys.stderr,
        )
        for failure in result.gate.failures:
            print(f"  - {failure}", file=sys.stderr)
        print(
            "\nTo record the flight anyway, re-run with:\n"
            '  --allow-noncompliant --bypass-reason "<why the override is '
            'authorized>"',
            file=sys.stderr,
        )
        return 1

    print(f"\nwrote {len(result.fields_written)} field(s) to {result.site_toml_path}")
    for field_name in result.fields_written:
        print(f"  - {field_name}")
    print(
        "\nNext: ingest the flight with "
        "`terranova-ingest --commissioning ...` to compute the acceptance grade."
    )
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
    except OperatorFacingError as exc:
        # Written to be read verbatim (a required answer not given): the
        # message, not a stack.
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


def _run_substation(args) -> int:
    from tnv.audit_log import emit as audit_emit
    from tnv.wizard.substation import run_wizard

    if not args.customer_slug and not args.customer_name.strip():
        print(
            "error: pass --customer-slug <slug> (with a customer "
            "profile under customers/<slug>/) OR --customer-name "
            "<name> for an ad-hoc substation site.",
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
            bay_id=args.bay_id,
            voltage_level_kv=args.voltage_level_kv,
            modality=args.modality,
            flight_date=args.flight_date,
            legacy_fixture=args.legacy_fixture,
            audit_emit=audit_emit,
        )
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OperatorFacingError as exc:
        # Written to be read verbatim (a required answer not given): the
        # message, not a stack.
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
    print(f"  short_id     = {result.short_id}")
    print(f"  location_id  = {result.location_id}")
    print(f"  modality     = {result.answers.modality}")
    print(f"  NERC CIP     = {result.answers.nerc_cip_classification}")
    print(f"  subdirs      = {len(result.subdirs_created)} created")
    # 🔴 THE NEXT STEP, NAMED. The telemetry CSV is the most likely way a
    # substation trip produces nothing — nothing on an M3T emits it, someone
    # builds it by hand, and `_pose_at` refuses to extrapolate past either end
    # of the window. `substation-telemetry-check` rehearses that at the desk
    # with the real parser, and was reachable only by already knowing it
    # existed: the field checklist did not name it either.
    print(
        "\nNEXT — build raw/telemetry/*.csv, then rehearse it BEFORE travel:\n"
        f"  python -m tnv substation-telemetry-check {result.site_dir}\n"
        "  Save the CSV as plain UTF-8; Excel's \"CSV UTF-8\" adds a "
        "byte-order mark."
    )
    return 0


def _run_customer(args) -> int:
    from tnv.audit_log import emit as audit_emit
    from tnv.wizard.customer import run_wizard

    if not args.customer_name.strip():
        print(
            "error: --customer-name is required + must be non-blank.",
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
            customer_name=args.customer_name,
            slug_override=args.slug_override,
            force=args.force,
            audit_emit=audit_emit,
        )
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OperatorFacingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nwizard aborted; nothing written.", file=sys.stderr)
        return 130

    if not result.written:
        if result.aborted_reason.startswith("customer_dir_exists"):
            print(
                f"\nerror: {result.aborted_reason[len('customer_dir_exists: '):]}",
                file=sys.stderr,
            )
            return 2
        if result.aborted_reason == "slug_confirm_cancelled":
            print(
                "\nslug confirm cancelled; nothing written.",
                file=sys.stderr,
            )
            return 1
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

    print(f"\nwrote {result.customer_toml_path}")
    print(f"  slug        = {result.slug}")
    print(f"  transcript  = {result.transcript_path.name}")
    print(f"  subdirs     = {len(result.subdirs_created)} created")
    return 0


def _run_aircraft(args) -> int:
    from tnv.audit_log import emit_platform_event
    from tnv.wizard.aircraft import run_wizard

    if not args.repo_root.is_dir():
        print(
            f"error: repo-root is not a directory: {args.repo_root}",
            file=sys.stderr,
        )
        return 2

    try:
        result = run_wizard(
            repo_root=args.repo_root,
            action=args.action,
            serial=args.serial,
            audit_emit=emit_platform_event,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OperatorFacingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nwizard aborted; nothing written.", file=sys.stderr)
        return 130

    # The list / show actions are read-only — they "succeed" without
    # writing. Treat any non-error termination as rc=0; only the
    # explicit error states (save_failed, invalid action) return
    # non-zero.
    if result.aborted_reason.startswith("save_failed"):
        return 1
    if result.aborted_reason == "serial_already_active":
        return 1
    return 0


#: Bare-call picker entries — ordered as the operator-facing
#: decision table in docs/operator/wizard-family.md. Each row is
#: (subcommand, summary, next-command hint, walkthrough path).
#: A drift-guard test asserts the subcommands here match the
#: argparse subparsers list so a future wizard arc can't ship
#: without updating the picker.
_PICKER_TABLE: tuple[tuple[str, str, str, str], ...] = (
    (
        "customer",
        "Onboard a new customer (writes customers/<slug>/)",
        'tnv wizard customer --customer-name "<name>"',
        "docs/operator/customer-onboarding.md",
    ),
    (
        "site",
        "Solar PV site bootstrap (writes sites/<id>/)",
        'tnv wizard site --customer-slug <slug> --site-name "<name>"',
        "docs/operator/site-bootstrap.md",
    ),
    (
        "substation",
        "Substation site bootstrap (writes sites/<id>/)",
        'tnv wizard substation --customer-slug <slug> --site-name "<name>"',
        "docs/operator/substation-bootstrap.md",
    ),
    (
        "preflight",
        "Fill pre-flight gate on an existing site.toml",
        "tnv wizard preflight <site_dir>",
        "docs/operator/how-to-run.md (transcribe section)",
    ),
    (
        "aircraft",
        "Manage aircraft calibration profiles (per-serial defaults)",
        "tnv wizard aircraft",
        "docs/operator/wizard-family.md",
    ),
    (
        "commissioning-acceptance",
        "Record a post-commissioning acceptance flight (IEC 62446-1)",
        "tnv wizard commissioning-acceptance <site_dir>",
        "docs/operator/wizard-family.md",
    ),
)


def _format_picker_menu() -> str:
    """Render the bare-call decision table.

    Pure function so tests assert on the rendered text without
    touching stdin / stdout.
    """
    lines = ["", "Which wizard? Pick by number:", ""]
    for idx, (name, summary, _next_cmd, _walkthrough) in enumerate(
        _PICKER_TABLE, start=1,
    ):
        lines.append(f"  {idx}. {name:<10} - {summary}")
    lines.append("")
    lines.append("See docs/operator/wizard-family.md for the full decision guide.")
    lines.append("")
    return "\n".join(lines)


def _resolve_pick(raw: str) -> tuple[str, str, str] | None:
    """Match operator input against the picker table.

    Accepts either a number (``1``..``len(_PICKER_TABLE)``) or a
    case-insensitive subcommand name (``customer`` / ``site`` /
    ``substation`` / ``preflight``). Returns
    ``(subcommand, next_cmd_hint, walkthrough)`` or ``None`` if
    the input doesn't match any entry.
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
