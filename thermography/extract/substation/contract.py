"""
Electrical substation extraction contract.

This is the *only* module that ``cv-ml`` should import from when consuming
substation extractions. Everything else in ``thermography/extract/substation/``
is implementation detail and may change. Field names, units, and semantics in
this file are stable and changes here are breaking changes.

Why a single contract type across three very different modalities
-----------------------------------------------------------------
Substation inspection runs over three physically distinct modalities:

1. **Thermal radiometric** (DJI M30T / H30T, handheld FLIR T-series / K-series).
   Per-pixel calibrated °C array. The classical "loose connection runs hot"
   inspection. Severity is delta-T against a phase reference at similar load,
   per NETA MTS-2019 Table 100.18.

2. **UV / corona** (Ofil DayCor, CoroCAM). Solar-blind UV (240-280 nm)
   integrated photon-count map per pixel per integration window. Detects
   partial discharge, arcing, and insulator surface contamination invisible
   to thermal at typical inspection ranges.

3. **Visual RGB** (DJI Zenmuse H30T optical / wide / zoom, DJI P1). For
   vegetation encroachment, condition assessment, nameplate reading, and
   the operator-confirmation second-angle look at reflective targets.

The downstream detector should not have to care which one it is reading
beyond branching on ``modality`` for the ``data`` shape and unit semantics.
Everything else — pose, ambient, load context, calibration, NERC CIP
classification, provenance — is identical across all three because they all
need the same context to produce a defensible severity decision against a
NETA / IEEE / ISO 18434-1 standard.

Note on what is NOT here
------------------------
- No severity tier. Severity for substation work is computed downstream in
  ``thermography/classify/substation.py`` (not in this scaffold) per NETA MTS
  Table 100.18, against BOTH a phase-reference (similar component, similar
  load) AND ambient air temperature. The contract carries the inputs the
  classifier needs (load_context, ambient, calibration), not the output.
- No per-component emissivity correction. At extraction time we do not yet
  know which pixels belong to which component class — cv-ml classifies that.
  The extractor records *which* emissivity table was applied as a uniform
  assumption (``calibration["assumed_emissivity_table_id"]``); cv-ml is
  expected to re-derive per-component °C downstream once segmentation is
  available. See README.md "Emissivity two-pass" for the rationale.

Standards basis
---------------
- NETA MTS-2019 §9, Table 100.18 (severity vs phase reference at similar load)
- IEC 62271 series (high-voltage switchgear, used for component taxonomy)
- ISO 18434-1 (Condition monitoring and diagnostics of machines —
  thermography, Part 1: General procedures; in particular the >5 m/s wind
  ceiling for quantitative thermography)
- ASTM E1934-99a (Standard Guide for Examining Electrical and Mechanical
  Equipment with Infrared Thermography; in particular the solar reflection
  check requirement near solar noon)
- IEEE 62.2 (Diagnostic field testing of electric power apparatus)

Compliance overlay
------------------
Imagery of energised substation equipment is frequently subject to NERC CIP
classification (Bulk Electric System Cyber System Information, or Critical
Energy / Electric Infrastructure Information). Every extraction carries
``provenance["nerc_cip_classification"]`` so downstream model cards, exports,
and audit log entries can apply the correct handling rules. Default is
``"unknown"`` which raises a ``nerc_cip_unclassified`` quality flag — caller
should set this explicitly from the mission's data-handling plan.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional

# Lazy heavy imports — see methane/contract.py for rationale. This module
# must stay importable from a thin scheduler worker without numpy / rasterio.
try:  # pragma: no cover - import-time convenience only
    import numpy as np  # noqa: F401
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Modality discriminator
# ---------------------------------------------------------------------------

Modality = Literal["thermal_radiometric", "uv_corona", "visual_rgb"]

# Allowed ``units`` strings, by modality. Keep this exhaustive — cv-ml
# branches on it, so a typo here is silently corrupting downstream models.
#
# - thermal_radiometric: calibrated Celsius, post-Planck-inversion.
# - uv_corona:
#     "photon_count_per_minute" — Ofil DayCor convention, normalised per
#         integration window to permit cross-camera comparison.
#     "discharge_intensity"     — CoroCAM dimensionless intensity (vendor
#         convention; useful when the integration window is unknown).
# - visual_rgb:
#     "uint8"  — straight 8-bit sRGB JPEG bytes after debayer / colour-space.
#     "linear" — radiometrically-linearised float per channel (only when the
#                payload provides DNG / raw and the operator turned this on).
ALLOWED_UNITS: dict[Modality, tuple[str, ...]] = {
    "thermal_radiometric": ("celsius",),
    "uv_corona":           ("photon_count_per_minute", "discharge_intensity"),
    "visual_rgb":          ("uint8", "linear"),
}

# NERC CIP classification literal. Enforced in `__post_init__`.
#
#   "BCSI"   - BES Cyber System Information (NERC CIP-011). Strongest controls.
#   "CEII"   - Critical Energy / Electric Infrastructure Information (FERC).
#   "public" - Operator has confirmed nothing on this capture is sensitive
#              (e.g. perimeter-vegetation visual outside the fence).
#   "unknown" - Caller did not set. Raises `nerc_cip_unclassified` quality
#               flag so the compliance scrub picks it up downstream.
NercCipClassification = Literal["BCSI", "CEII", "public", "unknown"]


# ---------------------------------------------------------------------------
# Frozen sub-records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SubstationCapturePose:
    """
    Platform + (optionally handheld) pose at capture time.

    Lat / lon in WGS84 (EPSG:4326). Altitude is height above the WGS84
    ellipsoid in metres; conversion to AGL is downstream against a site DEM.
    Attitude angles are degrees, right-hand rule, with yaw measured clockwise
    from true north.

    ``rtk_fix`` matters because substation severity reports are tied to a
    specific bay / breaker / phase. A non-RTK fix on a dense substation can
    drift the pose by metres and misattribute a hotspot to the wrong phase
    or even the wrong bay — the ``rtk_lost`` blocking quality flag is raised
    when ``rtk_fix`` is False.

    ``bay_name`` is the human-readable operational identifier the operator
    keyed in (e.g. ``"Bay 4 / 138kV / Breaker 4-3"``). Optional because some
    handheld FLIR captures are walked-in without keying a bay; the
    ``bay_id_missing`` quality flag fires when this is None.

    Attributes
    ----------
    lat_deg, lon_deg : float
        WGS84 geographic coordinates at capture time.
    alt_m_wgs84 : float
        Height above WGS84 ellipsoid, metres.
    yaw_deg, pitch_deg, roll_deg : float
        Platform attitude in degrees (true-north reference for yaw).
    rtk_fix : bool
        True if the receiver reported an RTK-fixed solution at capture.
    horizontal_accuracy_m, vertical_accuracy_m : float | None
        1-sigma reported uncertainties from the receiver.
    bay_name : str | None
        Operator-keyed operational identifier. Free-form but conventionally
        ``"Bay <n> / <kV> / <component>"``. None for non-bay-attributed
        captures (e.g. drone sweep over a control yard).
    """

    lat_deg: float
    lon_deg: float
    alt_m_wgs84: float
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    rtk_fix: bool
    horizontal_accuracy_m: Optional[float] = None
    vertical_accuracy_m: Optional[float] = None
    bay_name: Optional[str] = None
    #: Ground sample distance in metres per pixel at the target, or None
    #: when it could not be resolved.
    #:
    #: 🔴 Without this the geolocation path had to invent a scale, and did:
    #: it multiplied ``alt_m_wgs84`` -- an ELLIPSOIDAL height -- by a
    #: placeholder 60 deg diagonal FOV, as though the first were height above
    #: ground and the second were the camera. At substation elevations that
    #: came out ~20x too large, so every polygon was inflated and every
    #: centroid landed tens of metres away, silently.
    #:
    #: Derived from the RECORDED STANDOFF, not from altitude: substation work
    #: is oblique and close, so the target is not below the aircraft and an
    #: AGL figure does not describe the distance to it.
    gsd_m_per_px: "float | None" = None


@dataclass(frozen=True)
class SubstationAmbient:
    """
    Environmental conditions at capture time.

    These feed both the per-pixel temperature inversion (atmospheric
    transmission needs ambient T + RH + pressure + distance) AND the
    quality-gating logic (wind ceiling per ISO 18434-1, solar irradiance
    threshold per ASTM E1934, cold/hot regime flags).

    Attributes
    ----------
    air_temp_c : float
        Ambient air temperature in degrees Celsius. Required for ΔT-vs-
        ambient severity per NETA Table 100.18 and for atmospheric
        transmission correction.
    rh_percent : float
        Relative humidity, percent. Feeds atmospheric transmission AND
        the corona-detection reliability check (high RH suppresses corona
        signal).
    pressure_hpa : float
        Atmospheric pressure, hPa. Atmospheric transmission term.
    wind_avg_m_per_s : float
        Mean wind speed over the inspection leg, m/s. ISO 18434-1 caps
        thermographic inspections at 5 m/s; above this, convective cooling
        masks ΔT.
    wind_gust_m_per_s : float | None
        Peak gust over the inspection leg, m/s. Used to set the
        ``wind_too_high`` flag conservatively (gusts kill ΔT even when
        sustained mean is borderline).
    solar_irradiance_w_per_m2 : float | None
        Global horizontal irradiance at site, W/m². Per ASTM E1934,
        direct sunlight on glossy hardware inflates apparent temperature;
        when this is high AND solar elevation > 30° the solar-reflection
        check must run on thermal frames. None when the operator did not
        instrument irradiance — treated as "unknown / run check anyway".
    """

    air_temp_c: float
    rh_percent: float
    pressure_hpa: float
    wind_avg_m_per_s: float
    wind_gust_m_per_s: Optional[float] = None
    solar_irradiance_w_per_m2: Optional[float] = None


@dataclass(frozen=True)
class SubstationLoadContext:
    """
    Electrical loading context at the time of inspection.

    Severity per NETA MTS-2019 Table 100.18 is a function of ΔT *at similar
    load*. A 5 °C delta on a bushing at 90% nameplate is structurally
    different from the same delta at 30% nameplate. cv-ml's severity
    classifier reads ``load_percent`` and ``inspection_load_class`` to
    apply the NETA condition-tier adjustment.

    ``bay_id`` is the canonical machine-readable identifier (distinct from
    ``capture_pose.bay_name`` which is human-readable / display-only) that
    keys into the platform's bay registry so severity can be compared
    against the correct phase reference.

    Attributes
    ----------
    voltage_level_kv : float
        Nominal voltage of the bay, kV (e.g. 138.0, 230.0, 500.0). Required.
    bay_id : str
        Canonical bay identifier from the platform's bay registry. Required.
        Empty string raises the ``bay_id_missing`` blocking flag.
    inspection_load_class : Literal["full_load","reduced_load","light_load","unknown"]
        Coarse NETA condition-tier classification of the load at inspection
        time. NETA's severity table treats these tiers differently — a
        deficiency at light load may upgrade severity by one tier on the
        reasonable expectation that the symptom worsens with load.
    load_percent : float | None
        % of nameplate at inspection time. Computed from SCADA when
        available. None when the client did not provide SCADA access;
        ``load_unknown`` flag fires.
    phase_a_current_a, phase_b_current_a, phase_c_current_a : float | None
        Per-phase current in amps. Lets the severity classifier compare a
        suspect phase against its mates at the bay (the cleanest NETA
        reference frame — same component, same physical load).
    """

    voltage_level_kv: float
    bay_id: str
    inspection_load_class: Literal[
        "full_load", "reduced_load", "light_load", "unknown"
    ]
    load_percent: Optional[float] = None
    phase_a_current_a: Optional[float] = None
    phase_b_current_a: Optional[float] = None
    phase_c_current_a: Optional[float] = None


# ---------------------------------------------------------------------------
# Canonical extraction record
# ---------------------------------------------------------------------------


@dataclass
class SubstationExtraction:
    """
    The canonical substation extraction record consumed by ``cv-ml``.

    One ``SubstationExtraction`` corresponds to one logical capture unit:

      - ``"thermal_radiometric"`` -> one thermal frame (full °C array) or
        one ortho tile (1024x1024 with 64-px overlap).
      - ``"uv_corona"``           -> one integration window (a photon-count
        map accumulated over the configured integration interval).
      - ``"visual_rgb"``          -> one optical / zoom frame.

    cv-ml MUST branch on ``modality`` to interpret ``data``:

    +-----------------------+--------------------------------+----------------------------+
    | modality              | type(data) / shape             | units                      |
    +-----------------------+--------------------------------+----------------------------+
    | "thermal_radiometric" | np.ndarray (H, W) float32 °C   | "celsius"                  |
    +-----------------------+--------------------------------+----------------------------+
    | "uv_corona"           | np.ndarray (H, W) float32      | "photon_count_per_minute"  |
    |                       | photon counts (window-norm.)   | or "discharge_intensity"   |
    +-----------------------+--------------------------------+----------------------------+
    | "visual_rgb"          | np.ndarray (H, W, 3)           | "uint8" or "linear"        |
    |                       | uint8 sRGB or float32 linear   |                            |
    +-----------------------+--------------------------------+----------------------------+

    Attributes
    ----------
    modality : Modality
        ``"thermal_radiometric" | "uv_corona" | "visual_rgb"``. cv-ml
        branches on this.
    data : np.ndarray
        Per-modality payload, see table above.
    units : str
        One of ``ALLOWED_UNITS[modality]``. Validated in ``__post_init__``.
    capture_timestamp_utc : datetime
        UTC instant of the underlying capture. For UV corona this is the
        *centre* of the integration window.
    capture_pose : SubstationCapturePose
        Platform / handheld pose at capture time. Always required.
    ambient : SubstationAmbient
        Environmental record. Always required.
    load_context : SubstationLoadContext
        Electrical loading context. Always required — severity is uninter-
        pretable without it (working-agreement and standards basis).
    calibration : dict
        Modality-specific. Common required keys:
          ``sensor_calibration_id`` : str
          ``calibration_date_utc``  : datetime
          ``camera_model``          : str

        Thermal also requires:
          ``nuc_last_done_utc``               : datetime
          ``assumed_emissivity_table_id``     : str
              Pointer to the emissivity table the operator used as the
              uniform per-pixel ε at extraction time. cv-ml is expected
              to re-derive per-component °C downstream once it has
              classified the component. See README.md.

        UV corona also requires:
          ``solar_blind_window_nm`` : tuple[float, float]
              The UV camera's spectral filter range (typically
              ``(240.0, 280.0)`` for solar-blind sensors).
          ``gain_setting``          : float | str

        Visual RGB also requires:
          ``focal_length_mm`` : float
          ``zoom_level``      : float | None
    quality_flags : list[str]
        Subset of ``substation.quality.QUALITY_FLAGS`` raised for this
        extraction. Empty list means clean. Use
        :meth:`has_blocking_quality_issue` to test against ``BLOCKING_FLAGS``.
    provenance : dict
        Required keys:
          ``raw_paths``                : list[str]   absolute paths to source
          ``raw_sha256``               : dict[str, str]  path -> sha256 hex
          ``extractor_version``        : str
          ``extractor_params``         : dict
          ``model_version``            : str | None  reserved for cv-ml
          ``tenant_id``                : str         working agreement #2
          ``site_id``                  : str
          ``mission_id``               : str
          ``nerc_cip_classification``  : NercCipClassification  ("BCSI",
              "CEII", "public", or "unknown"). Defaults to "unknown" if
              caller omits — and the ``nerc_cip_unclassified`` flag fires.

        Validated in ``__post_init__``.
    """

    modality: Modality
    data: Any  # np.ndarray; per-modality shape — see class docstring
    units: str
    capture_timestamp_utc: datetime
    capture_pose: SubstationCapturePose
    ambient: SubstationAmbient
    load_context: SubstationLoadContext
    calibration: dict
    quality_flags: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)

    # ---- Validation -------------------------------------------------------

    def __post_init__(self) -> None:
        """Lightweight invariants; raise on contract violation.

        Mirrors the M5 fix from the solar contract: snapshot ``provenance``
        first so the ``setdefault`` for ``model_version`` / ``nerc_cip_*``
        cannot mutate the caller's dict.
        """
        # M5 fix: snapshot provenance so the setdefaults below do not mutate
        # the caller's dict. Callers that reuse the same literal across many
        # extractions or assert key count get bitten otherwise.
        self.provenance = dict(self.provenance)

        if self.modality not in ALLOWED_UNITS:
            raise ValueError(
                f"modality must be one of {list(ALLOWED_UNITS)}, "
                f"got {self.modality!r}"
            )
        if self.units not in ALLOWED_UNITS[self.modality]:
            raise ValueError(
                f"units={self.units!r} not allowed for modality="
                f"{self.modality!r}. Expected one of "
                f"{ALLOWED_UNITS[self.modality]}."
            )

        # Calibration required keys (common across modalities).
        for key in ("sensor_calibration_id", "calibration_date_utc", "camera_model"):
            if key not in self.calibration:
                raise ValueError(
                    f"calibration is missing required key {key!r}"
                )

        # Modality-specific calibration keys.
        if self.modality == "thermal_radiometric":
            for key in ("nuc_last_done_utc", "assumed_emissivity_table_id"):
                if key not in self.calibration:
                    raise ValueError(
                        f"thermal_radiometric calibration is missing required "
                        f"key {key!r}"
                    )
        elif self.modality == "uv_corona":
            for key in ("solar_blind_window_nm", "gain_setting"):
                if key not in self.calibration:
                    raise ValueError(
                        f"uv_corona calibration is missing required key {key!r}"
                    )
        elif self.modality == "visual_rgb":
            for key in ("focal_length_mm", "zoom_level"):
                if key not in self.calibration:
                    raise ValueError(
                        f"visual_rgb calibration is missing required key {key!r}"
                    )

        # Provenance required keys (working agreements #2, #4, #6 plus the
        # NERC CIP overlay).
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

        # NERC CIP classification — default to "unknown" if caller omitted.
        # Quality flag `nerc_cip_unclassified` is the downstream signal for
        # the compliance scrub; we do NOT raise here, just record + flag.
        cip = self.provenance.setdefault("nerc_cip_classification", "unknown")
        allowed_cip: tuple[str, ...] = ("BCSI", "CEII", "public", "unknown")
        if cip not in allowed_cip:
            raise ValueError(
                f"provenance['nerc_cip_classification'] must be one of "
                f"{allowed_cip}, got {cip!r}"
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
    "NercCipClassification",
    "ALLOWED_UNITS",
    "SubstationCapturePose",
    "SubstationAmbient",
    "SubstationLoadContext",
    "SubstationExtraction",
]
