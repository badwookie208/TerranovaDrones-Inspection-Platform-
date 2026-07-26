"""`terranova-ingest` CLI — LEGACY DJI-Terra import; NOT the canonical ingest.

⚠️ Ingests a dead DJI-Terra folder (Terra has no PV thermal inspection; ADR-0033 +
docs/scoping/terra-premise-correction-2026-07-15.md). Retained for a future real
third-party CSV export only. The canonical ingest is the edge→cloud analyzed-findings
receiver `POST /inspections/{id}/detection-findings` (ADR-0033).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

from app.core.logging import configure_logging, get_logger
from app.db.models import InspectionType
from app.db.session import AsyncSessionLocal
from app.ingestion.pipeline import run_ingestion
from app.ingestion.storage import make_store_from_settings

log = get_logger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="terranova-ingest",
        description="Ingest a DJI Terra output folder into Terranova.",
    )
    parser.add_argument(
        "--folder",
        required=True,
        type=Path,
        help="Path to the Terra output folder (contains defects.csv|shp and orthomosaics).",
    )
    parser.add_argument(
        "--site-id",
        required=True,
        type=UUID,
        help="UUID of the site this inspection belongs to.",
    )
    parser.add_argument(
        "--inspection-id",
        type=UUID,
        default=None,
        help="Attach defects to this existing inspection. Otherwise a new one is created.",
    )
    parser.add_argument(
        "--commissioning",
        action="store_true",
        help=(
            "Mark this as a post-commissioning acceptance flight (IEC 62446-1). "
            "The inspection is typed 'post_commissioning', which turns on "
            "acceptance grading + the acceptance banner/report section. Omit for "
            "routine O&M (IEC TS 62446-3)."
        ),
    )
    return parser.parse_args(argv)


async def _main(args: argparse.Namespace) -> int:
    configure_logging()
    store = make_store_from_settings()

    async with AsyncSessionLocal() as session:
        try:
            result = await run_ingestion(
                session,
                folder=args.folder,
                site_id=args.site_id,
                inspection_id=args.inspection_id,
                store=store,
                inspection_type=(
                    InspectionType.POST_COMMISSIONING if args.commissioning else None
                ),
            )
        except Exception as e:
            log.exception("ingestion_failed", error=str(e))
            print(f"\nINGESTION FAILED: {e}\n", file=sys.stderr)
            return 1

    print()
    print("=" * 60)
    print(" INGESTION SUMMARY")
    print("=" * 60)
    print(f" Inspection ID:       {result.inspection_id}")
    print(f" Defects parsed:      {result.parsed}")
    print(f" Defects inserted:    {result.inserted}")
    print(f"   Mapped to asset:   {result.mapped}")
    print(f"   Unmapped:          {result.unmapped}")
    print(f" Defects skipped:     {result.skipped}")
    print()
    print(f" Estimated power loss:    {result.estimated_power_loss_kw:.2f} kW")
    print(f" Estimated annual loss:   ${result.estimated_annual_loss_usd:,.2f}")
    print()
    print(f" Thermal orthomosaic:     {result.thermal_url or '(none)'}")
    print(f" RGB orthomosaic:         {result.rgb_url or '(none)'}")
    print("=" * 60)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return asyncio.run(_main(args))


if __name__ == "__main__":
    sys.exit(main())
