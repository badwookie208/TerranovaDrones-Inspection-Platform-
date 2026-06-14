from __future__ import annotations

"""Operator-facing CLI for the customer-PDF pipeline.

Runs as ``python -m tnv.customer_pdf …``. For PR A/B the live
subcommands are:

* ``resolve`` — read a findings JSON, run the coordinate-resolution
  fallback chain against an ortho (+ optional EXIF root / flight
  log / asset DB), write the resolved findings JSON. The structural
  workhorse of PR B.

PDF extraction (``extract``) and label rendering (``render``)
subcommands are stubbed; they bind in PR C and PR D respectively.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from tnv._cli_prog import resolve_prog
from tnv.customer_pdf.extractors import extract_findings
from tnv.customer_pdf.flight_log import FlightLog
from tnv.customer_pdf.rendering import render_labels_on_ortho
from tnv.customer_pdf.rendering.asset_plugins import plugin_for_vertical
from tnv.customer_pdf.resolver import (
    DictAssetDB,
    ResolverInputs,
    resolve_findings,
)
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    dump_findings,
    load_findings,
)
from tnv.ortho_io import OrthoContext

logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=resolve_prog("python -m tnv.customer_pdf"),
        description=(
            "Customer-PDF ingestion pipeline. PR A/B ships the schema "
            "and coordinate-resolution chain; extract / render land in "
            "PR C / PR D."
        ),
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    resolve = subparsers.add_parser(
        "resolve",
        help="Run the coordinate-resolution fallback chain on a findings JSON.",
    )
    resolve.add_argument(
        "--findings-in", required=True, type=Path,
        help="Input JSON of Finding records (e.g. from PR C extraction).",
    )
    resolve.add_argument(
        "--findings-out", required=True, type=Path,
        help="Output JSON path for resolved findings.",
    )
    resolve.add_argument(
        "--ortho", required=True, type=Path,
        help="Orthomosaic GeoTIFF — the spatial ground truth.",
    )
    resolve.add_argument(
        "--image-root", type=Path, default=None,
        help="Directory containing source images for the EXIF GPS tier.",
    )
    resolve.add_argument(
        "--flight-log", type=Path, default=None,
        help="Flight-log CSV (DJI Pilot / Litchi convention by default).",
    )
    resolve.add_argument(
        "--asset-db", type=Path, default=None,
        help=(
            "Asset-DB JSON keyed by component_id "
            "({comp_id: {x, y, crs, elevation_m?}})."
        ),
    )

    extract = subparsers.add_parser(
        "extract",
        help="Extract findings from customer PDF(s).",
    )
    extract.add_argument(
        "--pdf",
        action="append",
        required=True,
        type=Path,
        help="PDF input (repeatable).",
    )
    extract.add_argument(
        "--findings-out",
        required=True,
        type=Path,
        help="Output JSON path for the extracted findings.",
    )
    extract.add_argument(
        "--no-ocr",
        action="store_true",
        help="Skip the tesseract OCR fallback for scanned pages.",
    )
    extract.add_argument(
        "--use-anthropic",
        action="store_true",
        help=(
            "Run the Anthropic JSON-coerce pass for pages no other tier "
            "extracted from. Requires ANTHROPIC_API_KEY and the "
            "anthropic SDK installed; no-ops otherwise."
        ),
    )

    render = subparsers.add_parser(
        "render",
        help="Draw labels for resolved findings onto an orthomosaic.",
    )
    render.add_argument(
        "--findings-in",
        required=True,
        type=Path,
        help="Resolved findings JSON (output of the resolve subcommand).",
    )
    render.add_argument(
        "--ortho",
        required=True,
        type=Path,
        help="Orthomosaic GeoTIFF (same one the resolver anchored against).",
    )
    render.add_argument(
        "--out-dir",
        required=True,
        type=Path,
        help="Directory to write the labeled PNG + GeoTIFF into.",
    )
    render.add_argument(
        "--vertical",
        default="solar",
        help=(
            "Asset-plugin vertical (solar / substation / oil_field / "
            "utilities). PR D ships solar; other plugins fall back to solar."
        ),
    )

    return parser


def _load_asset_db(path: Path) -> DictAssetDB:
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    if not isinstance(payload, dict):
        raise ValueError(f"asset-db: expected an object at top level of {path}")
    mapping: dict[str, Coordinates] = {}
    for comp_id, raw in payload.items():
        if isinstance(raw, dict):
            mapping[str(comp_id)] = Coordinates.from_dict(raw)
    return DictAssetDB(mapping)


def _cmd_resolve(args: argparse.Namespace) -> int:
    findings = load_findings(args.findings_in)
    ortho = OrthoContext.from_geotiff(args.ortho)
    inputs = ResolverInputs(
        ortho=ortho,
        image_root=args.image_root,
        flight_log=FlightLog.from_csv(args.flight_log) if args.flight_log else None,
        asset_db=_load_asset_db(args.asset_db) if args.asset_db else None,
    )
    counts = resolve_findings(findings, inputs)
    dump_findings(findings, args.findings_out)

    # Operator-facing summary
    print(f"resolved {len(findings)} finding(s); tier breakdown:")
    for tier in ConfidenceTier:
        n = counts.get(tier, 0)
        if n:
            print(f"  {tier.value:>16}: {n}")
    return 0


def _cmd_extract(args: argparse.Namespace) -> int:
    all_findings = []
    for pdf in args.pdf:
        all_findings.extend(
            extract_findings(
                pdf,
                use_ocr=not args.no_ocr,
                use_anthropic=args.use_anthropic,
            )
        )
    dump_findings(all_findings, args.findings_out)
    print(
        f"extracted {len(all_findings)} finding(s) from {len(args.pdf)} PDF(s)"
    )
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    findings = load_findings(args.findings_in)
    plugin = plugin_for_vertical(args.vertical)
    result = render_labels_on_ortho(
        args.ortho,
        findings,
        args.out_dir,
        plugin=plugin,
    )
    print(
        f"rendered {result.rendered_count} of {len(findings)} finding(s); "
        f"{result.skipped_unplaced} unplaced (no pixel_position — need "
        f"manual placement)."
    )
    print(f"  PNG:     {result.png_path}")
    print(f"  GeoTIFF: {result.geotiff_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "resolve":
        return _cmd_resolve(args)
    if args.cmd == "extract":
        return _cmd_extract(args)
    if args.cmd == "render":
        return _cmd_render(args)
    return 1  # pragma: no cover — argparse blocks us before here


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
