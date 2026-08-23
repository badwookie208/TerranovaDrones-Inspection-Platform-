"""``python -m tnv pair-check`` — does the camera agree with the contact probe?

Turns an SD card into a verdict on the extractor ``-prod`` criterion, so the
question "did the trip succeed?" is answerable the same evening rather than
weeks later. The judgment itself lives in :mod:`tnv.probe_pairing`; this module
is the plumbing that feeds it.

What it does, in order:

1. reads the site's ``[acquisition].ground_truth_*`` reading;
2. extracts the hover frames **with the site's own calibration**, not eval
   constants — the thing being measured is ABSOLUTE temperature, so extracting
   with someone else's emissivity would answer a different question;
3. takes each frame's module temperature at the frame centre, because the
   criterion asks for a NADIR hover over the marked module, which puts that
   module under the optical axis;
4. timestamps every frame from ``drone-dji:UTCAtExposure`` (:mod:`tnv.frame_clock`),
   so the camera timeline is real UTC and does not depend on the aircraft clock
   being set correctly — on the 2026-08-11 flight it was an hour out;
5. reads the probe CSV and hands both series to
   :func:`tnv.probe_pairing.evaluate_pairing`.

⛔ ``--probe-utc-offset-s`` has NO DEFAULT. The camera is anchored to UTC by its
own metadata, but a probe log's timestamps are whatever the operator's device
recorded, and nothing on disk says which zone that was. Guessing it would
silently compare the wrong frames — the failure the evaluator exists to refuse.
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

logger = logging.getLogger(__name__)

#: Fraction of the frame's half-diagonal within which a module's centre must sit
#: to count as "under the optical axis". Generous — a hover drifts — but small
#: enough that a module from the next row over cannot win.
_CENTRE_TOLERANCE = 0.25


@dataclass(frozen=True)
class HoverFrame:
    path: Path
    utc_s: float
    temp_c: float


def read_probe_csv(path: Path | str, *, utc_offset_s: float) -> list:
    """Read ``time,temp_c`` rows into probe samples on the UTC timeline.

    ``time`` may be an ISO timestamp or a bare number of seconds. Rows that do
    not parse are SKIPPED and counted by the caller via the returned length —
    a probe log with a header or a trailing blank line is normal, but a log that
    is mostly unparseable should not quietly become a short trace.
    """
    from tnv.probe_pairing import ProbeSample

    out = []
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 2:
                continue
            raw_t, raw_v = row[0].strip(), row[1].strip()
            try:
                temp = float(raw_v)
            except ValueError:
                continue  # header row, most likely
            try:
                t_s = float(raw_t)
            except ValueError:
                try:
                    dt = datetime.fromisoformat(raw_t)
                except ValueError:
                    continue
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                t_s = dt.timestamp()
            out.append(ProbeSample(t_s + utc_offset_s, temp))
    return out


def use_probe_trace(csv_path, utc_offset_s) -> bool:
    """Should the probe log be used at all?

    ⛔ Both halves are required. A probe log with no stated timezone is not
    "assume UTC" — the offset has no default precisely because nothing on disk
    records the logger's zone, and defaulting it would compare the wrong frames
    while the run still looked complete. Pulled out as a function so this is
    testable as BEHAVIOUR; asserting it from the CLI's source text would pass
    while the wiring rotted.
    """
    return csv_path is not None and utc_offset_s is not None


def _module_temp_at_centre(temp_array, crops, *, tolerance=_CENTRE_TOLERANCE):
    """Median °C of the module under the optical axis, or ``None``.

    ``None`` when no module centre falls within ``tolerance`` of the frame
    centre — which is a real outcome (the hover drifted off the marked module,
    or the segmenter found nothing there) and must not be silently replaced by
    the nearest module several rows away.
    """
    import numpy as np

    from ml.inference.solar.thermal.module_crops import crop_to_array

    h, w = temp_array.shape
    cx, cy = w / 2.0, h / 2.0
    limit = tolerance * ((w ** 2 + h ** 2) ** 0.5) / 2.0
    best, best_d = None, None
    for c in crops:
        d = ((c.cx - cx) ** 2 + (c.cy - cy) ** 2) ** 0.5
        if d <= limit and (best_d is None or d < best_d):
            best, best_d = c, d
    if best is None:
        return None
    return float(np.median(crop_to_array(temp_array, best)))


def collect_hover(
    site_dir: Path,
    frame_paths: Sequence[Path],
    *,
    progress=None,
) -> list:
    """Extract each frame with the SITE's calibration and read the centre module."""
    import tomllib

    from thermography.extract.solar.rjpeg import extract_frame, RJPEGExtractionParams
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter
    from ml.inference.solar.thermal.module_crops import module_crops_from_mask

    from tnv.detect import _build_ambient, _build_calibration
    from tnv.frame_clock import utc_seconds

    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    dcfg = cfg.get("detect", {}) or {}
    ambient = _build_ambient(cfg, dcfg)
    calibration = _build_calibration(cfg, dcfg, site_dir)

    segmenter = ModuleSegmenter.from_pretrained()
    out = []
    for i, p in enumerate(frame_paths, 1):
        utc = utc_seconds(p)
        if utc is None:
            logger.warning("pair-check: %s has no UTCAtExposure; skipped", p.name)
            continue
        extraction = list(extract_frame(
            image_paths=[str(p)],
            ambient=ambient,
            calibration=calibration,
            tenant_id=str(cfg.get("site", {}).get("tenant_id", "local")),
            site_id=str(cfg.get("site", {}).get("short_id", "site")),
            mission_id="pair-check",
            params=RJPEGExtractionParams(rtk_gate_bypass=True),
        ))[0]
        mask = segmenter.segment(extraction.data)
        crops = module_crops_from_mask(mask, gsd_m_per_px=extraction.gsd_m_per_px)
        temp = _module_temp_at_centre(extraction.data, crops)
        if temp is None:
            logger.warning(
                "pair-check: no module under the optical axis in %s; skipped", p.name
            )
            continue
        out.append(HoverFrame(p, utc, temp))
        if progress:
            progress(i, len(frame_paths), p.name)
    return out


def _in_window(p: Path, start: Optional[float], end: Optional[float]) -> bool:
    from tnv.frame_clock import utc_seconds

    t = utc_seconds(p)
    if t is None:
        return False
    return (start is None or t >= start) and (end is None or t <= end)


def _parse_utc(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _render(verdict, frames, probe) -> str:
    from tnv.probe_pairing import PASS

    tick = "PASS" if verdict.verdict == PASS else verdict.verdict
    lines = [
        "",
        f"  verdict          : {tick}",
        f"  hover frames     : {verdict.n_frames} over {verdict.hover_span_s:.0f} s",
        f"  NUC events       : {verdict.nuc_events}  ({verdict.whole_cycles} whole cycle(s))",
    ]
    if verdict.camera_cycle_mean_c is not None:
        lines.append(f"  camera cycle mean: {verdict.camera_cycle_mean_c:.2f} C")
    if verdict.probe_mean_c is not None:
        lines.append(f"  probe            : {verdict.probe_mean_c:.2f} C")
    if verdict.delta_k is not None:
        lines.append(
            f"  difference       : {verdict.delta_k:.2f} K "
            f"(band {verdict.band_k:g} K)"
        )
    if verdict.correlation_ran:
        lines.append(f"  probe coupling   : r = {verdict.coupling_correlation:.3f}")
    else:
        lines.append("  probe coupling   : NOT TESTED")
    if verdict.reasons:
        lines.append("")
        for r in verdict.reasons:
            lines.append(f"  - {r}")
    lines.append("")
    return "\n".join(lines)


def cli(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m tnv pair-check",
        description="Check a contact-probe pairing against the camera's absolute output.",
    )
    ap.add_argument("site_dir", type=Path, help="site directory holding site.toml")
    ap.add_argument("--frames", type=Path, required=True,
                    help="directory of R-JPEG (_T.JPG) hover frames")
    ap.add_argument("--probe-csv", type=Path,
                    help="probe log: time,temp_c per row. Without it the coupling "
                         "test cannot run and the verdict cannot be PASS.")
    ap.add_argument("--probe-utc-offset-s", type=float, default=None,
                    help="seconds to ADD to the probe log's timestamps to reach "
                         "UTC. Required: nothing on disk records the probe "
                         "device's zone, and guessing compares the wrong frames.")
    ap.add_argument("--start", help="hover start, ISO UTC (e.g. 2026-08-25T18:40:00)")
    ap.add_argument("--end", help="hover end, ISO UTC")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if not (args.site_dir / "site.toml").is_file():
        print(f"error: no site.toml in {args.site_dir}", file=sys.stderr)
        return 2

    start, end = _parse_utc(args.start), _parse_utc(args.end)
    frames = sorted(p for p in args.frames.glob("*_T.JPG")
                    if _in_window(p, start, end))
    if not frames:
        print(f"error: no frames in {args.frames} within the window", file=sys.stderr)
        return 2

    from tnv.frame_clock import anchor_from_frames
    from tnv.ground_truth import load_ground_truth
    from tnv.probe_pairing import FrameSample, PASS, evaluate_pairing

    anchor = anchor_from_frames(frames)
    print(f"clock anchor: camera local - UTC = {anchor.offset_s:+.1f} s "
          f"(spread {anchor.spread_s:.2f} s, {anchor.n_missing} frame(s) missing "
          f"the tag, reliable={anchor.reliable})" if anchor.offset_s is not None
          else "clock anchor: NOT MEASURABLE (no UTCAtExposure on these frames)")

    import tomllib
    cfg = tomllib.loads((args.site_dir / "site.toml").read_text(encoding="utf-8"))
    reading = load_ground_truth(cfg.get("acquisition", {}))

    print(f"extracting {len(frames)} frame(s) with the site's calibration...")
    hover = collect_hover(
        args.site_dir, frames,
        progress=lambda i, n, name: print(f"  [{i}/{n}] {name}", end="\r"),
    )
    print()
    if not hover:
        print("error: no frame yielded a module under the optical axis",
              file=sys.stderr)
        return 2

    probe = (
        read_probe_csv(args.probe_csv, utc_offset_s=args.probe_utc_offset_s)
        if use_probe_trace(args.probe_csv, args.probe_utc_offset_s)
        else None
    )
    if args.probe_csv and args.probe_utc_offset_s is None:
        print("note: --probe-csv given without --probe-utc-offset-s, so the probe "
              "trace was NOT used — see the reasons below.", file=sys.stderr)

    verdict = evaluate_pairing(
        reading,
        [FrameSample(f.utc_s, f.temp_c) for f in hover],
        # Both series are already on UTC: the frames by their own metadata, the
        # probe by the offset the operator supplied. So no residual shift.
        probe_clock_offset_s=0.0 if probe is not None else args.probe_utc_offset_s,
        probe_trace=probe,
    )
    print(_render(verdict, hover, probe))
    return 0 if verdict.verdict == PASS else 1


if __name__ == "__main__":
    raise SystemExit(cli())
