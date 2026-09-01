"""`frames_dir` must REFUSE, not return an empty run.

Regression test for the 2026-09-01 incident: block 087's `site.toml` carried
`frames_dir = "D:/DCIM/..."`, the drive letter its SD card held at flight time.
The archive had since moved to `G:`. Re-running detect read zero frames, wrote
`raw_anomalies.json` = [] and `solar_detections.json` = [] over a live
5,837-detection analysis, reported `detection_count: 0`, and exited 0.

Nothing in that output distinguished it from a genuinely clean site. The run
even printed "detect run is UNPUBLISHABLE", which is the NORMAL outcome for
that site. The only tell was that 1,372 frames finished in seconds.

So the two tests that matter here are not "does it raise" but:

* it raises for BOTH shapes of missing input (no directory, and a directory
  with no frames in it) -- an operator who copies only the visible frames hits
  the second one, and it fails exactly as loudly; and
* it raises BEFORE touching the filesystem, so a stale path cannot destroy the
  previous run's analysis on its way to failing. That is the property that
  turns a silent data loss into a typo the operator fixes in ten seconds.
"""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from tnv import detect as detect_mod


def _write_site_toml(site_dir: Path, *, frames_dir: str) -> None:
    (site_dir / "site.toml").write_text(
        f"""
[detect]
source_type = "rjpeg_frame"
tenant_id = "tnt"
site_id = "ste"
mission_id = "msn"
camera_model = "M3T"

[detect.rjpeg_frame]
frames_dir = "{frames_dir}"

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


def _run(site_dir: Path, *, frames_dir: str):
    _write_site_toml(site_dir, frames_dir=frames_dir)
    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    return detect_mod._run_detect_body(
        site_dir=site_dir, cfg=cfg, dcfg=cfg["detect"],
        source_type="rjpeg_frame",
        tenant_id="tnt", site_id="ste", mission_id="msn",
        _audit_common=dict(
            site_dir=site_dir, tenant_id="tnt", site_id="ste",
            mission_id="msn", domain="solar", actor="tnv.detect.run",
        ),
    )


def test_missing_frames_dir_raises(tmp_path):
    """The 087 case: the configured drive letter no longer exists."""
    with pytest.raises(detect_mod.FramesNotFoundError) as exc:
        _run(tmp_path, frames_dir="Q:/DCIM/does-not-exist")
    assert "does not exist" in str(exc.value)
    # The operator needs the path they typed, not a generic failure.
    assert "does-not-exist" in str(exc.value)


def test_empty_frames_dir_raises(tmp_path):
    """The directory resolves but holds no frames -- e.g. only the visible
    frames were copied off the card. Fails as loudly as a missing drive."""
    (tmp_path / "frames").mkdir()
    with pytest.raises(detect_mod.FramesNotFoundError) as exc:
        _run(tmp_path, frames_dir="frames")
    assert "No frames" in str(exc.value)


def test_non_thermal_files_do_not_satisfy_the_gate(tmp_path):
    """A folder of stray non-image files is still an empty frame set."""
    frames = tmp_path / "frames"
    frames.mkdir()
    (frames / "notes.txt").write_text("not a frame", encoding="utf-8")
    (frames / "MEDIA.DAT").write_text("nor this", encoding="utf-8")
    with pytest.raises(detect_mod.FramesNotFoundError):
        _run(tmp_path, frames_dir="frames")


#: What a refused run is allowed to leave behind. The audit log is append-only
#: and a refusal is exactly the kind of thing it exists to record -- the run was
#: attempted, and it stopped. Everything else is derived DATA, and a refusal
#: that writes derived data is the bug this file is about.
_REFUSAL_MAY_CREATE = {"site.toml", "analysis", "audit_log.jsonl"}


def test_refusal_writes_no_derived_data(tmp_path):
    """🔴 The property that makes this a data-loss fix rather than a nicer
    error message: the refusal writes no detections, anomalies or summary.

    It MAY record itself in the audit log -- that is wanted, not tolerated.
    """
    before = {p for p in tmp_path.rglob("*")}
    with pytest.raises(detect_mod.FramesNotFoundError):
        _run(tmp_path, frames_dir="Q:/DCIM/does-not-exist")
    created = {p.name for p in tmp_path.rglob("*")} - {p.name for p in before}
    assert created <= _REFUSAL_MAY_CREATE, (
        f"refusal created derived data: {created - _REFUSAL_MAY_CREATE}")

    # Named explicitly so a rename cannot quietly slip past the set above.
    for name in ("raw_anomalies.json", "solar_detections.json",
                 "anomalies.json", "summary.json", "detect_summary.json",
                 "frame_tracks.json"):
        assert not (tmp_path / "analysis" / name).exists(), (
            f"refusal wrote {name}")


def test_the_refusal_is_on_the_record(tmp_path):
    """A refused run must be visible after the fact, not just on stderr."""
    with pytest.raises(detect_mod.FramesNotFoundError):
        _run(tmp_path, frames_dir="Q:/DCIM/does-not-exist")
    log = tmp_path / "analysis" / "audit_log.jsonl"
    assert log.is_file() and log.read_text(encoding="utf-8").strip(), (
        "a refused run left no audit trail")


def test_refusal_leaves_a_previous_analysis_intact(tmp_path):
    """The actual 087 loss: a stale path overwrote a real analysis with [].

    Fails if the gate is moved below the first write, which is the only way
    this regression comes back.
    """
    analysis = tmp_path / "analysis"
    analysis.mkdir()
    payload = [{"detection_id": "keep-me"}] * 3
    for name in ("raw_anomalies.json", "solar_detections.json",
                 "anomalies.json"):
        (analysis / name).write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(detect_mod.FramesNotFoundError):
        _run(tmp_path, frames_dir="Q:/DCIM/does-not-exist")

    for name in ("raw_anomalies.json", "solar_detections.json",
                 "anomalies.json"):
        kept = json.loads((analysis / name).read_text(encoding="utf-8"))
        assert kept == payload, f"{name} was clobbered by a refused run"
