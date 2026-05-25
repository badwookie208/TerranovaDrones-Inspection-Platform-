from __future__ import annotations

"""
MethaneDetection record — downstream-locked schema.

This dataclass is the unit of output from ``ml.inference.oil_gas.methane.detect``.
Field names, types and semantics are pinned: ``backend``, ``geospatial``,
``tnv/methane.py``, and the review UI all consume this shape directly.
Any change here is a breaking change and requires an ADR.
"""

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Union
from uuid import UUID, uuid4

from shapely.geometry import Point, Polygon, mapping


RegulatoryClass = Literal[
    "super_emitter",
    "high",
    "medium",
    "low",
    "below_threshold",
]


@dataclass
class MethaneDetection:
    """
    One methane-plume detection.

    Geometry is always WGS84 (EPSG:4326). For polygon detections the polygon is
    the projected ground footprint of the plume signature; for point detections
    (typical of low-density TDLAS clusters) it is the cluster centroid.

    ``estimated_leak_rate_kg_hr`` is intentionally optional and is None at the
    cv-ml stage. Rate estimation requires (concentration x wind x distance) and
    lives in ``thermography/classify/methane.py`` (not yet shipped). The cv-ml
    head produces the geometry + confidence; classification fills the rate fields
    afterwards.

    ``model_version`` MUST be set and non-empty. The orchestrator
    ``ml.inference.oil_gas.methane.detect.detect`` stamps it from
    ``MODEL_VERSION_REGISTRY`` after a successful predict call.

    ``tenant_id`` / ``mission_id`` / ``site_id`` are enforced non-empty in
    ``__post_init__`` (working agreement #2 — tenant isolation non-negotiable).
    """

    tenant_id: str
    mission_id: str
    site_id: str
    sensor_type: str
    geometry: Union[Polygon, Point]
    confidence: float
    model_version: str
    extraction_provenance: dict
    crs: str = "EPSG:4326"
    estimated_leak_rate_kg_hr: Optional[float] = None
    leak_rate_uncertainty: Optional[dict] = None
    back_traced_source_candidates: Optional[list[dict]] = None
    regulatory_class: Optional[RegulatoryClass] = None
    detection_id: UUID = field(default_factory=uuid4)
    created_at_utc: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def __post_init__(self) -> None:
        # Tenant isolation invariants — working agreement #2.
        for name in ("tenant_id", "mission_id", "site_id"):
            val = getattr(self, name)
            if val is None or not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"MethaneDetection.{name} is mandatory and must be a "
                    f"non-empty string (got {val!r})"
                )

        # model_version must be set; the orchestrator stamps it post-predict.
        if (
            self.model_version is None
            or not isinstance(self.model_version, str)
            or not self.model_version.strip()
        ):
            raise ValueError(
                "MethaneDetection.model_version is mandatory and must be a "
                f"non-empty string (got {self.model_version!r})"
            )

        # Confidence sanity — downstream code treats <0.5 as human-review.
        if not isinstance(self.confidence, (int, float)):
            raise ValueError(
                f"MethaneDetection.confidence must be a number, "
                f"got {type(self.confidence).__name__}"
            )
        if not (0.0 <= float(self.confidence) <= 1.0):
            raise ValueError(
                f"MethaneDetection.confidence must be in [0, 1], "
                f"got {self.confidence!r}"
            )

    # ------------------------------------------------------------------ #
    # Serialization                                                       #
    # ------------------------------------------------------------------ #

    def to_dict(self) -> dict[str, Any]:
        """
        Render the record as a JSON-serializable dict.

        - ``detection_id`` -> str (UUID hex with dashes)
        - ``created_at_utc`` -> ISO 8601 string
        - ``geometry`` -> GeoJSON via ``shapely.geometry.mapping``
        - ``extraction_provenance`` -> deep-copied (so callers can't mutate ours)
        """
        return {
            "detection_id": str(self.detection_id),
            "tenant_id": self.tenant_id,
            "mission_id": self.mission_id,
            "site_id": self.site_id,
            "sensor_type": self.sensor_type,
            "geometry": mapping(self.geometry),
            "crs": self.crs,
            "confidence": float(self.confidence),
            "estimated_leak_rate_kg_hr": self.estimated_leak_rate_kg_hr,
            "leak_rate_uncertainty": (
                copy.deepcopy(self.leak_rate_uncertainty)
                if self.leak_rate_uncertainty is not None
                else None
            ),
            "back_traced_source_candidates": (
                copy.deepcopy(self.back_traced_source_candidates)
                if self.back_traced_source_candidates is not None
                else None
            ),
            "regulatory_class": self.regulatory_class,
            "model_version": self.model_version,
            "extraction_provenance": copy.deepcopy(self.extraction_provenance),
            "created_at_utc": self.created_at_utc.isoformat(),
        }


__all__ = ["MethaneDetection", "RegulatoryClass"]
