"""
OGI (cooled MWIR) methane extraction.

Decisions baked into this module
--------------------------------
- **Background subtraction**: temporal-median over a sliding window of
  ``BG_WINDOW_FRAMES`` (default 31, ~1 s at 30 fps). Rationale: hover/slow-orbit
  drone OGI surveys keep the same patch of equipment in view for many seconds,
  so a median across a window cancels static scene and lets plume turbulence
  remain. Falls back to **frame-pair differencing** when the platform is
  translating fast enough that the median window blurs the scene (detected via
  per-frame median pixel shift > ``MEDIAN_SHIFT_FALLBACK_PX``).
- **Motion compensation**: **gimbal-telemetry registration** as primary. The
  payload's IMU + gimbal encoders give a sub-pixel homography per frame for
  free, and the drone is typically hovering or slow-orbiting (low parallax) so
  pure rotational warp is sufficient. Feature-based (ORB + RANSAC) is the
  fallback when gimbal telemetry is stale (> ``GIMBAL_STALE_SECONDS``) or
  inconsistent with optical flow. Reason for preferring telemetry: feature
  detectors can lock onto the plume itself when the background is uniform sky,
  which would *remove* the very signal we are trying to keep.
- **Output unit**: ``contrast_ratio`` — signed dimensionless quantity per pixel
  after temporal median bg-subtract and per-frame normalisation. Values are
  pre-detection input; cv-ml is responsible for thresholding / shape modelling.
  ``absorption_delta`` (in detector DN) is an alternative for downstream models
  that prefer pre-normalisation values; switch via ``mode="absorption_delta"``.

What this module does NOT do
----------------------------
- It does not run a plume detector. That's cv-ml.
- It does not compute leak rates. That's a downstream classifier with the
  Gaussian-plume model + wind.
- It does not call vendor SDKs that need a license — see ``_read_radiometric_video``
  for the SDK-vs-stub split.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Literal, Optional

# Lazy heavy imports — see contract.py rationale.
try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

from .contract import (
    CapturePose,
    MethaneExtraction,
    WindVector,
)
from . import quality


__version__ = "0.1.0"


# ---- Tuning knobs (move to YAML once the first dataset lands) ------------

BG_WINDOW_FRAMES: int = 31           # ~1 s at 30 fps
MEDIAN_SHIFT_FALLBACK_PX: float = 4.0  # pixels per frame; above -> pair diff
GIMBAL_STALE_SECONDS: float = 0.20   # > 200 ms old gimbal pose -> use ORB
ABSORPTION_BAND_NM: tuple[float, float] = (3200.0, 3400.0)  # for documentation
NORMALISATION_PERCENTILES: tuple[float, float] = (1.0, 99.0)


# ---- Public API ----------------------------------------------------------


@dataclass
class OGIExtractionParams:
    """Operator-supplied params for one OGI mission's extraction."""

    bg_window_frames: int = BG_WINDOW_FRAMES
    mode: Literal["contrast_ratio", "absorption_delta"] = "contrast_ratio"
    motion_comp: Literal["auto", "gimbal", "orb", "none"] = "auto"
    output_dtype: str = "float32"


def extract_video(
    *,
    video_path: str | Path,
    telemetry_path: str | Path,
    ambient: dict,
    wind: Optional[WindVector],
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    params: Optional[OGIExtractionParams] = None,
) -> Iterator[MethaneExtraction]:
    """
    Generator over one OGI flight's worth of MethaneExtraction frames.

    Yields one MethaneExtraction per *processed* frame (i.e. one per centre
    frame of the bg-subtract window). For a 30 fps, 5 minute survey with
    ``BG_WINDOW_FRAMES=31`` this is roughly 9000 - 31 = ~8970 outputs.

    Parameters
    ----------
    video_path : Path
        Vendor-format radiometric video (FLIR SEQ, Sierra-Olympia raw, etc.).
        See ``_read_radiometric_video`` for supported containers.
    telemetry_path : Path
        Time-synchronised platform + gimbal telemetry (CSV / Parquet). Schema:
        ``t_utc, lat, lon, alt_m_wgs84, yaw, pitch, roll, rtk_fix,
        gimbal_yaw, gimbal_pitch, gimbal_roll, gimbal_t_utc``.
    ambient : dict
        See MethaneExtraction docstring.
    wind : WindVector | None
        Attached here at extraction time (chain resolution upstream). May be
        None; quality flags will note it.
    calibration : dict
        Must include NUC log. The NUC age per frame is computed here.
    params : OGIExtractionParams | None
        Override defaults.

    Yields
    ------
    MethaneExtraction
        One per centre frame. Frames marked with blocking quality flags are
        still yielded (so the audit log is complete); cv-ml filters them.
    """
    params = params or OGIExtractionParams()
    video_path = Path(video_path)
    telemetry_path = Path(telemetry_path)
    raw_sha256 = {
        str(video_path): _sha256(video_path),
        str(telemetry_path): _sha256(telemetry_path),
    }

    # Algorithm outline:
    # 1. Open vendor video + telemetry. Compute per-frame UTC timestamps and
    #    pose (interpolate telemetry to frame times).
    # 2. Maintain a ring buffer of the last `bg_window_frames` motion-comp'd
    #    frames.
    # 3. For each centre frame:
    #      a. Motion-comp current frame to the window's reference (centre).
    #      b. Compute pixelwise temporal median across the window.
    #      c. Subtract median from centre frame -> absorption_delta (DN).
    #      d. Optional: normalise by per-frame robust scale -> contrast_ratio.
    #      e. Run quality.collect_frame_flags(...).
    #      f. Yield MethaneExtraction.

    nuc_last = calibration.get("nuc_last_done_utc")
    frame_iter = _read_radiometric_video(video_path)
    pose_at = _make_pose_interpolator(telemetry_path)

    bg_buffer: list[Any] = []   # list[np.ndarray], length up to bg_window_frames
    bg_timestamps: list[datetime] = []

    for raw_frame, t_utc, gimbal_pose in frame_iter:
        # --- Motion compensation
        # TODO: implement
        #   strategy = _select_motion_comp(params.motion_comp, gimbal_pose,
        #                                  prev_frame_pose)
        #   if strategy == "gimbal":
        #       warped = _warp_by_gimbal(raw_frame, gimbal_pose, ref_gimbal_pose)
        #   elif strategy == "orb":
        #       warped = _warp_by_features(raw_frame, ref_frame)
        #   else:
        #       warped = raw_frame
        warped = raw_frame  # placeholder

        bg_buffer.append(warped)
        bg_timestamps.append(t_utc)
        if len(bg_buffer) < params.bg_window_frames:
            continue
        if len(bg_buffer) > params.bg_window_frames:
            bg_buffer.pop(0)
            bg_timestamps.pop(0)

        # Centre frame of the window
        centre_idx = params.bg_window_frames // 2
        centre = bg_buffer[centre_idx]
        centre_t = bg_timestamps[centre_idx]

        # --- Background subtract
        # TODO: implement
        #   bg = np.median(np.stack(bg_buffer, axis=0), axis=0)
        #   absorption_delta = centre.astype(np.float32) - bg.astype(np.float32)
        #   if params.mode == "contrast_ratio":
        #       data = _robust_normalise(absorption_delta,
        #                                NORMALISATION_PERCENTILES)
        #   else:
        #       data = absorption_delta
        data = centre.astype("float32") if hasattr(centre, "astype") else centre

        # --- Fallback to pair-diff on high platform translation
        # TODO: detect via median per-frame shift in the buffer, and if above
        # MEDIAN_SHIFT_FALLBACK_PX, recompute `data` as (centre - prev) instead
        # of (centre - median(window)).

        # --- Pose at centre frame
        pose = pose_at(centre_t)

        # --- NUC age at centre frame
        nuc_age = _nuc_age_seconds(nuc_last, centre_t) if nuc_last else None
        cal = dict(calibration)
        if nuc_age is not None:
            cal["nuc_age_seconds_at_capture"] = nuc_age

        # --- Quality flags
        flags = quality.collect_frame_flags(
            pose=pose,
            wind=wind,
            ambient=ambient,
            nuc_age_seconds_at_capture=nuc_age,
            raw_frame=centre,
        )

        yield MethaneExtraction(
            sensor_type="ogi",
            data=data,
            units=params.mode,
            capture_timestamp_utc=centre_t,
            capture_pose=pose,
            wind=wind,
            ambient=ambient,
            calibration=cal,
            quality_flags=flags,
            provenance={
                "raw_paths": [str(video_path), str(telemetry_path)],
                "raw_sha256": raw_sha256,
                "extractor_version": __version__,
                "extractor_params": {
                    "bg_window_frames": params.bg_window_frames,
                    "mode": params.mode,
                    "motion_comp": params.motion_comp,
                    "absorption_band_nm": list(ABSORPTION_BAND_NM),
                },
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )


# ---- Internal helpers ----------------------------------------------------


def _read_radiometric_video(
    path: Path,
) -> Iterator[tuple[Any, datetime, Any]]:
    """
    Decode a vendor radiometric video into ``(frame, t_utc, gimbal_pose)``
    tuples. Dispatches on file extension:

    .seq     -> FLIR SEQ via `flirpy.io.seq.Splitter`
    .raw     -> Sierra-Olympia Ventus via internal record format
    .mp4+csv -> H.264-with-companion-radiometric (Workswell pattern)

    The frame yielded is the **pre-NUC, pre-bg-subtract** detector DN array
    (uint14 / uint16 typically). NUC is assumed already applied by the camera;
    we do not re-apply it.
    """
    # TODO: implement vendor dispatch. Reference libs:
    #   - flirpy (BSD): Splitter for SEQ
    #   - DJI thermal SDK (proprietary): for H30T if/when methane payload
    #     becomes available
    # Until then, this is the integration point.
    raise NotImplementedError(f"No radiometric video decoder configured for {path}")


def _make_pose_interpolator(telemetry_path: Path):
    """
    Return a callable ``pose_at(t_utc: datetime) -> CapturePose`` that
    interpolates the time-series telemetry. We treat lat/lon with great-circle
    interp at the rates drones move at — linear is fine; reserve geographiclib
    for any leg > ~30 m of horizontal travel between samples.
    """
    # TODO: implement
    raise NotImplementedError


def _nuc_age_seconds(nuc_last_done_utc: datetime, frame_t_utc: datetime) -> float:
    """Seconds elapsed between last NUC and this frame."""
    return (frame_t_utc - nuc_last_done_utc).total_seconds()


def _sha256(path: Path) -> str:
    """Stream-hash a file (raw video can be many GB)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = ["OGIExtractionParams", "extract_video"]
