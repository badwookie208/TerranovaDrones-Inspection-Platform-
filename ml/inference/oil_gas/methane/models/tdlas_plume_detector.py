from __future__ import annotations

"""
TDLAS plume detector — DBSCAN clustering over point ppm-m measurements.

The input is a ``GeoDataFrame`` of TDLAS hits along a survey leg (one row per
beam measurement). We reproject to a local UTM CRS so that the eps parameter of
DBSCAN is in real metres rather than degrees, build a 3-D feature vector per
point (x_m, y_m, log10(ppm_m)), cluster, and return a polygon per cluster.

Confidence: an uncalibrated proxy ``n / (n + 5)`` where n is the point count in
the cluster. Until we have a held-out controlled-release benchmark this should
NOT be treated as a probability. Tagged in the docstring of ``predict``.
"""

import logging
from typing import Any, Optional

import numpy as np
from shapely.geometry import MultiPoint, Polygon

try:
    import geopandas as gpd  # type: ignore[import-untyped]
except Exception:  # pragma: no cover
    gpd = None  # type: ignore[assignment]

from sklearn.cluster import DBSCAN

from ml.inference.oil_gas.methane.config import (
    DBSCAN_TDLAS_EPS,
    DBSCAN_TDLAS_MIN_SAMPLES,
)
from ml.inference.oil_gas.methane.record import MethaneDetection


logger = logging.getLogger(__name__)


class TdlasPlumeDetector:
    """Density-based clustering of TDLAS ppm-m points into plume candidates."""

    def __init__(
        self,
        eps: float = DBSCAN_TDLAS_EPS,
        min_samples: int = DBSCAN_TDLAS_MIN_SAMPLES,
    ) -> None:
        self.eps = eps
        self.min_samples = min_samples

    def predict(
        self,
        gdf: "gpd.GeoDataFrame",
        capture_pose: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
    ) -> list[MethaneDetection]:
        """
        Cluster TDLAS points and emit one MethaneDetection per cluster.

        Returned ``confidence`` is an **uncalibrated** ``n / (n + 5)`` proxy
        based on cluster point-count. Do not treat as a probability until the
        Stanford METEC controlled-release calibration pass has been run; the
        evaluation harness in ``ml/eval/oil_gas/methane`` will produce the
        recalibration map.

        Aggregated cluster stats (mean/max ppm_m, point_count) are embedded in
        the ``back_traced_source_candidates`` field as a single entry per
        cluster — that field is the natural carrier because TDLAS *is*
        effectively source localisation.

        ``tenant_id`` / ``mission_id`` / ``site_id`` / ``model_version`` are
        keyword-only and have no defaults; the orchestrator in ``detect.py``
        passes the authoritative values. No ``"PLACEHOLDER"`` fallback exists
        — calling this method without them raises ``TypeError`` at the
        boundary (working agreement #2).

        Contract expectation — ``gdf`` MUST be a ``geopandas.GeoDataFrame``
        with at least the ``ppm_m`` column + a point-geometry column. The
        ``MethaneExtraction`` contract (``thermography.extract.methane.contract``)
        does NOT currently constrain TDLAS data shape — its ``data`` field
        is typed ``Any`` and the orchestrator forwards it unchanged. This
        head's contract is therefore TIGHTER than the extraction contract:
        TDLAS adoption WILL need an extractor that produces a GeoDataFrame
        (analogous to how the hyperspectral path produces an ndarray of
        column densities). The 75th-follow-up flagged this as forward-
        looking work for the future TDLAS Stage 1 adoption ADR; the
        77th-follow-up landed a typed guard below so the contract mismatch
        surfaces as a clear ``TypeError`` rather than a downstream
        ``AttributeError`` on ``gdf.empty``.
        """
        if gpd is None:
            raise RuntimeError(
                "geopandas is required for TdlasPlumeDetector.predict"
            )

        # 77th-follow-up typed contract guard. Pre-fix the orchestrator
        # would catch an AttributeError ('numpy.ndarray' has no 'empty')
        # silently; the smoke test surfaced this as PASS_WITH_SCAFFOLD_GAP
        # at the 75th-follow-up. The typed error now makes the contract
        # requirement explicit: a future TDLAS extractor MUST produce a
        # GeoDataFrame. Scaffold-mode posture preserved: orchestrator's
        # try/except still catches; smoke test's stage-aware discipline
        # still classifies as PASS_WITH_SCAFFOLD_GAP.
        if not isinstance(gdf, gpd.GeoDataFrame):
            raise TypeError(
                f"TdlasPlumeDetector.predict expects a geopandas.GeoDataFrame "
                f"with 'ppm_m' column + point geometry; got {type(gdf).__name__}. "
                "The MethaneExtraction contract's TDLAS data shape is "
                "currently underconstrained ('data: Any'); future TDLAS Stage 1 "
                "adoption (no ADR exists yet) must define an extractor that "
                "produces a GeoDataFrame. Forward-looking work — see "
                "75th-follow-up + 77th-follow-up + ADR-0015 §'TDLAS scaffold-mode "
                "gap' for the discipline trail."
            )

        if gdf.empty:
            return []

        if "ppm_m" not in gdf.columns:
            raise ValueError("TDLAS GeoDataFrame is missing required 'ppm_m' column")

        # 1) Reproject to UTM zone derived from centroid.
        try:
            utm_crs = gdf.estimate_utm_crs()  # type: ignore[attr-defined]
        except Exception:  # pragma: no cover - older geopandas fallback
            # TODO: hand-derive UTM zone from centroid lat/lon.
            logger.warning(
                "gdf.estimate_utm_crs() unavailable; falling back to EPSG:3857 "
                "(Web Mercator) which distorts eps in metres."
            )
            utm_crs = "EPSG:3857"

        projected = gdf.to_crs(utm_crs)

        xs = projected.geometry.x.to_numpy()
        ys = projected.geometry.y.to_numpy()
        ppm_m = projected["ppm_m"].to_numpy().astype(np.float64)

        # 2) Feature stack.
        features = np.column_stack(
            [xs, ys, np.log10(np.maximum(ppm_m, 0.0) + 1e-6)]
        )

        # 3) Cluster.
        labels = DBSCAN(eps=self.eps, min_samples=self.min_samples).fit_predict(
            features
        )

        detections: list[MethaneDetection] = []
        for label in sorted(set(labels)):
            if label < 0:
                continue  # DBSCAN noise label.
            mask = labels == label
            cluster_xs = xs[mask]
            cluster_ys = ys[mask]
            cluster_ppm = ppm_m[mask]
            n_points = int(mask.sum())

            # 4) Convex hull in projected space.
            try:
                hull_proj = MultiPoint(
                    list(zip(cluster_xs, cluster_ys))
                ).convex_hull
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(
                    "Failed to compute convex hull for cluster %d: %s", label, exc
                )
                continue

            # 6) Reproject back to WGS84 *before* building the record.
            hull_gdf = gpd.GeoDataFrame(
                geometry=[hull_proj], crs=utm_crs
            ).to_crs("EPSG:4326")
            geom = hull_gdf.geometry.iloc[0]
            if not isinstance(geom, Polygon):
                # 1- or 2-point cluster -> Point/LineString. Buffer minimally to
                # carry through as a polygon, otherwise leave to caller.
                try:
                    geom = geom.buffer(1e-6)
                except Exception:  # pragma: no cover
                    continue

            # 5) Confidence — UNCALIBRATED.
            conf = float(np.clip(n_points / (n_points + 5.0), 0.0, 1.0))

            cluster_stats = {
                "lat": float(hull_gdf.geometry.iloc[0].centroid.y),
                "lon": float(hull_gdf.geometry.iloc[0].centroid.x),
                "score": conf,
                "method": "tdlas_dbscan_centroid",
                "mean_ppm_m": float(cluster_ppm.mean()),
                "max_ppm_m": float(cluster_ppm.max()),
                "point_count": n_points,
            }

            detections.append(
                MethaneDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    sensor_type="tdlas",
                    geometry=geom,
                    confidence=conf,
                    model_version=model_version,
                    extraction_provenance=extraction_provenance,
                    back_traced_source_candidates=[cluster_stats],
                )
            )

        return detections


__all__ = ["TdlasPlumeDetector"]
