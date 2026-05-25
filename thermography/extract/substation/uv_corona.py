"""
Substation UV / corona extraction.

Inputs
------
Ofil DayCor and CoroCAM are solar-blind UV cameras tuned to 240-280 nm,
where the ozone layer absorbs the solar UV reaching the ground. In that
band, partial-discharge events (corona, arcing, surface tracking on
insulators) appear as discrete photon-counting events against a quiet
background. The instruments integrate photon counts per pixel over a
configurable integration window (typically seconds to tens of seconds);
the integrated map is what we treat as one ``SubstationExtraction``.

Output
------
- ``modality = "uv_corona"``
- ``data`` : float32 (H, W) photon-count map for one integration window,
  normalised to **photons / minute** for cross-camera comparison
  (``units = "photon_count_per_minute"``). Or kept as a vendor-native
  dimensionless intensity if the integration window is unknown
  (``units = "discharge_intensity"``).
- One ``SubstationExtraction`` per integration window.

Why integrated photon counts and not raw frames
-----------------------------------------------
Corona is a stochastic photon-counting signal. A single frame at 30 fps
gives you a Poisson sample with mean ~0.1 photon / pixel — useless.
Integrating over multiple seconds resolves the spatial distribution of
partial discharge. The vendor SDKs (Ofil, CoroCAM) do this integration
internally and expose the integrated frame; we consume that.

Decisions baked into this module
--------------------------------
- **Photon-count normalisation.** Vendor SDKs report counts per integration
  window. We divide by the window duration (seconds) and multiply by 60 to
  produce counts / minute. This makes Ofil and CoroCAM outputs comparable
  on the same ΔIntensity scale downstream.
- **Solar-blind gate.** Even with a 240-280 nm filter, midday inspections in
  direct sunlight can saturate the detector due to non-zero filter leak.
  ``quality.check_uv_solar_blind`` enforces the gate; in violation, the
  ``solar_blind_window_violation`` flag blocks downstream.
- **Humidity dependence.** Corona inception voltage drops with humidity, so
  high RH can produce *more* corona signal than the actual fault would
  otherwise suggest — flagging ``humidity_too_high`` is essential context
  for the severity classifier.

What this module does NOT do
----------------------------
- Vendor SDK reads. Ofil and CoroCAM bindings are vendor-licensed; the
  integration point is ``_read_uv_video``.
- Partial-discharge counting / event classification. That's cv-ml.
- Localisation of the discharge to a specific component. Same — cv-ml plus
  geospatial.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Literal, Optional

try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

from .contract import (
    SubstationAmbient,
    SubstationCapturePose,
    SubstationExtraction,
    SubstationLoadContext,
)
from . import quality


__version__ = "0.1.0"

logger = logging.getLogger(__name__)


# ---- Tuning knobs --------------------------------------------------------

DEFAULT_INTEGRATION_WINDOW_S: float = 5.0     # 5 s integration; vendor-tunable
SOLAR_BLIND_WINDOW_NM: tuple[float, float] = (240.0, 280.0)
MIN_INTEGRATION_WINDOW_S: float = 1.0         # below this, S/N is poor


# ---- Public API ----------------------------------------------------------


@dataclass
class UVCoronaExtractionParams:
    """Operator-supplied params for one UV inspection's extraction."""

    integration_window_s: float = DEFAULT_INTEGRATION_WINDOW_S

    # If the operator left the camera on auto-gain, we record the
    # per-window gain but cannot fully normalise. Set ``normalise_by_gain``
    # to True only when the vendor SDK exposes a linear gain coefficient.
    normalise_by_gain: bool = False

    # If True, output normalised photons/min ("photon_count_per_minute");
    # if False, output vendor-native dimensionless "discharge_intensity".
    normalise_to_per_minute: bool = True

    output_dtype: str = "float32"


def extract_uv_frame(
    *,
    video_path: str | Path,
    telemetry_path: str | Path,
    ambient: SubstationAmbient,
    load_context: SubstationLoadContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    nerc_cip_classification: Literal["BCSI", "CEII", "public", "unknown"] = "unknown",
    params: Optional[UVCoronaExtractionParams] = None,
) -> Iterator[SubstationExtraction]:
    """Generator over one UV-camera inspection's integration windows.

    Yields one ``SubstationExtraction`` per integration window of duration
    ``params.integration_window_s``.

    Parameters
    ----------
    video_path : Path
        Vendor-format UV recording. Ofil DayCor uses its own .ofv container;
        CoroCAM exposes .mp4 + a sidecar metadata file.
    telemetry_path : Path
        Time-synchronised platform / handheld telemetry. Same schema as the
        thermal extractor (with optional ``bay_name``).
    ambient : SubstationAmbient
        Environmental record — RH and irradiance feed UV gating.
    load_context : SubstationLoadContext
        Electrical loading context. Corona inception is voltage-driven, not
        load-driven; recorded for the audit log + reporting.
    calibration : dict
        See ``SubstationExtraction.calibration``. UV requires
        ``solar_blind_window_nm`` and ``gain_setting`` keys.
    tenant_id, site_id, mission_id : str
        Working-agreement #2 isolation IDs.
    nerc_cip_classification : Literal
        NERC CIP classification of the imagery.
    params : UVCoronaExtractionParams | None
        Override defaults.

    Yields
    ------
    SubstationExtraction
        One per integration window.
    """
    params = params or UVCoronaExtractionParams()
    video_path = Path(video_path)
    telemetry_path = Path(telemetry_path)

    raw_sha256 = {
        str(video_path): _sha256(video_path),
        str(telemetry_path): _sha256(telemetry_path),
    }

    if params.integration_window_s < MIN_INTEGRATION_WINDOW_S:
        logger.warning(
            "integration_window_s=%.2f below MIN_INTEGRATION_WINDOW_S=%.2f; "
            "S/N will be poor",
            params.integration_window_s, MIN_INTEGRATION_WINDOW_S,
        )

    solar_blind = calibration.get("solar_blind_window_nm", SOLAR_BLIND_WINDOW_NM)

    # Algorithm outline:
    # 1. Open vendor video + telemetry. Compute per-window UTC timestamps
    #    (centre of each window) and pose.
    # 2. For each integration window:
    #      a. Sum photon counts over the window per pixel.
    #      b. Optionally normalise: counts -> counts/min.
    #      c. Apply gain normalisation if vendor exposes linear gain.
    #      d. Run quality.collect_frame_flags (UV-specific path).
    #      e. Yield SubstationExtraction.

    window_iter = _read_uv_video(video_path, params.integration_window_s)

    for raw_window, window_centre_t_utc, gain in window_iter:
        # --- Normalisation ---
        # TODO: implement
        #   counts_per_minute = raw_window * (60.0 / params.integration_window_s)
        #   if params.normalise_by_gain and gain is not None:
        #       counts_per_minute = counts_per_minute / gain
        if params.normalise_to_per_minute:
            data = _normalise_to_per_minute(
                raw_window,
                window_seconds=params.integration_window_s,
                gain=gain if params.normalise_by_gain else None,
            )
            units: Literal[
                "photon_count_per_minute", "discharge_intensity"
            ] = "photon_count_per_minute"
        else:
            data = raw_window
            units = "discharge_intensity"

        # --- Pose at window centre ---
        pose = _pose_at(telemetry_path, window_centre_t_utc)

        # --- Quality flags ---
        flags = quality.collect_frame_flags(
            pose=pose,
            ambient=ambient,
            load_context=load_context,
            provenance={"nerc_cip_classification": nerc_cip_classification},
            modality="uv_corona",
            solar_blind_window_nm=solar_blind,
            solar_elevation_deg=_estimate_solar_elevation(pose, window_centre_t_utc),
        )

        yield SubstationExtraction(
            modality="uv_corona",
            data=data,
            units=units,
            capture_timestamp_utc=window_centre_t_utc,
            capture_pose=pose,
            ambient=ambient,
            load_context=load_context,
            calibration=calibration,
            quality_flags=flags,
            provenance={
                "raw_paths": [str(video_path), str(telemetry_path)],
                "raw_sha256": raw_sha256,
                "extractor_version": __version__,
                "extractor_params": {
                    "integration_window_s": params.integration_window_s,
                    "normalise_by_gain": params.normalise_by_gain,
                    "normalise_to_per_minute": params.normalise_to_per_minute,
                    "solar_blind_window_nm": list(solar_blind),
                    "gain": gain,
                },
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
                "nerc_cip_classification": nerc_cip_classification,
            },
        )


# ---- Internal helpers ----------------------------------------------------


def _read_uv_video(
    path: Path,
    integration_window_s: float,
) -> Iterator[tuple[Any, datetime, Optional[float]]]:
    """Decode a vendor UV recording into integration-window tuples.

    Yields ``(integrated_count_map_HxW, window_centre_t_utc, gain)``.

    Dispatch:
        .ofv   -> Ofil DayCor SDK
        .ccx   -> CoroCAM SDK
        .mp4   -> CoroCAM low-end variant (frames + sidecar metadata)
    """
    # TODO: implement vendor dispatch.
    raise NotImplementedError(
        f"Ofil / CoroCAM SDK binding required for {path} — "
        "no UV decoder configured."
    )


def _normalise_to_per_minute(
    raw_window: Any,
    *,
    window_seconds: float,
    gain: Optional[float],
) -> Any:
    """Normalise photon counts integrated over a window to counts / minute.

    Optionally divides by linear gain if the vendor exposes it. If gain is
    None, the counts are not gain-normalised and the caller's
    ``normalise_by_gain`` should be False so the audit log records the
    omission.
    """
    # TODO: implement
    #   import numpy as np
    #   per_min = raw_window.astype("float32") * (60.0 / window_seconds)
    #   if gain is not None and gain > 0:
    #       per_min = per_min / float(gain)
    #   return per_min
    raise NotImplementedError(
        "UV photon-count normalisation requires numpy + vendor gain model."
    )


def _pose_at(telemetry_path: Path, t_utc: datetime) -> SubstationCapturePose:
    """Interpolate telemetry to ``t_utc`` (mirror of thermal._pose_at)."""
    # TODO: implement (shared helper across modalities; lift to utility).
    raise NotImplementedError(
        "Pose interpolation binding required (pandas + great-circle interp)."
    )


def _estimate_solar_elevation(
    pose: SubstationCapturePose, t_utc: datetime
) -> Optional[float]:
    """Estimate solar elevation, degrees above horizon."""
    # TODO: implement via pysolar / astropy.
    return None


def _sha256(path: Path) -> str:
    """Stream-hash a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "UVCoronaExtractionParams",
    "extract_uv_frame",
    "DEFAULT_INTEGRATION_WINDOW_S",
    "SOLAR_BLIND_WINDOW_NM",
]
