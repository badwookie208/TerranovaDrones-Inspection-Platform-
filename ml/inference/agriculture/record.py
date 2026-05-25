from __future__ import annotations

"""
AgricultureDetection record — downstream-locked schema.

One detection per emitted finding (one stress polygon, one row's plant-count,
one weed-component). Geometry is always WGS84 (EPSG:4326). The record carries
the head-key discriminator + head-specific fields so the orchestrator's caller
(``tnv/agriculture.py`` next) can branch on ``head_key`` without re-running
the model.

Compared to ``SolarDetection`` there is **no ``to_raw_anomaly`` projection**:
agriculture has no legacy ``tnv/classify.py``-style downstream consumer of a
locked record shape. ``backend`` consumes this dataclass directly and writes
to PostGIS via the next pass.

Tenant + classification carry-through
-------------------------------------
``tenant_id`` / ``mission_id`` / ``site_id`` are working-agreement-#2
mandatory (tenant isolation). ``data_classification`` is the agriculture-
specific compliance overlay (``"farmer_confidential"`` /
``"aggregated_anonymized"`` / ``"public"``). It carries through from the
upstream ``AgricultureExtraction.provenance["data_classification"]`` and is
used by export gates: scaffold detections must NEVER leave the tenant
boundary regardless of classification.
"""

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Union
from uuid import UUID, uuid4

from shapely.geometry import Point, Polygon, mapping


# ---------------------------------------------------------------------------- #
# Literal sets (single source of truth for __post_init__ validation)            #
# ---------------------------------------------------------------------------- #

# Mirror ``thermography.extract.agriculture.contract.CropType`` value set.
# Intentionally not imported from upstream — sibling-package isolation; if
# upstream rewords a literal we want a controlled break, not a silent shift.
_VALID_CROP_TYPES: frozenset[str] = frozenset(
    {"corn", "soybean", "wheat", "cotton", "rice", "alfalfa", "other"}
)

_VALID_HEAD_KEYS: frozenset[str] = frozenset(
    {"crop_stress", "plant_count", "weed"}
)

_VALID_VIGOR_CLASSES: frozenset[str] = frozenset(
    {"high", "medium", "low", "none"}
)

_VALID_WEED_CLASSES: frozenset[str] = frozenset(
    {"broadleaf", "grass", "unknown"}
)

_VALID_SEVERITIES: frozenset[str] = frozenset(
    {"high", "medium", "low", "monitor", "none"}
)

_VALID_DATA_CLASSIFICATIONS: frozenset[str] = frozenset(
    {"farmer_confidential", "aggregated_anonymized", "public"}
)

_VALID_MODALITIES: frozenset[str] = frozenset(
    {"multispectral", "hyperspectral", "rgb"}
)


# Type aliases for IDE / static-checker friendliness. The closed-set validation
# is enforced at runtime in ``__post_init__``; these literals document intent.
CropType = Literal["corn", "soybean", "wheat", "cotton", "rice", "alfalfa", "other"]
HeadKey = Literal["crop_stress", "plant_count", "weed"]
VigorClass = Literal["high", "medium", "low", "none"]
WeedClass = Literal["broadleaf", "grass", "unknown"]
Severity = Literal["high", "medium", "low", "monitor", "none"]
DataClassification = Literal["farmer_confidential", "aggregated_anonymized", "public"]


@dataclass
class AgricultureDetection:
    """
    One agriculture inspection detection.

    Geometry is WGS84 (EPSG:4326). ``centroid_lat`` / ``centroid_lon`` are
    pre-computed from ``geometry.centroid``.

    Head-specific optional fields
    -----------------------------
    - ``vigor_class``                   — set by crop_stress head only.
    - ``mean_ndvi``                     — always populated when polygon-based
                                          and NDVI is in the input ``data``.
    - ``mean_ndre``                     — None when red_edge band is absent.
    - ``ndvi_deficit_vs_field_median``  — crop_stress head only; signed.
    - ``plant_count`` / ``plant_count_confidence_*`` / ``population_per_acre``
                                          — plant_count head only.
    - ``weed_class`` / ``weed_coverage_fraction``
                                          — weed head only.

    ``severity`` is a head-derived scaffold tier. The mapping is documented
    per head:
      - crop_stress: from ``STRESS_SEVERITY_BINS_BY_DEFICIT`` on the
        NDVI deficit-vs-field-median.
      - weed:        from ``WEED_COVERAGE_SEVERITY_BINS`` on the coverage
        fraction.
      - plant_count: typically ``None`` (no severity semantics — counts speak
        for themselves; downstream agronomy may bin on
        ``population_per_acre`` vs target rate).
    """

    # Required identity / tenancy
    tenant_id: str
    mission_id: str
    site_id: str
    modality: str            # mirrors AgricultureExtraction.modality
    crop_type: str           # from AgricultureExtraction.field_context.crop_type
    geometry: Union[Polygon, Point]
    head_key: str
    confidence: float
    data_classification: str
    model_version: str
    extraction_provenance: dict

    # Optional context
    field_name: Optional[str] = None
    growth_stage_bbch: Optional[int] = None
    growth_stage_label: Optional[str] = None

    # Derived / optional geometry-side fields
    crs: str = "EPSG:4326"
    centroid_lat: float = field(init=False)
    centroid_lon: float = field(init=False)
    area_acres: Optional[float] = None

    # Head-specific
    vigor_class: Optional[str] = None
    mean_ndvi: Optional[float] = None
    mean_ndre: Optional[float] = None
    ndvi_deficit_vs_field_median: Optional[float] = None

    plant_count: Optional[int] = None
    plant_count_confidence_lower: Optional[int] = None
    plant_count_confidence_upper: Optional[int] = None
    population_per_acre: Optional[float] = None

    weed_class: Optional[str] = None
    weed_coverage_fraction: Optional[float] = None

    severity: Optional[str] = None

    # Identity / timestamps
    detection_id: UUID = field(default_factory=uuid4)
    created_at_utc: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # ------------------------------------------------------------------ #
    # Validation                                                          #
    # ------------------------------------------------------------------ #

    def __post_init__(self) -> None:
        # Tenant / mission / site / model_version non-empty
        # (working agreement #2 + #4).
        for name in ("tenant_id", "mission_id", "site_id", "model_version"):
            val = getattr(self, name)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"AgricultureDetection.{name} is mandatory and must be a "
                    f"non-empty string (got {val!r})"
                )

        # Modality literal.
        if self.modality not in _VALID_MODALITIES:
            raise ValueError(
                f"AgricultureDetection.modality must be one of "
                f"{sorted(_VALID_MODALITIES)}, got {self.modality!r}"
            )

        # Crop type literal.
        if self.crop_type not in _VALID_CROP_TYPES:
            raise ValueError(
                f"AgricultureDetection.crop_type must be one of "
                f"{sorted(_VALID_CROP_TYPES)}, got {self.crop_type!r}"
            )

        # Head key literal.
        if self.head_key not in _VALID_HEAD_KEYS:
            raise ValueError(
                f"AgricultureDetection.head_key must be one of "
                f"{sorted(_VALID_HEAD_KEYS)}, got {self.head_key!r}"
            )

        # Data classification literal (carried from extraction provenance).
        if self.data_classification not in _VALID_DATA_CLASSIFICATIONS:
            raise ValueError(
                f"AgricultureDetection.data_classification must be one of "
                f"{sorted(_VALID_DATA_CLASSIFICATIONS)}, "
                f"got {self.data_classification!r}"
            )

        # Optional literals — only validated when not None.
        if self.vigor_class is not None and self.vigor_class not in _VALID_VIGOR_CLASSES:
            raise ValueError(
                f"AgricultureDetection.vigor_class must be one of "
                f"{sorted(_VALID_VIGOR_CLASSES)} or None, "
                f"got {self.vigor_class!r}"
            )
        if self.weed_class is not None and self.weed_class not in _VALID_WEED_CLASSES:
            raise ValueError(
                f"AgricultureDetection.weed_class must be one of "
                f"{sorted(_VALID_WEED_CLASSES)} or None, got {self.weed_class!r}"
            )
        if self.severity is not None and self.severity not in _VALID_SEVERITIES:
            raise ValueError(
                f"AgricultureDetection.severity must be one of "
                f"{sorted(_VALID_SEVERITIES)} or None, got {self.severity!r}"
            )

        # Confidence bounds — downstream code treats <0.5 as human-review.
        if not isinstance(self.confidence, (int, float)):
            raise ValueError(
                "AgricultureDetection.confidence must be a number, "
                f"got {type(self.confidence).__name__}"
            )
        conf = float(self.confidence)
        if not (0.0 <= conf <= 1.0):
            raise ValueError(
                f"AgricultureDetection.confidence must be in [0, 1], "
                f"got {conf!r}"
            )

        # Geometry must be a shapely Polygon or Point.
        if not isinstance(self.geometry, (Polygon, Point)):
            raise ValueError(
                "AgricultureDetection.geometry must be a shapely Polygon or "
                f"Point, got {type(self.geometry).__name__}"
            )

        # Pre-compute centroid lat/lon (field(init=False)).
        centroid = self.geometry.centroid
        object.__setattr__(self, "centroid_lat", float(centroid.y))
        object.__setattr__(self, "centroid_lon", float(centroid.x))

    # ------------------------------------------------------------------ #
    # Serialization                                                       #
    # ------------------------------------------------------------------ #

    def to_dict(self) -> dict[str, Any]:
        """Render as a JSON-serializable dict.

        - ``detection_id``        -> str
        - ``created_at_utc``      -> ISO 8601
        - ``geometry``            -> GeoJSON mapping
        - ``extraction_provenance`` -> deep-copied to prevent caller mutation
        """
        return {
            "detection_id": str(self.detection_id),
            "tenant_id": self.tenant_id,
            "mission_id": self.mission_id,
            "site_id": self.site_id,
            "field_name": self.field_name,
            "modality": self.modality,
            "crop_type": self.crop_type,
            "growth_stage_bbch": self.growth_stage_bbch,
            "growth_stage_label": self.growth_stage_label,
            "geometry": mapping(self.geometry),
            "crs": self.crs,
            "centroid_lat": float(self.centroid_lat),
            "centroid_lon": float(self.centroid_lon),
            "area_acres": (
                float(self.area_acres) if self.area_acres is not None else None
            ),
            "head_key": self.head_key,
            "vigor_class": self.vigor_class,
            "mean_ndvi": (
                float(self.mean_ndvi) if self.mean_ndvi is not None else None
            ),
            "mean_ndre": (
                float(self.mean_ndre) if self.mean_ndre is not None else None
            ),
            "ndvi_deficit_vs_field_median": (
                float(self.ndvi_deficit_vs_field_median)
                if self.ndvi_deficit_vs_field_median is not None
                else None
            ),
            "plant_count": (
                int(self.plant_count) if self.plant_count is not None else None
            ),
            "plant_count_confidence_lower": (
                int(self.plant_count_confidence_lower)
                if self.plant_count_confidence_lower is not None
                else None
            ),
            "plant_count_confidence_upper": (
                int(self.plant_count_confidence_upper)
                if self.plant_count_confidence_upper is not None
                else None
            ),
            "population_per_acre": (
                float(self.population_per_acre)
                if self.population_per_acre is not None
                else None
            ),
            "weed_class": self.weed_class,
            "weed_coverage_fraction": (
                float(self.weed_coverage_fraction)
                if self.weed_coverage_fraction is not None
                else None
            ),
            "severity": self.severity,
            "confidence": float(self.confidence),
            "data_classification": self.data_classification,
            "model_version": self.model_version,
            "extraction_provenance": copy.deepcopy(self.extraction_provenance),
            "created_at_utc": self.created_at_utc.isoformat(),
        }


__all__ = [
    "AgricultureDetection",
    "CropType",
    "HeadKey",
    "VigorClass",
    "WeedClass",
    "Severity",
    "DataClassification",
]
