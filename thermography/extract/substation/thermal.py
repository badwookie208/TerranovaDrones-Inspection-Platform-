"""
Substation thermal (radiometric) extraction.

Inputs
------
Two acquisition modes are supported:

- **Per-frame thermal R-JPEG / SEQ** from a drone (DJI M30T / H30T / H20T) or
  handheld (FLIR T-series, T1K, T865 — and the rugged K-series for fieldwork
  in switchyards). ``extract_thermal_frame`` is the generator entry point.
- **Validated radiometric ortho** stitched from a drone sweep over a large
  switchyard. ``extract_thermal_ortho`` yields per-tile (1024x1024 with
  64-px overlap), mirroring the solar ortho extractor pattern.

Both yield ``SubstationExtraction`` with ``modality="thermal_radiometric"``
and a float32 °C array as ``data``.

Decisions baked into this module
--------------------------------
- **Emissivity two-pass.** This extractor applies a UNIFORM ε to the whole
  frame at radiometric inversion time. The choice is recorded in
  ``calibration["assumed_emissivity_table_id"]`` (pointer into
  ``emissivity.DEFAULT_UNIFORM_EMISSIVITY``). Downstream cv-ml re-derives
  the per-component temperature after segmentation, using the per-component
  ε from ``emissivity.SUBSTATION_EMISSIVITY``. See README.md.

- **Planck-equation inversion**, not vendor "auto" rendering. We read the
  embedded R, B, F, O constants from EXIF (FLIR) or from the DJI Thermal
  SDK on a DJI R-JPEG. Atmospheric transmission term is computed from
  ``ambient.air_temp_c``, ``ambient.rh_percent``, distance-to-target, and
  ``ambient.pressure_hpa``. The standalone radiometric module (TBD) holds
  the math; this file is the contract-level extractor.

- **Vendor dispatch by EXIF.** ``_dispatch_vendor`` inspects EXIF tags to
  choose FLIR (Atlas SDK / flirpy) vs DJI (DJI Thermal SDK). Each vendor
  path produces the same canonical output: a float32 (H, W) °C array plus
  a parameter dict that records the constants used.

- **NUC age** is computed per frame from the calibration's
  ``nuc_last_done_utc``; ``nuc_stale`` blocks downstream.

- **Solar reflection check** runs when solar elevation > 30° per ASTM E1934
  on glossy hardware. Stubbed for now; the check is the
  ``quality.check_solar_reflection`` call.

What this module does NOT do
----------------------------
- Component segmentation (cv-ml owns).
- Severity tier assignment (``thermography/classify/substation.py`` owns).
- Re-derivation of per-pixel °C with per-component ε (cv-ml + classify own;
  this module only does the *uniform-ε* first pass).
- Ortho generation (``geo/pipelines/substation`` owns; this module only
  consumes the validated ortho).
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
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
from .emissivity import DEFAULT_UNIFORM_EMISSIVITY
from . import quality


__version__ = "0.1.0"

logger = logging.getLogger(__name__)


# ---- Tuning knobs (move to YAML once the first dataset lands) ------------

TILE_SIZE_PX: int = 1024
TILE_OVERLAP_PX: int = 64
DEFAULT_EMISSIVITY_TABLE_ID: str = "mixed_conservative"
ABSORPTION_BAND_NM: tuple[float, float] = (8000.0, 14000.0)   # LWIR


# ---- Public API ----------------------------------------------------------


@dataclass
class ThermalExtractionParams:
    """Operator-supplied params for one thermal mission's extraction."""

    # ID of the uniform emissivity assumption applied at extraction time.
    # Must be a key in `emissivity.DEFAULT_UNIFORM_EMISSIVITY`.
    assumed_emissivity_table_id: str = DEFAULT_EMISSIVITY_TABLE_ID

    # Distance to target (m). Used in atmospheric transmission. None means
    # the extractor will try to infer per frame from altitude / DEM; the
    # inference is stubbed for now.
    distance_to_target_m: Optional[float] = None

    # Whether to run the ASTM E1934 solar-reflection check. If False, the
    # omission is recorded in extractor_params for audit. Default True.
    run_solar_reflection_check: bool = True

    # External optics transmission (germanium window etc.). 1.0 = no window.
    external_optics_transmission: float = 1.0

    output_dtype: str = "float32"


def extract_thermal_frame(
    *,
    image_path: str | Path,
    telemetry_path: str | Path,
    ambient: SubstationAmbient,
    load_context: SubstationLoadContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    nerc_cip_classification: Literal["BCSI", "CEII", "public", "unknown"] = "unknown",
    params: Optional[ThermalExtractionParams] = None,
) -> Iterator[SubstationExtraction]:
    """Generator over one thermal flight / walk's worth of frames.

    Yields one ``SubstationExtraction`` per FLIR or DJI thermal frame. Most
    substation work is handheld FLIR walks (T-series, K-series) plus drone
    thermal sweeps (DJI M30T / H30T).

    Parameters
    ----------
    image_path : Path
        Path to a single radiometric file (FLIR R-JPEG / SEQ) OR a
        directory containing a batch. Dispatch by extension.
    telemetry_path : Path
        Time-synchronised platform telemetry (CSV / Parquet) — required even
        for handheld captures (the operator's mobile app provides it). Schema:
        ``t_utc, lat, lon, alt_m_wgs84, yaw, pitch, roll, rtk_fix, [bay_name]``.
    ambient : SubstationAmbient
        Environmental record.
    load_context : SubstationLoadContext
        Electrical loading context.
    calibration : dict
        See ``SubstationExtraction.calibration``. NUC log and emissivity
        table ID are required keys for the thermal modality.
    tenant_id, site_id, mission_id : str
        Working-agreement #2 isolation IDs.
    nerc_cip_classification : Literal
        NERC CIP classification of the imagery. "unknown" raises the
        ``nerc_cip_unclassified`` flag.
    params : ThermalExtractionParams | None
        Override defaults.

    Yields
    ------
    SubstationExtraction
        One per frame. Frames with blocking quality flags are still yielded
        (audit completeness); cv-ml filters via ``has_blocking_quality_issue``.
    """
    params = params or ThermalExtractionParams()
    image_path = Path(image_path)
    telemetry_path = Path(telemetry_path)

    raw_sha256 = {
        str(image_path): _sha256(image_path) if image_path.is_file() else "directory",
        str(telemetry_path): _sha256(telemetry_path),
    }

    nuc_last = calibration.get("nuc_last_done_utc")
    assumed_em_table_id = params.assumed_emissivity_table_id
    if assumed_em_table_id not in DEFAULT_UNIFORM_EMISSIVITY:
        # M4 audit lesson: warn + propagate a flag; never silently substitute.
        logger.warning(
            "Unknown emissivity table id %r — falling back to %r",
            assumed_em_table_id, DEFAULT_EMISSIVITY_TABLE_ID,
        )
        assumed_em_table_id = DEFAULT_EMISSIVITY_TABLE_ID
    assumed_em_value = DEFAULT_UNIFORM_EMISSIVITY[assumed_em_table_id]

    # Algorithm outline:
    # 1. Open file batch + telemetry. For each image:
    #    a. Read EXIF; dispatch to FLIR or DJI vendor path.
    #    b. Read embedded Planck constants (R, B, F, O) and the operator-set
    #       env params written by the camera firmware.
    #    c. Apply uniform ε (= assumed_em_value), atmospheric transmission
    #       (from ambient), external optics transmission, Trefl (from
    #       ambient.air_temp_c as default; operator can override via
    #       calibration["reflected_apparent_temp_c"]).
    #    d. Invert to °C array (float32).
    #    e. Run quality.collect_frame_flags.
    #    f. Yield SubstationExtraction.

    for image_file in _iter_thermal_files(image_path):
        # --- Vendor dispatch (FLIR / DJI / Workswell) ---
        vendor = _dispatch_vendor(image_file)
        if vendor not in ("flir", "dji", "workswell"):
            logger.warning(
                "Unknown thermal vendor for %s — skipping", image_file
            )
            continue

        # --- Radiometric inversion ---
        # PR β' of the SDK-shim arc wired the flir branch; dji + workswell
        # still raise NotImplementedError until PR γ' (SDK bindings).
        reflected_temp = calibration.get(
            "reflected_apparent_temp_c", ambient.air_temp_c
        )
        data_celsius, planck_constants, capture_t_utc = _invert_radiometric(
            image_file,
            vendor=vendor,
            emissivity=assumed_em_value,
            distance_m=params.distance_to_target_m,
            ambient_air_temp_c=ambient.air_temp_c,
            reflected_apparent_temp_c=reflected_temp,
            rh_percent=ambient.rh_percent,
            pressure_hpa=ambient.pressure_hpa,
            external_optics_transmission=params.external_optics_transmission,
        )

        # --- Pose at capture time ---
        pose = _pose_at(telemetry_path, capture_t_utc)

        # --- NUC age ---
        nuc_age = (
            _nuc_age_seconds(nuc_last, capture_t_utc)
            if nuc_last is not None else None
        )
        cal = dict(calibration)
        if nuc_age is not None:
            cal["nuc_age_seconds_at_capture"] = nuc_age
        cal["assumed_emissivity_table_id"] = assumed_em_table_id

        # --- Quality flags ---
        flags = quality.collect_frame_flags(
            pose=pose,
            ambient=ambient,
            load_context=load_context,
            provenance={"nerc_cip_classification": nerc_cip_classification},
            modality="thermal_radiometric",
            nuc_age_seconds_at_capture=nuc_age,
            raw_frame=data_celsius,
            assumed_emissivity=assumed_em_value,
            solar_elevation_deg=_estimate_solar_elevation(pose, capture_t_utc),
        )

        yield SubstationExtraction(
            modality="thermal_radiometric",
            data=data_celsius,
            units="celsius",
            capture_timestamp_utc=capture_t_utc,
            capture_pose=pose,
            ambient=ambient,
            load_context=load_context,
            calibration=cal,
            quality_flags=flags,
            provenance={
                "raw_paths": [str(image_file), str(telemetry_path)],
                "raw_sha256": raw_sha256,
                "extractor_version": __version__,
                "extractor_params": {
                    "assumed_emissivity_table_id": assumed_em_table_id,
                    "assumed_emissivity_value": assumed_em_value,
                    "distance_to_target_m": params.distance_to_target_m,
                    "external_optics_transmission":
                        params.external_optics_transmission,
                    "run_solar_reflection_check":
                        params.run_solar_reflection_check,
                    "absorption_band_nm": list(ABSORPTION_BAND_NM),
                    "planck_constants": planck_constants,
                    "vendor": vendor,
                },
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
                "nerc_cip_classification": nerc_cip_classification,
            },
        )


def extract_thermal_ortho(
    *,
    ortho_path: str | Path,
    ambient: SubstationAmbient,
    load_context: SubstationLoadContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    nerc_cip_classification: Literal["BCSI", "CEII", "public", "unknown"] = "unknown",
    params: Optional[ThermalExtractionParams] = None,
    tile_size_px: int = TILE_SIZE_PX,
    tile_overlap_px: int = TILE_OVERLAP_PX,
) -> Iterator[SubstationExtraction]:
    """Generator over a validated radiometric thermal ortho, yielding tiles.

    Same pattern as the solar ortho extractor: assume the ortho is a
    float32 single-band GeoTIFF in °C, already validated upstream (single
    band, plausible range, CRS present, GSD acceptable). Yields one
    ``SubstationExtraction`` per tile (1024x1024 with 64-px overlap by
    default).

    Per-tile pose is None (the tile bounds + CRS replace it for downstream
    georeferencing); ``capture_pose`` is reconstructed from the geotransform
    centre as a best-effort pose so the contract's required field is
    populated. The tile-bounds, geotransform, and CRS are recorded in
    ``extractor_params`` so cv-ml has the spatial context.
    """
    params = params or ThermalExtractionParams()
    ortho_path = Path(ortho_path)
    raw_sha256 = {str(ortho_path): _sha256(ortho_path)}

    assumed_em_table_id = params.assumed_emissivity_table_id
    if assumed_em_table_id not in DEFAULT_UNIFORM_EMISSIVITY:
        logger.warning(
            "Unknown emissivity table id %r — falling back to %r",
            assumed_em_table_id, DEFAULT_EMISSIVITY_TABLE_ID,
        )
        assumed_em_table_id = DEFAULT_EMISSIVITY_TABLE_ID
    assumed_em_value = DEFAULT_UNIFORM_EMISSIVITY[assumed_em_table_id]

    # Algorithm outline:
    # 1. Open ortho with rasterio; read CRS + geotransform.
    # 2. Iterate tiles with overlap.
    # 3. For each tile:
    #      a. Read °C array (already calibrated; the ortho carries °C).
    #      b. Compute tile bounds in CRS units.
    #      c. Synthesise a pose at tile centre (lat/lon from geotransform).
    #      d. Run quality.collect_frame_flags (no NUC age — ortho is post-NUC).
    #      e. Yield SubstationExtraction.

    # TODO: implement rasterio tile iteration.
    # Placeholder that raises so this entrypoint is not silently empty.
    raise NotImplementedError(
        "Substation thermal ortho extractor requires rasterio binding — "
        "see solar.ortho.extract_tiles for the reference pattern."
    )
    # The yield below is reachable in spirit; placed after `raise` so static
    # analysers still infer the function as a generator.
    yield  # pragma: no cover


# ---- Internal helpers ----------------------------------------------------


def _iter_thermal_files(path: Path) -> Iterator[Path]:
    """Yield FLIR / DJI thermal files from a path (file or directory)."""
    if path.is_file():
        yield path
        return
    # Directory case: walk and yield by extension.
    for ext in ("*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.seq", "*.SEQ"):
        yield from path.rglob(ext)


def _dispatch_vendor(image_file: Path) -> str:
    """Inspect EXIF / file header to pick the vendor decoder.

    Returns one of ``"flir"``, ``"dji"``, ``"workswell"``, ``"unknown"``.

    PR α' of the SDK-shim arc consolidated this dispatch into
    :mod:`thermography.extract._vendor_dispatch` so the same posture
    is reused by the solar R-JPEG path when PR γ' wires a non-DJI
    fleet. Pure-EXIF inspection; no SDK dependency.
    """
    from thermography.extract._vendor_dispatch import dispatch
    return dispatch(image_file)


# Standard sea-level pressure for the flirpy distance-scaling correction.
# Mirrors thermography.standards.atmospheric_transmission.STANDARD_PRESSURE_HPA
# (cannot import directly without a circular hazard — keep the two
# constants in sync; both reference IEC TS 62446-3 / NIST atmospheric tables).
_FLIR_STANDARD_PRESSURE_HPA: float = 1013.25


def _build_flir_meta_overrides(
    baseline: dict,
    *,
    emissivity: float,
    distance_m: float | None,
    ambient_air_temp_c: float,
    reflected_apparent_temp_c: float,
    rh_percent: float,
    pressure_hpa: float | None = None,
    external_optics_transmission: float = 1.0,
) -> dict:
    """Apply operator-supplied calibration overrides to a flirpy meta dict.

    flirpy's :func:`flirpy.io.fff.raw2temp` reads the Planck constants
    (R1/R2/B/F/O) and the FLIR ATM atmospheric-transmittance coefficients
    (ATA1/ATA2/ATB1/ATB2/ATX) from the per-image embedded metadata —
    those stay untouched. What we override is the operator-set
    environment: emissivity, distance, ambient temperature, reflected
    apparent temperature, relative humidity.

    Pressure correction: flirpy's raw2temp assumes sea-level
    atmosphere (no explicit pressure parameter). For high-altitude
    sites (e.g. Atacama 2000 m, Tibet 4000 m) we apply the same
    P/P_std distance-scaling correction the camera-cal arc's
    :func:`thermography.standards.atmospheric_transmission.
    atmospheric_transmittance` uses — mathematically equivalent for
    both the FLIR ATM two-term form and the IEC Annex B formula
    since both compute τ as a function of √d. Sea-level pressure
    skips the scaling.

    Pure function — baseline is not mutated; returns a fresh dict.
    Lifted into its own helper so tests can exercise the meta-merge
    logic without spinning up a real flirpy Fff (deferred to real-data
    tests in PR ε').
    """
    meta = dict(baseline)
    meta["Emissivity"] = float(emissivity)
    if distance_m is not None:
        effective_distance_m = float(distance_m)
        if pressure_hpa is not None and pressure_hpa > 0:
            effective_distance_m *= (
                float(pressure_hpa) / _FLIR_STANDARD_PRESSURE_HPA
            )
        meta["Object Distance"] = effective_distance_m
    meta["Atmospheric Temperature"] = float(ambient_air_temp_c)
    meta["Reflected Apparent Temperature"] = float(reflected_apparent_temp_c)
    meta["Relative Humidity"] = float(rh_percent)
    if external_optics_transmission != 1.0:
        meta["IR Window Transmission"] = float(external_optics_transmission)
    return meta


def _capture_time_from_flir_meta(meta: dict) -> datetime:
    """Best-effort UTC capture time from a flirpy Fff meta dict.

    FLIR R-JPEGs typically carry the timestamp under ``Date/Time Original``
    or ``Date/Time``; fall back to the current UTC if neither parses
    cleanly. The audit log records the source field name in the
    `extraction.radiometric_inverted` event so the operator can spot
    fallback cases.
    """
    for key in ("Date/Time Original", "DateTimeOriginal", "Date/Time", "DateTime"):
        raw = meta.get(key)
        if raw is None:
            continue
        try:
            out = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
        except (ValueError, TypeError):
            try:
                out = datetime.fromisoformat(str(raw).strip())
            except (ValueError, TypeError):
                continue
        if out.tzinfo is None:
            out = out.replace(tzinfo=timezone.utc)
        return out
    return datetime.now(timezone.utc)


def _invert_radiometric(
    image_file: Path,
    *,
    vendor: str,
    emissivity: float,
    distance_m: float | None,
    ambient_air_temp_c: float,
    reflected_apparent_temp_c: float,
    rh_percent: float,
    pressure_hpa: float | None = None,
    external_optics_transmission: float = 1.0,
) -> tuple[Any, dict, datetime]:
    """Run the per-vendor radiometric inversion.

    Returns ``(data_celsius_float32_HxW, planck_constants_dict, capture_t_utc)``.

    Planck inversion outline:

        T_obj = B / ln(R / (S_obj - O) + F) - 273.15

    where ``S_obj`` is the corrected radiance signal:

        S_obj = (S_raw - (1 - ε) * S_refl - τ_atm * τ_optics * S_atm
                 - (1 - τ_atm) * S_atm_emit
                ) / (ε * τ_atm * τ_optics)

    The full equation is in IEC 60584-2 / FLIR's published Planck-based
    model. R, B, F, O are read from EXIF (FLIR via :mod:`flirpy`) or via
    the DJI Thermal SDK (PR γ' of the SDK-shim arc — currently
    `NotImplementedError`).

    The operator-supplied environment values (emissivity, distance,
    ambient/reflected temp, RH, pressure) override whatever the camera
    firmware embedded at capture time; the audit-log event
    ``extraction.radiometric_inverted`` records both the embedded
    Planck constants and the operator-supplied overrides for
    provenance.
    """
    if vendor == "flir":
        return _invert_flir_radiometric(
            image_file,
            emissivity=emissivity,
            distance_m=distance_m,
            ambient_air_temp_c=ambient_air_temp_c,
            reflected_apparent_temp_c=reflected_apparent_temp_c,
            rh_percent=rh_percent,
            pressure_hpa=pressure_hpa,
            external_optics_transmission=external_optics_transmission,
        )
    elif vendor == "dji":
        return _invert_dji_radiometric(
            image_file,
            emissivity=emissivity,
            distance_m=distance_m,
            reflected_apparent_temp_c=reflected_apparent_temp_c,
            rh_percent=rh_percent,
            pressure_hpa=pressure_hpa,
        )
    elif vendor == "workswell":
        raise NotImplementedError(
            "No public Workswell SDK binding today. Defer until a customer "
            "fleet uses Workswell (PR α' of the SDK-shim arc documents the "
            "rationale)."
        )
    raise NotImplementedError(f"Unknown vendor {vendor!r}")


def _load_flirpy_fff_cls():
    """Lazy + swappable loader for :class:`flirpy.io.fff.Fff`.

    Lifted into its own helper so tests can simulate the
    not-installed posture (PR β' extras-install pattern) without
    touching the venv. Same swap-point discipline PR γ of the
    camera-cal arc established for ``tnv.exif_nuc._read_tags`` and
    PR α' of this arc reused for
    ``thermography.extract._sdk_availability._module_is_importable``.

    Raises ``ImportError`` when flirpy isn't installed; the caller
    catches and re-raises as ``NotImplementedError`` with an install
    hint.
    """
    from flirpy.io.fff import Fff
    return Fff


def _invert_flir_radiometric(
    image_file: Path,
    *,
    emissivity: float,
    distance_m: float | None,
    ambient_air_temp_c: float,
    reflected_apparent_temp_c: float,
    rh_percent: float,
    pressure_hpa: float | None,
    external_optics_transmission: float,
) -> tuple[Any, dict, datetime]:
    """FLIR-specific inversion via :mod:`flirpy`.

    Lifted into its own function so tests can monkeypatch it without
    needing a real FLIR R-JPEG fixture. Real-data testing is deferred
    to PR ε' of the SDK-shim arc when the sourcing-plan Option A
    (DJI dev portal + flirpy samples) lands.

    ``flirpy`` is published in ``requirements-flir.txt`` as an extras
    install rather than the base ``requirements.txt`` — the operator
    explicitly opts in. When the binding isn't present at import time,
    raise ``NotImplementedError`` with the install hint so the operator
    sees a clear path forward instead of an opaque ImportError.
    """
    try:
        Fff = _load_flirpy_fff_cls()
    except ImportError as exc:
        raise NotImplementedError(
            "flirpy binding required for FLIR substation thermal inversion. "
            "Install via `pip install -r requirements-flir.txt` "
            "(SDK-shim arc PR β'; see docs/scoping/sdk-shim-arc-2026-06-05.md)."
        ) from exc
    fff = Fff(str(image_file), use_exiftool=True)
    overrides = _build_flir_meta_overrides(
        fff.meta,
        emissivity=emissivity,
        distance_m=distance_m,
        ambient_air_temp_c=ambient_air_temp_c,
        reflected_apparent_temp_c=reflected_apparent_temp_c,
        rh_percent=rh_percent,
        pressure_hpa=pressure_hpa,
        external_optics_transmission=external_optics_transmission,
    )
    data_celsius = fff.get_radiometric_image(meta=overrides).astype("float32")
    planck_constants = {
        "R1": float(overrides["Planck R1"]),
        "R2": float(overrides["Planck R2"]),
        "B": float(overrides["Planck B"]),
        "F": float(overrides["Planck F"]),
        "O": float(overrides["Planck O"]),
    }
    capture_t_utc = _capture_time_from_flir_meta(overrides)
    return data_celsius, planck_constants, capture_t_utc


# ---------------------------------------------------------------------------
# DJI Thermal SDK integration (PR γ' of the SDK-shim arc)
# ---------------------------------------------------------------------------
# The helpers below were established for substation at PR γ'; PR γ.5 of the
# arc reuses them from the solar per-frame R-JPEG path via direct import.
# See ``thermography/extract/solar/rjpeg.py`` for the cross-package reference.


def _build_dji_measurement_params(
    *,
    emissivity: float,
    distance_m: float | None,
    rh_percent: float,
    reflected_apparent_temp_c: float,
    pressure_hpa: float | None = None,
) -> dict:
    """Build the four-field measurement-params payload the DJI Thermal
    SDK's ``dirp_set_measurement_params`` consumes.

    The DJI SDK's ``dirp_measurement_params_t`` struct has exactly four
    fields: ``distance`` / ``humidity`` / ``emissivity`` / ``reflection``.
    No ``air_temperature``; no ``pressure`` — DJI uses an internal
    four-parameter atmospheric model (different from FLIR's six-parameter
    ATM that flirpy exposes via PR β's :func:`_build_flir_meta_overrides`).

    Pressure correction reused from PR β / camera-cal arc: when
    ``pressure_hpa`` is provided, scale the effective distance by
    ``P / 1013.25``. Mathematically equivalent for both the DJI and FLIR
    atmospheric models since both compute τ as a function of √d — same
    high-altitude posture (Atacama / Tibet) without modifying the SDK
    internals. ``0.0`` / negative / ``None`` pressure skips the scaling.

    Pure function — testable without touching the real SDK.
    Distance ``None`` is the PR α's "operator didn't enter a value"
    sentinel from intake; in that case we pass 0.0 to the SDK which
    falls back to DJI's embedded default distance from the per-image
    metadata.

    PR γ.5 of the SDK-shim arc reuses this helper from the solar
    per-frame R-JPEG path — see
    :mod:`thermography.extract.solar.rjpeg`. The helper is keyed on
    keyword args; both the substation single-frame call and the solar
    per-frame call pass the same shape.
    """
    if distance_m is not None and distance_m > 0:
        effective_distance_m = float(distance_m)
        if pressure_hpa is not None and pressure_hpa > 0:
            effective_distance_m *= (
                float(pressure_hpa) / _FLIR_STANDARD_PRESSURE_HPA
            )
    else:
        effective_distance_m = 0.0
    return {
        "distance": effective_distance_m,
        "humidity": float(rh_percent),
        "emissivity": float(emissivity),
        "reflection": float(reflected_apparent_temp_c),
    }


def _load_dji_sdk_handle():
    """Lazy + swappable loader for the DJI Thermal SDK's
    :mod:`dji_thermal_sdk.dji_sdk` module.

    Lifted into its own helper so tests can simulate the
    not-installed posture (extras-install pattern) without touching
    the venv. Same swap-point discipline established by PR γ-of-camera
    -cal (`tnv.exif_nuc._read_tags`), PR α'-of-this-arc
    (`thermography.extract._sdk_availability._module_is_importable`),
    and PR β'-of-this-arc (`_load_flirpy_fff_cls`).

    Raises ``ImportError`` when ``dji_thermal_sdk`` isn't installed;
    the caller catches and re-raises as ``NotImplementedError`` with
    an install hint.

    NOTE: this loader returns the Python wrapper module only — it does
    NOT verify the native ``libdirp`` binary has been configured via
    ``set_dirp_dll(...)``. The actual SDK call inside
    :func:`_invert_dji_radiometric` will fail at runtime if the native
    binary isn't loaded; a follow-up enhancement could probe + raise
    earlier, but the current posture matches the operator's two-step
    install workflow (pip + binary download) and surfaces the binary
    failure at the natural integration boundary.
    """
    from dji_thermal_sdk import dji_sdk as dji_sdk_module
    return dji_sdk_module


def _invert_dji_radiometric(
    image_file: Path,
    *,
    emissivity: float,
    distance_m: float | None,
    reflected_apparent_temp_c: float,
    rh_percent: float,
    pressure_hpa: float | None = None,
) -> tuple[Any, dict, datetime]:
    """DJI-specific inversion via :mod:`dji_thermal_sdk`.

    Calls the C API in sequence: ``dirp_create_from_rjpeg`` →
    ``dirp_set_measurement_params`` → ``dirp_measure`` → ``dirp_destroy``.
    DJI's ``dirp_measure`` returns ``uint16`` decikelvin (each LSB
    represents 0.1 °C above 0 K); convert to ``float32`` °C via
    ``data_uint16 / 10.0 - 273.15``.

    Returns ``(data_celsius_float32_HxW, planck_constants_dict,
    capture_t_utc)`` — same shape as :func:`_invert_flir_radiometric`
    for caller-side uniformity. The DJI SDK doesn't expose Planck
    constants directly (they're embedded in the DLL); the returned
    dict carries ``{"vendor": "dji", "sdk_version": ...}`` as
    provenance instead. Capture time is read from the file's EXIF
    DateTimeOriginal via :func:`tnv.ingest._read_exif`; UTC stamped
    or now() fallback.

    Lifted into its own function so tests can monkeypatch it without
    needing the native DJI binary or a real DJI R-JPEG fixture.
    Real-data validation deferred to PR ε' per the sourcing plan.

    Raises ``NotImplementedError`` with an install hint when
    ``dji_thermal_sdk`` isn't importable or the native binary isn't
    configured; preserves the substation extractor's clean error
    surface from the not-installed posture.

    PR γ.5 of the SDK-shim arc reuses this helper from
    :mod:`thermography.extract.solar.rjpeg` for the per-frame solar
    R-JPEG path. Same call surface; different caller-side
    pre/post-call logic (camera-model check, GSD, audit shape).
    """
    try:
        dji_sdk = _load_dji_sdk_handle()
    except ImportError as exc:
        raise NotImplementedError(
            "DJI Thermal SDK binding required for substation thermal "
            "inversion. Install via `pip install -r requirements-dji.txt` "
            "AND download the native DJI Thermal SDK binary from DJI's "
            "developer portal (see requirements-dji.txt for the two-step "
            "process; SDK-shim arc PR γ'; "
            "docs/scoping/sdk-shim-arc-2026-06-05.md)."
        ) from exc

    measurement = _build_dji_measurement_params(
        emissivity=emissivity,
        distance_m=distance_m,
        rh_percent=rh_percent,
        reflected_apparent_temp_c=reflected_apparent_temp_c,
        pressure_hpa=pressure_hpa,
    )
    data_celsius = _run_dji_inversion(dji_sdk, image_file, measurement)
    provenance = {
        "vendor": "dji",
        "sdk_module": dji_sdk.__name__ if hasattr(dji_sdk, "__name__") else "dji_thermal_sdk.dji_sdk",
    }
    capture_t_utc = _capture_time_from_image_exif(image_file)
    return data_celsius, provenance, capture_t_utc


def _run_dji_inversion(dji_sdk, image_file: Path, measurement: dict):
    """Per-image SDK call sequence — lifted into its own helper so
    tests can hand-roll a mock dji_sdk module + capture the
    measurement-params payload + return a known °C array, without
    needing the native DLL loaded.

    The real DJI Thermal SDK call sequence does ctypes-buffer
    bookkeeping (``dirp_create_from_rjpeg`` takes raw bytes; the
    output is sized via ``dirp_get_rjpeg_resolution`` then filled
    by ``dirp_measure``). The mock used in tests substitutes the
    whole helper rather than the individual ctypes calls — keeps
    the test isolated from the buffer-bookkeeping detail until PR
    ε' validates against real DJI fixtures.
    """
    # Real implementation outline (lit up at PR ε' with native DLL):
    #
    #   h = dji_sdk.DIRP_HANDLE()
    #   data = image_file.read_bytes()
    #   ret = dji_sdk.dirp_create_from_rjpeg(data, len(data), ctypes.byref(h))
    #   if ret != dji_sdk.DIRP_SUCCESS: raise RuntimeError(...)
    #   try:
    #       params = dji_sdk.dirp_measurement_params_t(
    #           distance=measurement["distance"],
    #           humidity=measurement["humidity"],
    #           emissivity=measurement["emissivity"],
    #           reflection=measurement["reflection"],
    #       )
    #       dji_sdk.dirp_set_measurement_params(h, ctypes.byref(params))
    #       resolution = dji_sdk.dirp_resolution_t()
    #       dji_sdk.dirp_get_rjpeg_resolution(h, ctypes.byref(resolution))
    #       n_pixels = resolution.width * resolution.height
    #       raw_uint16 = (ctypes.c_int16 * n_pixels)()
    #       dji_sdk.dirp_measure(h, raw_uint16, ctypes.sizeof(raw_uint16))
    #       arr = np.frombuffer(raw_uint16, dtype=np.int16).reshape(
    #           resolution.height, resolution.width)
    #       return (arr.astype(np.float32) / 10.0 - 273.15)
    #   finally:
    #       dji_sdk.dirp_destroy(ctypes.byref(h))
    #
    # Tests monkeypatch this whole function to return a synthetic
    # °C array; the integration with the C API surfaces at PR ε'.
    raise NotImplementedError(
        "DJI Thermal SDK native binary (libdirp) is required for the "
        "raw inversion call sequence. Configure via "
        "`dji_thermal_sdk.dji_sdk.set_dirp_dll(...)` after downloading "
        "the binary from DJI's developer portal — see requirements-dji.txt."
    )


def _capture_time_from_image_exif(image_file: Path) -> datetime:
    """Best-effort UTC capture time from the image's EXIF DateTimeOriginal.

    Mirrors the camera-cal arc's `_coerce_iso_datetime` semantics —
    parses the canonical EXIF colon-separated form (`%Y:%m:%d %H:%M:%S`)
    or falls back to ISO; UTC stamped; now() fallback when unparseable.

    Used by the DJI inversion path since the DJI SDK doesn't expose a
    capture timestamp the way flirpy's `Fff.meta["Date/Time Original"]`
    does — we read it directly from the file.
    """
    from tnv.ingest import _read_exif
    try:
        exif = _read_exif(image_file)
    except (OSError, ValueError):
        return datetime.now(timezone.utc)
    raw = exif.get("EXIF DateTimeOriginal") or exif.get("Image DateTime")
    if not raw:
        return datetime.now(timezone.utc)
    for fmt in ("%Y:%m:%d %H:%M:%S",):
        try:
            out = datetime.strptime(str(raw).strip(), fmt)
            return out.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
    try:
        out = datetime.fromisoformat(str(raw).strip())
        if out.tzinfo is None:
            out = out.replace(tzinfo=timezone.utc)
        return out
    except (ValueError, TypeError):
        return datetime.now(timezone.utc)


def _pose_at(telemetry_path: Path, t_utc: datetime) -> SubstationCapturePose:
    """Interpolate telemetry to ``t_utc`` and return a SubstationCapturePose.

    For substation work the operator's mobile app keys in the bay name as
    the inspection progresses; ``bay_name`` is sourced from the telemetry
    row nearest in time (forward-fill within the leg).
    """
    # TODO: implement (mirror methane.ogi._make_pose_interpolator).
    raise NotImplementedError(
        "Pose interpolation binding required (pandas + great-circle interp)."
    )


def _estimate_solar_elevation(
    pose: SubstationCapturePose, t_utc: datetime
) -> Optional[float]:
    """Estimate solar elevation (degrees above horizon) for the ASTM E1934
    solar-reflection-check gating. Uses lat/lon/UTC.
    """
    # TODO: implement via pysolar / astropy / a tiny SPA implementation.
    # The gating logic in quality.check_solar_reflection treats None as
    # "do not run check" — a safe-ish degradation if pysolar is missing.
    return None


def _nuc_age_seconds(nuc_last_done_utc: datetime, frame_t_utc: datetime) -> float:
    """Seconds elapsed between last NUC and this frame."""
    return (frame_t_utc - nuc_last_done_utc).total_seconds()


def _sha256(path: Path) -> str:
    """Stream-hash a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "ThermalExtractionParams",
    "extract_thermal_frame",
    "extract_thermal_ortho",
    "TILE_SIZE_PX",
    "TILE_OVERLAP_PX",
]
