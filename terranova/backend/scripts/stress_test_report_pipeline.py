"""Stress-test the inspection-report pipeline at 420MW-flight scale.

Prep for the 420MW free-first-flight (2026-06-30 evening): verifies
that report_service + build_report_view_model + WeasyPrint PDF render
don't OOM or timeout at utility-scale defect counts.

Usage:
    python scripts/stress_test_report_pipeline.py
    python scripts/stress_test_report_pipeline.py --scales 100,1000,5000
    python scripts/stress_test_report_pipeline.py --scales 10000 --keep

Measures at each scale N:
  - Bulk-insert time (N defects into one inspection)
  - build_report_view_model wall time
  - render_pdf wall time (real WeasyPrint, real image fetches via file://)
  - Peak process RSS memory
  - Output PDF file size

Uses `postgresql+asyncpg://terranova:terranova@localhost:5432/terranova_test`
by default; override with TEST_DATABASE_URL. Requires WeasyPrint installed.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import random
import struct
import sys
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

os.environ.setdefault("ENV", "test")
os.environ.setdefault("AUTH_DEV_BYPASS", "true")
os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova_test",
    ),
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.db.models import (  # noqa: E402
    Base, Defect, DefectStatus, DefectType, Inspection, InspectionStatus,
    Organization, Site, User, UserRole, VerticalType,
)
from app.db.session import AsyncSessionLocal, engine  # noqa: E402
from app.reporting.renderer import render_pdf  # noqa: E402
from app.reporting.view_model import build_report_view_model  # noqa: E402


# --- Realistic defect severity distribution (matches Raptor-published stats) ---
# 60% sev 2 (soiling / minor hotspot), 25% sev 3 (PID / small crack),
# 12% sev 4 (multi-cell hotspot / bypass diode), 3% sev 5 (string outage).
_SEVERITY_WEIGHTS = [(2, 60), (3, 25), (4, 12), (5, 3)]
_SEVERITY_POOL = [s for s, w in _SEVERITY_WEIGHTS for _ in range(w)]


# --- Tiny placeholder PNG (100×100 gray square) built inline so the stress
# script doesn't depend on an external image asset. WeasyPrint fetches it
# via file:// on every image tag; realistic simulation of the prod S3 case. ---
def _write_placeholder_png(path: Path) -> None:
    def _chunk(kind: bytes, data: bytes) -> bytes:
        chunk = kind + data
        return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk))
    w = h = 100
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)  # grayscale, 8-bit
    raw = b"".join(b"\x00" + b"\x88" * w for _ in range(h))  # filter byte + gray row
    idat = zlib.compress(raw, 9)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)


async def _reset_schema() -> None:
    """Drop + recreate all tables + PostGIS extension."""
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)


async def _seed_fixtures(session: AsyncSession):
    """Create the org/user/site/inspection/defect_types shared across scales.
    Returns (org, inspection, defect_types_by_code)."""
    org = Organization(name="Stress-Test Org", slug="stress-org")
    session.add(org)
    await session.flush()
    user = User(
        organization_id=org.id, clerk_user_id="stress-user",
        email="stress@test.dev", full_name="Stress Rep", role=UserRole.ADMIN,
    )
    session.add(user)

    codes = [
        ("hotspot_single",   "Single-cell hotspot",         2),
        ("hotspot_multi",    "Multi-cell hotspot cluster",  4),
        ("bypass_diode",     "Bypass diode failure",        4),
        ("string_outage",    "String outage",               5),
        ("pid",              "Potential induced degradation", 3),
        ("soiling",          "Soiling",                     2),
    ]
    defect_types = {}
    for code, name, sev in codes:
        dt = DefectType(
            id=uuid4(), vertical=VerticalType.SOLAR, code=code,
            display_name=name, default_severity=sev,
        )
        session.add(dt)
        defect_types[code] = dt

    site = Site(
        id=uuid4(), organization_id=org.id, name="420MW-Simulacrum",
        vertical=VerticalType.SOLAR, capacity_mw=420.0,
        location_text="Test County, TX",
    )
    session.add(site)
    inspection = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
        capture_start=datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc),
        capture_end=datetime(2026, 7, 1, 16, 0, tzinfo=timezone.utc),
        drone_model="DJI M400 + H30T", thermal_sensor="H30T thermal",
        rgb_sensor="H30T RGB", pilot_name="Stress Pilot",
        ambient_temp_c=32.0, wind_speed_ms=3.5,
    )
    session.add(inspection)
    await session.commit()
    await session.refresh(inspection)
    return org, inspection, defect_types


def _generate_defect(inspection_id, defect_types, image_url: str) -> Defect:
    severity = random.choice(_SEVERITY_POOL)
    if severity == 5:
        code = "string_outage"
    elif severity == 4:
        code = random.choice(["hotspot_multi", "bypass_diode"])
    elif severity == 3:
        code = "pid"
    else:
        code = random.choice(["soiling", "hotspot_single"])
    return Defect(
        id=uuid4(),
        inspection_id=inspection_id,
        defect_type_id=defect_types[code].id,
        severity=severity,
        status=DefectStatus.NEW,
        delta_temp_c=random.uniform(2.5, 25.0),
        affected_module_count=random.randint(1, 12),
        thermal_image_url=image_url,
        rgb_image_url=image_url,
        estimated_power_loss_kw=random.uniform(0.05, 4.0),
        estimated_annual_loss_usd=random.uniform(20.0, 900.0),
        confidence=random.uniform(0.65, 0.99),
        recommended_action=random.choice([
            "Clean modules within 30 days.",
            "Schedule combiner-box inspection.",
            "Replace bypass diode; retest string.",
            "Investigate string-level fault; check DC connections.",
        ]),
        correlation_notes=[],
    )


async def _run_scale(
    session: AsyncSession, inspection: Inspection, defect_types: dict,
    org_id, n: int, image_url: str, out_dir: Path,
):
    """Insert N defects, build view model, render PDF, measure everything."""
    print(f"\n--- scale N={n:,} ---")
    random.seed(42)  # deterministic runs

    # --- Bulk insert ---
    t0 = time.perf_counter()
    defects = [_generate_defect(inspection.id, defect_types, image_url) for _ in range(n)]
    session.add_all(defects)
    await session.commit()
    insert_s = time.perf_counter() - t0
    print(f"  bulk_insert      {insert_s:7.2f}s  ({n / insert_s:,.0f} rows/s)")

    # --- View model ---
    report_id = uuid4()
    t0 = time.perf_counter()
    view_model = await build_report_view_model(
        session, org_id=org_id, inspection_id=inspection.id, report_id=report_id,
        terranova_logo_url=image_url,
    )
    vm_s = time.perf_counter() - t0
    critical = len(view_model["critical_defects"])
    total = view_model["summary"]["total_defects"]
    print(f"  view_model_build {vm_s:7.2f}s  (total={total:,}, critical={critical:,})")

    # --- Render PDF ---
    import psutil
    proc = psutil.Process()
    rss_before = proc.memory_info().rss
    t0 = time.perf_counter()
    try:
        pdf = render_pdf(view_model)
        render_s = time.perf_counter() - t0
        rss_peak = max(rss_before, proc.memory_info().rss)
        pdf_path = out_dir / f"stress_report_{n}.pdf"
        pdf_path.write_bytes(pdf)
        print(f"  render_pdf       {render_s:7.2f}s  ({len(pdf) / 1024 / 1024:5.2f} MB, RSS +{(rss_peak - rss_before) / 1024 / 1024:5.0f} MB)")
        print(f"                   -> {pdf_path.name}")
    except Exception as e:
        render_s = time.perf_counter() - t0
        print(f"  render_pdf       FAILED after {render_s:.1f}s: {type(e).__name__}: {e}")
        pdf = None

    # --- Cleanup so the next scale starts from 0 defects ---
    await session.execute(text("DELETE FROM defects WHERE inspection_id = :i"), {"i": str(inspection.id)})
    await session.commit()

    return {
        "n": n, "insert_s": insert_s, "vm_s": vm_s,
        "render_s": render_s if pdf else None,
        "pdf_mb": len(pdf) / 1024 / 1024 if pdf else None,
        "rss_delta_mb": (rss_peak - rss_before) / 1024 / 1024 if pdf else None,
        "critical": critical, "total": total,
    }


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scales", default="100,1000,5000,10000",
                        help="Comma-separated defect counts to test.")
    parser.add_argument("--out", default=None, help="Output dir for PDFs.")
    parser.add_argument("--keep", action="store_true",
                        help="Skip schema reset (preserves existing data).")
    args = parser.parse_args()

    scales = [int(s) for s in args.scales.split(",")]
    out_dir = Path(args.out) if args.out else Path("./stress-results")
    out_dir.mkdir(parents=True, exist_ok=True)

    placeholder_png = (out_dir / "placeholder-100x100.png").resolve()
    _write_placeholder_png(placeholder_png)
    image_url = placeholder_png.as_uri()  # portable, Windows-safe file:// URL
    # Suppress WeasyPrint's per-image warning spam so the summary is readable.
    import logging
    logging.getLogger("weasyprint").setLevel(logging.ERROR)
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    for name in ("app", "app.reporting", "app.reporting.renderer"):
        logging.getLogger(name).setLevel(logging.ERROR)
    print(f"Placeholder image: {image_url}")

    if not args.keep:
        print("Resetting schema...")
        await _reset_schema()

    async with AsyncSessionLocal() as session:
        org, inspection, defect_types = await _seed_fixtures(session)

    results = []
    async with AsyncSessionLocal() as session:
        for n in scales:
            result = await _run_scale(session, inspection, defect_types, org.id, n, image_url, out_dir)
            results.append(result)

    # --- Summary table ---
    print("\n" + "=" * 80)
    print(f"{'N':>8}  {'insert':>8}  {'vm':>7}  {'render':>8}  {'pdf':>9}  {'RSS d':>7}  {'critical':>8}")
    print("-" * 80)
    for r in results:
        render = f"{r['render_s']:.1f}s" if r["render_s"] else "FAIL"
        pdf = f"{r['pdf_mb']:.1f}MB" if r["pdf_mb"] else "-"
        rss = f"{r['rss_delta_mb']:+.0f}MB" if r["rss_delta_mb"] else "-"
        print(f"{r['n']:>8,}  {r['insert_s']:6.1f}s   {r['vm_s']:5.1f}s   {render:>8}  {pdf:>9}  {rss:>7}  {r['critical']:>8,}")


if __name__ == "__main__":
    asyncio.run(main())
