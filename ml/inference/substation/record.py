from __future__ import annotations

"""
SubstationDetection record — downstream-locked schema for substation defects.

One detection, one record
-------------------------
Substation inspection is greenfield: there is no parallel legacy pipeline
to bridge into (contrast with solar, which projects through
``tnv.classify.RawAnomaly``). The single rich record ``SubstationDetection``
is what flows downstream:

    ml.inference.substation.detect(extraction) -> list[SubstationDetection]
    tnv/substation.py -> writes ``analysis/substation_detections.json``
    tnv/substation_punchlist.py -> XLSX / KML / GeoJSON export

The schema names are LOCKED — ``tnv/substation_punchlist.py`` keys off the
exact attribute names on this dataclass for its column mapping, and the
backend's JSON dump is byte-keyed on them too. Adding a field is safe;
renaming a field is a breaking change across the punch-list, the JSON
dump, and any review-UI that consumes them.

Records carry every audit-grade field this platform needs:

  - tenant / mission / site (working agreement #2 — tenant isolation).
  - ``model_version`` stamped from ``MODEL_VERSION_REGISTRY`` (#4).
  - Full deep-copied ``extraction_provenance`` for working-agreement #6
    (audit log everything that touches client data).
  - ``nerc_cip_classification`` propagated unchanged from the extraction
    — cv-ml never produces a BCSI/CEII classification; it is purely a
    pass-through carrier.
  - ``crs`` defaults to ``"EPSG:4326"`` (#4: CRS recorded with every
    derived artifact).

What this record does NOT carry
-------------------------------
- The NETA-aligned severity tier *justification* (the comparison cohort,
  the load reference, the standards-reference snippet). The
  ``thermography/classify/substation.py`` module — separate work package,
  not in scope here — will own the justification packet and persist it
  alongside the detection in the audit log.
- Any reference to ``tnv/`` types. Unlike solar there is no
  ``to_raw_anomaly`` projection here.
"""

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Union
from uuid import UUID, uuid4

from shapely.geometry import Point, Polygon, mapping


# --------------------------------------------------------------------------- #
# Closed literal sets — keep in sync with the dataclass annotations            #
# --------------------------------------------------------------------------- #

ComponentClass = Literal[
    "bushing",
    "ct_pt",
    "breaker",
    "disconnect_switch",
    "transformer_radiator",
    "transformer_tank",
    "insulator",
    "conductor",
    "arrester",
    "unknown",
]
_VALID_COMPONENT_CLASSES: frozenset[str] = frozenset(
    {
        "bushing",
        "ct_pt",
        "breaker",
        "disconnect_switch",
        "transformer_radiator",
        "transformer_tank",
        "insulator",
        "conductor",
        "arrester",
        "unknown",
    }
)


HeadKey = Literal["component", "thermal_anomaly", "corona", "vegetation"]
_VALID_HEAD_KEYS: frozenset[str] = frozenset(
    {"component", "thermal_anomaly", "corona", "vegetation"}
)


SeverityTier = Literal["critical", "major", "minor", "monitor", "none"]
_VALID_SEVERITY_TIERS: frozenset[str] = frozenset(
    {"critical", "major", "minor", "monitor", "none"}
)


NercCipClassification = Literal["BCSI", "CEII", "public", "unknown"]
_VALID_NERC_CIP: frozenset[str] = frozenset({"BCSI", "CEII", "public", "unknown"})


# --------------------------------------------------------------------------- #
# Dataclass                                                                    #
# --------------------------------------------------------------------------- #


@dataclass
class SubstationDetection:
    """
    One substation-inspection defect candidate.

    Geometry is WGS84 (EPSG:4326). ``centroid_lat`` / ``centroid_lon`` are
    derived in ``__post_init__`` and stamped via ``object.__setattr__``
    (the fields use ``init=False``).

    Thermal fields (``peak_temp_c``, ``phase_reference_temp_c``,
    ``delta_t_phase_c``, ``delta_t_ambient_c``) are populated only by the
    thermal-anomaly head; left ``None`` by the component, corona, and
    vegetation heads. ``discharge_intensity`` is populated only by the
    corona head. ``vegetation_height_estimate_m`` is reserved for the
    vegetation head once photogrammetry from ``geo/`` lands — today it is
    always ``None`` (stub).
    """

    # ---- Required identity / tenancy ---------------------------------------
    tenant_id: str
    mission_id: str
    site_id: str
    modality: str  # mirrors extraction.modality
    bay_id: str
    bay_name: Optional[str]
    voltage_level_kv: float

    # ---- Component classification ------------------------------------------
    component_class: ComponentClass
    component_material: Optional[str]

    # ---- Geometry (WGS84) ---------------------------------------------------
    geometry: Union[Polygon, Point]

    # ---- Per-head numeric fields (most optional) ---------------------------
    confidence: float
    nerc_cip_classification: NercCipClassification
    model_version: str
    head_key: HeadKey
    extraction_provenance: dict

    # Thermal-only (None unless head_key == "thermal_anomaly")
    peak_temp_c: Optional[float] = None
    phase_reference_temp_c: Optional[float] = None
    delta_t_phase_c: Optional[float] = None
    delta_t_ambient_c: Optional[float] = None

    # UV-corona-only
    discharge_intensity: Optional[float] = None

    # Vegetation-only (stub TODO until photogrammetry)
    vegetation_height_estimate_m: Optional[float] = None

    # Severity tier — None when load too low, emissivity unreliable, or
    # otherwise outside the NETA usable envelope (see config.py).
    severity_tier: Optional[SeverityTier] = None

    # ---- Defaulted / derived ----------------------------------------------
    crs: str = "EPSG:4326"
    detection_id: UUID = field(default_factory=uuid4)
    centroid_lat: float = field(init=False)
    centroid_lon: float = field(init=False)
    created_at_utc: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # ------------------------------------------------------------------ #
    # Validation                                                          #
    # ------------------------------------------------------------------ #

    def __post_init__(self) -> None:
        # Tenant / mission / site / model_version non-empty
        # (working agreements #2 and #4).
        for name in ("tenant_id", "mission_id", "site_id", "model_version"):
            val = getattr(self, name)
            if val is None or not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"SubstationDetection.{name} is mandatory and must be a "
                    f"non-empty string (got {val!r})"
                )

        # bay_id: mandatory non-empty (NETA severity needs a bay context).
        if (
            not isinstance(self.bay_id, str)
            or not self.bay_id.strip()
        ):
            raise ValueError(
                "SubstationDetection.bay_id must be a non-empty string "
                f"(got {self.bay_id!r}) — substation severity is bay-scoped"
            )

        # voltage_level_kv: numeric, finite, positive.
        if not isinstance(self.voltage_level_kv, (int, float)):
            raise ValueError(
                "SubstationDetection.voltage_level_kv must be a number, "
                f"got {type(self.voltage_level_kv).__name__}"
            )
        if not (float(self.voltage_level_kv) > 0):
            raise ValueError(
                "SubstationDetection.voltage_level_kv must be > 0 kV, "
                f"got {self.voltage_level_kv!r}"
            )

        # Confidence bounds — downstream code treats <0.5 as human-review.
        if not isinstance(self.confidence, (int, float)):
            raise ValueError(
                "SubstationDetection.confidence must be a number, "
                f"got {type(self.confidence).__name__}"
            )
        conf = float(self.confidence)
        if not (0.0 <= conf <= 1.0):
            raise ValueError(
                f"SubstationDetection.confidence must be in [0, 1], got {conf!r}"
            )

        # component_class must be in the closed set.
        if self.component_class not in _VALID_COMPONENT_CLASSES:
            raise ValueError(
                f"SubstationDetection.component_class must be one of "
                f"{sorted(_VALID_COMPONENT_CLASSES)}, "
                f"got {self.component_class!r}"
            )

        # head_key must be in the closed set.
        if self.head_key not in _VALID_HEAD_KEYS:
            raise ValueError(
                f"SubstationDetection.head_key must be one of "
                f"{sorted(_VALID_HEAD_KEYS)}, got {self.head_key!r}"
            )

        # nerc_cip_classification must be in the closed set.
        if self.nerc_cip_classification not in _VALID_NERC_CIP:
            raise ValueError(
                f"SubstationDetection.nerc_cip_classification must be one of "
                f"{sorted(_VALID_NERC_CIP)}, "
                f"got {self.nerc_cip_classification!r}"
            )

        # severity_tier may be None OR one of the closed set.
        if self.severity_tier is not None and (
            self.severity_tier not in _VALID_SEVERITY_TIERS
        ):
            raise ValueError(
                f"SubstationDetection.severity_tier must be None or one of "
                f"{sorted(_VALID_SEVERITY_TIERS)}, "
                f"got {self.severity_tier!r}"
            )

        # Geometry must be a shapely Polygon or Point.
        if not isinstance(self.geometry, (Polygon, Point)):
            raise ValueError(
                "SubstationDetection.geometry must be a shapely Polygon or "
                f"Point, got {type(self.geometry).__name__}"
            )

        # Pre-compute centroid lat/lon for downstream consumers
        # (PostGIS point columns, review-UI markers, KML placemarks).
        # field(init=False) requires direct attribute set rather than going
        # through __init__.
        centroid = self.geometry.centroid
        object.__setattr__(self, "centroid_lat", float(centroid.y))
        object.__setattr__(self, "centroid_lon", float(centroid.x))

    # ------------------------------------------------------------------ #
    # Serialization                                                       #
    # ------------------------------------------------------------------ #

    def to_dict(self) -> dict[str, Any]:
        """Render as a JSON-serializable dict.

        - ``detection_id``         -> str
        - ``created_at_utc``       -> ISO 8601
        - ``geometry``             -> GeoJSON mapping
        - ``extraction_provenance``-> deep-copied to prevent caller mutation
        """
        return {
            "detection_id": str(self.detection_id),
            "tenant_id": self.tenant_id,
            "mission_id": self.mission_id,
            "site_id": self.site_id,
            "modality": self.modality,
            "bay_id": self.bay_id,
            "bay_name": self.bay_name,
            "voltage_level_kv": float(self.voltage_level_kv),
            "component_class": self.component_class,
            "component_material": self.component_material,
            "geometry": mapping(self.geometry),
            "crs": self.crs,
            "centroid_lat": float(self.centroid_lat),
            "centroid_lon": float(self.centroid_lon),
            "peak_temp_c": (
                float(self.peak_temp_c) if self.peak_temp_c is not None else None
            ),
            "phase_reference_temp_c": (
                float(self.phase_reference_temp_c)
                if self.phase_reference_temp_c is not None
                else None
            ),
            "delta_t_phase_c": (
                float(self.delta_t_phase_c)
                if self.delta_t_phase_c is not None
                else None
            ),
            "delta_t_ambient_c": (
                float(self.delta_t_ambient_c)
                if self.delta_t_ambient_c is not None
                else None
            ),
            "discharge_intensity": (
                float(self.discharge_intensity)
                if self.discharge_intensity is not None
                else None
            ),
            "vegetation_height_estimate_m": (
                float(self.vegetation_height_estimate_m)
                if self.vegetation_height_estimate_m is not None
                else None
            ),
            "severity_tier": self.severity_tier,
            "confidence": float(self.confidence),
            "nerc_cip_classification": self.nerc_cip_classification,
            "model_version": self.model_version,
            "head_key": self.head_key,
            "extraction_provenance": copy.deepcopy(self.extraction_provenance),
            "created_at_utc": self.created_at_utc.isoformat(),
        }


__all__ = [
    "SubstationDetection",
    "ComponentClass",
    "HeadKey",
    "SeverityTier",
    "NercCipClassification",
]
