from __future__ import annotations

"""
End-to-end smoke test of the four detect.py orchestrators after the
70th-follow-up wiring fix. Constructs minimal synthetic extractions
per domain and calls ``detect(extraction)`` to verify the orchestrator
returns a list (empty or populated) without crashing, and that any
detections carry the load-bearing fields (tenant_id, model_version,
crs, geometry).

Per the 73rd-follow-up "silent-try/except" discipline, this script
ALSO captures every ``logger.exception()`` / ``logger.error()`` emitted
from the orchestrator's logger during the detect() call. If the
orchestrator's ``try/except Exception`` branches silently caught a
real wiring error (precedent: the 72nd-follow-up channel-mismatch
gap), the smoke test downgrades that domain's status to
``PASS_WITH_SILENT_EXCEPTIONS`` and the process exits 1. PASS now
requires ZERO orchestrator-caught exceptions on the canonical
inputs.

Authored per the 71st audit-doc follow-up's cross-domain spot-check
discipline; tightened per the 73rd-follow-up. The
candidate-promotion checklist at
``docs/templates/candidate-promotion-checklist.md`` references this
script under §Evaluation.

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

# The summary prints ✓ / ⓘ, and the Windows console is cp1252 — without this the run
# does all its work and then dies on the LAST line, taking the summary (including the
# `SILENT_EXC (candidate)` count the promotion checklist reads) with it. House pattern,
# same as tnv/detect.py::cli.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("smoke_test_detect_e2e")

RESULTS: list[tuple[str, str, str]] = []  # (domain, status, message)
ORCHESTRATOR_EXCEPTIONS: list[tuple[str, str]] = []  # (domain, logger_message)
SCAFFOLD_MODE_GAPS: list[tuple[str, str]] = []  # (domain, logger_message) — informational only


class _OrchestratorExceptionCapture(logging.Handler):
    """Capture every logger.exception() / logger.error() emitted from
    ml.inference.*.detect during smoke-test runs. Per 73rd-follow-up
    discipline: silent try/except branches must surface as visible
    smoke-test failures, not just empty-result fallbacks.
    """

    def __init__(self, domain_logger_prefix: str) -> None:
        super().__init__(level=logging.ERROR)
        self.domain_logger_prefix = domain_logger_prefix
        self.captured: list[tuple[str, str]] = []  # (level, message)

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith(self.domain_logger_prefix):
            msg = self.format(record)
            self.captured.append((record.levelname, msg))


def _attach_capture(orchestrator_module_name: str) -> _OrchestratorExceptionCapture:
    """Attach an exception-capture handler to the orchestrator's logger."""
    handler = _OrchestratorExceptionCapture(orchestrator_module_name)
    handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
    logging.getLogger(orchestrator_module_name).addHandler(handler)
    return handler


def _record(domain: str, status: str, message: str = "") -> None:
    RESULTS.append((domain, status, message))
    print(f"  {domain}: {status}{(' — ' + message) if message else ''}")


def _finalize_status(
    domain: str,
    base_message: str,
    capture: _OrchestratorExceptionCapture,
    *,
    expected_stage: str = "candidate",
) -> None:
    """Downgrade PASS to PASS_WITH_SILENT_EXCEPTIONS if the orchestrator
    caught anything during the smoke test.

    Per 73rd-follow-up: silent try/except branches are the failure mode
    we are explicitly hunting. Per 75th-follow-up refinement: only
    candidate-stage dispatch paths fail the smoke test on silent
    exceptions. Scaffold-mode paths report PASS_WITH_SCAFFOLD_GAP
    (informational; not a wiring bug — the head isn't trained yet).

    The 73rd rule's spirit was "the orchestrator is wired incorrectly to
    its TRAINED head." Scaffold-mode heads aren't trained; expecting
    them to be wired is wrong. Future adoption ADRs will close the
    scaffold-mode gaps as part of promoting those heads to candidate.
    """
    if not capture.captured:
        _record(domain, "PASS", base_message)
        return
    summaries = "; ".join(
        msg.split("\n", 1)[0] for _, msg in capture.captured[:3]
    )
    if expected_stage == "scaffold":
        suffix = (
            f" — orchestrator caught {len(capture.captured)} exception(s) "
            f"(EXPECTED for scaffold-mode head): {summaries}"
        )
        _record(domain, "PASS_WITH_SCAFFOLD_GAP", base_message + suffix)
        for level, msg in capture.captured:
            SCAFFOLD_MODE_GAPS.append((domain, f"[{level}] {msg.split(chr(10), 1)[0]}"))
        return
    suffix = f" but ORCHESTRATOR CAUGHT {len(capture.captured)} exception(s): {summaries}"
    _record(domain, "PASS_WITH_SILENT_EXCEPTIONS", base_message + suffix)
    for level, msg in capture.captured:
        first_line = msg.split("\n", 1)[0]
        ORCHESTRATOR_EXCEPTIONS.append((domain, f"[{level}] {first_line}"))


def smoke_solar() -> None:
    """Solar detect() end-to-end."""
    print("=== SOLAR ===")
    capture = _attach_capture("ml.inference.solar.thermal.detect")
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
        _finalize_status("SOLAR", f"detect() returned {len(detections)} detection(s) on uniform-25°C tile", capture)
        for i, d in enumerate(detections[:2]):
            print(f"    [{i}]: head_key={d.head_key} model_version={d.model_version} "
                  f"tenant_id={d.tenant_id} crs={d.crs} confidence={d.confidence:.4f}")
    except Exception as e:
        _record("SOLAR", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_methane() -> None:
    """Methane hyperspectral detect() end-to-end. Completes deferred half
    of the 71st-follow-up by constructing a MethaneExtraction and running
    detect() on it. Per 72nd-follow-up workstream."""
    print("\n=== METHANE (hyperspectral) ===")
    capture = _attach_capture("ml.inference.oil_gas.methane.detect")
    try:
        from thermography.extract.methane.contract import (
            MethaneExtraction, CapturePose,
        )
        from ml.inference.oil_gas.methane.detect import detect

        # Uniform zero column-density tile (no plume) exercises the full
        # orchestrator path including HyperspectralPlumeDetectorNeural.from_pretrained().
        extraction = MethaneExtraction(
            sensor_type="hyperspectral",
            data=np.zeros((64, 64), dtype=np.float32),  # ppm·m; no plume
            units="ppm_m",
            capture_timestamp_utc=datetime(2026, 5, 31, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=CapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=120.0,
                yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
            ),
            wind=None,  # optional
            ambient={
                "air_temp_c": 20.0, "rh_percent": 45.0, "pressure_hpa": 1013.0,
            },
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-05-31",
                "wavelength_cal_id": "smoke-test-wcal-1.0",
                "wavelength_rmse_nm": 0.5,
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 64},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("METHANE", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _finalize_status("METHANE", f"detect() returned {len(detections)} detection(s) on zero-plume tile", capture)
        for i, d in enumerate(detections[:2]):
            mv = getattr(d, "model_version", None)
            tid = getattr(d, "tenant_id", None)
            crs = getattr(d, "crs", None)
            print(f"    [{i}]: model_version={mv} tenant_id={tid} crs={crs}")
    except Exception as e:
        _record("METHANE", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_substation() -> None:
    """Substation component_classifier detect() end-to-end. Completes
    deferred half of the 71st-follow-up by constructing a
    SubstationExtraction and running detect() on it."""
    print("\n=== SUBSTATION (component) ===")
    capture = _attach_capture("ml.inference.substation.detect")
    try:
        from thermography.extract.substation.contract import (
            SubstationExtraction, SubstationCapturePose,
            SubstationAmbient, SubstationLoadContext,
        )
        from ml.inference.substation.detect import detect

        extraction = SubstationExtraction(
            modality="visual_rgb",
            data=np.full((64, 64, 3), 128, dtype=np.uint8),
            units="uint8",
            capture_timestamp_utc=datetime(2026, 5, 31, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=SubstationCapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=20.0,
                yaw_deg=0.0, pitch_deg=-30.0, roll_deg=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
                bay_name="smoke-test-bay",
            ),
            ambient=SubstationAmbient(
                air_temp_c=20.0, rh_percent=45.0, pressure_hpa=1013.0,
                wind_avg_m_per_s=1.5, wind_gust_m_per_s=2.5,
                solar_irradiance_w_per_m2=900.0,
            ),
            load_context=SubstationLoadContext(
                voltage_level_kv=138.0,
                bay_id="smoke-test-bay-1",
                inspection_load_class="full_load",
                load_percent=65.0,
                phase_a_current_a=200.0, phase_b_current_a=200.0,
                phase_c_current_a=200.0,
            ),
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-05-31",
                "camera_model": "smoke-test-substation-camera",
                "focal_length_mm": 10.5,  # visual_rgb-specific
                "zoom_level": 1.0,  # visual_rgb-specific
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 64},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
                "nerc_cip_classification": "public",
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("SUBSTATION", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _finalize_status("SUBSTATION", f"detect() returned {len(detections)} detection(s) on uniform-gray RGB tile", capture)
        for i, d in enumerate(detections[:2]):
            mv = getattr(d, "model_version", None)
            tid = getattr(d, "tenant_id", None)
            crs = getattr(d, "crs", None)
            print(f"    [{i}]: model_version={mv} tenant_id={tid} crs={crs}")
    except Exception as e:
        _record("SUBSTATION", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_methane_tdlas() -> None:
    """Methane TDLAS sensor_type end-to-end. Exercises the TdlasPlumeDetector
    scaffold-mode dispatch branch with the TDLAS-specific data shape (1-D
    time-series of ppm·m). Per 75th-follow-up cross-domain spot check —
    closes a deferred-from-74th item."""
    print("\n=== METHANE (tdlas) ===")
    capture = _attach_capture("ml.inference.oil_gas.methane.detect")
    try:
        from thermography.extract.methane.contract import (
            MethaneExtraction, CapturePose,
        )
        from ml.inference.oil_gas.methane.detect import detect

        # 1-D time-series of zero ppm·m values (no plume).
        extraction = MethaneExtraction(
            sensor_type="tdlas",
            data=np.zeros(128, dtype=np.float32),
            units="ppm_m",
            capture_timestamp_utc=datetime(2026, 6, 3, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=CapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=20.0,
                yaw_deg=0.0, pitch_deg=-30.0, roll_deg=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
            ),
            wind=None,
            ambient={
                "air_temp_c": 20.0, "rh_percent": 45.0, "pressure_hpa": 1013.0,
            },
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-06-03",
                "reference_cell_check_passed": True,
                "beam_alignment_check_passed": True,
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"n_samples": 128},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("METHANE_TDLAS", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _finalize_status(
            "METHANE_TDLAS",
            f"detect() returned {len(detections)} detection(s) on zero-concentration TDLAS trace (scaffold-mode head)",
            capture,
            expected_stage="scaffold",
        )
    except Exception as e:
        _record("METHANE_TDLAS", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_substation_uv_corona() -> None:
    """Substation uv_corona modality end-to-end. Exercises the CoronaDetector
    scaffold-mode dispatch branch. Photon-count units; different orchestrator
    path from visual_rgb / thermal_radiometric. Per 75th-follow-up cross-
    domain spot check — closes a deferred-from-74th item."""
    print("\n=== SUBSTATION (uv_corona) ===")
    capture = _attach_capture("ml.inference.substation.detect")
    try:
        from thermography.extract.substation.contract import (
            SubstationExtraction, SubstationCapturePose,
            SubstationAmbient, SubstationLoadContext,
        )
        from ml.inference.substation.detect import detect

        extraction = SubstationExtraction(
            modality="uv_corona",
            data=np.zeros((64, 64), dtype=np.float32),  # photon counts per pixel
            units="photon_count_per_minute",
            capture_timestamp_utc=datetime(2026, 6, 3, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=SubstationCapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=20.0,
                yaw_deg=0.0, pitch_deg=-30.0, roll_deg=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
                bay_name="smoke-test-bay",
            ),
            ambient=SubstationAmbient(
                air_temp_c=20.0, rh_percent=45.0, pressure_hpa=1013.0,
                wind_avg_m_per_s=1.5, wind_gust_m_per_s=2.5,
                solar_irradiance_w_per_m2=900.0,
            ),
            load_context=SubstationLoadContext(
                voltage_level_kv=138.0,
                bay_id="smoke-test-bay-1",
                inspection_load_class="full_load",
                load_percent=65.0,
                phase_a_current_a=200.0, phase_b_current_a=200.0,
                phase_c_current_a=200.0,
            ),
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-06-03",
                "camera_model": "smoke-test-uv-camera",
                "solar_blind_window_nm": (240, 280),
                "gain_setting": 100,
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 64},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
                "nerc_cip_classification": "public",
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("SUBSTATION_UV", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _finalize_status(
            "SUBSTATION_UV",
            f"detect() returned {len(detections)} detection(s) on zero-photon UV tile (scaffold-mode head)",
            capture,
            expected_stage="scaffold",
        )
    except Exception as e:
        _record("SUBSTATION_UV", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_substation_thermal() -> None:
    """Substation thermal_radiometric modality end-to-end. Exercises a
    DIFFERENT orchestrator dispatch branch than the visual_rgb smoke
    test — the thermal_radiometric branch calls component_classifier
    on the thermal °C array (not luminance) and conditionally invokes
    thermal_anomaly_detector. Per 74th-follow-up cross-domain spot
    check at the next layer: yesterday's discipline closure surfaced
    nothing in visual_rgb; what about the other 2 modalities?
    """
    print("\n=== SUBSTATION (thermal_radiometric) ===")
    capture = _attach_capture("ml.inference.substation.detect")
    try:
        from thermography.extract.substation.contract import (
            SubstationExtraction, SubstationCapturePose,
            SubstationAmbient, SubstationLoadContext,
        )
        from ml.inference.substation.detect import detect

        # Single-channel uniform-25°C thermal tile.
        extraction = SubstationExtraction(
            modality="thermal_radiometric",
            data=np.zeros((64, 64), dtype=np.float32) + 25.0,
            units="celsius",
            capture_timestamp_utc=datetime(2026, 6, 2, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=SubstationCapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=20.0,
                yaw_deg=0.0, pitch_deg=-30.0, roll_deg=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
                bay_name="smoke-test-bay",
            ),
            ambient=SubstationAmbient(
                air_temp_c=20.0, rh_percent=45.0, pressure_hpa=1013.0,
                wind_avg_m_per_s=1.5, wind_gust_m_per_s=2.5,
                solar_irradiance_w_per_m2=900.0,
            ),
            load_context=SubstationLoadContext(
                voltage_level_kv=138.0,
                bay_id="smoke-test-bay-1",
                inspection_load_class="full_load",
                load_percent=65.0,
                phase_a_current_a=200.0, phase_b_current_a=200.0,
                phase_c_current_a=200.0,
            ),
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-06-02",
                "camera_model": "smoke-test-thermal-camera",
                # thermal_radiometric-specific calibration keys
                "nuc_last_done_utc": "2026-06-02T10:00:00Z",
                "assumed_emissivity_table_id": "smoke-test-eps-1.0",
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 64},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
                "nerc_cip_classification": "public",
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("SUBSTATION_THERMAL", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _finalize_status(
            "SUBSTATION_THERMAL",
            f"detect() returned {len(detections)} detection(s) on uniform-25°C thermal tile",
            capture,
            # Component is candidate (real weights) but this dispatch path
            # uses thermal °C input (not luminance). Still treated as
            # candidate-stage since the head is trained; the orchestrator
            # path itself must not silently fail.
            expected_stage="candidate",
        )
        for i, d in enumerate(detections[:2]):
            mv = getattr(d, "model_version", None)
            tid = getattr(d, "tenant_id", None)
            print(f"    [{i}]: model_version={mv} tenant_id={tid}")
    except Exception as e:
        _record("SUBSTATION_THERMAL", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_methane_ogi() -> None:
    """Methane OGI sensor_type end-to-end. Exercises the OgiPlumeUNet
    scaffold-mode dispatch branch (vs hyperspectral which is candidate).
    Per 74th-follow-up cross-domain spot check.
    """
    print("\n=== METHANE (ogi) ===")
    capture = _attach_capture("ml.inference.oil_gas.methane.detect")
    try:
        from thermography.extract.methane.contract import (
            MethaneExtraction, CapturePose,
        )
        from ml.inference.oil_gas.methane.detect import detect

        extraction = MethaneExtraction(
            sensor_type="ogi",
            data=np.zeros((64, 64), dtype=np.float32),
            units="contrast_ratio",
            capture_timestamp_utc=datetime(2026, 6, 2, 14, 0, 0, tzinfo=timezone.utc),
            capture_pose=CapturePose(
                lat_deg=37.4, lon_deg=-122.1, alt_m_wgs84=20.0,
                yaw_deg=0.0, pitch_deg=-30.0, roll_deg=0.0,
                rtk_fix=True, horizontal_accuracy_m=0.02, vertical_accuracy_m=0.04,
            ),
            wind=None,
            ambient={
                "air_temp_c": 20.0, "rh_percent": 45.0, "pressure_hpa": 1013.0,
            },
            calibration={
                "sensor_calibration_id": "smoke-test-cal-1.0",
                "calibration_date_utc": "2026-06-02",
                "nuc_last_done_utc": "2026-06-02T10:00:00Z",
                "nuc_age_seconds_at_capture": 14400,
            },
            quality_flags=[],
            provenance={
                "tenant_id": "smoke-test-tenant",
                "site_id": "smoke-test-site",
                "mission_id": "smoke-test-mission",
                "extractor_version": "smoke-test-1.0",
                "extractor_params": {"tile_size_px": 64},
                "raw_paths": [],
                "raw_sha256": [],
                "model_version": None,
            },
        )
        detections = detect(extraction)
        if not isinstance(detections, list):
            _record("METHANE_OGI", "FAIL", f"detect() returned {type(detections).__name__}, not list")
            return
        _finalize_status(
            "METHANE_OGI",
            f"detect() returned {len(detections)} detection(s) on zero-contrast OGI tile (scaffold-mode head)",
            capture,
            expected_stage="scaffold",
        )
    except Exception as e:
        _record("METHANE_OGI", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def smoke_agriculture() -> None:
    """Agriculture plant_counter detect() end-to-end."""
    print("\n=== AGRICULTURE (plant_count) ===")
    capture = _attach_capture("ml.inference.agriculture.detect")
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
        _finalize_status("AGRICULTURE", f"detect() returned {len(detections)} detection(s) on uniform-gray RGB tile", capture)
        for i, d in enumerate(detections[:2]):
            print(f"    [{i}]: head_key={d.head_key} model_version={d.model_version} "
                  f"tenant_id={d.tenant_id} crs={d.crs} confidence={d.confidence:.4f}")
    except Exception as e:
        _record("AGRICULTURE", "ERROR", f"{type(e).__name__}: {e}")
        import traceback; traceback.print_exc()


def main() -> int:
    smoke_solar()
    smoke_methane()
    smoke_methane_ogi()
    smoke_methane_tdlas()
    smoke_substation()
    smoke_substation_thermal()
    smoke_substation_uv_corona()
    smoke_agriculture()

    print("\n" + "=" * 60)
    print("SMOKE TEST SUMMARY")
    print("=" * 60)
    pass_count = sum(1 for _, s, _ in RESULTS if s == "PASS")
    silent_count = sum(1 for _, s, _ in RESULTS if s == "PASS_WITH_SILENT_EXCEPTIONS")
    scaffold_gap_count = sum(1 for _, s, _ in RESULTS if s == "PASS_WITH_SCAFFOLD_GAP")
    fail_count = sum(1 for _, s, _ in RESULTS if s in ("FAIL", "ERROR"))
    warn_count = sum(1 for _, s, _ in RESULTS if s in ("DEFERRED", "WARN"))
    for domain, status, message in RESULTS:
        symbol = {
            "PASS": "✓", "FAIL": "✗", "ERROR": "✗",
            "DEFERRED": "○", "WARN": "△",
            "PASS_WITH_SILENT_EXCEPTIONS": "✗",  # candidate-stage = real failure
            "PASS_WITH_SCAFFOLD_GAP": "ⓘ",     # scaffold-stage = expected gap
        }.get(status, "?")
        print(f"  {symbol} {domain:20s} {status}")
    print(
        f"\nPASS: {pass_count} | SCAFFOLD_GAP: {scaffold_gap_count} | "
        f"SILENT_EXC (candidate): {silent_count} | "
        f"FAIL/ERROR: {fail_count} | DEFERRED/WARN: {warn_count}"
    )
    if ORCHESTRATOR_EXCEPTIONS:
        print("\nORCHESTRATOR-CAUGHT EXCEPTIONS — CANDIDATE-STAGE (silent wiring failures):")
        for domain, msg in ORCHESTRATOR_EXCEPTIONS:
            print(f"  {domain}: {msg}")
    if SCAFFOLD_MODE_GAPS:
        print("\nSCAFFOLD-MODE WIRING GAPS (informational; will be closed when these heads land real weights):")
        for domain, msg in SCAFFOLD_MODE_GAPS:
            print(f"  {domain}: {msg}")
    # Per 75th-follow-up refinement: only candidate-stage silent exceptions
    # fail the smoke test. Scaffold-mode gaps are documented + informational.
    return 0 if (fail_count == 0 and silent_count == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
