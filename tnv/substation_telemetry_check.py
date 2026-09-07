from __future__ import annotations

"""Desk rehearsal for a substation flight's telemetry — run it BEFORE travel.

⛔ **The single most likely way a substation trip comes back unprocessable.**

`[substation.thermal_radiometric].telemetry_path` is hard-required, and
**nothing on a DJI M3T emits it**. Someone has to build the CSV, and three
properties of the reader make that unforgiving:

* :func:`~thermography.extract.substation.thermal._pose_at` **refuses to
  extrapolate**. A frame whose capture time falls outside the telemetry window
  raises and stops the whole run. That refusal is correct — a clamped pose is
  well-formed and wrong, and substation findings are reported against a named
  bay — but it means the window must cover every frame at both ends.
* :func:`~thermography.extract.substation.thermal._read_telemetry` **raises on
  one malformed row** rather than skipping it, because a dropped row silently
  widens the interpolation gap either side of it.
* ``rtk_fix`` is **per-sample**, and the parser treats any token it does not
  recognise as NOT fixed. ``rtk_lost`` is a BLOCKING quality flag, and
  ``_pose_at`` ANDs the two bracketing samples. **A CSV that cannot carry a
  real per-sample fix flag blocks every frame and yields zero detections.**

Every check here runs the **real** parser and the **real** pose interpolation.
Reimplementing them would produce a checker that passes while the pipeline
fails, which is worse than no checker: it spends the operator's trust before
the flight rather than after.

⚠️ This validates telemetry you already have. It does not generate telemetry,
and it will not invent a pose — see the module's ``--help`` for what to do when
the answer is "you do not have a usable file yet".
"""

import argparse
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from thermography.extract.substation.thermal import (
    _iter_thermal_files,
    _pose_at,
    _read_telemetry,
)


@dataclass
class FrameVerdict:
    """One frame, and whether it would survive the pipeline."""

    name: str
    capture_utc: "str | None" = None
    ok: bool = False
    reason: str = ""
    rtk_fixed: "bool | None" = None


@dataclass
class TelemetryReport:
    telemetry_path: "Path | None" = None
    parse_error: str = ""
    sample_count: int = 0
    window_start: str = ""
    window_end: str = ""
    rtk_fixed_samples: int = 0
    frames: list[FrameVerdict] = field(default_factory=list)

    @property
    def blocked_frames(self) -> list[FrameVerdict]:
        return [f for f in self.frames if not f.ok]

    @property
    def would_run(self) -> bool:
        """Whether a run would produce any usable extraction at all."""
        if self.parse_error or not self.frames:
            return False
        return any(f.ok for f in self.frames)


def _capture_time(image_file: Path):
    """Capture time as the extractor reads it, or None."""
    from thermography.extract.substation.thermal import (
        _capture_time_from_image_exif,
    )
    try:
        return _capture_time_from_image_exif(image_file)
    except Exception:
        return None


def check_site(site_dir: Path) -> TelemetryReport:
    """Run every check against one site directory."""
    report = TelemetryReport()
    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    scfg = cfg.get("substation") or {}
    tc = scfg.get("thermal_radiometric") or {}

    raw_telemetry = tc.get("telemetry_path")
    if not raw_telemetry:
        report.parse_error = (
            "[substation.thermal_radiometric].telemetry_path is not set. The "
            "pipeline requires it and nothing on the aircraft produces it."
        )
        return report

    telemetry_path = Path(raw_telemetry)
    if not telemetry_path.is_absolute():
        telemetry_path = site_dir / telemetry_path
    report.telemetry_path = telemetry_path

    if not telemetry_path.is_file():
        report.parse_error = f"telemetry file not found: {telemetry_path}"
        return report

    # The real parser, so a file that passes here cannot fail there.
    try:
        rows = _read_telemetry(telemetry_path)
    except Exception as exc:
        report.parse_error = f"{type(exc).__name__}: {exc}"
        return report

    report.sample_count = len(rows)
    report.window_start = rows[0]["t"].isoformat()
    report.window_end = rows[-1]["t"].isoformat()
    report.rtk_fixed_samples = sum(1 for r in rows if r["rtk"])

    image_paths = tc.get("image_paths") or []
    if not image_paths:
        report.parse_error = (
            "[substation.thermal_radiometric].image_paths is empty, so there "
            "are no frames to check the telemetry against."
        )
        return report

    first = Path(image_paths[0])
    if not first.is_absolute():
        first = site_dir / first

    for image_file in _iter_thermal_files(first):
        verdict = FrameVerdict(name=image_file.name)
        captured = _capture_time(image_file)
        if captured is None:
            verdict.reason = "no readable capture time in EXIF"
            report.frames.append(verdict)
            continue
        verdict.capture_utc = captured.isoformat()

        # The real interpolation, including its refusal to extrapolate and
        # its AND of the bracketing samples' fix flags.
        try:
            pose = _pose_at(telemetry_path, captured)
        except Exception as exc:
            verdict.reason = str(exc).split(".")[0]
            report.frames.append(verdict)
            continue

        verdict.rtk_fixed = bool(getattr(pose, "rtk_fix", False))
        if not verdict.rtk_fixed:
            # Not fatal to the pose, but `rtk_lost` is a BLOCKING quality
            # flag, so the extraction is dropped downstream. Reporting it as
            # a pass here would be the checker lying by omission.
            verdict.reason = (
                "no RTK fix on the bracketing samples — rtk_lost is a "
                "blocking flag, so this frame yields nothing"
            )
            report.frames.append(verdict)
            continue

        verdict.ok = True
        report.frames.append(verdict)

    return report


def render(report: TelemetryReport) -> str:
    """Operator-facing text. Says what to do, not just what is wrong."""
    out: list[str] = ["Substation telemetry check", "=" * 26, ""]

    if report.parse_error:
        out += [
            "REFUSED: " + report.parse_error,
            "",
            "The telemetry CSV must carry these columns, exactly:",
            "  t_utc, lat, lon, alt_m_wgs84, yaw, pitch, roll, rtk_fix",
            "  (optional: bay_name, horizontal_accuracy_m, "
            "vertical_accuracy_m)",
            "",
            "rtk_fix is per-sample. Anything the parser does not recognise "
            "as fixed",
            "counts as NOT fixed, and rtk_lost blocks the frame. Accepted "
            "tokens:",
            "  1 / true / yes / fixed / rtk_fixed",
        ]
        return "\n".join(out)

    total = len(report.frames)
    ok = sum(1 for f in report.frames if f.ok)
    out += [
        f"telemetry:  {report.telemetry_path}",
        f"samples:    {report.sample_count}",
        f"window:     {report.window_start}  ..  {report.window_end}",
        f"rtk fixed:  {report.rtk_fixed_samples} / {report.sample_count} samples",
        f"frames:     {ok} / {total} would produce an extraction",
        "",
    ]

    blocked = report.blocked_frames
    if blocked:
        # Group by reason: 1,400 frames failing the same way is one problem,
        # and listing it 1,400 times hides the second one.
        by_reason: dict[str, list[str]] = {}
        for f in blocked:
            by_reason.setdefault(f.reason, []).append(f.name)
        out.append("BLOCKED:")
        for reason, names in sorted(by_reason.items(),
                                    key=lambda kv: -len(kv[1])):
            out.append(f"  {len(names)} frame(s): {reason}")
            for n in names[:3]:
                out.append(f"      {n}")
            if len(names) > 3:
                out.append(f"      ... and {len(names) - 3} more")
        out.append("")

    if ok == 0:
        out += [
            "RESULT: this flight would produce NOTHING.",
            "",
            "Fix the telemetry before travelling, not after. The commonest "
            "causes:",
            "  * the window does not cover every frame — _pose_at refuses to "
            "extrapolate",
            "  * rtk_fix is blank, or spelled something the parser does not "
            "accept",
            "  * the CSV's clock is not UTC, so it misses the frames entirely",
        ]
    elif blocked:
        out += [
            f"RESULT: partial — {ok} of {total} frames usable.",
            "",
            "A partial flight still processes. Decide whether the coverage "
            "you would",
            "get is worth the trip before you take it.",
        ]
    else:
        out += ["RESULT: every frame resolves a pose with an RTK fix."]

    return "\n".join(out)


def cli(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tnv substation-telemetry-check",
        description=(
            "Desk rehearsal for a substation flight's telemetry. Run it "
            "before travel: the CSV is hard-required, nothing on the "
            "aircraft emits it, and a file the reader rejects blocks every "
            "frame."
        ),
        epilog=(
            "Runs the real parser and the real pose interpolation, so a file "
            "that passes here cannot fail in the pipeline for these reasons."
        ),
    )
    parser.add_argument("site_dir", type=Path)
    args = parser.parse_args(argv)

    site_dir = args.site_dir.resolve()
    if not (site_dir / "site.toml").is_file():
        print(f"no site.toml in {site_dir}", file=sys.stderr)
        return 2

    report = check_site(site_dir)
    print(render(report))
    # Non-zero when the flight would yield nothing, so this is usable as a
    # pre-travel gate in a script rather than only by eye.
    return 0 if report.would_run else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
