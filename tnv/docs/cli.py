"""CLI entry for `tnv docs <subcommand>`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tnv._cli_prog import resolve_prog
from tnv.docs.mission_template import MissionTemplateError, generate


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=resolve_prog("python -m tnv docs"),
        description=(
            "Operator-facing docs + mission-template helpers. "
            "Sub-commands: mission-template."
        ),
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    mt = sub.add_parser(
        "mission-template",
        help="Generate a starter KML for DJI Pilot 2 import.",
        description=(
            "Reads site.toml flight params + (optional) boundary GeoJSON "
            "and writes a mission-template.kml the pilot imports into "
            "DJI Pilot 2 → Edit Mission. See docs/operator/"
            "field-reference.md §2 for the recommended altitude / "
            "overlap / payload settings the description quotes."
        ),
    )
    mt.add_argument(
        "site_dir",
        type=Path,
        help="Path to the site directory (must contain site.toml).",
    )
    mt.add_argument(
        "--boundary",
        type=Path,
        default=None,
        help=(
            "Optional GeoJSON file with the site perimeter (Polygon or "
            "FeatureCollection). Falls back to <site_dir>/boundary.geojson "
            "when present."
        ),
    )
    mt.add_argument(
        "--output",
        type=Path,
        default=None,
        help=(
            "Output KML path. Defaults to <site_dir>/mission-template.kml."
        ),
    )
    return parser


def cli(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.subcommand == "mission-template":
        try:
            out = generate(args.site_dir, args.boundary, args.output)
        except MissionTemplateError as e:
            # Single-line, no Python traceback (priority 2).
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"Wrote {out}")
        return 0
    parser.error(f"Unknown subcommand: {args.subcommand}")
    return 2  # unreachable; parser.error exits


if __name__ == "__main__":
    raise SystemExit(cli())
