"""
Unit tests for tnv.ingest (DJI flight folder audit + EXIF check).

The module is the field-side gate that catches missions like the May 2025
Permian flights where Infrared payload was disabled and nobody noticed
until Terra processing failed two days later.

Coverage:
  - KNOWN_THERMAL_CAMERAS drift guard.
  - _classify_filename: _V.JPG / _T.JPG / other / case insensitivity.
  - _camera_model_from_exif: known camera detected, unknown returned raw,
    empty returns None.
  - IngestReport dataclass: fail / warn / to_dict.
  - audit_folder folder structure cases (zero EXIF reads — uses
    monkeypatch on _read_exif so the test doesn't need real EXIF):
      * Not a directory.
      * Empty folder (no _V or _T).
      * Visible only (no _T) -> fail (the Permian failure mode).
      * Thermal only (no _V) -> warn but pass.
      * 1:1 parity -> pass.
      * Off-ratio parity -> fail.
      * Recursive walk (rglob).
  - audit_folder EXIF checks with canned EXIF:
      * camera_models counter populated.
      * thermal_resolution stamped from primary camera.
      * Thermal dimensions mismatch -> warn.
      * Emissivity out of 0.80-0.95 -> warn.
      * Reflected temp at 25 C default -> warn.
      * Unreadable EXIF -> warn (does not crash).
  - CLI: usage error, exit 0 on pass, exit 1 on fail.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv import ingest as i_mod
from tnv.ingest import (
    KNOWN_THERMAL_CAMERAS,
    IngestReport,
    _camera_model_from_exif,
    _classify_filename,
    audit_folder,
    cli,
)


# --------------------------------------------------------------------------- #
# Constants                                                                    #
# --------------------------------------------------------------------------- #


def test_known_thermal_cameras_includes_documented_payloads() -> None:
    """Drift guard: removing a camera here breaks operators flying that hardware."""
    for cam in ("M3T", "H30T", "XT2", "H20T", "M30T"):
        assert cam in KNOWN_THERMAL_CAMERAS
        spec = KNOWN_THERMAL_CAMERAS[cam]
        assert "thermal_w" in spec and "thermal_h" in spec
        assert "rgb_w" in spec and "rgb_h" in spec


def test_known_thermal_cameras_m3t_resolution_is_640x512() -> None:
    """M3T is the workhorse payload; the resolution is hardcoded across
    several downstream modules."""
    assert KNOWN_THERMAL_CAMERAS["M3T"]["thermal_w"] == 640
    assert KNOWN_THERMAL_CAMERAS["M3T"]["thermal_h"] == 512


def test_known_thermal_cameras_h30t_resolution_is_1280x1024() -> None:
    """H30T is the M400 payload; downstream report.py keys off this resolution."""
    assert KNOWN_THERMAL_CAMERAS["H30T"]["thermal_w"] == 1280
    assert KNOWN_THERMAL_CAMERAS["H30T"]["thermal_h"] == 1024


# --------------------------------------------------------------------------- #
# _classify_filename                                                           #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "name,expected",
    [
        ("DJI_0001_V.JPG", "V"),
        ("DJI_0001_T.JPG", "T"),
        ("DJI_0001_v.jpg", "V"),  # case-insensitive
        ("DJI_0001_t.jpg", "T"),
        ("DJI_0001_W.JPG", None),  # wide — not visible nor thermal
        ("DJI_0001.JPG", None),  # no suffix
        ("README.md", None),
        ("", None),
    ],
)
def test_classify_filename(name: str, expected) -> None:
    assert _classify_filename(name) == expected


# --------------------------------------------------------------------------- #
# _camera_model_from_exif                                                      #
# --------------------------------------------------------------------------- #


def test_camera_model_from_exif_detects_m3t() -> None:
    assert _camera_model_from_exif({"Image Model": "M3T"}) == "M3T"


def test_camera_model_from_exif_strips_whitespace_and_uppercases() -> None:
    """Real EXIF strings may have spaces or different casing."""
    assert _camera_model_from_exif({"EXIF Model": " m 3 t "}) == "M3T"


def test_camera_model_from_exif_falls_back_to_exif_model_key() -> None:
    """Some firmwares emit Image Model; others emit EXIF Model — handle either."""
    assert _camera_model_from_exif({"EXIF Model": "H30T"}) == "H30T"


def test_camera_model_from_exif_unknown_returned_raw() -> None:
    """An unknown camera string should still be returned (not None) so the
    operator can see what was detected."""
    assert _camera_model_from_exif({"Image Model": "FutureCam-XYZ"}) == "FutureCam-XYZ"


def test_camera_model_from_exif_empty_returns_none() -> None:
    assert _camera_model_from_exif({}) is None
    assert _camera_model_from_exif({"Image Model": ""}) is None


# --------------------------------------------------------------------------- #
# IngestReport                                                                 #
# --------------------------------------------------------------------------- #


def test_ingest_report_starts_passed_with_empty_lists() -> None:
    r = IngestReport(folder="/x")
    assert r.passed is True
    assert r.issues == []
    assert r.warnings == []
    assert r.parity_ok is True


def test_ingest_report_fail_flips_passed_and_appends() -> None:
    r = IngestReport(folder="/x")
    r.fail("bad ingest")
    assert r.passed is False
    assert r.issues == ["bad ingest"]


def test_ingest_report_warn_does_not_flip_passed() -> None:
    r = IngestReport(folder="/x")
    r.warn("borderline")
    assert r.passed is True
    assert r.warnings == ["borderline"]


def test_ingest_report_to_dict_round_trip_through_json() -> None:
    """to_dict() output must be JSON-serialisable (CLI prints json.dumps)."""
    r = IngestReport(folder="/x")
    r.fail("bad")
    r.warn("warning")
    d = r.to_dict()
    s = json.dumps(d)
    parsed = json.loads(s)
    assert parsed["passed"] is False
    assert parsed["issues"] == ["bad"]


# --------------------------------------------------------------------------- #
# audit_folder — folder structure cases (no EXIF needed)                       #
# --------------------------------------------------------------------------- #


@pytest.fixture(autouse=True)
def _stub_exif(monkeypatch):
    """Default to empty EXIF for tests that don't care about EXIF content.
    Individual EXIF tests override this with their own canned dict."""
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {})


def _make_jpegs(folder: Path, names: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_bytes(b"")


def test_audit_folder_not_a_directory_fails(tmp_path) -> None:
    not_a_dir = tmp_path / "iam-a-file"
    not_a_dir.write_text("x")
    r = audit_folder(not_a_dir)
    assert r.passed is False
    assert any("Not a directory" in i for i in r.issues)


def test_audit_folder_empty_folder_fails_with_no_frames(tmp_path) -> None:
    r = audit_folder(tmp_path)
    assert r.passed is False
    assert any("No _V or _T frames" in i for i in r.issues)


def test_audit_folder_visible_only_fails_as_thermal_disabled(tmp_path) -> None:
    """The Permian failure mode: dual-payload mission template had thermal
    OFF. Operator gets a folder of _V files and zero _T files."""
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0002_V.JPG"])
    r = audit_folder(tmp_path)
    assert r.passed is False
    assert any("ZERO thermal" in i and "Infrared payload" in i for i in r.issues)


def test_audit_folder_thermal_only_warns_but_passes(tmp_path) -> None:
    """Thermal without visible -> no cross-referencing for reflection
    artifacts, but the mission itself succeeded."""
    _make_jpegs(tmp_path, ["DJI_0001_T.JPG", "DJI_0002_T.JPG"])
    r = audit_folder(tmp_path)
    assert r.passed is True
    assert any("ZERO visible" in w for w in r.warnings)


def test_audit_folder_one_to_one_parity_passes(tmp_path) -> None:
    _make_jpegs(tmp_path, [
        "DJI_0001_V.JPG", "DJI_0001_T.JPG",
        "DJI_0002_V.JPG", "DJI_0002_T.JPG",
    ])
    r = audit_folder(tmp_path)
    assert r.passed is True
    assert r.parity_ok is True
    assert r.visible_count == 2
    assert r.thermal_count == 2


def test_audit_folder_off_ratio_parity_fails(tmp_path) -> None:
    """100 _V with 50 _T means thermal capture dropped — incomplete copy
    or interval-mode failure."""
    names = [f"DJI_{i:04d}_V.JPG" for i in range(10)]
    names += [f"DJI_{i:04d}_T.JPG" for i in range(5)]
    _make_jpegs(tmp_path, names)
    r = audit_folder(tmp_path)
    assert r.passed is False
    assert r.parity_ok is False
    assert any("parity mismatch" in i for i in r.issues)


def test_audit_folder_recursive_walk_finds_files_in_subdirs(tmp_path) -> None:
    """audit_folder uses rglob — operators sometimes nest mission folders
    inside a wrapper directory."""
    sub = tmp_path / "mission-A"
    _make_jpegs(sub, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    r = audit_folder(tmp_path)
    assert r.visible_count == 1
    assert r.thermal_count == 1
    assert r.passed is True


def test_audit_folder_ignores_non_dji_files(tmp_path) -> None:
    """README.md / mission_metadata.json / etc. should not contribute to counts."""
    _make_jpegs(tmp_path, [
        "DJI_0001_V.JPG", "DJI_0001_T.JPG",
        "README.md", "mission.json", "track.kml",
    ])
    r = audit_folder(tmp_path)
    assert r.visible_count == 1
    assert r.thermal_count == 1


# --------------------------------------------------------------------------- #
# audit_folder — EXIF audit                                                    #
# --------------------------------------------------------------------------- #


def test_audit_folder_camera_models_counter_populated(monkeypatch, tmp_path) -> None:
    _make_jpegs(tmp_path, ["DJI_0001_T.JPG", "DJI_0002_T.JPG"])
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {
        "Image Model": "M3T",
        "EXIF ExifImageWidth": "640",
        "EXIF ExifImageLength": "512",
    })
    # Need at least one _V so we don't take the visible-only path.
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0002_V.JPG"])
    r = audit_folder(tmp_path)
    assert r.camera_models == {"M3T": 2}
    assert r.thermal_resolution == "640 x 512"


def test_audit_folder_thermal_dims_mismatch_warns(monkeypatch, tmp_path) -> None:
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {
        "Image Model": "M3T",
        "EXIF ExifImageWidth": "320",   # wrong — should be 640
        "EXIF ExifImageLength": "256",  # wrong — should be 512
    })
    r = audit_folder(tmp_path)
    assert any("don't match" in w and "M3T" in w for w in r.warnings)


def test_audit_folder_emissivity_out_of_range_warns(monkeypatch, tmp_path) -> None:
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {
        "Image Model": "M3T",
        "EXIF ExifImageWidth": "640",
        "EXIF ExifImageLength": "512",
        "Image Emissivity": "0.50",  # way out of range
    })
    r = audit_folder(tmp_path)
    assert any("emissivity" in w and "0.5" in w for w in r.warnings)


def test_audit_folder_emissivity_in_range_does_not_warn(monkeypatch, tmp_path) -> None:
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {
        "Image Model": "M3T",
        "EXIF ExifImageWidth": "640",
        "EXIF ExifImageLength": "512",
        "Image Emissivity": "0.88",  # IEC PV glass default
    })
    r = audit_folder(tmp_path)
    assert not any("emissivity" in w for w in r.warnings)


def test_audit_folder_reflected_temp_factory_default_warns(
    monkeypatch, tmp_path,
) -> None:
    """25 C is the factory default — almost certainly NOT what the operator
    measured for the sky."""
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {
        "Image Model": "M3T",
        "EXIF ExifImageWidth": "640",
        "EXIF ExifImageLength": "512",
        "Image ReflectedApparentTemperature": "25.0",
    })
    r = audit_folder(tmp_path)
    assert any("25 C" in w and "factory default" in w for w in r.warnings)


def test_audit_folder_reflected_temp_measured_does_not_warn(
    monkeypatch, tmp_path,
) -> None:
    """A reasonable measured sky temp (e.g. -30 C) should not trip the warning."""
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    monkeypatch.setattr(i_mod, "_read_exif", lambda p: {
        "Image Model": "M3T",
        "EXIF ExifImageWidth": "640",
        "EXIF ExifImageLength": "512",
        "Image ReflectedApparentTemperature": "-30.0",
    })
    r = audit_folder(tmp_path)
    assert not any("factory default" in w for w in r.warnings)


def test_audit_folder_unreadable_exif_warns_does_not_crash(
    monkeypatch, tmp_path,
) -> None:
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])

    def boom(p):
        raise OSError("corrupted EXIF segment")
    monkeypatch.setattr(i_mod, "_read_exif", boom)

    r = audit_folder(tmp_path)
    # Frame count succeeded; EXIF read failed -> warning, not crash.
    assert r.visible_count == 1
    assert r.thermal_count == 1
    assert any("Could not read EXIF" in w for w in r.warnings)


def test_audit_folder_exif_sample_size_limits_reads(monkeypatch, tmp_path) -> None:
    """exif_sample_size caps the per-folder EXIF audit so large flights
    don't take forever."""
    names = [f"DJI_{i:04d}_V.JPG" for i in range(20)]
    names += [f"DJI_{i:04d}_T.JPG" for i in range(20)]
    _make_jpegs(tmp_path, names)
    call_count = {"n": 0}

    def counting_read(p):
        call_count["n"] += 1
        return {"Image Model": "M3T",
                "EXIF ExifImageWidth": "640",
                "EXIF ExifImageLength": "512"}
    monkeypatch.setattr(i_mod, "_read_exif", counting_read)

    audit_folder(tmp_path, exif_sample_size=3)
    assert call_count["n"] == 3


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_returns_2_on_no_args(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_returns_0_on_pass(monkeypatch, capsys, tmp_path) -> None:
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0001_T.JPG"])
    monkeypatch.setattr("sys.argv", ["prog", str(tmp_path)])
    assert cli() == 0
    out = capsys.readouterr().out
    # CLI prints the report as JSON.
    parsed = json.loads(out)
    assert parsed["passed"] is True


def test_cli_returns_1_on_fail(monkeypatch, capsys, tmp_path) -> None:
    """Visible-only folder (the Permian failure mode) -> exit 1 so the
    process wizard halts before triggering Terra."""
    _make_jpegs(tmp_path, ["DJI_0001_V.JPG", "DJI_0002_V.JPG"])
    monkeypatch.setattr("sys.argv", ["prog", str(tmp_path)])
    assert cli() == 1
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["passed"] is False
