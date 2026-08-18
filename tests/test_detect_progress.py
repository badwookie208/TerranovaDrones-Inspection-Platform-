"""Detect reports progress, and the report is real.

Detect is ~95% of a run's wall clock. It used to print "starting" and then nothing for
an hour, so an operator on a field laptop could not distinguish a slow run from a hung
one. These tests cover the callback that feeds both surfaces (the terminal bar and the
operator panel's stage row).

⚠️ The emit is deliberately wrapped in ``except Exception`` so a display concern can
never sink a detect run — which means a bug in the emit itself would be swallowed and
logged at debug, and the run would look completely normal while reporting nothing. That
happened during development: the total was referenced before it was ever defined, and
the only symptom was a bar that never appeared. So the first test below asserts the
callback is CALLED, with the right numbers — it is the only thing standing between that
silent failure and the field.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from tnv import detect as detect_mod
from thermography.extract.solar.contract import (
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
)

pytest.importorskip("torch")

T0 = datetime(2026, 7, 31, 12, 30, tzinfo=timezone.utc)
LAT0, LON0 = 32.1131, -102.5570
N_FRAMES = 7


def _extraction(order: int) -> SolarThermalExtraction:
    return SolarThermalExtraction(
        source_type="rjpeg_frame",
        data=np.full((8, 8), 58.9, dtype=np.float32),
        crs=None, geotransform=None, tile_bounds=None,
        gsd_m_per_px=0.033,
        capture_timestamp_utc=T0,
        capture_pose=SolarCapturePose(
            lat_deg=LAT0, lon_deg=LON0, alt_m_wgs84=1100.0, yaw_deg=0.0,
            pitch_deg=0.0, roll_deg=0.0, rtk_fix=False, gimbal_pitch_deg=-90.0,
        ),
        ambient=SolarAmbient(air_temp_c=33.9, irradiance_w_per_m2=1012.0,
                             rh_percent=25.0),
        calibration=SolarCalibration(
            emissivity=0.88, reflected_apparent_temp_c=33.9,
            sensor_calibration_id="cal", camera_model="M3T",
            calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc),
        ),
        quality_flags=[],
        provenance={
            "raw_paths": [f"f{order}_T.JPG"],
            "raw_sha256": {f"f{order}_T.JPG": f"{order:012d}"},
            "extractor_version": "thermography.extract.solar.rjpeg-1.0.0-prod",
            "extractor_params": {},
            "tenant_id": "tnt", "site_id": "ste", "mission_id": "msn",
        },
    )


def _site(site_dir: Path) -> None:
    frames = site_dir / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    # Real files on disk: the total comes from globbing this directory, so a fixture
    # with an empty frames_dir would silently assert against a total of zero.
    for i in range(N_FRAMES):
        (frames / f"f{i}_T.JPG").write_bytes(b"")
    (site_dir / "site.toml").write_text(
        "\n".join([
            "[detect]", 'source_type = "rjpeg_frame"', 'tenant_id = "tnt"',
            'site_id = "ste"', 'mission_id = "msn"', 'camera_model = "M3T"',
            "", "[detect.rjpeg_frame]", 'frames_dir = "frames"',
            "", "[acquisition]", "ambient_c_takeoff = 33.9",
            "irradiance_w_per_m2 = 1012.0", "rh_percent = 25.0",
            "emissivity = 0.88", "reflected_temp_c = 33.9",
        ]) + "\n", encoding="utf-8")


def _run(monkeypatch, site_dir, **kwargs):
    _site(site_dir)

    def _fake_extract(**_kw):
        for i in range(N_FRAMES):
            yield _extraction(i)

    # **_ so a new detect() keyword does not break every double at once — this
    # signature change broke 11 tests, none of them for a real reason.
    def _fake_detect(extraction, *, thumbnail_dir=None, module_sink=None,
                     coverage_sink=None, **_):
        return []

    monkeypatch.setattr(detect_mod, "extract_rjpeg", _fake_extract)
    monkeypatch.setattr(detect_mod, "detect", _fake_detect)
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kw: None)
    return detect_mod.run(site_dir, force=True, **kwargs)


def _extractions(result) -> int:
    """How many frames detect actually processed.

    run() does not return this; it lands in the summary the run writes, which is
    also what the audit trail reports against.
    """
    return json.loads(
        Path(result["summary_json"]).read_text(encoding="utf-8")
    )["total_extractions"]


def test_progress_is_reported_once_per_frame_against_the_real_total(
        monkeypatch, tmp_path):
    """🔴 The regression guard. An emit that raises is swallowed by design, so
    'the callback ran at all, with a sane total' has to be asserted explicitly."""
    seen: list[tuple[int, int]] = []
    _run(monkeypatch, tmp_path, on_progress=lambda d, t: seen.append((d, t)))

    assert seen, (
        "detect reported no progress at all — the emit is wrapped in a bare except, "
        "so an error inside it would look exactly like this"
    )
    assert [d for d, _ in seen] == list(range(1, N_FRAMES + 1)), (
        "progress must count each frame once, monotonically"
    )
    assert {t for _, t in seen} == {N_FRAMES}, (
        "the total must be the frame count known before the run, not a moving target"
    )


def test_a_broken_callback_cannot_sink_the_run(monkeypatch, tmp_path):
    """Progress is a display concern. An operator panel that raises mid-repaint
    must not cost an hour of detect."""
    def _explode(done, total):
        raise RuntimeError("the panel blew up")

    result = _run(monkeypatch, tmp_path, on_progress=_explode)

    assert _extractions(result) == N_FRAMES


def test_no_callback_is_the_unchanged_path(monkeypatch, tmp_path):
    """Every existing caller passes nothing; that path must stay exactly as it was."""
    result = _run(monkeypatch, tmp_path)

    assert _extractions(result) == N_FRAMES


# --------------------------------------------------------------------------- #
# The CLI bar                                                                  #
# --------------------------------------------------------------------------- #


class _FakeStream:
    def __init__(self, tty: bool) -> None:
        self.tty = tty
        self.text = ""

    def isatty(self) -> bool:
        return self.tty

    def write(self, s: str) -> int:
        self.text += s
        return len(s)

    def flush(self) -> None:
        pass


def _drive_cli(monkeypatch, tmp_path, *, tty: bool) -> _FakeStream:
    """Run the CLI against a stubbed detect that reports 40 frames."""
    (tmp_path / "site.toml").write_text("", encoding="utf-8")

    def _fake_run(site_dir, *, force=False, on_progress=None):
        if on_progress is not None:
            for i in range(1, 41):
                on_progress(i, 40)
        return {"detection_count": 0, "unpublishable": True}

    stream = _FakeStream(tty)
    monkeypatch.setattr(detect_mod, "run", _fake_run)
    monkeypatch.setattr(detect_mod.sys, "stderr", stream)
    monkeypatch.setattr(detect_mod.sys, "argv", ["tnv-detect", str(tmp_path)])
    assert detect_mod.cli() == 0
    return stream


def test_the_terminal_bar_paints_on_a_tty(monkeypatch, tmp_path, capsys):
    stream = _drive_cli(monkeypatch, tmp_path, tty=True)

    assert "40/40" in stream.text
    assert "100%" in stream.text
    assert "\r" in stream.text, "the bar must repaint one line, not scroll"


def test_the_bar_is_silent_when_output_is_redirected(monkeypatch, tmp_path):
    """🔴 A carriage-return bar in a log file or CI transcript is thousands of
    unreadable lines. Not a TTY -> not a bar."""
    stream = _drive_cli(monkeypatch, tmp_path, tty=False)

    assert stream.text == ""


def test_the_json_result_still_goes_to_stdout(monkeypatch, tmp_path, capsys):
    """The bar shares the terminal with a machine-readable result; the bar goes to
    stderr precisely so anything parsing stdout is unaffected."""
    _drive_cli(monkeypatch, tmp_path, tty=True)

    out = capsys.readouterr().out
    assert json.loads(out)["detection_count"] == 0
