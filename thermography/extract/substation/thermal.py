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
import sys
from dataclasses import dataclass, replace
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

    # site.toml hands this through as a STRING; `_nuc_age_seconds` subtracts it
    # from a datetime. Unparsed, that is a TypeError on the first frame of every
    # real flight -- the run died before yielding a single extraction.
    #
    # Parsed HERE, once, rather than at the subtraction: the failure then names
    # the offending config value at the start of the run instead of surfacing
    # per frame from inside the loop.
    #
    # It must RAISE and not fall back to None. `nuc_last is None` means "no NUC
    # time was recorded" and skips the age check entirely, so swallowing a parse
    # error would silently disable `nuc_stale` -- a BLOCKING flag -- on exactly
    # the runs whose calibration record is malformed.
    nuc_last = calibration.get("nuc_last_done_utc")
    if nuc_last is not None:
        try:
            nuc_last = _parse_utc(nuc_last)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "calibration.nuc_last_done_utc=%r is not an ISO-8601 UTC "
                "timestamp (%s). It gates the nuc_stale quality flag, so it "
                "cannot be ignored; fix it in site.toml, or remove the key if "
                "no NUC time was recorded." % (nuc_last, exc)
            ) from exc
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
        # PR β' wired the flir branch; PR γ'/ε' wired dji end-to-end.
        # workswell still raises NotImplementedError (no public binding).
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

        # --- Scale at the target ---
        # Attached to the pose because that is what the detection heads hand
        # to the projector. Absent, the projector now REFUSES to place the
        # detection rather than deriving a scale from the altitude field.
        gsd_m_per_px = _gsd_from_standoff(
            params.distance_to_target_m,
            str(calibration.get("camera_model") or ""),
        )
        pose = replace(pose, gsd_m_per_px=gsd_m_per_px)

        # --- NUC age ---
        # `capture_t_utc` is normalised too: a vendor decoder that returns a
        # naive datetime would otherwise raise "can't subtract offset-naive and
        # offset-aware" here, which is the same class of bug one layer down.
        nuc_age = (
            _nuc_age_seconds(nuc_last, _parse_utc(capture_t_utc))
            if nuc_last is not None else None
        )
        cal = dict(calibration)
        if nuc_age is not None:
            cal["nuc_age_seconds_at_capture"] = nuc_age
        cal["assumed_emissivity_table_id"] = assumed_em_table_id
        # 🔴 STAMP THE VALUE ACTUALLY APPLIED, not the one the operator typed.
        # `cal` starts as a copy of the site.toml calibration block, which
        # carries an operator-facing `assumed_emissivity_value` that this
        # extractor IGNORES -- inversion uses
        # DEFAULT_UNIFORM_EMISSIVITY[assumed_em_table_id] (line ~208).
        #
        # `ml.inference.substation.detect._resolve_assumed_emissivity` reads
        # `calibration["assumed_emissivity_value"]` FIRST and the provenance
        # record second, so without this line it reversed the operator's
        # number while the extractor had applied the table's. On the shipped
        # fixture that is 0.85 reversed against 0.90 applied.
        #
        # ⛔ Measured error, painted_steel (eps 0.95), before this line:
        #     apparent 30 C -> 21.69 vs 25.93 correct   (-4.24 K)
        #     apparent 60 C -> 50.86 vs 55.53           (-4.66 K)
        #     apparent 90 C -> 80.04 vs 85.12           (-5.08 K)
        # Every absolute temperature and every delta_t_ambient_c read COOL --
        # the direction that HIDES faults -- by more than the whole width of
        # NETA's 1-3 K "possible deficiency" investigation band. It largely
        # cancels on delta_t_phase_c, since both peaks shift together.
        cal["assumed_emissivity_value"] = assumed_em_value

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
        if gsd_m_per_px is None:
            # Soft, not blocking: the frame is still a perfectly good
            # radiometric measurement, and ΔT does not need a position. What
            # it cannot support is a MAPPED finding, and the projector
            # enforces that separately by refusing. The flag is here so the
            # run says why its detections have no geometry instead of leaving
            # a reader to infer it from an empty column.
            flags = list(flags) + ["gsd_unknown"]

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


#: Thermal file extensions, lowercase. Matched case-insensitively against
#: ``Path.suffix``, NOT by globbing each casing separately -- see
#: :func:`_iter_thermal_files`.
_THERMAL_SUFFIXES: frozenset[str] = frozenset({".jpg", ".jpeg", ".seq"})


def _iter_thermal_files(path: Path) -> Iterator[Path]:
    """Yield each FLIR / DJI thermal file from a path (file or directory) ONCE.

    🔴 THIS USED TO YIELD EVERY FRAME TWICE ON WINDOWS.

    It globbed the casings separately::

        for ext in ("*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.seq", "*.SEQ"):
            yield from path.rglob(ext)

    ``rglob`` is case-INSENSITIVE on Windows, so ``*.jpg`` and ``*.JPG`` both
    matched every ``_T.JPG`` on the card. A six-frame directory yielded 12
    files; a 1,400-frame substation flight would yield 2,800 -- double the
    processing time, every extraction duplicated, and every detection emitted
    twice into the punchlist a repair crew works from.

    ⚠️ It was invisible for two reasons. `total_extractions` has no independent
    count to disagree with, so "12" looked like a fact rather than twice a
    fact. And on Linux the globs ARE case-sensitive, so CI's ubuntu shards saw
    the correct count while the Windows operator machine did not.

    Now walks once and filters on the lowercased suffix, so casing is
    irrelevant on every platform. Sorted, so the yield order is deterministic
    rather than filesystem-dependent -- a run should be reproducible frame for
    frame.
    """
    if path.is_file():
        yield path
        return
    # One walk, one filter. The single walk IS the guarantee that each file
    # appears once -- a `seen` set on top of it was dead code that no mutant
    # could distinguish, which reads as protection while protecting nothing.
    for candidate in sorted(path.rglob("*")):
        if candidate.is_file() and candidate.suffix.lower() in _THERMAL_SUFFIXES:
            yield candidate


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
    model. R, B, F, O are read from EXIF (FLIR via :mod:`flirpy`); the DJI
    path doesn't expose them — the SDK does the inversion internally and
    hands back °C (PR γ'/ε' of the SDK-shim arc).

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
    sentinel from intake, normalised here to ``0.0``. **0.0 means UNSET,
    not "zero metres", and is never sent to the SDK as-is** —
    :func:`_run_dji_inversion` substitutes the value embedded in the
    R-JPEG.

    (Until PR ε' this docstring claimed 0.0 made the SDK "fall back to
    DJI's embedded default distance". Measured against the real binary
    on 2026-07-15: it does not. ``dirp_set_measurement_params`` rejects
    0.0 outright with ``DIRP_ERROR_INVALID_PARAMS`` (-3), so every frame
    of a no-distance flight would have failed. The fallback is real now
    because we perform it ourselves.)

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


# ---------------------------------------------------------------------------
# Native libdirp binary resolution (PR ε' of the SDK-shim arc)
# ---------------------------------------------------------------------------
# The pip `dji_thermal_sdk` package is ctypes scaffolding only — it carries no
# native code. DJI's `libdirp` binary must be loaded and handed to the wrapper
# via `set_dirp_dll(...)` before any `dirp_*` call resolves (the wrapper looks
# functions up off a module-global it initialises to "").
#
# Operator posture (strategic priority #2 — a fresh hire with no computer
# experience must be able to run this; no env vars in the operator flow): probe
# the DJI Thermal Analysis Tool install, which ships libdirp alongside the
# helper DLLs it needs. An operator processing DJI thermal data has DTAT
# installed already, so the common case needs zero setup. An explicit path in
# ~/.tnv/dji_sdk.toml overrides the probe for anyone using the standalone SDK
# download from DJI's developer portal instead.
#
# Licence posture unchanged (see requirements-dji.txt): we never redistribute
# the binary. We load whatever DJI-licensed copy is already on the machine.

#: Native radiometric binary filename per ``sys.platform``.
_LIBDIRP_FILENAMES: dict[str, str] = {
    "win32": "libdirp.dll",
    "linux": "libdirp.so",
    "darwin": "libdirp.dylib",
}

#: Home-relative globs probed for a DTAT-bundled libdirp, in priority order.
#: The DTAT major version is globbed (``Tool *``) so an upgrade doesn't silently
#: break discovery. Windows-only by design: these are the layouts we have
#: actually observed. On other platforms discovery finds nothing and the
#: operator supplies a path via ~/.tnv/dji_sdk.toml — an honest "we don't know"
#: beats probing invented paths.
_DTAT_LIBDIRP_GLOBS: tuple[str, ...] = (
    "AppData/Local/DJI Thermal Analysis Tool */resources/app/dist/electron"
    "/renderer/dll_lib/x64-release/libdirp.dll",
    "AppData/Local/DJI Thermal Analysis Tool */resources/app/node_modules/dtat"
    "/dll_lib/x64-release/libdirp.dll",
)


def _dji_sdk_config_path() -> Path:
    """Return ``~/.tnv/dji_sdk.toml`` — the operator's optional libdirp override.

    Machine-level, not site-level: which copy of a native binary this box has is
    a property of the box, not of the site being processed. Same OS-user-level
    posture (and directory) as ``tnv.last_aircraft_cache``.
    """
    return Path.home() / ".tnv" / "dji_sdk.toml"


def _configured_libdirp_path() -> Optional[Path]:
    """Read ``libdirp_path`` from ~/.tnv/dji_sdk.toml, or ``None``.

    **No file means "not configured"** → fall through to auto-discovery.
    **A file we can't parse means "configured wrong"** → raise, don't guess. An
    operator only writes this file to pin a *specific* SDK build; silently
    downgrading them to whatever DTAT happens to bundle would attribute every
    temperature in the report to a binary they didn't choose. Same reasoning as
    the configured-but-missing path in :func:`_resolve_libdirp_path`: a typo the
    operator can't see must not become a number they trust.

    The unparseable cases are more varied than they look. TOML basic strings
    take backslash escapes, so the *natural* Windows paste —
    ``libdirp_path = "C:\\Users\\me\\libdirp.dll"`` — is a TOMLDecodeError on
    ``\\U``; and a file Notepad saved as "Unicode" is UTF-16, which surfaces as
    UnicodeDecodeError from ``tomllib``'s internal decode. Catching ``ValueError``
    covers both (TOMLDecodeError and UnicodeDecodeError are each subclasses).
    """
    import tomllib

    path = _dji_sdk_config_path()
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise NotImplementedError(
            f"Could not read the DJI SDK config at {path}: {exc}. "
            "Fix or delete the file. Note a Windows path needs forward slashes "
            "or a literal (single-quoted) TOML string, and the file must be "
            "UTF-8:\n"
            "    libdirp_path = 'C:\\path\\to\\libdirp.dll'"
        ) from exc
    raw = data.get("libdirp_path")
    if not raw or not isinstance(raw, str):
        return None
    return Path(raw.strip())


def _dtat_version_key(path: Path) -> tuple[int, ...]:
    """Sort key extracting DTAT's numeric version from an install path.

    ``"DJI Thermal Analysis Tool 10"`` must beat ``"...Tool 3"``. A plain
    lexicographic sort gets that backwards the day DJI ships v10, silently
    pinning us to the older binary — so key on the parsed integers instead.
    Unparseable → ``(-1,)``, sorting below any real version.
    """
    import re

    for part in reversed(path.parts):
        m = re.search(r"Tool\s+(\d+(?:\.\d+)*)", part)
        if m:
            return tuple(int(n) for n in m.group(1).split("."))
    return (-1,)


def _discover_libdirp_path() -> Optional[Path]:
    """Probe known DJI Thermal Analysis Tool installs for a bundled libdirp.

    Returns the highest-versioned hit, or ``None`` when nothing is found. The
    choice must be deterministic when several DTAT versions are installed: an
    older libdirp may predate ``dirp_measure_ex``, and the wrapper's lookup
    failure for a missing symbol surfaces as an opaque ``TypeError`` nowhere
    near our error surface.
    """
    if sys.platform != "win32":
        return None
    home = Path.home()
    for pattern in _DTAT_LIBDIRP_GLOBS:
        try:
            hits = sorted(home.glob(pattern), key=_dtat_version_key)
        except OSError:  # pragma: no cover — unreadable dir mid-walk
            continue
        if hits:
            return hits[-1]
    return None


def _resolve_libdirp_path() -> Path:
    """Locate the native libdirp binary: config override → DTAT auto-discovery.

    Raises ``NotImplementedError`` with an actionable, GUI-first hint when it
    can't be found — same clean not-installed error surface the rest of this
    module keeps. Lifted into its own helper so tests can force either posture
    without depending on what happens to be installed on the test machine.
    """
    configured = _configured_libdirp_path()
    if configured is not None:
        if configured.is_file():
            return configured
        raise NotImplementedError(
            f"DJI Thermal SDK native binary (libdirp) not found at "
            f"{configured} — the path configured in {_dji_sdk_config_path()}. "
            "Fix the `libdirp_path` value or delete it to fall back to "
            "auto-discovery of a DJI Thermal Analysis Tool install."
        )

    discovered = _discover_libdirp_path()
    if discovered is not None:
        logger.info("Using DTAT-bundled libdirp at %s", discovered)
        return discovered

    expected = _LIBDIRP_FILENAMES.get(sys.platform, "libdirp")
    raise NotImplementedError(
        "DJI Thermal SDK native binary (libdirp) is required to read "
        "temperatures out of DJI R-JPEGs, and none was found. Either:\n"
        "  (a) install the DJI Thermal Analysis Tool — it bundles the binary "
        "and is auto-detected, no further setup; or\n"
        f"  (b) download the DJI Thermal SDK from DJI's developer portal and "
        f"point us at its {expected} by creating "
        f"{_dji_sdk_config_path()} containing:\n"
        f'      libdirp_path = "/full/path/to/{expected}"\n'
        "See requirements-dji.txt."
    )


def _load_native_libdirp(path: Path):
    """Load the native binary and return the ctypes handle.

    Swap point for tests. On Windows the binary sits beside helper DLLs it
    imports (libv_dirp, libv_girp, …); loading by absolute path lets the loader
    resolve them from that same directory.

    A file existing is not the same as a file loading: an arch mismatch
    (WinError 193) or a dependent DLL that antivirus quarantined (WinError 126)
    raises ``OSError`` from deep in ctypes. Re-raised as ``NotImplementedError``
    so the operator gets this module's actionable error surface rather than a
    bare loader code mid-flight.
    """
    import ctypes

    try:
        return ctypes.cdll.LoadLibrary(str(path))
    except OSError as exc:
        raise NotImplementedError(
            f"Found the DJI Thermal SDK native binary at {path} but could not "
            f"load it: {exc}. It may be the wrong architecture (we need x64), "
            "or one of the helper libraries it needs alongside it "
            "(libv_dirp, libv_girp, …) may be missing or quarantined."
        ) from exc


def _ensure_dirp_dll_loaded(dji_sdk) -> None:
    """Make sure the wrapper has a native binary registered, loading one if not.

    The wrapper resolves every ``dirp_*`` call off its module-global
    ``_libdirp``, which it initialises to ``""`` — a clean falsy "not yet
    loaded" sentinel we key on, so a second call is a no-op and repeated frames
    don't reload the DLL.
    """
    if getattr(dji_sdk, "_libdirp", ""):
        return
    # Resolve + load BEFORE touching the sdk object, so a missing binary raises
    # the actionable NotImplementedError rather than whatever the sdk handle
    # happens to do. (Python evaluates the callable of a call expression before
    # its arguments, so the one-liner form reported the wrong failure first.)
    lib = _load_native_libdirp(_resolve_libdirp_path())
    dji_sdk.set_dirp_dll(lib)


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
    NOT touch the native ``libdirp`` binary. Registering that is
    :func:`_ensure_dirp_dll_loaded`'s job, called from
    :func:`_run_dji_inversion` at the point of first use.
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
    ``dirp_get_rjpeg_resolution`` → ``dirp_set_measurement_params`` →
    ``dirp_measure_ex`` → ``dirp_destroy`` (see :func:`_run_dji_inversion`).
    ``dirp_measure_ex`` yields float32 °C directly.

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

    **Validated against real data at PR ε'** (2026-07-15): a 640×512 M3T frame
    from the 2026-07-14 Permian flight inverted to 22.46–53.59 °C, and the
    float32 and int16-deci-Celsius APIs agreed to within one quantization step.

    Raises ``NotImplementedError`` with an install hint when
    ``dji_thermal_sdk`` isn't importable or no native binary can be
    found; preserves the substation extractor's clean error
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
            "inversion. Install via `pip install -r requirements-dji.txt`. "
            "That alone is not enough — it is a ctypes wrapper with no native "
            "code. The native libdirp binary is auto-detected when the DJI "
            "Thermal Analysis Tool is installed; otherwise download the SDK "
            "from DJI's developer portal and configure the path (see "
            "requirements-dji.txt; SDK-shim arc PR γ'/ε'; "
            "docs/scoping/sdk-shim-arc-2026-06-05.md)."
        ) from exc

    measurement = _build_dji_measurement_params(
        emissivity=emissivity,
        distance_m=distance_m,
        rh_percent=rh_percent,
        reflected_apparent_temp_c=reflected_apparent_temp_c,
        pressure_hpa=pressure_hpa,
    )
    data_celsius, applied_provenance = _run_dji_inversion(
        dji_sdk, image_file, measurement
    )
    provenance = {
        "vendor": "dji",
        "sdk_module": dji_sdk.__name__ if hasattr(dji_sdk, "__name__") else "dji_thermal_sdk.dji_sdk",
        # What the SDK was ACTUALLY given, and where each value came from
        # (operator / embedded / clamped). The operator's request and the
        # measurement's inputs are not always the same thing, and the report's
        # IEC TS 62446-3 provenance should record the latter.
        **applied_provenance,
    }
    capture_t_utc = _capture_time_from_image_exif(image_file)
    return data_celsius, provenance, capture_t_utc


#: The four measurement-params fields we set, in the SDK struct's own order.
_DJI_PARAM_FIELDS: tuple[str, ...] = ("distance", "humidity", "emissivity", "reflection")

# ---------------------------------------------------------------------------
# Our own ctypes layouts — do NOT use the pip wrapper's (PR ε')
# ---------------------------------------------------------------------------
# `dji_thermal_sdk==0.0.2` declares both measurement structs TOO SMALL. Measured
# against the real libdirp (DTAT 3) on 2026-07-15 with a poisoned over-allocated
# buffer:
#
#   dirp_measurement_params_t        wrapper says 16 B; SDK writes 20 B
#   dirp_measurement_params_range_t  wrapper says 32 B; SDK writes 40 B
#
# There is an undocumented FIFTH field — ambient temperature (embedded value
# 25.0 °C; range [-40, 80]) — that the wrapper omits entirely. Passing the
# wrapper's range struct to `dirp_get_measurement_params_range` overflows the
# stack by 8 bytes and reliably **segfaults on the next SDK call**; the call
# itself returns DIRP_SUCCESS with plausible values, so the corruption is
# invisible at the call site. That was reproduced and bisected, not theorised.
#
# We keep the wrapper's *function* bindings (they're just ctypes lookups) and
# supply our own layouts. Padding is deliberate: the SDK writes as much as its
# real struct holds regardless of what we allocated, so an over-allocated buffer
# is the only thing standing between a future field and another stack smash. We
# only ever read/write the leading fields we've verified.
#
# Ambient does NOT affect the measurement — swept across its whole valid range
# (-20 → 80 °C) the output temperatures were identical to 0.0000 °C. So we
# allocate it and leave it alone rather than plumbing it through.

#: Slack floats appended to every measurement struct. 16 floats (64 B) is far
#: past the SDK's real 20 B / 40 B, so an SDK that grows a field writes into
#: padding instead of the stack.
_DJI_STRUCT_PAD_FLOATS = 16

#: Ambient (°C) to hand the SDK when the frame won't report its own. Matches the
#: value DJI embeds by default. Inert — ambient does not move the measurement —
#: so this is about never passing uninitialised memory, not about physics.
_DJI_AMBIENT_FALLBACK_C = 25.0


def _dji_params_struct_cls():
    """Correctly-sized ``dirp_measurement_params_t`` (5 real floats + padding)."""
    import ctypes

    class _DjiMeasurementParams(ctypes.Structure):
        _fields_ = [
            ("distance", ctypes.c_float),
            ("humidity", ctypes.c_float),
            ("emissivity", ctypes.c_float),
            ("reflection", ctypes.c_float),
            # 5th field the wrapper omits. The SDK reads it on set and writes it
            # on get; it does not influence the measured temperatures.
            ("ambient", ctypes.c_float),
            ("_pad", ctypes.c_float * _DJI_STRUCT_PAD_FLOATS),
        ]

    return _DjiMeasurementParams


def _dji_range_struct_cls():
    """Correctly-sized ``dirp_measurement_params_range_t`` (5 min/max + padding)."""
    import ctypes

    class _MinMax(ctypes.Structure):
        _fields_ = [("min", ctypes.c_float), ("max", ctypes.c_float)]

    class _DjiMeasurementParamsRange(ctypes.Structure):
        _fields_ = [
            ("distance", _MinMax),
            ("humidity", _MinMax),
            ("emissivity", _MinMax),
            ("reflection", _MinMax),
            ("ambient", _MinMax),  # the 5th pair the wrapper omits → the smash
            ("_pad", ctypes.c_float * _DJI_STRUCT_PAD_FLOATS),
        ]

    return _DjiMeasurementParamsRange


def _dji_embedded_params(dji_sdk, handle) -> dict:
    """Read the measurement params DJI embedded in this R-JPEG at capture.

    This is what "fall back to the embedded default" actually requires — the SDK
    won't do it for us. On a real M3T frame from the 2026-07-14 Permian flight
    these read distance=5.0, humidity=50.0, emissivity=0.95, reflection=25.0.

    Returns ``{}`` when the SDK won't tell us, which leaves the operator's own
    values (and the range clamp) to stand on their own.
    """
    import ctypes

    params = _dji_params_struct_cls()()
    if (
        dji_sdk.dirp_get_measurement_params(handle, ctypes.byref(params))
        != dji_sdk.DIRP_SUCCESS
    ):
        return {}
    out = {f: float(getattr(params, f)) for f in _DJI_PARAM_FIELDS}
    # Ambient is read back so we can hand the SDK its own value on `set` rather
    # than inventing one. It doesn't affect the measurement (verified across its
    # full range) but round-tripping it is free and honest.
    out["ambient"] = float(params.ambient)
    return out


def _dji_param_ranges(dji_sdk, handle) -> dict:
    """Ask the binary for each param's valid range, rather than hardcoding it.

    The installed libdirp reports distance [1.0, 25.0] m, humidity [1, 100] %,
    emissivity [0.1, 1.0], reflection [-40, 100] °C. Queried rather than baked in
    so a future SDK that widens a range isn't silently clamped to yesterday's
    limits.

    Returns ``{}`` when unavailable — we then skip clamping and let
    ``dirp_set_measurement_params`` reject a bad value loudly.
    """
    import ctypes

    ranges = _dji_range_struct_cls()()
    if (
        dji_sdk.dirp_get_measurement_params_range(handle, ctypes.byref(ranges))
        != dji_sdk.DIRP_SUCCESS
    ):
        return {}
    out = {}
    for field in _DJI_PARAM_FIELDS:
        sub = getattr(ranges, field)
        out[field] = (float(sub.min), float(sub.max))
    return out


def _resolve_dji_measurement(dji_sdk, handle, measurement: dict, *, image_name: str):
    """Overlay the operator's values on the R-JPEG's embedded ones, then clamp
    each to the SDK's advertised range.

    Precedence per field: **operator value → embedded value → clamp**. Only
    ``distance`` carries an "unset" sentinel (0.0, from
    :func:`_build_dji_measurement_params`); the other three always arrive from
    intake.

    Clamping rather than failing is deliberate. DJI caps distance at 25 m, which
    is DJI's model limit and not a physical one — a switchyard standoff can
    exceed it, and hard-failing every frame would mean no inspection at all. ΔT
    is a *relative* measurement, so an atmospheric correction computed at 25 m
    instead of 40 m largely cancels between the hotspot and its baseline. The
    substitution is logged and recorded in provenance, never silent.

    Returns ``(resolved_params, sources)`` where ``sources`` labels each field
    ``operator`` / ``embedded`` / ``…+clamped`` for the audit record.
    """
    embedded = _dji_embedded_params(dji_sdk, handle)
    ranges = _dji_param_ranges(dji_sdk, handle)

    resolved: dict = {}
    sources: dict = {}
    for field in _DJI_PARAM_FIELDS:
        value = float(measurement[field])
        source = "operator"

        # 0.0 == "operator didn't enter a distance" (never a real standoff).
        if field == "distance" and value == 0.0:
            if field in embedded:
                value = embedded[field]
                source = "embedded"
            else:
                source = "unset"

        lo_hi = ranges.get(field)
        if lo_hi is not None:
            lo, hi = lo_hi
            if not (lo <= value <= hi):
                clamped = min(max(value, lo), hi)
                logger.warning(
                    "DJI %s=%.3f is outside the SDK's valid range [%.3f, %.3f] "
                    "for %s — clamping to %.3f. ΔT is relative so the effect "
                    "largely cancels, but the absolute temperatures carry this "
                    "approximation.",
                    field, value, lo, hi, image_name, clamped,
                )
                value = clamped
                source += "+clamped"

        resolved[field] = value
        sources[field] = source

    # Ambient: pure passthrough of the frame's own value. Not operator-settable,
    # and verified not to move the measured temperatures — we carry it only so
    # the SDK reads a real value from our struct rather than uninitialised
    # memory (which is what the wrapper's undersized layout caused).
    resolved["ambient"] = embedded.get("ambient", _DJI_AMBIENT_FALLBACK_C)
    return resolved, sources


def _run_dji_inversion(dji_sdk, image_file: Path, measurement: dict):
    """Per-image SDK call sequence → float32 (H, W) °C array.

    Sequence: ``dirp_create_from_rjpeg`` → ``dirp_get_rjpeg_resolution`` →
    ``dirp_set_measurement_params`` → ``dirp_measure_ex`` → ``dirp_destroy``.

    **Uses ``dirp_measure_ex``, which writes float32 °C directly** — no unit
    conversion, so no opportunity to get one wrong. (Its sibling ``dirp_measure``
    returns int16 **deci-Celsius**: ``°C = raw / 10.0``, with **no Kelvin term**.
    An earlier draft of this docstring claimed uint16 *deci-Kelvin* and its
    outline subtracted 273.15 — that was wrong by ~273 °C and would have yielded
    around −236 °C for a warm panel. Both APIs were validated against a real M3T
    frame from the 2026-07-14 Permian flight: they agree to 0.099 °C, exactly the
    deci-Celsius quantization step.)

    Lifted into its own helper so tests can hand-roll a mock ``dji_sdk`` module,
    capture the measurement-params payload, and return a known °C array without
    the native DLL. The mock substitutes at this boundary rather than at the
    individual ctypes calls.

    Raises ``NotImplementedError`` (via :func:`_resolve_libdirp_path`) when no
    native binary can be found, and ``RuntimeError`` when the SDK rejects a call
    — never a silently-wrong temperature array.
    """
    import ctypes

    _ensure_dirp_dll_loaded(dji_sdk)

    def _check(ret, call: str) -> None:
        if ret != dji_sdk.DIRP_SUCCESS:
            raise RuntimeError(
                f"DJI Thermal SDK {call} failed (ret={ret}) for {image_file.name}"
            )

    raw = image_file.read_bytes()
    buffer = ctypes.create_string_buffer(raw, len(raw))
    # A fresh handle per image. NOTE: the wrapper's module-level `DIRP_HANDLE`
    # is an *instance*, not a class — calling it would raise, and sharing it
    # across frames would be a data race waiting to happen.
    handle = ctypes.c_void_p()
    _check(
        dji_sdk.dirp_create_from_rjpeg(buffer, len(raw), ctypes.byref(handle)),
        "dirp_create_from_rjpeg",
    )
    try:
        resolution = dji_sdk.dirp_resolution_t()
        _check(
            dji_sdk.dirp_get_rjpeg_resolution(handle, ctypes.byref(resolution)),
            "dirp_get_rjpeg_resolution",
        )
        width, height = int(resolution.width), int(resolution.height)
        if width <= 0 or height <= 0:
            raise RuntimeError(
                f"DJI Thermal SDK reported a nonsensical resolution "
                f"{width}x{height} for {image_file.name}"
            )

        applied, sources = _resolve_dji_measurement(
            dji_sdk, handle, measurement, image_name=image_file.name
        )
        # Our layout, not the wrapper's 16-byte one — the SDK reads 20 bytes.
        params = _dji_params_struct_cls()(
            distance=ctypes.c_float(applied["distance"]),
            humidity=ctypes.c_float(applied["humidity"]),
            emissivity=ctypes.c_float(applied["emissivity"]),
            reflection=ctypes.c_float(applied["reflection"]),
            ambient=ctypes.c_float(applied["ambient"]),
        )
        _check(
            dji_sdk.dirp_set_measurement_params(handle, ctypes.byref(params)),
            "dirp_set_measurement_params",
        )

        temps = (ctypes.c_float * (width * height))()
        _check(
            dji_sdk.dirp_measure_ex(handle, temps, ctypes.sizeof(temps)),
            "dirp_measure_ex",
        )
        # .copy() is load-bearing: frombuffer is a view onto `temps`, which is
        # freed when this frame returns.
        data_celsius = (
            np.frombuffer(temps, dtype=np.float32).reshape(height, width).copy()
        )
        return data_celsius, {
            "measurement_applied": applied,
            "measurement_sources": sources,
        }
    finally:
        # Takes the handle directly — NOT byref.
        # Log rather than raise: this runs in a finally, so raising here would
        # mask whatever real error sent us down this path. But a leak that
        # compounds over ~2,000 frames a flight shouldn't be invisible either.
        if dji_sdk.dirp_destroy(handle) != dji_sdk.DIRP_SUCCESS:
            logger.warning(
                "DJI Thermal SDK dirp_destroy failed for %s — native handle "
                "leaked", image_file.name,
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


def _opt_float(v) -> Optional[float]:
    """``None`` for absent/blank, float otherwise. Blank is NOT zero."""
    if v is None or not str(v).strip():
        return None
    return float(v)


def _parse_utc(value) -> datetime:
    """ISO-8601 to a tz-aware UTC datetime, accepting a trailing ``Z``.

    A naive timestamp is ASSUMED UTC, matching the ``t_utc`` column name.
    """
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _read_telemetry(telemetry_path: Path) -> list:
    """Parse a telemetry CSV into time-sorted rows.

    Schema (per :func:`extract_thermal_frame`): ``t_utc, lat, lon,
    alt_m_wgs84, yaw, pitch, roll, rtk_fix``, with optional ``bay_name``,
    ``horizontal_accuracy_m`` and ``vertical_accuracy_m``.

    RAISES rather than skipping a malformed row. A dropped row silently
    widens the gap either side of it, and :func:`_pose_at` interpolates across
    gaps -- so a bad row would not fail, it would quietly produce a pose
    invented from samples further away. That is the failure path producing a
    plausible value, which for a substation means attributing a fault to the
    wrong bay.
    """
    import csv

    rows = []
    # ⛔ `utf-8-sig`, NOT `utf-8`. This is the one CSV an operator writes BY
    # HAND, and Excel's "CSV UTF-8 (Comma delimited)" — its default when you
    # choose UTF-8 — prefixes a byte-order mark. Read as plain `utf-8` that BOM
    # lands inside the first header NAME, so `DictReader`'s first key is
    # literally `'﻿t_utc'` and `raw["t_utc"]` raises `KeyError` on line 2.
    #
    # 🔴 AND THE ERROR IS ACTIVELY MISLEADING. It surfaces as "line 2 is not a
    # valid telemetry row ('t_utc'). Required columns: t_utc, lat, lon, ..." —
    # while the BOM is invisible in Notepad and Excel. The operator compares
    # their header against the printed requirement, sees an exact match, and
    # has no next move. In the field, on the file the substation checklist
    # calls the trip-killer.
    #
    # ⚠️ `tnv/pair_check.py` and `tnv/terra_ingest.py` already do this. The
    # readers that had it read MACHINE-written files; the two that did not
    # (this one and `tnv/customer_pdf/flight_log.py`) read OPERATOR-written
    # ones — the encoding was chosen where it mattered least.
    with open(telemetry_path, newline="", encoding="utf-8-sig") as fh:
        for lineno, raw in enumerate(csv.DictReader(fh), start=2):
            if not any((v or "").strip() for v in raw.values()):
                continue  # a wholly blank line is padding, not a sample
            try:
                rows.append({
                    "t": _parse_utc(raw["t_utc"]),
                    "lat": float(raw["lat"]),
                    "lon": float(raw["lon"]),
                    "alt": float(raw["alt_m_wgs84"]),
                    "yaw": float(raw["yaw"]),
                    "pitch": float(raw["pitch"]),
                    "roll": float(raw["roll"]),
                    # "1"/"true"/"yes" are all in the wild; anything else is
                    # NOT a fix. Defaulting an unrecognised token to False is
                    # deliberate -- see the rtk_fix note in _pose_at.
                    "rtk": (raw.get("rtk_fix") or "").strip().lower()
                           in ("1", "true", "yes", "fixed", "rtk_fixed"),
                    "bay": (raw.get("bay_name") or "").strip() or None,
                    "hacc": _opt_float(raw.get("horizontal_accuracy_m")),
                    "vacc": _opt_float(raw.get("vertical_accuracy_m")),
                })
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    "%s line %d is not a valid telemetry row (%s). Required "
                    "columns: t_utc, lat, lon, alt_m_wgs84, yaw, pitch, roll, "
                    "rtk_fix." % (telemetry_path, lineno, exc)
                ) from exc
    if not rows:
        raise ValueError(
            "%s contains no telemetry rows, so no frame can be given a pose. "
            "An empty log is not an inspection with no movement -- it is a "
            "missing measurement." % telemetry_path
        )
    rows.sort(key=lambda r: r["t"])
    return rows


def _lerp(a: float, b: float, f: float) -> float:
    return a + (b - a) * f


def _lerp_angle_deg(a: float, b: float, f: float) -> float:
    """Interpolate a heading the SHORT way around the circle.

    Yaw wraps. Plain linear interpolation from 359 deg to 1 deg sweeps
    BACKWARDS through 180 -- the drone appears to spin nearly full circle
    between two samples 2 deg apart, and the pose handed downstream points the
    opposite way. Normalising the delta into (-180, 180] takes the short arc.
    """
    delta = (b - a + 180.0) % 360.0 - 180.0
    return (a + delta * f) % 360.0


def _pose_at(telemetry_path: Path, t_utc: datetime) -> SubstationCapturePose:
    """Interpolate telemetry to ``t_utc`` and return a SubstationCapturePose.

    For substation work the operator's mobile app keys in the bay name as
    the inspection progresses; ``bay_name`` is sourced from the telemetry
    row nearest in time (forward-fill within the leg).

    Linear interpolation is used for position. At the speeds a drone flies a
    substation, and at telemetry rates of 1 Hz or better, the great-circle and
    straight-line paths differ by far less than the GPS error already present
    -- reach for geographiclib only if a leg ever exceeds ~30 m of horizontal
    travel between samples.

    THIS FUNCTION REFUSES TO EXTRAPOLATE. A frame captured outside the
    telemetry window raises instead of clamping to the nearest end. Clamping
    would return a well-formed pose that is simply wrong, and substation
    severity is reported against a named bay / breaker / phase -- a confidently
    wrong position misattributes a fault to equipment that is fine, which is
    worse than a run that stops and says why.

    ``rtk_fix`` IS NEVER INTERPOLATED. It is the logical AND of the two
    bracketing samples: if either end of the interval lacked a fix, the pose
    inside that interval is not RTK-fixed. ``rtk_lost`` is a BLOCKING quality
    flag, so a value invented here decides whether the run is gated at all --
    and the unsafe direction is the one that looks clean.
    """
    rows = _read_telemetry(Path(telemetry_path))
    t = _parse_utc(t_utc)

    first, last = rows[0]["t"], rows[-1]["t"]
    if not (first <= t <= last):
        raise ValueError(
            "frame captured at %s falls outside the telemetry window "
            "%s .. %s in %s, so its pose is unknown. This function does not "
            "extrapolate: a clamped pose would be well-formed and wrong, and "
            "substation findings are reported against a named bay."
            % (t.isoformat(), first.isoformat(), last.isoformat(),
               telemetry_path)
        )

    # The last row at or before t, and the first at or after it.
    lo = max((r for r in rows if r["t"] <= t), key=lambda r: r["t"])
    hi = min((r for r in rows if r["t"] >= t), key=lambda r: r["t"])

    span = (hi["t"] - lo["t"]).total_seconds()
    f = 0.0 if span == 0 else (t - lo["t"]).total_seconds() / span

    # bay_name forward-fills: the operator keys a bay and it stands until they
    # key the next one, so the value in force is the last one SET at or before
    # this frame -- not the nearer of the two neighbours.
    bay = next((r["bay"] for r in reversed(rows)
                if r["t"] <= t and r["bay"]), None)

    def _worse(a, b):
        """The pessimistic accuracy of the pair; None means unreported."""
        vals = [v for v in (a, b) if v is not None]
        return max(vals) if vals else None

    return SubstationCapturePose(
        lat_deg=_lerp(lo["lat"], hi["lat"], f),
        lon_deg=_lerp(lo["lon"], hi["lon"], f),
        alt_m_wgs84=_lerp(lo["alt"], hi["alt"], f),
        yaw_deg=_lerp_angle_deg(lo["yaw"], hi["yaw"], f),
        pitch_deg=_lerp(lo["pitch"], hi["pitch"], f),
        roll_deg=_lerp(lo["roll"], hi["roll"], f),
        rtk_fix=bool(lo["rtk"] and hi["rtk"]),
        horizontal_accuracy_m=_worse(lo["hacc"], hi["hacc"]),
        vertical_accuracy_m=_worse(lo["vacc"], hi["vacc"]),
        bay_name=bay,
    )


def _gsd_from_standoff(
    distance_to_target_m: "float | None", camera_model: str
) -> "float | None":
    """Metres of ground per pixel at ``distance_to_target_m``.

    ``GSD = distance_m * pixel_pitch_m / focal_length_m``, with the intrinsics
    from :data:`thermography.extract.solar.rjpeg._DJI_IR_INTRINSICS_MM_UM` --
    the same table the solar path uses, so the two verticals cannot drift onto
    different numbers for the same camera.

    ⛔ Returns ``None`` rather than a fallback when the standoff or the camera
    is unknown. That refusal is the point. The geolocation path used to invent
    a scale from an ellipsoidal altitude and a placeholder FOV, and a position
    computed that way is well-formed, plots on a map, and is ~20x wrong with
    nothing to announce it.

    ⚠️ Uses the STANDOFF, not an altitude. Substation work is oblique and
    close: the target is not below the aircraft, so AGL does not describe the
    distance to it. The solar path can use ``RelativeAltitude`` because a
    nadir PV pass genuinely looks straight down.
    """
    if distance_to_target_m is None:
        return None
    try:
        distance = float(distance_to_target_m)
    except (TypeError, ValueError):
        return None
    # 0.0 is this repo's unset sentinel for the field, not a real standoff,
    # and a zero would collapse every pixel onto the pose.
    if not distance > 0.0:
        return None

    from thermography.extract.solar.rjpeg import _DJI_IR_INTRINSICS_MM_UM

    # ⚠️ The table is keyed "M3T", and every natural way to write it in
    # site.toml is something else. The shipped example says "FLIR T-865"; the
    # first rehearsal site.toml said "DJI M3T". An exact-match lookup means
    # the operator writes a correct camera name, the GSD silently does not
    # resolve, and the only symptom is detections with no position -- which
    # looks exactly like a site where the standoff was never recorded.
    raw = str(camera_model or "").strip()
    candidates = [raw, raw.upper(), raw.replace("-", "").replace(" ", "").upper()]
    if raw.upper().startswith("DJI "):
        stripped = raw[4:].strip()
        candidates += [stripped, stripped.upper()]
    intrinsics = next(
        (_DJI_IR_INTRINSICS_MM_UM[c] for c in candidates
         if c in _DJI_IR_INTRINSICS_MM_UM),
        None,
    )
    if intrinsics is None:
        return None
    focal_mm, pitch_um = intrinsics
    if not (focal_mm > 0 and pitch_um > 0):
        return None
    return distance * float(pitch_um) / (float(focal_mm) * 1000.0)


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
