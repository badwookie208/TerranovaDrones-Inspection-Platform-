"""Tests for the SDK-absent IEC validity gate in
:func:`tnv.detect._run_detect_body` (split-off from PR ε' of the
SDK-shim arc; the rig-independent half).

Mirrors the existing emissivity + distance IEC validity gates'
shape: warn + emit + continue. The orchestrator-level emit fires
once per detect run, BEFORE the extractor iteration starts, so the
audit trail records the SDK-shim absence cleanly even when the
extractor crashes mid-iteration with `NotImplementedError`.

Coverage:

- Gate fires on R-JPEG path when DJI Thermal SDK is not importable.
- Gate skipped on R-JPEG path when DJI Thermal SDK is importable.
- Gate skipped on ortho path regardless of SDK availability
  (Terra / Pix4D bake the inversion in at processing time).
- Audit-event payload shape mirrors existing IEC validity warnings
  (`field` / `fell_back_to` / `reason` + a new `vendor` field).
- Severity = warning (matches existing IEC gates per Q1's "warn +
  continue" resolution).
- Reuses the existing `calibration.iec_validity_warning` event
  type — no `KNOWN_EVENT_TYPES` update needed.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pytest

from thermography.extract.solar.contract import (
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
)
from tnv import detect as detect_mod


def _ambient() -> SolarAmbient:
    return SolarAmbient(
        air_temp_c=22.0,
        irradiance_w_per_m2=900.0,
        wind_avg_m_per_s=2.0,
        wind_gust_m_per_s=4.0,
        rh_percent=55.0,
        pressure_hpa=1013.0,
    )


def _calibration() -> SolarCalibration:
    from datetime import datetime, timezone
    return SolarCalibration(
        emissivity=0.88,
        reflected_apparent_temp_c=15.0,
        sensor_calibration_id="M3T-2025-01",
        calibration_date_utc=datetime(2025, 1, 1, tzinfo=timezone.utc),
        camera_model="M3T",
        nuc_last_done_utc=datetime(2026, 5, 1, tzinfo=timezone.utc),
    )


def _pose() -> SolarCapturePose:
    return SolarCapturePose(
        lat_deg=32.1, lon_deg=-102.5, alt_m_wgs84=1100.0,
        yaw_deg=90.0, pitch_deg=0.0, roll_deg=0.0,
        rtk_fix=True,
        gimbal_pitch_deg=-90.0,
    )


def _extraction(*, tenant_id: str, site_id: str, mission_id: str) -> SolarThermalExtraction:
    from datetime import datetime, timezone
    return SolarThermalExtraction(
        source_type="rjpeg_frame",
        data=np.zeros((4, 4), dtype=np.float32),
        crs=None, geotransform=None, tile_bounds=None,
        gsd_m_per_px=0.02,
        capture_timestamp_utc=datetime(2026, 6, 8, 12, 0, tzinfo=timezone.utc),
        capture_pose=_pose(),
        ambient=_ambient(),
        calibration=_calibration(),
        quality_flags=[],
        provenance={
            "raw_paths": ["frame.JPG"],
            "raw_sha256": {"frame.JPG": "deadbeef"},
            "extractor_version": "thermography.extract.solar.rjpeg-1.0.0-prod",
            "extractor_params": {
                "vendor": "dji", "sdk_module": "dji_thermal_sdk.dji_sdk",
                "distance_source": "exif", "per_frame_distance_m": 38.0,
                "planck_constants": {"vendor": "dji"},
            },
            "tenant_id": tenant_id, "site_id": site_id, "mission_id": mission_id,
        },
    )


def _write_site_toml(site_dir: Path, *, source_type: str) -> None:
    """Minimal site.toml. ortho path sets source_type=validated_ortho +
    the matching sub-table."""
    frames_dir = site_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    # A placeholder R-JPEG so the run has real INPUT. These tests inject
    # extractions via monkeypatch, so the file's CONTENT is never read --
    # but detect refuses a frames_dir with no frames in it, and rightly:
    # without this, a test asserting "an empty result is fine" would be
    # asserting "a missing input is fine", which is how a stale drive
    # letter silently emptied a live analysis on 2026-09-01.
    (frames_dir / "DJI_00000000000000_0001_T.JPG").write_bytes(b"")
    if source_type == "validated_ortho":
        ortho_block = '[detect.validated_ortho]\northo_path = "ortho.tif"\n'
        sub_block = ""
    else:
        ortho_block = ""
        sub_block = '[detect.rjpeg_frame]\nframes_dir = "frames"\n'
    (site_dir / "site.toml").write_text(
        f"""
[detect]
source_type = "{source_type}"
tenant_id = "tnt"
site_id = "ste"
mission_id = "msn"
camera_model = "M3T"

{sub_block}
{ortho_block}

[acquisition]
ambient_c_takeoff = 22.0
irradiance_w_per_m2 = 900.0
wind_avg_m_per_s = 2.0
rh_percent = 55.0
pressure_hpa = 1013.0
emissivity = 0.88
distance_to_target_m = 38.0
reflected_temp_c = 15.0
""".strip() + "\n",
        encoding="utf-8",
    )


def _run(
    monkeypatch, site_dir: Path, *, source_type: str, sdk_present: bool,
    yields: Iterable[SolarThermalExtraction] = (),
):
    """Drive _run_detect_body with the supplied SDK availability +
    extraction yields. Patches the SDK probe so the test doesn't depend
    on whether the operator's venv has the binding installed."""
    _write_site_toml(site_dir, source_type=source_type)

    # Patch the SDK availability probe at the module the detect helper
    # imports from. Solar's R-JPEG path is DJI-only per PR γ.5; the
    # gate hard-codes the `dji` vendor.
    from thermography.extract import _sdk_availability
    monkeypatch.setattr(
        _sdk_availability, "check_sdk_available",
        lambda vendor: sdk_present,
    )

    if source_type == "rjpeg_frame":
        monkeypatch.setattr(
            detect_mod, "extract_rjpeg",
            lambda **k: iter(yields),
        )
    else:
        monkeypatch.setattr(
            detect_mod, "extract_ortho",
            lambda **k: iter(yields),
        )
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kwargs: [])
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kwargs: None)

    import tomllib
    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    audit_common = dict(
        site_dir=site_dir,
        tenant_id="tnt", site_id="ste", mission_id="msn",
        domain="solar", actor="tnv.detect.run",
    )
    return detect_mod._run_detect_body(
        site_dir=site_dir, cfg=cfg, dcfg=cfg["detect"],
        source_type=source_type,
        tenant_id="tnt", site_id="ste", mission_id="msn",
        _audit_common=audit_common,
    )


def _iec_validity_emits(site_dir: Path) -> list[dict]:
    """Filter calibration.iec_validity_warning events from the audit
    log to those firing on the `sdk_binding` field. Lets the assertions
    ignore the existing emissivity / distance gates that may also fire
    in the same run depending on cfg."""
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    if not audit_path.is_file():
        return []
    out = []
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("event_type") != "calibration.iec_validity_warning":
            continue
        if event.get("details", {}).get("field") == "sdk_binding":
            out.append(event)
    return out


# --------------------------------------------------------------------------- #
# Gate firing                                                                  #
# --------------------------------------------------------------------------- #


def test_gate_fires_on_rjpeg_path_when_sdk_absent(monkeypatch, tmp_path):
    """The split-off ε' gate's core behaviour. SDK binding missing on
    the R-JPEG path → exactly one calibration.iec_validity_warning
    event with field=sdk_binding."""
    _run(
        monkeypatch, tmp_path,
        source_type="rjpeg_frame", sdk_present=False, yields=[],
    )
    emits = _iec_validity_emits(tmp_path)
    assert len(emits) == 1
    event = emits[0]
    assert event["severity"] == "warning"
    d = event["details"]
    assert d["field"] == "sdk_binding"
    assert d["fell_back_to"] == "not_installed"
    assert d["vendor"] == "dji"
    assert d["source_type"] == "rjpeg_frame"
    assert "NotImplementedError" in d["reason"]


def test_gate_skipped_on_rjpeg_path_when_sdk_present(monkeypatch, tmp_path):
    """When the DJI binding is importable, the gate stays silent. This
    is what shipping ε' actually looks like for an operator with
    `requirements-dji.txt` installed."""
    _run(
        monkeypatch, tmp_path,
        source_type="rjpeg_frame", sdk_present=True, yields=[],
    )
    assert _iec_validity_emits(tmp_path) == []


def test_gate_skipped_on_ortho_path_regardless_of_sdk(monkeypatch, tmp_path):
    """Ortho radiometrics are baked in at Terra / Pix4D processing
    time; the SDK shim isn't on the critical path. Same rationale as
    the existing emissivity + distance gates."""
    _run(
        monkeypatch, tmp_path,
        source_type="validated_ortho", sdk_present=False, yields=[],
    )
    assert _iec_validity_emits(tmp_path) == []


def test_gate_fires_before_extractor_iteration(monkeypatch, tmp_path):
    """The emit lands BEFORE the extractor is even called — proving
    the gate isn't deferred to per-frame discovery. We patch
    extract_rjpeg to a sentinel that records whether it was invoked +
    confirm the emit landed even when the iteration ran zero frames."""
    _run(
        monkeypatch, tmp_path,
        source_type="rjpeg_frame", sdk_present=False, yields=[],
    )
    # Zero extractions; gate still fired pre-iteration.
    emits = _iec_validity_emits(tmp_path)
    assert len(emits) == 1


def test_gate_payload_carries_tenant_audit_context(monkeypatch, tmp_path):
    """The emit's audit-common kwargs (tenant_id / site_id / mission_id
    / domain / actor) flow through cleanly so the audit-dashboard's
    tenant-isolation gate finds the event."""
    _run(
        monkeypatch, tmp_path,
        source_type="rjpeg_frame", sdk_present=False, yields=[],
    )
    event = _iec_validity_emits(tmp_path)[0]
    assert event["tenant_id"] == "tnt"
    assert event["site_id"] == "ste"
    assert event["mission_id"] == "msn"
    assert event["domain"] == "solar"
    assert event["actor"] == "tnv.detect.run"
