from __future__ import annotations

"""
SolarDetection record — downstream-locked schema for solar PV thermal defects.

Two records, one detection
--------------------------
The solar pipeline persists detections in **two** shapes:

  1. ``SolarDetection`` (this module)  — rich, audit-friendly. Carries
     ``tenant_id``, ``mission_id``, ``site_id``, ``model_version``, full
     ``extraction_provenance``, and the originating ``head_key``. Backend
     persists this for audit + working-agreement #4 (model version + CRS
     recorded with every derived artifact).

  2. ``tnv.classify.RawAnomaly`` (legacy) — the lean shape that the existing
     ``tnv/analyze.py`` -> ``tnv/classify.py`` -> ``tnv/production_loss.py``
     -> ``tnv/punchlist.py`` pipeline reads from
     ``<site_dir>/analysis/raw_anomalies.json``. Its schema predates this
     scaffold and is **locked**: changing it would break the IEC TS 62446-3
     severity classifier and the punch-list exporter.

The projection :meth:`SolarDetection.to_raw_anomaly` produces the latter from
the former with no information loss for the downstream pipeline's purposes.

Architectural exception
-----------------------
This module contains the **sole** sanctioned import from ``tnv/`` anywhere
under ``ml/``. The general rule is that ``ml.inference`` is an upstream
producer for ``tnv``; importing the other direction would create a cycle. The
exception exists because:

  - The ``RawAnomaly`` shape is the integration contract with the existing
    PV pipeline, which predates this scaffold.
  - Re-declaring ``RawAnomaly`` here would risk drift (two definitions, two
    sources of truth, eventual mismatch).

Treat this as a one-off; do **not** add further ``tnv`` imports under
``ml/`` without an ADR. RGB defect detection, when it lands, will project
through the same ``to_raw_anomaly`` discipline rather than introducing a
parallel pathway.
"""

import copy
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Union
from uuid import UUID, uuid4

from shapely.geometry import Point, Polygon, mapping

# ---------------------------------------------------------------------------- #
# SOLE sanctioned import of tnv/ from anywhere under ml/.                       #
# ---------------------------------------------------------------------------- #
from tnv.classify import RawAnomaly


PatternHint = Literal[
    "single_cell",
    "sub_string",
    "full_string",
    "full_module",
    "hotspot_cluster",
    "linear",
    "random",
    "unknown",
]

# Mirrors the PatternHint Literal at runtime for validation.
_VALID_PATTERN_HINTS: frozenset[str] = frozenset(
    {
        "single_cell",
        "sub_string",
        "full_string",
        "full_module",
        "hotspot_cluster",
        "linear",
        "random",
        "unknown",
    }
)


HeadKey = Literal["hotspot", "pattern", "soiling"]
_VALID_HEAD_KEYS: frozenset[str] = frozenset({"hotspot", "pattern", "soiling"})


# --------------------------------------------------------------------------- #
# Pattern-hint vocabulary translation                                          #
# --------------------------------------------------------------------------- #
#
# Why this exists
# ---------------
# ``SolarDetection.pattern_hint`` is the *learned* cv-ml vocabulary emitted by
# the hotspot / pattern / soiling heads. ``tnv/classify.py::PATTERN_TO_CLASS``
# is the *IEC-aligned* vocabulary keyed by ``tnv/classify.py::_classify_one``.
# The two vocabularies were designed independently and intersect only on
# ``single_cell``. Without translation, every other learned hint is silently
# dropped by the IEC classifier's ``PATTERN_TO_CLASS.get(hint)`` lookup,
# defeating the integration boundary that ``to_raw_anomaly`` exists for.
#
# Why translate here, not in ``tnv/``
# -----------------------------------
# ``RawAnomaly`` (and the JSON it serialises to in
# ``<site_dir>/analysis/raw_anomalies.json``) is the locked contract with the
# existing PV pipeline — punch-list export, production-loss calc, severity
# tiering all key off ``pattern_hints`` strings drawn from the IEC vocabulary.
# Translating here keeps the cv-ml-internal vocabulary free to evolve while
# the projection method remains the single point of synchronisation between
# the two.
#
# Maintenance rule
# ----------------
# If ``tnv/classify.py::PATTERN_TO_CLASS`` ever gains a new key, mirror it
# here. If the cv-ml vocabulary (the ``PatternHint`` Literal above) gains a
# new value, add a row to ``_PATTERN_HINT_TO_TNV`` — either pointing at an
# existing IEC slug, or mapping to ``None`` if the hint is ambiguous and
# should be dropped (fall through to ``tnv/classify.py``'s ΔT-only path).

# Internal cv-ml vocabulary -> tnv/classify.py PATTERN_TO_CLASS key.
# ``None`` means "drop the hint" (empty ``pattern_hints`` list -> IEC
# classifier uses its ΔT-only fallback ordering).
_PATTERN_HINT_TO_TNV: dict[str, Optional[str]] = {
    "single_cell":     "single_cell",
    "sub_string":      "substring",
    "full_string":     "string_uniform",
    "full_module":     "module_uniform",
    "hotspot_cluster": "multi_cell",
    "linear":          "irregular_diffuse",   # learned linear pattern -> IEC's irregular bucket (crack/delam family)
    "random":          None,                  # ambiguous; resolved by head_key-aware override below
    "unknown":         None,                  # explicit unknown -> drop entirely
}


def _translate_pattern_hint(hint: str, head_key: str) -> Optional[str]:
    """Translate a cv-ml ``pattern_hint`` to the ``tnv/classify.py`` vocabulary.

    Head-key-aware override: ``"random"`` from the soiling head means a
    diffuse warm region with no organised shape, which is exactly the IEC
    ``soiling`` slug's domain. ``"random"`` from any other head (the
    hotspot/pattern heads should rarely emit it) is treated as an irregular
    diffuse signature so the IEC classifier still has a chance to route it.

    Returns ``None`` when the hint should be dropped from
    ``RawAnomaly.pattern_hints`` so the IEC classifier falls through to its
    ΔT-only fallback ordering.
    """
    if hint == "random":
        if head_key == "soiling":
            return "soiling"
        return "irregular_diffuse"
    return _PATTERN_HINT_TO_TNV.get(hint)


@dataclass
class SolarDetection:
    """
    One solar PV thermal defect detection.

    Geometry is WGS84 (EPSG:4326). ``centroid_lat`` / ``centroid_lon`` are
    pre-computed from ``geometry.centroid`` so that downstream code that only
    needs a point (notably ``RawAnomaly``) does not need shapely.

    ``delta_t_c`` is the **signed** Celsius delta of the hotspot vs a *local*
    panel baseline (median of a dilated ring around the hotspot polygon). This
    is the core IEC field — ``tnv/classify.py`` keys severity tiers off it
    using thresholds from ``config/iec_thresholds.toml``.

    ``pattern_hint`` is the spatial-pattern lever that lets
    ``tnv/classify.py`` distinguish between hotspot / sub-string / full-string
    / full-module / cluster signatures *without* this module attempting
    classification itself. The projection to ``RawAnomaly.pattern_hints``
    emits a single-element list when the hint is not ``"unknown"``, and an
    empty list when it is (so ``tnv/classify.py`` falls through to its
    ΔT-only fallback path).
    """

    # Required identity / tenancy
    tenant_id: str
    mission_id: str
    site_id: str
    source_type: str  # mirrors extraction.source_type
    geometry: Union[Polygon, Point]
    delta_t_c: float
    confidence: float
    pattern_hint: PatternHint
    model_version: str
    head_key: HeadKey
    extraction_provenance: dict

    # Derived / optional fields with defaults
    crs: str = "EPSG:4326"
    centroid_lat: float = field(init=False)
    centroid_lon: float = field(init=False)
    peak_temp_c: Optional[float] = None
    baseline_temp_c: Optional[float] = None
    module_id: Optional[str] = None
    inverter_id: Optional[str] = None
    string_id: Optional[str] = None
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None
    detection_id: UUID = field(default_factory=uuid4)
    created_at_utc: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # ------------------------------------------------------------------ #
    # Validation                                                          #
    # ------------------------------------------------------------------ #

    def __post_init__(self) -> None:
        # Tenant / mission / site / model_version non-empty (working agreement #2 + #4).
        for name in ("tenant_id", "mission_id", "site_id", "model_version"):
            val = getattr(self, name)
            if val is None or not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"SolarDetection.{name} is mandatory and must be a "
                    f"non-empty string (got {val!r})"
                )

        # Confidence bounds — downstream code treats <0.5 as human-review.
        if not isinstance(self.confidence, (int, float)):
            raise ValueError(
                "SolarDetection.confidence must be a number, "
                f"got {type(self.confidence).__name__}"
            )
        conf = float(self.confidence)
        if not (0.0 <= conf <= 1.0):
            raise ValueError(
                f"SolarDetection.confidence must be in [0, 1], got {conf!r}"
            )

        # pattern_hint must be in the closed set.
        if self.pattern_hint not in _VALID_PATTERN_HINTS:
            raise ValueError(
                f"SolarDetection.pattern_hint must be one of "
                f"{sorted(_VALID_PATTERN_HINTS)}, got {self.pattern_hint!r}"
            )

        # head_key must be in the closed set.
        if self.head_key not in _VALID_HEAD_KEYS:
            raise ValueError(
                f"SolarDetection.head_key must be one of "
                f"{sorted(_VALID_HEAD_KEYS)}, got {self.head_key!r}"
            )

        # delta_t_c must be a real, finite float (signed).
        if not isinstance(self.delta_t_c, (int, float)):
            raise ValueError(
                "SolarDetection.delta_t_c must be a number, "
                f"got {type(self.delta_t_c).__name__}"
            )
        if not math.isfinite(float(self.delta_t_c)):
            raise ValueError(
                "SolarDetection.delta_t_c must be finite (no NaN/Inf), "
                f"got {self.delta_t_c!r}"
            )

        # Geometry must be a shapely Polygon or Point.
        if not isinstance(self.geometry, (Polygon, Point)):
            raise ValueError(
                "SolarDetection.geometry must be a shapely Polygon or Point, "
                f"got {type(self.geometry).__name__}"
            )

        # Pre-compute centroid lat/lon for downstream consumers (RawAnomaly,
        # PostGIS point columns, review-UI markers).
        centroid = self.geometry.centroid
        # field(init=False) requires direct attribute set rather than going
        # through __init__.
        object.__setattr__(self, "centroid_lat", float(centroid.y))
        object.__setattr__(self, "centroid_lon", float(centroid.x))

    # ------------------------------------------------------------------ #
    # Projection to the legacy RawAnomaly shape                           #
    # ------------------------------------------------------------------ #

    def to_raw_anomaly(self) -> RawAnomaly:
        """
        Project this detection to the locked ``tnv.classify.RawAnomaly`` shape
        that ``tnv/analyze.py`` reads from
        ``<site_dir>/analysis/raw_anomalies.json``.

        Field mapping:

          - ``id``                <- ``str(detection_id)``
          - ``lat`` / ``lon``     <- ``centroid_lat`` / ``centroid_lon``
          - ``delta_t_c``         <- ``delta_t_c``  (signed °C)
          - ``module_id``         <- 1:1
          - ``inverter_id``       <- 1:1
          - ``string_id``         <- 1:1
          - ``pattern_hints``     <- ``[translated]`` when
                                    ``_translate_pattern_hint`` returns a
                                    non-``None`` string, else ``[]`` (so
                                    ``tnv/classify.py`` falls through to its
                                    ΔT-only fallback). See
                                    ``_PATTERN_HINT_TO_TNV`` /
                                    ``_translate_pattern_hint`` above for the
                                    vocabulary mapping — the cv-ml ``pattern_hint``
                                    set and the IEC ``PATTERN_TO_CLASS`` keys
                                    are independent vocabularies and this is
                                    the single point of synchronisation.
          - ``rgb_thumbnail``     <- 1:1
          - ``thermal_thumbnail`` <- 1:1

        Note that several rich fields of ``SolarDetection`` are intentionally
        **not** carried over — ``peak_temp_c``, ``baseline_temp_c``,
        ``confidence``, ``model_version``, ``head_key``,
        ``extraction_provenance``, ``geometry`` itself, ``created_at_utc``,
        ``tenant_id``/``mission_id``/``site_id`` — those persist on the
        ``SolarDetection`` side for audit. The legacy pipeline does not
        consume them and we will not bloat its schema.
        """
        translated = _translate_pattern_hint(self.pattern_hint, self.head_key)
        return RawAnomaly(
            id=str(self.detection_id),
            lat=self.centroid_lat,
            lon=self.centroid_lon,
            delta_t_c=float(self.delta_t_c),
            module_id=self.module_id,
            inverter_id=self.inverter_id,
            string_id=self.string_id,
            pattern_hints=[translated] if translated is not None else [],
            rgb_thumbnail=self.rgb_thumbnail,
            thermal_thumbnail=self.thermal_thumbnail,
        )

    # ------------------------------------------------------------------ #
    # Serialization                                                       #
    # ------------------------------------------------------------------ #

    def to_dict(self) -> dict[str, Any]:
        """Render as a JSON-serializable dict.

        - ``detection_id`` -> str
        - ``created_at_utc`` -> ISO 8601
        - ``geometry`` -> GeoJSON mapping
        - ``extraction_provenance`` -> deep-copied to prevent caller mutation
        """
        return {
            "detection_id": str(self.detection_id),
            "tenant_id": self.tenant_id,
            "mission_id": self.mission_id,
            "site_id": self.site_id,
            "source_type": self.source_type,
            "geometry": mapping(self.geometry),
            "crs": self.crs,
            "centroid_lat": float(self.centroid_lat),
            "centroid_lon": float(self.centroid_lon),
            "delta_t_c": float(self.delta_t_c),
            "peak_temp_c": (
                float(self.peak_temp_c) if self.peak_temp_c is not None else None
            ),
            "baseline_temp_c": (
                float(self.baseline_temp_c)
                if self.baseline_temp_c is not None
                else None
            ),
            "confidence": float(self.confidence),
            "pattern_hint": self.pattern_hint,
            "module_id": self.module_id,
            "inverter_id": self.inverter_id,
            "string_id": self.string_id,
            "rgb_thumbnail": self.rgb_thumbnail,
            "thermal_thumbnail": self.thermal_thumbnail,
            "model_version": self.model_version,
            "head_key": self.head_key,
            "extraction_provenance": copy.deepcopy(self.extraction_provenance),
            "created_at_utc": self.created_at_utc.isoformat(),
        }


__all__ = ["SolarDetection", "PatternHint", "HeadKey"]
