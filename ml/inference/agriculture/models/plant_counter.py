from __future__ import annotations

"""
Plant Counter — RGB density-map regression for stand-count estimation.

Architecture summary
--------------------
Density-map regression is the standard treatment for plant counting and
crowd-counting tasks: the network predicts a per-pixel density value such
that integrating over any region returns the count in that region. This
plays well with row-aware aggregation (operator supplies a row geometry
GeoJSON, we integrate per row).

The scaffold is a tiny CNN tower (no encoder/decoder pyramid yet — the
density-map magnitude in pixels of resolution is generally < 5 px wide
for canopy-stage corn, so wide receptive fields aren't critical until
training).

Weights status
--------------
Untrained. ``from_pretrained`` raises ``NotImplementedError`` per scaffold
rules. See ``ml/cards/agriculture/plant_counter.md`` for the training plan,
dataset candidates (UAV-derived plant-count labels — public TerraSentia /
UAV-PlantCounting derivatives, properly licensed), and held-out-site
protocol.
"""

import logging
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.inference.agriculture._geo import (
    pixel_polygon_to_wgs84,
    polygon_area_in_acres,
)
from ml.inference.agriculture.record import AgricultureDetection


logger = logging.getLogger(__name__)


#: 🔴 THE INTERVAL THIS HEAD USED TO EMIT WAS FABRICATED.
#:
#: It was ``int(round(0.9 * count))`` / ``int(round(1.1 * count))`` -- a
#: hardcoded +/-10% derived from no error distribution at all -- and the model
#: card described it to the reader as "a 95% confidence interval". It reached
#: the customer-facing XLSX / GeoJSON / KML exports.
#:
#: Measured against the GWHD cross-team held-out ground truth:
#:   * empirical coverage 28.6% at tile level, 12.6% at image level;
#:   * 90% of tiles got a ZERO-WIDTH interval, because
#:     ``round(0.9c) == round(1.1c)`` for c <= 4 and the held-out tile mean
#:     is 2.53;
#:   * an interval that actually covered 95% would need to be +/-155%.
#:
#: ⛔ Do NOT replace this with another constant. The honest value is absent:
#: no error distribution has ever been measured for this head, so there is no
#: interval to state. The record fields are Optional and every exporter
#: already handles None. This is the same pattern as #590 / #591 / #612 --
#: reported as measured, never measured -- and the fix there was the same:
#: stop asserting the number, not assert a different one.
#:
#: To restore an interval, measure one: per-tile residuals on a held-out set
#: with the same crop and GSD, then a quantile interval from that
#: distribution, recorded with the population it came from.
_COUNT_INTERVAL_IS_UNMEASURED = None

class PlantCounter(nn.Module):
    """RGB density-map plant counter (scaffold)."""

    def __init__(self, in_channels: int = 3, base_channels: int = 32) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.base_channels = base_channels

        c = base_channels
        self.tower = nn.Sequential(
            nn.Conv2d(in_channels, c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c),
            nn.ReLU(inplace=True),
            nn.Conv2d(c, c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c),
            nn.ReLU(inplace=True),
            nn.Conv2d(c, c * 2, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c * 2),
            nn.ReLU(inplace=True),
            nn.Conv2d(c * 2, c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c),
            nn.ReLU(inplace=True),
        )
        # Density-map head: 1x1 conv to a single channel + ReLU
        # (density values are non-negative).
        self.density_head = nn.Conv2d(c, 1, kernel_size=1)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        if x.ndim != 4:
            raise ValueError(
                f"PlantCounter.forward expected 4D (B,C,H,W), got {x.ndim}D"
            )
        feats = self.tower(x)
        density = F.relu(self.density_head(feats), inplace=False)
        return {"density_map": density}

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "PlantCounter":
        """Load the 0.2.0-candidate GWHD-trained checkpoint by default.

        Bumped from scaffold to candidate on 2026-05-24 after the
        count-aware loss fix retrained the head on GWHD 2021 (wheat-only;
        ~44% count_mae relative to ground-truth mean; honestly not yet
        usable for customer delivery — publishability gate still requires
        -prod; -shadow requires held-out-customer-SITE evaluation).
        See ``ml/cards/agriculture/plant_counter.md`` for full metrics.
        """
        if weights_path is None:
            # parents[4] = repo root: this file is at
            # ml/inference/agriculture/models/plant_counter.py
            # -> .parent = models -> .parent = agriculture -> .parent = inference
            # -> .parent = ml -> .parent = repo_root
            repo_root = Path(__file__).resolve().parents[4]
            weights_path = (
                repo_root
                / "ml"
                / "training"
                / "agriculture"
                / "checkpoints"
                / "plant_counter-0.2.0-candidate.pt"
            )

        weights_path = Path(weights_path)
        if not weights_path.exists():
            raise FileNotFoundError(
                f"plant_counter checkpoint not found at {weights_path}. "
                "Run scripts/train_agriculture_plant_counter_gwhd.py first."
            )

        model = cls(in_channels=3, base_channels=32)
        state = torch.load(weights_path, weights_only=True, map_location="cpu")
        model.load_state_dict(state["model_state_dict"])
        model.eval()
        return model

    # ------------------------------------------------------------------ #
    # Inference adapter                                                   #
    # ------------------------------------------------------------------ #

    def predict(
        self,
        data: dict[str, np.ndarray],
        capture_pose: Any,
        geotransform: Optional[tuple[float, ...]],
        crs: Optional[str],
        gsd_m_per_px: float,
        ambient: Any,
        field_context: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        data_classification: str,
        row_polygon_geojson: Optional[str | Path] = None,
    ) -> list[AgricultureDetection]:
        """Run the density-map head and integrate per row (or per tile).

        Row-aware integration
        ---------------------
        ``row_polygon_geojson`` (optional) is a path to a WGS84 GeoJSON of
        crop-row polygons conforming to
        :func:`geo.rasterise.read_row_polygons_geojson`'s contract. When
        supplied, the density map is rasterised against the per-row pixel
        masks and integrated per row, emitting ONE detection per row
        polygon (geometry = the row polygon in WGS84). If reading or
        rasterising the GeoJSON fails, or if no row pixels overlap the
        tile, the head logs a warning and falls back to whole-tile
        integration — the head MUST NOT raise on row-file problems
        (orchestrator catches but we degrade gracefully).

        Whole-tile fallback
        -------------------
        When no row geometry is provided (or row rasterisation falls back),
        the density map is summed across the whole tile and one
        ``AgricultureDetection`` is emitted whose polygon is the tile bounds
        projected to WGS84. This will over-count when weeds are present —
        documented as a known failure mode on the model card.
        """
        self.eval()

        # 1. Compose RGB input from the canonical RGB keys.
        for k in ("red", "green", "blue"):
            if k not in data:
                raise ValueError(
                    f"PlantCounter.predict: required RGB band {k!r} missing "
                    f"from data (have keys: {sorted(data.keys())}); "
                    "DJI M3M and similar multispectral cameras lack the blue "
                    "band and should be routed to crop-stress not plant-count"
                )

        red = np.asarray(data["red"], dtype=np.float32)
        green = np.asarray(data["green"], dtype=np.float32)
        blue = np.asarray(data["blue"], dtype=np.float32)

        # Normalise uint8 RGB to [0, 1] if appropriate.
        if red.max() > 1.5:
            red = red / 255.0
            green = green / 255.0
            blue = blue / 255.0

        stack = np.stack([red, green, blue], axis=0)
        h, w = stack.shape[1], stack.shape[2]
        x = torch.from_numpy(stack).float().unsqueeze(0)  # (1, 3, H, W)

        with torch.no_grad():
            out = self.forward(x)
        density_map = out["density_map"][0, 0].cpu().numpy()

        # 2. Build the integration polygons.
        crop_type = getattr(field_context, "crop_type", "other")
        bbch = getattr(field_context, "growth_stage_bbch", None)
        growth_stage_label = getattr(field_context, "growth_stage_label", None)
        field_name = getattr(capture_pose, "field_name", None)
        modality = "rgb"

        # 3. Per-row integration path (preferred when row geometry supplied
        #    AND the tile carries a geotransform + crs we can rasterise
        #    against).  Any failure here falls through to whole-tile.
        if (
            row_polygon_geojson is not None
            and geotransform is not None
            and crs is not None
        ):
            try:
                from geo.rasterise import (
                    read_row_polygons_geojson,
                    row_id_per_pixel,
                )

                rows_gdf = read_row_polygons_geojson(row_polygon_geojson)
                row_id_mask = row_id_per_pixel(
                    rows_gdf,
                    geotransform,
                    crs,
                    (h, w),
                )

                unique_ids = [int(rid) for rid in np.unique(row_id_mask) if int(rid) != 0]
                if not unique_ids:
                    logger.warning(
                        "PlantCounter.predict: row_polygon_geojson supplied "
                        "but no row pixels overlap this tile (shape=%s) — "
                        "falling back to whole-tile integration",
                        (h, w),
                    )
                else:
                    per_row_detections: list[AgricultureDetection] = []
                    for rid in unique_ids:
                        try:
                            row_geom = rows_gdf.loc[rid].geometry
                        except KeyError:
                            logger.warning(
                                "PlantCounter.predict: row_id %d present in "
                                "raster but missing from GeoDataFrame index; "
                                "skipping",
                                rid,
                            )
                            continue
                        if row_geom is None or row_geom.is_empty:
                            continue
                        # AgricultureDetection.geometry accepts Polygon | Point.
                        # read_row_polygons_geojson allows MultiPolygon; collapse
                        # to the largest component here so the per-row detection
                        # still emits cleanly (otherwise __post_init__ would
                        # ValueError and the surrounding catch would whole-tile
                        # the entire tile, not just this row).
                        if row_geom.geom_type == "MultiPolygon":
                            row_geom = max(row_geom.geoms, key=lambda g: g.area)
                            logger.debug(
                                "PlantCounter.predict: row_id %d is MultiPolygon; "
                                "using largest component for detection geometry",
                                rid,
                            )

                        pixel_mask = row_id_mask == rid
                        plant_count_row = int(round(float(density_map[pixel_mask].sum())))
                        # Unmeasured -- see _COUNT_INTERVAL_IS_UNMEASURED.
                        lower_row = _COUNT_INTERVAL_IS_UNMEASURED
                        upper_row = _COUNT_INTERVAL_IS_UNMEASURED

                        row_area_acres = polygon_area_in_acres(row_geom)
                        population_per_acre_row: Optional[float] = None
                        if row_area_acres is not None and row_area_acres > 0.0:
                            population_per_acre_row = (
                                float(plant_count_row) / row_area_acres
                            )

                        per_row_detections.append(
                            AgricultureDetection(
                                tenant_id=tenant_id,
                                mission_id=mission_id,
                                site_id=site_id,
                                modality=modality,
                                crop_type=crop_type,
                                geometry=row_geom,
                                head_key="plant_count",
                                confidence=0.3,
                                data_classification=data_classification,
                                model_version=model_version,
                                extraction_provenance=extraction_provenance,
                                field_name=field_name,
                                growth_stage_bbch=bbch,
                                growth_stage_label=growth_stage_label,
                                area_acres=row_area_acres,
                                plant_count=plant_count_row,
                                plant_count_confidence_lower=lower_row,
                                plant_count_confidence_upper=upper_row,
                                population_per_acre=population_per_acre_row,
                            )
                        )
                    if per_row_detections:
                        return per_row_detections
                    logger.warning(
                        "PlantCounter.predict: row rasterisation produced no "
                        "usable per-row detections — falling back to "
                        "whole-tile integration"
                    )
            except (FileNotFoundError, ValueError) as exc:
                logger.warning(
                    "PlantCounter.predict: row_polygon_geojson read/parse "
                    "failed (%s); falling back to whole-tile integration",
                    exc,
                )
            except Exception as exc:
                logger.warning(
                    "PlantCounter.predict: row rasterisation failed (%s); "
                    "falling back to whole-tile integration",
                    exc,
                )
        elif row_polygon_geojson is not None:
            logger.warning(
                "PlantCounter.predict: row_polygon_geojson supplied but "
                "extraction lacks geotransform/crs — cannot rasterise rows; "
                "falling back to whole-tile integration"
            )

        # 4. Whole-tile integration fallback.
        # Project tile corners to WGS84 for the detection polygon.
        tile_polygon_px: list[tuple[float, float]] = [
            (0.0, 0.0),
            (float(w), 0.0),
            (float(w), float(h)),
            (0.0, float(h)),
        ]
        tile_polygon = pixel_polygon_to_wgs84(
            tile_polygon_px,
            geotransform,
            crs,
            pose=capture_pose,
            image_hw=(h, w),
            gsd_m_per_px=gsd_m_per_px,
        )
        if tile_polygon is None:
            logger.warning(
                "PlantCounter.predict: dropped tile-level count — no "
                "geotransform/crs and no pose to project the tile polygon"
            )
            return []

        plant_count = int(round(float(density_map.sum())))
        # Unmeasured -- see _COUNT_INTERVAL_IS_UNMEASURED.
        plant_count_lower = _COUNT_INTERVAL_IS_UNMEASURED
        plant_count_upper = _COUNT_INTERVAL_IS_UNMEASURED
        area_acres = polygon_area_in_acres(tile_polygon)
        population_per_acre: Optional[float] = None
        if area_acres is not None and area_acres > 0.0:
            population_per_acre = float(plant_count) / area_acres

        # Scaffold confidence: explicitly below 0.5 so downstream code routes
        # to human review until the head is trained.
        confidence = 0.3

        detection = AgricultureDetection(
            tenant_id=tenant_id,
            mission_id=mission_id,
            site_id=site_id,
            modality=modality,
            crop_type=crop_type,
            geometry=tile_polygon,
            head_key="plant_count",
            confidence=confidence,
            data_classification=data_classification,
            model_version=model_version,
            extraction_provenance=extraction_provenance,
            field_name=field_name,
            growth_stage_bbch=bbch,
            growth_stage_label=growth_stage_label,
            area_acres=area_acres,
            plant_count=plant_count,
            plant_count_confidence_lower=plant_count_lower,
            plant_count_confidence_upper=plant_count_upper,
            population_per_acre=population_per_acre,
        )
        return [detection]


__all__ = ["PlantCounter"]
