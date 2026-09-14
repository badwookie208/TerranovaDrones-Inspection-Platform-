"""
Radiometric ortho validator.

Hard gate: a Terra or Pix4D thermal output is only usable for quantitative
PV thermography if every check below passes. A common silent failure mode
(seen in the field on a Permian site) is Terra exporting a uint8 4-band
RGBA visualization that LOOKS thermal but carries no temperature data.
This module catches that and refuses to proceed.

Usage:
    from tnv.validate import validate_ortho
    result = validate_ortho("path/to/result_thermal.tif")
    if not result.passed:
        for issue in result.issues:
            print(issue)
        raise SystemExit(1)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
import rasterio
from rasterio.windows import Window


# IEC TS 62446-3 §6.4 — GSD threshold for cell-level anomaly detection
GSD_MAX_M_PER_PX = 0.05   # 5 cm/px hard ceiling for diode/PID work
GSD_PREF_M_PER_PX = 0.03  # 3 cm/px preferred

# Plausible °C value range for a PV array under sunlight
TEMP_MIN_PLAUSIBLE_C = -20.0
TEMP_MAX_PLAUSIBLE_C = 95.0


@dataclass
class ValidationResult:
    path: Path
    passed: bool = True
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def fail(self, msg: str) -> None:
        self.passed = False
        self.issues.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def as_markdown(self) -> str:
        lines = [f"## Radiometric ortho validation — `{self.path.name}`", ""]
        lines.append("**PASS**" if self.passed else "**FAIL**")
        lines.append("")
        if self.metadata:
            lines.append("### Metadata")
            for k, v in self.metadata.items():
                lines.append(f"- `{k}`: {v}")
            lines.append("")
        if self.issues:
            lines.append("### Issues (must fix before proceeding)")
            for i in self.issues:
                lines.append(f"- {i}")
            lines.append("")
        if self.warnings:
            lines.append("### Warnings (review)")
            for w in self.warnings:
                lines.append(f"- {w}")
            lines.append("")
        return "\n".join(lines)


def validate_ortho(
    path: str | Path,
    sample_window_size: int = 1024,
    gsd_max: float = GSD_MAX_M_PER_PX,
) -> ValidationResult:
    """
    Validate a thermal ortho is radiometric, geometrically sound, and within IEC spec.

    Parameters
    ----------
    path : Path to a GeoTIFF (typically Terra `result.tif` or Pix4D thermal reflectance map)
    sample_window_size : Size of the center window to sample for value-range stats (avoids reading 50 GB rasters)
    gsd_max : Maximum allowed GSD in CRS units (meters). Default 0.05 per IEC TS 62446-3.

    Returns
    -------
    ValidationResult with passed flag, issues list, warnings list, and metadata.
    """
    path = Path(path)
    result = ValidationResult(path=path)

    if not path.exists():
        result.fail(f"File does not exist: {path}")
        return result

    try:
        src = rasterio.open(path)
    except Exception as e:
        result.fail(f"rasterio could not open file: {e}")
        return result

    try:
        # --- Metadata snapshot
        result.metadata["dtype"] = src.dtypes
        result.metadata["bands"] = src.count
        result.metadata["shape"] = f"{src.height} x {src.width}"
        result.metadata["crs"] = str(src.crs) if src.crs else "(none)"
        gsd_x = abs(src.transform.a)
        gsd_y = abs(src.transform.e)
        result.metadata["gsd_x_m"] = round(gsd_x, 4)
        result.metadata["gsd_y_m"] = round(gsd_y, 4)
        result.metadata["bounds"] = str(src.bounds)

        # --- Check 1: must be single-band float32 (radiometric, °C)
        if src.count != 1:
            result.fail(
                f"Expected 1 band (radiometric); got {src.count}. "
                "This is likely a palette-rendered visualization, not the radiometric ortho. "
                "Re-export from Terra with 'Output Original Temperature Map' / 'Radiometric TIFF' enabled."
            )

        dtype = src.dtypes[0]
        if dtype not in ("float32", "float64"):
            result.fail(
                f"Expected float32 or float64 (°C); got dtype={dtype}. "
                "uint8 indicates a visualized palette ortho with no temperature data. "
                "Re-export from Terra with Radiometric Processing enabled and Dodging/Dehaze OFF."
            )

        # --- Check 2: CRS must be present
        if not src.crs:
            result.fail("No CRS — ortho cannot be georeferenced. Check Terra output settings.")

        # --- Check 3: GSD must be within IEC TS 62446-3
        gsd = max(gsd_x, gsd_y)
        if gsd > gsd_max:
            result.fail(
                f"GSD {gsd*100:.1f} cm/px exceeds IEC TS 62446-3 limit of {gsd_max*100:.1f} cm/px. "
                "Re-fly at lower altitude (M3T thermal: <= 40 m AGL for <= 5 cm/px)."
            )
        elif gsd > GSD_PREF_M_PER_PX:
            result.warn(
                f"GSD {gsd*100:.1f} cm/px exceeds preferred {GSD_PREF_M_PER_PX*100:.0f} cm/px — "
                "acceptable for string-level work but marginal for single-cell crack detection."
            )

        # --- Check 4: pixel value range plausibility (only if we got past dtype check)
        if src.count == 1 and dtype in ("float32", "float64"):
            h, w = src.height, src.width
            ws = min(sample_window_size, w, h)
            win = Window((w - ws) // 2, (h - ws) // 2, ws, ws)
            arr = src.read(1, window=win, masked=True)
            valid = arr.compressed() if hasattr(arr, "compressed") else arr[np.isfinite(arr)]
            if valid.size == 0:
                result.fail("Center sample window is entirely masked / no-data.")
            else:
                vmin, vmax, vmean = float(valid.min()), float(valid.max()), float(valid.mean())
                result.metadata["center_sample_min_C"] = round(vmin, 2)
                result.metadata["center_sample_max_C"] = round(vmax, 2)
                result.metadata["center_sample_mean_C"] = round(vmean, 2)
                if vmin < TEMP_MIN_PLAUSIBLE_C or vmax > TEMP_MAX_PLAUSIBLE_C:
                    result.warn(
                        f"Pixel values [{vmin:.1f}, {vmax:.1f}] °C extend beyond plausible "
                        f"PV range [{TEMP_MIN_PLAUSIBLE_C}, {TEMP_MAX_PLAUSIBLE_C}] °C. "
                        "Verify radiometric calibration and reflected-temp setting."
                    )
                if vmax - vmin < 5.0:
                    result.warn(
                        f"Pixel value spread is only {vmax-vmin:.1f} °C — "
                        "ortho may be uniform (sky shot?), array not energized, or calibration locked."
                    )

    finally:
        src.close()

    return result


def cli() -> int:
    """python -m tnv.validate <path>"""
    import sys
    # Windows console defaults to cp1252; force UTF-8 so degree signs and other
    # non-ASCII characters in messages render correctly.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    # The launcher sets TNV_CLI_PROG to its own invocation form so usage text
    # quotes the command the operator actually typed. Without it a newcomer who
    # ran `tnv validate` was taught `python -m tnv.validate` — the wrong
    # canonical incantation, and the one the GUI-first doc convention bans.
    import os
    prog = os.environ.get("TNV_CLI_PROG") or "python -m tnv validate"
    if len(sys.argv) != 2:
        print(f"usage: {prog} <path-to-ortho.tif>", file=sys.stderr)
        return 2
    # ⚠️ `--help` is the first thing anyone types, and START-HERE tells the
    # operator to use it. Without this it was taken as a FILENAME: the module
    # printed a full FAIL report reading "File does not exist: --help", which
    # looks like the ortho failed validation rather than like a usage mistake.
    # (The exit code was always correct — 1 on FAIL. A claim that it exited 0
    # came from reading `$?` through a pipe.)
    if sys.argv[1] in ("-h", "--help"):
        print(f"usage: {prog} <path-to-ortho.tif>")
        print()
        print("Checks a radiometric ortho before the detection pipeline reads it:")
        print("  CRS, pixel dtype, value range, and whether the scene looks")
        print("  energized. Exits 0 when it passes, 1 when it does not.")
        return 0
    result = validate_ortho(sys.argv[1])
    print(result.as_markdown())
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(cli())
