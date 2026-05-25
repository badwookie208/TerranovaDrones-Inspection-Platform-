"""
Agriculture extraction contract.

This is the *only* module that ``cv-ml`` should import from when consuming
agriculture extractions. Everything else in ``thermography/extract/agriculture/``
is implementation detail and may change. Field names, units, and semantics in
this file are stable; changes here are breaking changes for cv-ml.

Why a single contract type across three modalities
---------------------------------------------------
Agriculture inspection runs over three physically distinct modalities:

1. **Multispectral** (MicaSense RedEdge-MX / RedEdge-P, MicaSense Altum,
   DJI Mavic 3 Multispectral, Sentera 6X). Per-band reflectance arrays (5-7
   bands), optionally with a thermal band on Altum. The classic crop-vigor
   inspection — feeds NDVI / NDRE / GNDVI / SAVI / MCARI computation.

2. **Hyperspectral** (Headwall Nano-Hyperspec, BaySpec OCI series). A
   narrowband VIS-NIR reflectance cube ``(H, W, B)`` with a per-band
   wavelength array. Used for crop disease pre-symptomatic detection,
   nitrogen status, weed-species discrimination — anywhere the broadband
   multispectral bands lose the spectral fingerprint.

3. **RGB** (DJI P1, Zenmuse, Sony A7-class on heavy-lift). High-resolution
   true-colour ortho for plant counting, weed mapping, stand establishment.
   No spectral indices — the resolution-per-acre is what matters.

The downstream detector should not have to care which one beyond branching
on ``modality`` for the ``data`` shape and unit semantics. Everything else
— pose, ambient, field context, calibration, farmer-data classification,
provenance — is identical across all three because they all need the same
context to produce a defensible agronomic interpretation.

Note on what is NOT here
------------------------
- No severity tier / agronomic threshold. Agriculture has no IEC / NETA
  equivalent — agronomic interpretation (e.g. "this NDVI block triggers a
  scout-and-tissue-test recommendation") happens downstream against
  crop / growth-stage / region-specific thresholds maintained by the
  agronomy team. The contract carries the inputs the interpreter needs
  (field_context, ambient, calibration), not the output.
- No per-canopy reflectance correction beyond the panel-reference step.
  At extraction time we do not yet know which pixels are canopy vs. soil
  vs. residue — cv-ml does that segmentation; the extractor records the
  panel-reflectance assumption uniformly.

Standards basis
---------------
- BBCH growth-stage scale (international agronomic convention, 00-99).
- USDA NASS practice references (plant count, yield estimation).
- OEM agronomy interop guidance (Climate FieldView, John Deere Operations
  Center) — out of scope at extraction level, applied at export time.
- ASTM E2974 (general radiometric calibration practice for multispectral
  remote sensing, panel-reference convention).

Compliance overlay
------------------
Imagery of cultivated fields is farmer's confidential business information.
Every extraction carries ``provenance["data_classification"]`` so downstream
model cards, exports, and audit log entries can apply the correct handling
rules — analogous to NERC CIP on substation imagery. Default is
``"farmer_confidential"`` (the safe choice) which raises a non-blocking
``data_classification_default`` quality flag so the compliance scrub can
prompt the operator to confirm or downgrade.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, Optional

# Lazy heavy imports — same rationale as methane / substation contracts.
try:  # pragma: no cover - import-time convenience only
    import numpy as np  # noqa: F401
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Modality discriminator
# ---------------------------------------------------------------------------

Modality = Literal["multispectral", "hyperspectral", "rgb"]

# Crop type taxonomy. Keep narrow — every entry needs an agronomic
# interpretation table downstream. ``"other"`` is a catch-all that disables
# crop-specific thresholding downstream and triggers a quality flag warning.
CropType = Literal[
    "corn",
    "soybean",
    "wheat",
    "cotton",
    "rice",
    "alfalfa",
    "other",
]

# Irrigation type taxonomy. Drives both expected uniformity patterns
# (center-pivot rings, drip-line stripes) and water-stress baselines.
IrrigationType = Literal[
    "dryland",
    "center_pivot",
    "drip",
    "flood",
    "other",
]

# Farmer-data classification literal. Enforced in ``__post_init__`` via
# ``setdefault`` so omission silently defaults to the safest tier.
#
#   "farmer_confidential"   - Default. Per-farm yield / vigor maps; strongest
#                             controls; never aggregate across tenants.
#   "aggregated_anonymized" - Farm identifiers stripped, area aggregated,
#                             suitable for benchmark dashboards within the
#                             same crop / region cohort.
#   "public"                - Operator has explicitly confirmed (e.g. a
#                             university research plot with consent) that
#                             the imagery is publishable.
DataClassification = Literal[
    "farmer_confidential",
    "aggregated_anonymized",
    "public",
]

# Allowed ``units`` strings, by modality. cv-ml branches on these — a typo
# is silently corrupting downstream models. ``"unitless"`` is the generic
# string for vegetation indices; per-index range is documented on the VI
# helper docstrings (NDVI/NDRE/GNDVI ∈ [-1, +1], SAVI ∈ ~[-1.5, +1.5]).
#
# Per-key validation is the responsibility of the extractor (see
# ``validate_units_against_data``); the contract holds the allow-list.
ALLOWED_UNITS: dict[Modality, tuple[str, ...]] = {
    "multispectral": (
        "reflectance",                 # 0..1, panel-referenced
        "radiance_w_per_m2_sr_nm",     # at-sensor spectral radiance
        "celsius",                     # Altum thermal band only
        "unitless",                    # vegetation indices
    ),
    "hyperspectral": (
        "reflectance",
        "radiance",
        "nm",                          # wavelength axis
    ),
    "rgb": (
        "uint8",
        "linear",
    ),
}


# Known canonical band-name vocabulary for the multispectral modality.
# Different cameras have different subsets — see README.md "Band-name
# vocabulary" for the per-camera mapping. cv-ml should treat any band name
# not in this set as a vendor-specific extra and ignore it for VI math.
MULTISPECTRAL_CANONICAL_BANDS: tuple[str, ...] = (
    "blue",
    "green",
    "red",
    "red_edge",
    "nir",
    "panchromatic",     # RedEdge-P only
    "thermal",          # Altum only (Celsius, not reflectance)
)

# Vegetation indices the extractor knows how to compute. The hyperspectral
# extractor may also compute these from synthesised broadband channels but
# the canonical home is on multispectral output.
KNOWN_VEGETATION_INDICES: tuple[str, ...] = (
    "ndvi",
    "ndre",
    "gndvi",
    "savi",
    "mcari",
)


# ---------------------------------------------------------------------------
# Frozen sub-records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AgCapturePose:
    """
    Platform pose at capture time.

    Lat / lon in WGS84 (EPSG:4326). Altitude is height above the WGS84
    ellipsoid in metres; conversion to AGL is downstream against a site DEM.
    Attitude angles are degrees, right-hand rule, with yaw measured
    clockwise from true north.

    ``rtk_fix`` matters because variable-rate prescription maps generated
    from these extractions reference rows / passes that are sub-metre wide.
    Non-RTK drift corrupts row attribution; ``rtk_lost`` blocks downstream.

    ``field_name`` is the operator-keyed human-readable field identifier
    (e.g. ``"North 40 - Block C"``). Optional — many missions cover one
    field and the field is set at mission level.

    Attributes
    ----------
    lat, lon : float
        WGS84 geographic coordinates at capture time, degrees.
    alt_m_wgs84 : float
        Height above WGS84 ellipsoid, metres.
    yaw, pitch, roll : float
        Platform attitude in degrees (true-north reference for yaw).
    rtk_fix : bool
        True if the receiver reported an RTK-fixed solution at capture.
    horizontal_accuracy_m, vertical_accuracy_m : float | None
        1-sigma reported uncertainties from the receiver.
    field_name : str | None
        Operator-keyed display identifier.
    """

    lat: float
    lon: float
    alt_m_wgs84: float
    yaw: float
    pitch: float
    roll: float
    rtk_fix: bool
    horizontal_accuracy_m: Optional[float] = None
    vertical_accuracy_m: Optional[float] = None
    field_name: Optional[str] = None


@dataclass(frozen=True)
class AgAmbient:
    """
    Environmental conditions at capture time.

    These feed both reflectance calibration (DLS irradiance + solar
    elevation drive the panel-reference quality gate) and the quality-
    gating logic (wind ceiling, RH-dew check, solar-elevation BRDF gate).

    ``solar_elevation_deg`` is the most consequential single value for
    multispectral / hyperspectral ag: outside ±2 hours of solar noon (i.e.
    elevation < ~50° at mid-latitude in summer) the BRDF tilts the
    reflectance calibration and per-pixel reflectance drifts up to ~10%
    across the swath. The hard floor below which the panel-reference is
    not defensible is ``SOLAR_ELEVATION_MIN_DEG = 30°``.

    Attributes
    ----------
    air_temp_c : float
        Ambient air temperature, °C.
    rh_percent : float
        Relative humidity, percent. > 80 % flags dew-on-leaves.
    pressure_hpa : float
        Atmospheric pressure, hPa. Used by atmospheric path corrections.
    wind_avg_m_per_s : float
        Mean wind speed over the inspection leg, m/s. > 5 m/s rolls leaves
        and exposes the duller underside, distorting canopy reflectance.
    wind_gust_m_per_s : float | None
        Peak gust over the inspection leg, m/s.
    solar_irradiance_w_per_m2 : float | None
        Global horizontal irradiance, W/m². Cross-check against the DLS
        (Downwelling Light Sensor) per-band readings.
    solar_elevation_deg : float | None
        Solar elevation angle (degrees above horizon) at capture time.
        Drives the BRDF / panel-reference quality gate.
    """

    air_temp_c: float
    rh_percent: float
    pressure_hpa: float
    wind_avg_m_per_s: float
    wind_gust_m_per_s: Optional[float] = None
    solar_irradiance_w_per_m2: Optional[float] = None
    solar_elevation_deg: Optional[float] = None


@dataclass(frozen=True)
class AgFieldContext:
    """
    Agronomic context for the field under inspection.

    The agronomic interpretation downstream is crop- AND growth-stage
    specific. NDVI = 0.45 means "stressed corn at V8" but "approaching
    senescence in winter wheat" — the BBCH stage is the difference.

    ``growth_stage_bbch`` is the international BBCH (Biologische
    Bundesanstalt, Bundessortenamt, CHemische Industrie) scale, 00-99.
    Examples for corn:
        00 - dry seed
        09 - emergence
        16 - 6 leaves unfolded ("V6")
        61 - beginning of flowering ("R1" / silking)
        87 - dough stage
        99 - harvested product

    ``growth_stage_label`` is the free-form crop-specific stage name
    (e.g. ``"V6"``, ``"R1"``, ``"Feekes 10.5"``) — kept as an alternative
    because field agronomists often record in their crop's native scale
    rather than BBCH. Downstream interpreters consult BBCH first and
    fall back to the label.

    Attributes
    ----------
    crop_type : CropType
        Crop on the field. ``"other"`` disables crop-specific thresholding.
    growth_stage_bbch : int | None
        BBCH scale 00-99. None raises ``growth_stage_unknown``.
    growth_stage_label : str | None
        Free-form alternative stage label (e.g. ``"V6"``).
    planting_date_utc : date | None
        Planting date — feeds growing-degree-day calculations downstream.
    field_acres : float | None
        Field area in acres (or hectares × 2.471 if your operations team
        records metric). Used for yield-estimate scaling.
    irrigation_type : IrrigationType | None
        Drives expected uniformity patterns and water-stress baselines.
    """

    crop_type: CropType
    growth_stage_bbch: Optional[int] = None
    growth_stage_label: Optional[str] = None
    planting_date_utc: Optional[date] = None
    field_acres: Optional[float] = None
    irrigation_type: Optional[IrrigationType] = None


# ---------------------------------------------------------------------------
# Canonical extraction record
# ---------------------------------------------------------------------------


@dataclass
class AgricultureExtraction:
    """
    The canonical agriculture extraction record consumed by ``cv-ml``.

    One ``AgricultureExtraction`` corresponds to one logical capture unit:

      - ``"multispectral"`` -> one ortho tile (1024x1024 with 64-px overlap)
        OR one per-frame band-aligned multispectral frame.
      - ``"hyperspectral"`` -> one cube tile (spatial 1024x1024 with full
        spectral depth retained).
      - ``"rgb"``           -> one RGB ortho tile (1024x1024 with 64-px
        overlap).

    cv-ml MUST branch on ``modality`` to interpret ``data``:

    +------------------+-----------------------------------------------+
    | modality         | data shape contract                           |
    +------------------+-----------------------------------------------+
    | "multispectral"  | dict[str, np.ndarray]                         |
    |                  |   keys: subset of MULTISPECTRAL_CANONICAL_BANDS|
    |                  |          + optionally KNOWN_VEGETATION_INDICES |
    |                  |   each value: (H, W) float32 reflectance      |
    |                  |   thermal band (Altum only): (H, W) float32 °C |
    +------------------+-----------------------------------------------+
    | "hyperspectral"  | dict[str, np.ndarray]                         |
    |                  |   "cube":        (H, W, B) float32 reflectance|
    |                  |   "wavelengths_nm": (B,) float32 wavelengths  |
    +------------------+-----------------------------------------------+
    | "rgb"            | dict[str, np.ndarray]                         |
    |                  |   "red"/"green"/"blue": (H, W) uint8 or       |
    |                  |   float32 (linear)                            |
    +------------------+-----------------------------------------------+

    Attributes
    ----------
    modality : Modality
        ``"multispectral" | "hyperspectral" | "rgb"``.
    data : dict[str, np.ndarray]
        Per-modality payload — see table above.
    units : dict[str, str]
        Per-key unit string. Validated against ``ALLOWED_UNITS[modality]``.
        Required keys mirror ``data``'s keys exactly — a missing or extra
        ``units`` key relative to ``data`` raises in ``__post_init__``.
    capture_timestamp_utc : datetime
        UTC instant of the underlying capture. For an ortho tile this is
        the median capture time of the constituent frames written by the
        photogrammetry pipeline.
    capture_pose : AgCapturePose
        Platform pose at capture time. Always required (may be the tile
        centre best-effort pose for ortho tiles).
    crs : str | None
        EPSG / WKT string for ortho-tile extractions. None for per-frame.
    geotransform : tuple[float, ...] | None
        Affine geotransform for ortho-tile extractions (rasterio order:
        a, b, c, d, e, f). None for per-frame.
    tile_bounds : tuple[float, float, float, float] | None
        (min_x, min_y, max_x, max_y) in CRS units. None for per-frame.
    gsd_m_per_px : float
        Ground sample distance, metres per pixel. Always required.
    ambient : AgAmbient
        Environmental record. Always required.
    field_context : AgFieldContext
        Agronomic context. Always required.
    calibration : dict
        Modality-specific. Common required keys:
          ``sensor_calibration_id`` : str
          ``calibration_date_utc``  : datetime
          ``camera_model``          : str

        Multispectral also requires:
          ``panel_reflectance_image_path``     : str | None
              Path to the calibration reflectance panel capture (sky / panel
              shot taken before / after the survey).
          ``panel_reflectance_values``         : dict[band_name, float] | None
              Manufacturer / certificate reflectance value per band of the
              panel used (e.g. MicaSense CRP2 ships with a per-band cert).
          ``panel_capture_timestamp_utc``      : datetime | None
              When the panel capture was taken; > PANEL_REFLECTANCE_STALE_SECONDS
              from survey midpoint raises ``panel_reflectance_stale``.
          ``dls_irradiance_w_per_m2_per_band`` : dict | None
              Downwelling Light Sensor per-band irradiance log (MicaSense
              DLS / DLS-2). Used both for irradiance-stability gating and
              for an alternative reflectance retrieval path when the panel
              capture is missing or stale.

        Hyperspectral also requires:
          ``wavelength_cal_id``     : str
          ``wavelength_rmse_nm``    : float
              Last wavelength-calibration residual. Used by the
              ``wavelength_cal_stale`` gate (threshold lives in quality.py).
          ``panel_reflectance_cube_path`` : str | None
              Path to a calibration panel cube capture.

        RGB also requires:
          ``focal_length_mm`` : float
    quality_flags : list[str]
        Subset of ``agriculture.quality.QUALITY_FLAGS`` raised for this
        extraction. Empty list means clean. See
        :meth:`has_blocking_quality_issue`.
    provenance : dict
        Required keys:
          ``raw_paths``            : list[str]   absolute paths to source
          ``raw_sha256``           : dict[str, str]  path -> sha256 hex
          ``extractor_version``    : str
          ``extractor_params``     : dict
          ``model_version``        : str | None  reserved for cv-ml
          ``tenant_id``            : str         working agreement #2
          ``site_id``              : str
          ``mission_id``           : str
          ``data_classification``  : DataClassification ("farmer_confidential",
              "aggregated_anonymized", or "public"). Defaults to
              "farmer_confidential" via ``setdefault`` if caller omits — and
              the non-blocking ``data_classification_default`` flag fires.

        Validated in ``__post_init__``.
    """

    modality: Modality
    data: dict
    units: dict
    capture_timestamp_utc: datetime
    capture_pose: AgCapturePose
    gsd_m_per_px: float
    ambient: AgAmbient
    field_context: AgFieldContext
    calibration: dict
    crs: Optional[str] = None
    geotransform: Optional[tuple] = None
    tile_bounds: Optional[tuple] = None
    quality_flags: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)

    # ---- Validation -------------------------------------------------------

    def __post_init__(self) -> None:
        """Lightweight invariants; raise on contract violation.

        Mirrors the M5 fix from solar + substation: snapshot ``provenance``
        and ``calibration`` first so the ``setdefault`` calls below cannot
        mutate the caller's dicts.
        """
        # M5 fix: snapshot mutable inputs.
        self.provenance = dict(self.provenance)
        self.calibration = dict(self.calibration)
        self.data = dict(self.data)
        self.units = dict(self.units)

        if self.modality not in ALLOWED_UNITS:
            raise ValueError(
                f"modality must be one of {list(ALLOWED_UNITS)}, "
                f"got {self.modality!r}"
            )

        # `data` must be a non-empty dict and `units` keys must mirror `data`.
        if not isinstance(self.data, dict) or not self.data:
            raise ValueError(
                f"data must be a non-empty dict for modality={self.modality!r}"
            )
        data_keys = set(self.data.keys())
        units_keys = set(self.units.keys())
        if data_keys != units_keys:
            missing = data_keys - units_keys
            extra = units_keys - data_keys
            raise ValueError(
                f"units keys must mirror data keys exactly. "
                f"missing_in_units={sorted(missing)}, extra_in_units={sorted(extra)}"
            )

        # Validate each unit string against the allow-list.
        allowed = ALLOWED_UNITS[self.modality]
        for k, u in self.units.items():
            if u not in allowed:
                raise ValueError(
                    f"units[{k!r}]={u!r} not allowed for modality="
                    f"{self.modality!r}. Expected one of {allowed}."
                )

        # gsd is always required, must be positive finite.
        if not isinstance(self.gsd_m_per_px, (int, float)) or self.gsd_m_per_px <= 0:
            raise ValueError(
                f"gsd_m_per_px must be a positive number, got {self.gsd_m_per_px!r}"
            )

        # Calibration required keys (common across modalities).
        for key in ("sensor_calibration_id", "calibration_date_utc", "camera_model"):
            if key not in self.calibration:
                raise ValueError(
                    f"calibration is missing required key {key!r}"
                )

        # Modality-specific calibration keys.
        if self.modality == "multispectral":
            for key in (
                "panel_reflectance_image_path",
                "panel_reflectance_values",
                "panel_capture_timestamp_utc",
                "dls_irradiance_w_per_m2_per_band",
            ):
                if key not in self.calibration:
                    raise ValueError(
                        f"multispectral calibration is missing required key {key!r}"
                    )
        elif self.modality == "hyperspectral":
            for key in (
                "wavelength_cal_id",
                "wavelength_rmse_nm",
                "panel_reflectance_cube_path",
            ):
                if key not in self.calibration:
                    raise ValueError(
                        f"hyperspectral calibration is missing required key {key!r}"
                    )
        elif self.modality == "rgb":
            if "focal_length_mm" not in self.calibration:
                raise ValueError(
                    "rgb calibration is missing required key 'focal_length_mm'"
                )

        # Provenance required keys (working agreements #2, #4, #6 plus the
        # farmer-data classification overlay).
        for key in (
            "raw_paths",
            "raw_sha256",
            "extractor_version",
            "extractor_params",
            "tenant_id",
            "site_id",
            "mission_id",
        ):
            if key not in self.provenance:
                raise ValueError(
                    f"provenance is missing required key {key!r}"
                )

        # Tenant isolation: non-empty IDs required.
        for key in ("tenant_id", "site_id", "mission_id"):
            val = self.provenance.get(key)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"provenance[{key!r}] must be a non-empty string "
                    "(tenant isolation working agreement)"
                )

        # model_version reserved for cv-ml — must be present (even if None).
        self.provenance.setdefault("model_version", None)

        # data_classification: safest default is "farmer_confidential" — the
        # extractor will additionally raise the non-blocking
        # ``data_classification_default`` flag when this default applied so
        # the compliance scrub can prompt the operator to confirm.
        self.provenance.setdefault("data_classification", "farmer_confidential")
        allowed_dc: tuple[str, ...] = (
            "farmer_confidential",
            "aggregated_anonymized",
            "public",
        )
        if self.provenance["data_classification"] not in allowed_dc:
            raise ValueError(
                f"provenance['data_classification'] must be one of "
                f"{allowed_dc}, got {self.provenance['data_classification']!r}"
            )

    # ---- Convenience -----------------------------------------------------

    def has_blocking_quality_issue(self) -> bool:
        """Return True if any flag on this extraction is in BLOCKING_FLAGS.

        cv-ml should skip detection on extractions where this returns True,
        but should still surface them in the review UI so the operator can
        see *why* a frame was not analysed.
        """
        from .quality import BLOCKING_FLAGS

        return any(f in BLOCKING_FLAGS for f in self.quality_flags)


__all__ = [
    "Modality",
    "CropType",
    "IrrigationType",
    "DataClassification",
    "ALLOWED_UNITS",
    "MULTISPECTRAL_CANONICAL_BANDS",
    "KNOWN_VEGETATION_INDICES",
    "AgCapturePose",
    "AgAmbient",
    "AgFieldContext",
    "AgricultureExtraction",
]
