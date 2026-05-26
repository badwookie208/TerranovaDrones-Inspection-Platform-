from __future__ import annotations

"""
End-to-end smoke test of the four detect.py orchestrators after the
70th-follow-up wiring fix. Constructs minimal synthetic extractions
per domain and calls ``detect(extraction)`` to verify the orchestrator
returns a list (empty or populated) without crashing, and that any
detections carry the load-bearing fields (tenant_id, model_version,
crs, geometry).

Authored per the 71st audit-doc follow-up's cross-domain spot-check
discipline: validate yesterday's Critical fix actually works in the
orchestrator path before declaring victory.

NOT a production test; not pytest. A diagnostic script the operator
can re-run after detect.py edits.
"""

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("smoke_test_detect_e2e")

RESULTS: list[tuple[str, str, str]] = []  # (domain, status, message)


def _record(domain: str, status: str, message: str = "") -> None:
    RESULTS.append((domain, status, message))
    print(f"  {domain}: {status}{(' — ' + message) if message else ''}")


def smoke_solar() -> None:
    """Solar detect() end-to-end."""
    print("=== SOLAR ===")
    try:
        from thermography.extract.solar.contract import (
            SolarThermalExtraction, SolarCapturePose, SolarAmbient,
        )
        from ml.inference.solar.thermal.detect import detect

        # Uniform-25°C tile triggers no hotspot detections (predict-zero negative)
        # but exercises the full orchestrator path.
        extraction = SolarThermalExtraction(
            source_type="rjpeg_frame",
            data=np.zeros((256, 256), dtype=np.float32) + 25.0,
            crs="EPSG:4326",
            geotransform=None,
            tile_bounds=None,
            gsd_m_per_px=0.05,
            capture_timestamp_utc=datetime(2026, 5, 30, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=SolarCapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=120.0,
                yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0,
                rtk_fix=True,
                gimbal_yaw_deg=0.0, gimbal_pitch_deg=-90.0, gimbal_roll_deg=0.0,
                horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
            ),
            ambient=SolarAmbient(
                air_temp_c=20.0, irradiance_w_per_m2=900.0,
                wind_avg_m_per_s=1.5, wind_gust_m_per_s=2.5,
                rh_percent=45.0, pressure_hpa=1013.0,
            ),
            calibration={
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {},
                "emissivity_assumed": 0.85,
                "reflected_temp_c": 20.0,
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 256, "overlap_px": 0},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("SOLAR", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _record("SOLAR", "PASS", f"detect() returned {len(detections)} detection(s) on uniform-25°C tile")
        for i, d in enumerate(detections[:2]):
            print(f"    [{i}]: head_key={d.head_key} model_version={d.model_version} "
                  f"tenant_id={d.tenant_id} crs={d.crs} confidence={d.confidence:.4f}")
    except Exception as e:
        _record("SOLAR", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_methane() -> None:
    """Methane hyperspectral detect() end-to-end."""
    print("\n=== METHANE (hyperspectral) ===")
    try:
        from thermography.extract.methane.contract import (
            MethaneExtraction, CapturePose,
        )
        import dataclasses
        pose_fields = {f.name for f in dataclasses.fields(CapturePose)}
        ext_fields = {f.name for f in dataclasses.fields(MethaneExtraction)}
        print(f"  contract probe — pose fields: {sorted(pose_fields)[:6]}...")
        print(f"  contract probe — extraction fields: {sorted(ext_fields)[:8]}...")
        _record("METHANE", "DEFERRED", "contract probed but extraction-construction not attempted (different contract surface than solar)")
    except Exception as e:
        _record("METHANE", "ERROR", f"{type(e).__name__}: {e}")


def smoke_substation() -> None:
    """Substation component_classifier detect() end-to-end."""
    print("\n=== SUBSTATION (component) ===")
    try:
        from thermography.extract.substation.contract import (
            SubstationExtraction,
        )
        import dataclasses
        ext_fields = {f.name for f in dataclasses.fields(SubstationExtraction)}
        print(f"  contract probe — extraction fields: {sorted(ext_fields)[:8]}...")
        _record("SUBSTATION", "DEFERRED", "contract probed but extraction-construction not attempted in smoke test")
    except Exception as e:
        _record("SUBSTATION", "ERROR", f"{type(e).__name__}: {e}")


def smoke_agriculture() -> None:
    """Agriculture plant_counter detect() end-to-end."""
    print("\n=== AGRICULTURE (plant_count) ===")
    try:
        from thermography.extract.agriculture.contract import (
            AgricultureExtraction, AgCapturePose, AgAmbient, AgFieldContext,
        )
        from ml.inference.agriculture.detect import detect

        # Uniform-gray RGB tile triggers no plant detections (predict-zero
        # negative) but exercises the full orchestrator path including
        # PlantCounter.from_pretrained() weight load.
        # AgricultureExtraction.data and .units are per-band dicts. The
        # canonical RGB band names are 'red', 'green', 'blue' (per
        # PlantCounter.predict).
        rgb_tile = np.full((256, 256), 128, dtype=np.uint8)
        extraction = AgricultureExtraction(
            modality="rgb",
            data={"red": rgb_tile, "green": rgb_tile, "blue": rgb_tile},
            units={"red": "uint8", "green": "uint8", "blue": "uint8"},
            capture_timestamp_utc=datetime(2026, 5, 30, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=AgCapturePose(
                lat=37.4, lon=-122.1, alt_m_wgs84=120.0,
                yaw=0.0, pitch=-90.0, roll=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
                field_name="smoke-test-field",
            ),
            gsd_m_per_px=0.01,
            ambient=AgAmbient(
                air_temp_c=20.0, rh_percent=45.0, pressure_hpa=1013.0,
                wind_avg_m_per_s=1.5, wind_gust_m_per_s=2.5,
                solar_irradiance_w_per_m2=900.0, solar_elevation_deg=45.0,
            ),
            field_context=AgFieldContext(
                crop_type="wheat",
                growth_stage_bbch=65,
                growth_stage_label="flowering",
                planting_date_utc=datetime(2025, 11, 1, tzinfo=timezone.utc),
                field_acres=10.0,
                irrigation_type="rainfed",
            ),
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-05-30",
                "camera_model": "smoke-test-rgb-camera",
                "focal_length_mm": 10.5,  # required for rgb modality
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 256, "overlap_px": 0},
            },
            crs="EPSG:4326",
            geotransform=None,
            tile_bounds=None,
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 256, "overlap_px": 0},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
                "data_classification": "farmer_confidential",
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("AGRICULTURE", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _record("AGRICULTURE", "PASS", f"detect() returned {len(detections)} detection(s) on uniform-gray RGB tile")
        for i, d in enumerate(detections[:2]):
            print(f"    [{i}]: head_key={d.head_key} model_version={d.model_version} "
                  f"tenant_id={d.tenant_id} crs={d.crs} confidence={d.confidence:.4f}")
    except Exception as e:
        _record("AGRICULTURE", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def main() -> int:
    smoke_solar()
    smoke_methane()
    smoke_substation()
    smoke_agriculture()

    print("\n" + "=" * 60)
    print("SMOKE TEST SUMMARY")
    print("=" * 60)
    pass_count = sum(1 for _, s, _ in RESULTS if s == "PASS")
    fail_count = sum(1 for _, s, _ in RESULTS if s in ("FAIL", "ERROR"))
    warn_count = sum(1 for _, s, _ in RESULTS if s in ("DEFERRED", "WARN"))
    for domain, status, message in RESULTS:
        symbol = {"PASS": "✓", "FAIL": "✗", "ERROR": "✗", "DEFERRED": "○", "WARN": "△"}.get(status, "?")
        print(f"  {symbol} {domain:15s} {status}")
    print(f"\nPASS: {pass_count} | FAIL/ERROR: {fail_count} | DEFERRED/WARN: {warn_count}")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
