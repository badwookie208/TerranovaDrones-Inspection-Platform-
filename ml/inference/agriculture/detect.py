from __future__ import annotations

"""
Orchestrator: ``detect(extraction, *, row_polygon_geojson=None) -> list[AgricultureDetection]``.

The only function ``backend`` (and the next-pass ``tnv/agriculture.py``)
should call to run agriculture inference. Mirrors the post-fix solar
orchestrator and:

  1. Enforces tenant isolation FIRST (working agreement #2). Programming-
     error extractions (missing tenant/mission/site/data_classification)
     raise ``ValueError`` BEFORE the quality gate — otherwise the bug gets
     silently swallowed as ``[]`` by the gate and never surfaces upstream.
  2. Refuses to process extractions that carry a blocking quality flag.
  3. Resolves registry-pinned ``model_version`` strings per head.
  4. Dispatches per modality (see ``_dispatch_for_modality``).
  5. Wraps each head call in ``try/except Exception``; logs and returns ``[]``
     for that head. A head raising ``ValueError`` ("I don't handle this
     input") is caught here — that's a routing mismatch, not a programming
     error. The tenant-isolation ``ValueError`` from this orchestrator is
     NOT caught (it's a hard error).
  6. Heads emit ``AgricultureDetection`` records with all required kwargs;
     the orchestrator does NOT re-stamp — heads are authoritative (the
     solar M5 lesson).

Row geometry (``row_polygon_geojson``)
--------------------------------------
``row_polygon_geojson`` is an OPTIONAL keyword-only argument: a path to a
GeoJSON file conforming to :func:`geo.rasterise.read_row_polygons_geojson`'s
contract (WGS84 polygons, one feature per crop row, optional ``row_id``
property). When supplied, the RGB heads switch to per-row analysis:

  - ``plant_counter`` integrates the density map within each row polygon
    and emits one detection per row.
  - ``weed_detector`` subtracts the in-row pixel mask from the ExG
    candidate mask so crop foliage is not mis-classified as weed.

When ``None`` (the default), behaviour is backward-compatible:

  - ``plant_counter`` falls back to whole-tile integration with confidence
    0.3 (a single detection covering the tile bounds — over-counts when
    weeds are present, documented on the model card).
  - ``weed_detector`` treats all ExG > threshold pixels as weed candidates,
    which over-counts crop-as-weed (documented).

The kwarg is only forwarded for the ``rgb`` modality — the multispectral /
hyperspectral crop-stress head is row-agnostic.
"""

import copy
import logging
import threading
from pathlib import Path
from typing import Any

from thermography.extract.agriculture import AgricultureExtraction

from ml.inference.agriculture._version import MODEL_VERSION_REGISTRY
from ml.inference.agriculture.record import AgricultureDetection


logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Lazy singleton head cache                                                    #
# --------------------------------------------------------------------------- #


_HEADS: dict[str, Any] = {}
_HEADS_LOCK = threading.Lock()


def _construct_head(head_key: str) -> Any:
    """Build a head for ``head_key``. No caching, no locking — caller's job."""
    if head_key == "crop_stress":
        from ml.inference.agriculture.models.crop_stress_segmenter import (
            CropStressSegmenter,
        )

        return CropStressSegmenter()
    if head_key == "plant_count":
        from ml.inference.agriculture.models.plant_counter import PlantCounter

        return PlantCounter()
    if head_key == "weed":
        from ml.inference.agriculture.models.weed_detector import WeedDetector

        return WeedDetector()
    raise ValueError(
        f"unsupported head_key for agriculture detection: {head_key!r}"
    )


def _get_head(head_key: str) -> Any:
    """Return the cached head for ``head_key``, constructing it on first call.

    Thread-safe via double-checked locking. The first cache check avoids the
    lock on the common hot path; the lock then ensures concurrent first-time
    callers don't construct duplicate heads or partially-initialised state.
    """
    head = _HEADS.get(head_key)
    if head is not None:
        return head
    with _HEADS_LOCK:
        head = _HEADS.get(head_key)
        if head is not None:
            return head
        head = _construct_head(head_key)
        _HEADS[head_key] = head
        return head


# --------------------------------------------------------------------------- #
# Public entry point                                                           #
# --------------------------------------------------------------------------- #


def detect(
    extraction: AgricultureExtraction,
    *,
    row_polygon_geojson: str | Path | None = None,
) -> list[AgricultureDetection]:
    """Run agriculture inference on a single ``AgricultureExtraction``.

    Returns an empty list (never raises) if:
      - the extraction carries a blocking quality flag, OR
      - all dispatched head calls raise (each logged with full context).

    Raises ``ValueError`` only when tenant/mission/site/data_classification
    are missing from ``extraction.provenance`` — programming errors upstream
    (working agreement #2 — tenant isolation non-negotiable).

    Parameters
    ----------
    extraction:
        The ``AgricultureExtraction`` produced by the ``thermography`` /
        extraction pipeline.
    row_polygon_geojson:
        Optional path to a WGS84 GeoJSON of crop-row polygons. When
        provided AND the extraction modality is ``"rgb"``, it is forwarded
        to both ``plant_counter`` and ``weed_detector`` to enable per-row
        analysis. When ``None`` (default), behaviour is unchanged from
        previous releases — whole-tile fallback for plant_count and the
        over-counting baseline for weed (see module docstring).
    """
    # 1. Tenant-isolation guard FIRST (working agreement #2 — non-negotiable).
    #    A programming-error extraction (missing tenant/mission/site) MUST
    #    raise even when the same extraction also carries a blocking quality
    #    flag; otherwise the ValueError gets silently swallowed as ``[]`` by
    #    the quality gate and the upstream bug never surfaces.
    tenant_id = extraction.provenance.get("tenant_id")
    mission_id = extraction.provenance.get("mission_id")
    site_id = extraction.provenance.get("site_id")
    data_classification = extraction.provenance.get("data_classification")
    for name, val in (
        ("tenant_id", tenant_id),
        ("mission_id", mission_id),
        ("site_id", site_id),
    ):
        if not isinstance(val, str) or not val.strip():
            raise ValueError(
                f"extraction.provenance.{name} is mandatory and must be a "
                f"non-empty string (got {val!r}) — working agreement #2"
            )
    if data_classification not in (
        "farmer_confidential",
        "aggregated_anonymized",
        "public",
    ):
        raise ValueError(
            "extraction.provenance.data_classification invalid: "
            f"{data_classification!r} — must be one of "
            "('farmer_confidential', 'aggregated_anonymized', 'public')"
        )

    # 2. Pull crop / growth / pose context for log lines (the heads will
    #    re-derive these themselves; we only need them for observability).
    field_context = extraction.field_context
    capture_pose = extraction.capture_pose
    crop_type = getattr(field_context, "crop_type", None)
    field_name = getattr(capture_pose, "field_name", None)
    modality = extraction.modality

    # 3. Quality gate (after the guard).
    if extraction.has_blocking_quality_issue():
        logger.warning(
            "Skipping agriculture detect: blocking quality flag present",
            extra={
                "flags": list(extraction.quality_flags),
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "modality": modality,
                "crop_type": crop_type,
                "field_name": field_name,
            },
        )
        return []

    # 4. Resolve registry-pinned model versions per head.
    try:
        mv = {
            "crop_stress": str(MODEL_VERSION_REGISTRY["crop_stress"]),
            "plant_count": str(MODEL_VERSION_REGISTRY["plant_count"]),
            "weed":        str(MODEL_VERSION_REGISTRY["weed"]),
        }
    except KeyError as exc:
        raise ValueError(
            "MODEL_VERSION_REGISTRY missing a required agriculture head "
            f"key: {exc!s}"
        ) from exc

    # 5. Build per-head provenance copies with model_version stamped in.
    def _provenance_for(model_version: str) -> dict:
        p = copy.deepcopy(extraction.provenance)
        p["model_version"] = model_version
        return p

    # Common kwargs for every head's predict(...).
    common_args: dict[str, Any] = dict(
        data=extraction.data,
        capture_pose=capture_pose,
        geotransform=extraction.geotransform,
        crs=extraction.crs,
        gsd_m_per_px=extraction.gsd_m_per_px,
        ambient=extraction.ambient,
        field_context=field_context,
    )
    common_kwargs: dict[str, Any] = dict(
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        data_classification=data_classification,
    )

    # 6. Modality dispatch.
    aggregate: list[AgricultureDetection] = []

    if modality in ("multispectral", "hyperspectral"):
        # Crop-stress segmenter only. Plant count + weed need RGB resolution.
        head_key = "crop_stress"
        model_version = mv[head_key]
        try:
            head = _get_head(head_key)
            results = head.predict(
                **common_args,
                extraction_provenance=_provenance_for(model_version),
                model_version=model_version,
                **common_kwargs,
            )
            aggregate.extend(results)
        except Exception:
            logger.exception(
                "agriculture %s head raised; continuing with empty result",
                head_key,
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "modality": modality,
                    "model_version": model_version,
                    "crop_type": crop_type,
                    "field_name": field_name,
                },
            )

    elif modality == "rgb":
        for head_key in ("plant_count", "weed"):
            model_version = mv[head_key]
            try:
                head = _get_head(head_key)
                results = head.predict(
                    **common_args,
                    extraction_provenance=_provenance_for(model_version),
                    model_version=model_version,
                    **common_kwargs,
                    row_polygon_geojson=row_polygon_geojson,
                )
                aggregate.extend(results)
            except Exception:
                logger.exception(
                    "agriculture %s head raised; continuing with empty result",
                    head_key,
                    extra={
                        "tenant_id": tenant_id,
                        "mission_id": mission_id,
                        "site_id": site_id,
                        "modality": modality,
                        "model_version": model_version,
                        "crop_type": crop_type,
                        "field_name": field_name,
                    },
                )

    else:
        # Defensive — the contract's Literal should already prevent this.
        logger.warning(
            "agriculture detect: unrecognised modality %r; returning empty",
            modality,
            extra={
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
            },
        )

    return aggregate


__all__ = ["detect"]
