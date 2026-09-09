from __future__ import annotations

"""``python -m tnv.delivery ship --site X --customer Y --channel Z``

Thin operator-facing wrapper around :func:`tnv.delivery.ship.ship`.
Pulls the actor name from ``$env:USERNAME`` (or ``$USER`` on POSIX);
the audit-log entry records that actor as the egress witness.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

from tnv._cli_prog import resolve_prog
from tnv.delivery.ship import ship

logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=resolve_prog("python -m tnv.delivery"),
        description="Ship customer deliverables via email or S3 signed-link.",
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    ship_cmd = subparsers.add_parser(
        "ship",
        help="Ship a site's deliverables to the customer.",
    )
    ship_cmd.add_argument(
        "--site",
        required=True,
        type=Path,
        help="Site directory (e.g. sites/acme-block-a-2026-06-15/).",
    )
    ship_cmd.add_argument(
        "--customer",
        required=True,
        type=Path,
        help="Customer directory (e.g. customers/acme/).",
    )
    ship_cmd.add_argument(
        "--channel",
        # ⭐ OPTIONAL since 2026-09-09. Omitted, the channel comes from the
        # customer's own `[delivery].method` — the preference the operator GUI
        # has always stored and which nothing read at ship time. Given, it
        # overrides: the operator in front of the customer knows something the
        # file may not.
        default=None,
        choices=("signed_link", "email", "cmms_webhook"),
        help=("Delivery channel. Omit to use the customer's stored "
              "[delivery].method (secure-link / customer-s3 / email). A "
              "method the platform cannot perform, such as usb, is refused "
              "rather than silently substituted."),
    )
    ship_cmd.add_argument(
        "--pre-flight-checklist-completed",
        action="store_true",
        help=(
            "Required: confirms the operator ran the eight-item DLP-framework "
            "pre-flight egress checklist before shipping. Without this, the "
            "audit log entry records the egress as un-checklisted."
        ),
    )
    ship_cmd.add_argument(
        "--sensitivity",
        # 🔴 NO DEFAULT. This flag defaulting to "farmer_confidential" is how
        # every substation egress got recorded as non-BCSI and every methane
        # egress as non-CEII: the operator never typed the flag, so the
        # deliverable was labelled by an argparse default rather than by the
        # site. Omitted, `ship()` resolves the class from site.toml.
        default=None,
        choices=(
            "public",
            "farmer_confidential",
            "BCSI",
            "CEII",
            "pseudonymised",
        ),
        help="DLP-framework sensitivity class for the audit log entry. "
             "Omit to resolve it from the site (substation=BCSI, "
             "methane=CEII). An explicit cloud-eligible class is "
             "REFUSED on a BCSI/CEII site.",
    )
    return parser


def _operator_actor() -> str:
    username = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    return f"operator:{username}"


def _cmd_ship(args: argparse.Namespace) -> int:
    try:
        result = ship(
            args.site,
            args.customer,
            channel=args.channel,
            pre_flight_checklist_completed=args.pre_flight_checklist_completed,
            sensitivity_class=args.sensitivity,
            actor=_operator_actor(),
        )
    except Exception as exc:
        print(f"ship failed: {exc}", file=sys.stderr)
        return 1

    print(f"shipped {len(result.artifacts)} artifact(s) via {result.channel}")
    if result.upload is not None:
        print(f"  bucket:        {result.upload.bucket}")
        print(f"  keys:          {', '.join(result.upload.keys)}")
        print(f"  expires (UTC): {result.upload.expires_at_utc}")
        print(f"  signed URL:    {result.upload.signed_url}")
    if result.email is not None:
        print(f"  recipient:     {result.email.recipient}")
        print(f"  subject:       {result.email.subject}")
        print(f"  mode:          {result.email.mode}")
        if result.email.attachments:
            print(f"  attachments:   {', '.join(result.email.attachments)}")
    print(f"audit:           {result.egress_timestamp_utc}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "ship":
        return _cmd_ship(args)
    return 1  # pragma: no cover


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
