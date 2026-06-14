"""``python -m tnv`` top-level launcher.

Move A of the daily-workflow rollup arc (scoped in
``docs/scoping/three-perspective-evaluation-2026-06-13.md``).
Consolidates the platform's nine operator-facing CLI entry points
under a single flat dispatcher so muscle memory translates
``python -m tnv.X`` → ``python -m tnv X``.

Bare ``python -m tnv`` (no subcommand) launches a categorized
interactive picker that mirrors the wizard-level picker pattern
shipped at PR #135 — same numbered/named pick + same next-command
hint shape. Stewardship-mode pipelines (methane + agriculture per
ADR-0025) get an inline callout in the menu.

Delegation note: each subcommand routes to the existing per-module
``cli()`` / ``main()`` function — no business logic at the top
level. New tools added to the platform should append to the
``_TOP_TABLE`` constant + the matching argparse subparser; a
drift-guard test pins the table to importable modules.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Callable, NamedTuple


class _Entry(NamedTuple):
    """One row of the top-level launcher table."""
    name: str
    category: str
    summary: str
    next_cmd: str
    walkthrough: str
    stewardship: bool = False


#: Top-level launcher entries — Setup/Run/Deliver/Status categories
#: in the order operators encounter them across a typical flight.
#: A drift-guard test confirms each ``name`` resolves to an
#: importable module + a callable entry point.
_TOP_TABLE: tuple[_Entry, ...] = (
    _Entry(
        name="wizard",
        category="Setup",
        summary="Onboard customer / scaffold site / preflight gate",
        next_cmd="python -m tnv wizard",
        walkthrough="docs/operator/wizard-family.md",
    ),
    _Entry(
        name="ingest",
        category="Setup",
        summary="Audit SD-card frames (visible/thermal parity + EXIF checks)",
        next_cmd="python -m tnv ingest <sd-card-dir>",
        walkthrough="docs/operator/field-reference.md",
    ),
    _Entry(
        name="detect",
        category="Run",
        summary="Solar PV detection (IEC validity gate + anomaly classify)",
        next_cmd="python -m tnv detect <site_dir>",
        walkthrough="docs/operator/how-to-run.md",
    ),
    _Entry(
        name="substation",
        category="Run",
        summary="Substation thermal/UV/visual pipeline",
        next_cmd="python -m tnv substation <site_dir>",
        walkthrough="docs/operator/how-to-run.md",
    ),
    _Entry(
        name="methane",
        category="Run",
        summary="Methane pipeline (stewardship mode per ADR-0025)",
        next_cmd="python -m tnv methane <site_dir>",
        walkthrough="docs/operator/stewardship-mode.md",
        stewardship=True,
    ),
    _Entry(
        name="agriculture",
        category="Run",
        summary="Agriculture pipeline (stewardship mode per ADR-0025)",
        next_cmd="python -m tnv agriculture <site_dir>",
        walkthrough="docs/operator/stewardship-mode.md",
        stewardship=True,
    ),
    _Entry(
        name="customer-pdf",
        category="Deliver",
        summary="Customer PDF renderer",
        next_cmd="python -m tnv customer-pdf <site_dir>",
        walkthrough="docs/operator/how-to-run.md",
    ),
    _Entry(
        name="delivery",
        category="Deliver",
        summary="Delivery channel dispatcher",
        next_cmd="python -m tnv delivery <site_dir>",
        walkthrough="docs/operator/how-to-run.md",
    ),
    _Entry(
        name="dashboard",
        category="Status",
        summary="Portfolio + per-customer status",
        next_cmd="python -m tnv dashboard [<customer-slug>]",
        walkthrough="docs/operator/how-to-run.md",
    ),
    _Entry(
        name="audit-dashboard",
        category="Status",
        summary="Audit-log query CLI",
        next_cmd="python -m tnv audit-dashboard <subcmd>",
        walkthrough="docs/operator/audit-dashboard.md",
    ),
)


#: Maps each launcher subcommand to the importable entry-point.
#: Held separate from ``_TOP_TABLE`` because the table is operator-
#: facing (Setup/Run/Deliver labels) while this routing is
#: implementation detail. Drift-guard test ties the two together.
_DELEGATIONS: dict[str, tuple[str, str]] = {
    "wizard":          ("tnv.wizard.cli",          "cli"),
    "ingest":          ("tnv.ingest",              "cli"),
    "detect":          ("tnv.detect",              "cli"),
    "substation":      ("tnv.substation",          "cli"),
    "methane":         ("tnv.methane",             "cli"),
    "agriculture":     ("tnv.agriculture",         "cli"),
    "customer-pdf":    ("tnv.customer_pdf.cli",    "main"),
    "delivery":        ("tnv.delivery.cli",        "main"),
    "dashboard":       ("tnv.dashboard",           "cli"),
    "audit-dashboard": ("tnv.audit_dashboard.cli", "cli"),
}


def _resolve_delegate(name: str) -> Callable[[], int]:
    """Import + return the underlying entry-point callable.

    Kept lazy so importing the launcher doesn't import every
    sibling module (some carry heavyweight deps like Qt or
    Streamlit) just to dispatch one.
    """
    module_name, attr = _DELEGATIONS[name]
    import importlib
    module = importlib.import_module(module_name)
    return getattr(module, attr)


def cli(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(
        prog="python -m tnv",
        description=(
            "Terranova Drones inspection platform — top-level "
            "launcher. Mirrors the per-module CLIs 1:1 so "
            "`python -m tnv.X` translates to `python -m tnv X`. "
            "Bare call launches an interactive picker."
        ),
        epilog=(
            "See docs/operator/daily-workflow.md for the\n"
            "end-to-end inspection walkthrough; per-subcommand\n"
            "`--help` for the full option list."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        description=(
            "Run `python -m tnv <subcommand> --help` for the "
            "per-subcommand options. Or run with no subcommand "
            "to launch the interactive picker."
        ),
    )
    for entry in _TOP_TABLE:
        # Top-level launcher subparsers swallow all remaining args
        # and forward them to the underlying CLI. Per-subcommand
        # `--help` is handled by the underlying CLI itself.
        sp = subparsers.add_parser(
            entry.name,
            help=entry.summary,
            add_help=False,
        )
        sp.add_argument(
            "forward", nargs=argparse.REMAINDER,
            help="Arguments forwarded to the underlying CLI.",
        )

    args, _unknown = parser.parse_known_args(argv)

    if args.subcommand is None:
        return _run_picker()

    return _delegate(args.subcommand, args.forward, argv)


def _delegate(
    name: str, forward: list[str], argv: list[str] | None,
) -> int:
    """Hand control to the underlying per-module CLI.

    Swaps ``sys.argv`` so the delegate's own argparse sees only its
    own arguments (matches how Python invokes a fresh process for
    each ``python -m tnv.X`` today). Restores ``sys.argv`` on exit
    so a programmatic caller passing ``argv`` doesn't pollute the
    process state.

    Also sets ``TNV_CLI_PROG`` to the launcher's invocation form
    (``python -m tnv <name>``) so the delegate's argparse parser
    can render the right prog string in usage / error messages
    instead of the hardcoded per-module form (``python -m tnv.<name>``).
    Resolved 2026-06-14 second newcomer polish pass — without this
    a newcomer invoking ``tnv detect`` (via the bin/tnv.cmd shim)
    saw error usage messages quoting ``python -m tnv.detect`` and
    learned the wrong canonical incantation. Env var restored on
    exit so the launcher behaves correctly when called more than
    once in the same process (e.g. from tests).
    """
    delegate = _resolve_delegate(name)
    saved_argv = sys.argv
    saved_env = os.environ.get("TNV_CLI_PROG")
    try:
        sys.argv = [f"python -m tnv {name}", *forward]
        os.environ["TNV_CLI_PROG"] = f"python -m tnv {name}"
        return int(delegate() or 0)
    finally:
        sys.argv = saved_argv
        if saved_env is None:
            os.environ.pop("TNV_CLI_PROG", None)
        else:
            os.environ["TNV_CLI_PROG"] = saved_env


# ---------------------------------------------------------------------------
# Bare-call interactive picker — mirrors PR #135's wizard-level pattern.
# ---------------------------------------------------------------------------


def _format_top_menu() -> str:
    """Render the categorized launcher menu.

    Pure function so tests assert on rendered text without touching
    stdin / stdout. Categories appear in the operator's encounter
    order (Setup → Run → Deliver → Status).
    """
    lines = ["", "Which subcommand? Pick by number:", ""]
    seen_category: str | None = None
    for idx, entry in enumerate(_TOP_TABLE, start=1):
        if entry.category != seen_category:
            lines.append(f"  {entry.category}:")
            seen_category = entry.category
        suffix = "  (stewardship)" if entry.stewardship else ""
        lines.append(
            f"    {idx}. {entry.name:<16} - {entry.summary}{suffix}"
        )
    lines.append("")
    lines.append(
        "See docs/operator/daily-workflow.md for the end-to-end "
        "inspection flow."
    )
    lines.append("")
    return "\n".join(lines)


def _resolve_top_pick(raw: str) -> _Entry | None:
    """Match operator input against the launcher table.

    Accepts a number (``1``..``len(_TOP_TABLE)``) or a case-
    insensitive subcommand name. Returns the matching ``_Entry``
    or ``None`` if no match.
    """
    raw = raw.strip()
    if not raw:
        return None
    if raw.isdigit():
        idx = int(raw)
        if 1 <= idx <= len(_TOP_TABLE):
            return _TOP_TABLE[idx - 1]
        return None
    lowered = raw.lower()
    for entry in _TOP_TABLE:
        if entry.name == lowered:
            return entry
    return None


def _run_picker() -> int:
    print(_format_top_menu())
    while True:
        try:
            raw = input("> ")
        except (EOFError, KeyboardInterrupt):
            print("\nno selection; exiting.", file=sys.stderr)
            return 130
        pick = _resolve_top_pick(raw)
        if pick is None:
            print(
                "invalid pick - type a number 1-{n} or one of: "
                "{names}.".format(
                    n=len(_TOP_TABLE),
                    names=" / ".join(e.name for e in _TOP_TABLE),
                ),
                file=sys.stderr,
            )
            continue
        print()
        if pick.stewardship:
            print(
                "Note: this pipeline is in stewardship mode per "
                "ADR-0025 — runs cleanly but isn't actively "
                "advancing. See docs/operator/stewardship-mode.md."
            )
            print()
        print(f"Next: {pick.next_cmd}")
        print(f"        (see {pick.walkthrough})")
        return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
