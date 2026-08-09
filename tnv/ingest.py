"""
Field ingest + EXIF audit.

Takes a folder of raw DJI flight photos and:
  1. Counts _V (visible) and _T (thermal radiometric) frames
  2. Verifies parity (one _T per _V; otherwise thermal capture failed)
  3. Audits EXIF on a sample of _T frames for acquisition-condition compliance:
       - Camera model is a known thermal payload (M3T, H30T)
       - Emissivity is set (0.85-0.90 for PV)
       - Reflected apparent temperature is NOT the 25 C default
       - Image dimensions match the expected thermal resolution
  4. Writes a JSON audit report

This is the gate that catches missions like the May 2025 Permian flights,
where the mission template had thermal disabled and the operator didn't notice
until Terra processing failed two days later.

Run via the operator launcher (preferred):
    tnv ingest <folder>

Or directly as a module (developer / debugging path):
    python -m tnv.ingest <folder>
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import exifread


KNOWN_THERMAL_CAMERAS = {
    "M3T":     {"thermal_w": 640,  "thermal_h": 512,  "rgb_w": 4000, "rgb_h": 3000},
    "H30T":    {"thermal_w": 1280, "thermal_h": 1024, "rgb_w": 8192, "rgb_h": 6144},
    "XT2":     {"thermal_w": 640,  "thermal_h": 512,  "rgb_w": 4000, "rgb_h": 3000},
    "H20T":    {"thermal_w": 640,  "thermal_h": 512,  "rgb_w": 5184, "rgb_h": 3888},
    "M30T":    {"thermal_w": 640,  "thermal_h": 512,  "rgb_w": 4000, "rgb_h": 3000},
}


@dataclass
class IngestReport:
    folder: str
    visible_count: int = 0
    thermal_count: int = 0
    parity_ok: bool = True
    camera_models: dict = field(default_factory=dict)
    thermal_resolution: Optional[str] = None
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    exif_sample: list[dict] = field(default_factory=list)
    passed: bool = True

    def fail(self, msg: str) -> None:
        self.passed = False
        self.issues.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def to_dict(self) -> dict:
        return asdict(self)


def _classify_filename(name: str) -> Optional[str]:
    """DJI files end in _V.JPG (visible), _T.JPG (thermal). Returns 'V' or 'T' or None."""
    upper = name.upper()
    if upper.endswith("_V.JPG"):
        return "V"
    if upper.endswith("_T.JPG"):
        return "T"
    return None


def _read_exif(path: Path) -> dict:
    """Read EXIF; return a flat dict of stringified tag -> value."""
    with open(path, "rb") as f:
        tags = exifread.process_file(f, details=False)
    return {str(k): str(v) for k, v in tags.items()}


def canonical_camera_model(raw: Optional[str]) -> Optional[str]:
    """Resolve any spelling of a camera to its canonical code, or ``None``.

    "M3T", "DJI Mavic 3 Thermal (M3T)" and "MAVIC 3T" all resolve to ``M3T``.

    🔴 WHY THIS IS SHARED. This normalisation used to exist on the EXIF side
    ONLY. The calibration side compared its raw string to the normalised EXIF
    value with ``!=``, so the two sides spoke different dialects of the same
    fact. The operator intake writes the friendly label its combo box offers —
    "DJI Mavic 3 Thermal (M3T)" — and EXIF reports "M3T", so **every frame of
    every GUI-created site emitted a `camera_model_mismatch` quality flag.**
    Found by driving the real detect path against real frames (2026-08-09).

    A flag that is always on is a flag nobody reads, and it would have masked a
    genuine calibration-vs-airframe mismatch — which is the entire reason the
    check exists.

    ⚠️ LONGEST CODE FIRST. Matching is substring-based, so a shorter code that
    happens to sit inside a longer one would win on iteration order. No such
    pair exists among today's codes, but the ordering makes that a property of
    the function rather than a property of the current list.
    """
    if not raw:
        return None
    haystack = str(raw).upper().replace(" ", "").replace("-", "")
    for known in sorted(KNOWN_THERMAL_CAMERAS, key=len, reverse=True):
        if known in haystack:
            return known
    return None


def _camera_model_from_exif(exif: dict) -> Optional[str]:
    raw = exif.get("Image Model") or exif.get("EXIF Model") or ""
    raw = raw.strip()
    # Falls back to the raw string so an unknown-but-present camera still
    # reaches the caller's KNOWN_THERMAL_CAMERAS check with something to name
    # in its error, rather than a bare None.
    return canonical_camera_model(raw) or (raw or None)


def audit_folder(folder: Path, exif_sample_size: int = 5) -> IngestReport:
    folder = folder.resolve()
    report = IngestReport(folder=str(folder))

    if not folder.is_dir():
        report.fail(f"Not a directory: {folder}")
        return report

    visible: list[Path] = []
    thermal: list[Path] = []
    for p in folder.rglob("*"):
        if not p.is_file():
            continue
        kind = _classify_filename(p.name)
        if kind == "V":
            visible.append(p)
        elif kind == "T":
            thermal.append(p)

    report.visible_count = len(visible)
    report.thermal_count = len(thermal)

    if visible and not thermal:
        report.fail(
            f"Found {len(visible)} visible (_V) frames but ZERO thermal (_T) frames. "
            "Mission template likely did not have the Infrared payload enabled. "
            "Verify DJI Pilot 2 -> Payload Settings -> tick BOTH Wide AND Infrared, "
            "and Infrared Photo Mode is Single with R-JPEG ON."
        )
    elif thermal and not visible:
        report.warn(
            f"Found {len(thermal)} thermal frames but ZERO visible frames. "
            "Cross-referencing anomalies for reflection artifacts will not be possible."
        )
    elif visible and thermal:
        ratio = len(thermal) / len(visible)
        if 0.9 <= ratio <= 1.1:
            report.parity_ok = True
        else:
            report.parity_ok = False
            report.fail(
                f"Frame count parity mismatch: {len(visible)} _V vs {len(thermal)} _T "
                f"(ratio {ratio:.2f}). Expect ~1:1 for dual-payload missions. "
                "Check for incomplete SD card copy or interval-mode dropouts."
            )
    else:
        report.fail("No _V or _T frames found. Wrong folder, or unsupported naming convention.")
        return report

    # EXIF audit on a sample of thermal frames
    sample = thermal[:exif_sample_size] if thermal else visible[:exif_sample_size]
    cam_counter: Counter[str] = Counter()
    for p in sample:
        try:
            exif = _read_exif(p)
        except Exception as e:
            report.warn(f"Could not read EXIF from {p.name}: {e}")
            continue

        cam = _camera_model_from_exif(exif)
        if cam:
            cam_counter[cam] += 1

        # DJI-specific tags vary by firmware; check a few candidates.
        emissivity = (
            exif.get("Image Emissivity")
            or exif.get("EXIF Emissivity")
            or exif.get("MakerNote Emissivity")
        )
        reflected = (
            exif.get("Image ReflectedApparentTemperature")
            or exif.get("EXIF ReflectedApparentTemperature")
            or exif.get("MakerNote ReflectedApparentTemperature")
        )

        report.exif_sample.append({
            "file": p.name,
            "camera_model": cam,
            "image_dimensions": exif.get("EXIF ExifImageWidth", "?") + " x " + exif.get("EXIF ExifImageLength", "?"),
            "datetime": exif.get("EXIF DateTimeOriginal") or exif.get("Image DateTime"),
            "emissivity": emissivity,
            "reflected_apparent_temp": reflected,
        })

        # Issue-level checks
        if cam and cam in KNOWN_THERMAL_CAMERAS:
            spec = KNOWN_THERMAL_CAMERAS[cam]
            w = exif.get("EXIF ExifImageWidth", "")
            h = exif.get("EXIF ExifImageLength", "")
            try:
                w_i, h_i = int(w), int(h)
                # Thermal frame should match thermal resolution; visible matches RGB.
                if p.name.upper().endswith("_T.JPG"):
                    if (w_i, h_i) != (spec["thermal_w"], spec["thermal_h"]):
                        report.warn(
                            f"{p.name}: dimensions {w_i}x{h_i} don't match {cam} "
                            f"thermal spec {spec['thermal_w']}x{spec['thermal_h']} — "
                            "may not be radiometric."
                        )
            except (ValueError, TypeError):
                pass

        if emissivity is not None:
            try:
                em = float(emissivity)
                if em < 0.80 or em > 0.95:
                    report.warn(
                        f"{p.name}: emissivity {em} outside 0.80-0.95 range. "
                        "For PV glass, set to 0.88 (IEA PVPS T13-10 §4.3)."
                    )
            except (ValueError, TypeError):
                pass

        if reflected is not None:
            try:
                rt = float(reflected)
                if abs(rt - 25.0) < 0.5:
                    report.warn(
                        f"{p.name}: reflected apparent temperature is 25 C — "
                        "this is the factory default. Set to measured sky temp "
                        "(typically -20 to -50 C clear sky) for accurate radiometry."
                    )
            except (ValueError, TypeError):
                pass

    report.camera_models = dict(cam_counter)
    if cam_counter:
        primary = cam_counter.most_common(1)[0][0]
        if primary in KNOWN_THERMAL_CAMERAS:
            spec = KNOWN_THERMAL_CAMERAS[primary]
            report.thermal_resolution = f"{spec['thermal_w']} x {spec['thermal_h']}"

    return report


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = list(sys.argv[1:])
    # `-h` / `--help` route to usage + rc=0 (CLI Tier 3 polish 2026-06-15).
    # Pre-polish, `tnv ingest --help` ran `audit_folder(Path('--help'))`
    # and dumped a JSON report against a nonexistent path — silently
    # wrong instead of help.
    if "-h" in args or "--help" in args:
        from tnv._cli_prog import resolve_prog
        print(f"usage: {resolve_prog('python -m tnv.ingest')} <folder>")
        return 0
    if len(args) != 1:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.ingest')} <folder>",
            file=sys.stderr,
        )
        return 2
    folder = Path(args[0])
    report = audit_folder(folder)
    print(json.dumps(report.to_dict(), indent=2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(cli())
