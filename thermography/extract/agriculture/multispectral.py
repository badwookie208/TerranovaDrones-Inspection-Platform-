"""
Multispectral agriculture extraction.

Inputs
------
Two acquisition modes are supported:

- **Stitched multispectral ortho** from a drone sweep. This is the
  production path for ~90% of multispectral ag work: the field crew flies
  the field, Pix4D Fields / Agisoft / Terra stitches the per-band frames
  into a multi-band GeoTIFF (one band per spectral channel, optionally a
  thermal band on Altum), then ``extract_multispectral_ortho`` yields
  per-tile (1024x1024 with 64-px overlap), mirroring the solar ortho
  extractor pattern. The math is done at extraction time only when the
  ortho was NOT panel-referenced upstream; if it was, the bands are read
  through unchanged and the panel-reference math is a no-op.

- **Per-frame multispectral** (rarer — most ag work is on stitched
  orthos because per-frame band alignment is fiddly and stitching tools
  do it well). ``extract_multispectral_frame`` consumes pre-aligned
  per-band frames from one capture instant; if upstream alignment is not
  available, the function raises ``NotImplementedError`` (we do NOT do
  band alignment here — that is the photogrammetry pipeline's job).

Both yield ``AgricultureExtraction`` with ``modality="multispectral"``,
per-band reflectance arrays plus computed vegetation indices in
``data``, and per-key ``units`` mirroring ``data``.

Decisions baked into this module
--------------------------------
- **Panel-reference reflectance retrieval**. The calibration reflectance
  panel (MicaSense CRP2, Spectralon CRP, or vendor equivalent) is captured
  before AND after the survey; the operator points the camera at the panel
  for a few frames, the DLS records irradiance, and we compute per-band
  ``panel_DN`` arrays. Per-band reflectance is then::

      reflectance(b) = (DN(b) / panel_DN(b)) * panel_reflectance_value(b)

  Where the DLS shows strong drift between pre / post panel captures we
  blend them weighted by time-from-survey-midpoint. The blending logic is
  in ``_compute_panel_reference`` (stubbed).

- **Vegetation indices computed inline**. After per-band reflectance is
  retrieved we call ``vi.compute_standard_vis`` to attach NDVI / NDRE /
  GNDVI / SAVI / MCARI to ``data``. Indices for which the required bands
  are absent are silently skipped (a DJI M3M ortho with no red-edge will
  emit NDVI / GNDVI / SAVI but skip NDRE / MCARI).

- **Tile size 1024 x 1024 with 64 px overlap**. Mirror the solar ortho
  extractor pattern: 1024 keeps a several-row swath in one tile at typical
  2-5 cm/px ortho GSD, batch-friendly for GPU inference, and the 64-px
  overlap preserves between-tile detection context for plant-count /
  weed-mapping models.

- **Band-name vocabulary by camera_model**. The camera_model string in
  the calibration record drives a band-order lookup table (below). cv-ml
  should treat any band name not in ``MULTISPECTRAL_CANONICAL_BANDS`` as
  a vendor-specific extra and ignore it for index math. See README.md
  "Band-name vocabulary".

- **Thermal-on-Altum is auxiliary, not primary**. When ``"thermal"`` is
  present in the band dict we emit it as ``units["thermal"] = "celsius"``,
  but no analogous calibration / NUC correction is done here — Altum's
  on-board NUC + factory cal is trusted. If the operator wants Level III
  thermography on an Altum capture, they should fly an M30T sweep too;
  the Altum thermal is for "is anything weird here, agronomically" only.

What this module does NOT do
----------------------------
- Band alignment (photogrammetry / stitching pipeline owns).
- Atmospheric correction beyond the panel-reference step (the per-band
  panel-reference absorbs broadband atmospheric attenuation; finer
  corrections are out of scope at v1).
- Mosaic stitching from per-frame multispectral (photogrammetry owns).
- Crop / weed / disease classification (cv-ml owns).
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

try:  # pragma: no cover
    import rasterio
    from rasterio.windows import Window
except Exception:  # pragma: no cover
    rasterio = None  # type: ignore[assignment]
    Window = None  # type: ignore[assignment]

from .contract import (
    AgAmbient,
    AgCapturePose,
    AgFieldContext,
    AgricultureExtraction,
    MULTISPECTRAL_CANONICAL_BANDS,
)
from . import quality
from . import vi as vi_module


__version__ = "0.1.0"

logger = logging.getLogger(__name__)


# ---- Tuning knobs (move to YAML once first dataset lands) -----------------

DEFAULT_TILE_SIZE: int = 1024
DEFAULT_TILE_OVERLAP: int = 64
DEFAULT_SAVI_L: float = 0.5

# Reflectance plausibility — outside this we mask the pixel. 0..1 nominal;
# we allow a small over-range because well-illuminated NIR on snow / bright
# bare soil can legitimately tip > 1.0 with this calibration approach.
REFLECTANCE_VALID_MIN: float = -0.05
REFLECTANCE_VALID_MAX: float = 1.50


# ---- Camera band-order LUT -----------------------------------------------

# Per ``camera_model`` (lowercased substring match), the canonical band-name
# order as it appears in the multi-band ortho written by the photogrammetry
# tool. The extractor reads bands by name -> index using this table; cv-ml
# never needs to know the per-camera order.
#
# Source: vendor manuals current as of 2026 H1. Update with care — a
# band-order regression here silently corrupts every downstream index.
CAMERA_BAND_ORDER: dict[str, tuple[str, ...]] = {
    # MicaSense RedEdge-MX / RedEdge-MX Blue (the classic 5-band camera).
    "rededge-mx":   ("blue", "green", "red", "nir", "red_edge"),
    "rededge_mx":   ("blue", "green", "red", "nir", "red_edge"),

    # MicaSense RedEdge-P — adds a panchromatic band for pan-sharpening.
    "rededge-p":    ("blue", "green", "red", "nir", "red_edge", "panchromatic"),
    "rededge_p":    ("blue", "green", "red", "nir", "red_edge", "panchromatic"),

    # MicaSense Altum — RedEdge-MX-like bands plus an LWIR thermal band.
    "altum":        ("blue", "green", "red", "nir", "red_edge", "thermal"),

    # MicaSense Altum-PT — Altum plus panchromatic for pan-sharpening.
    "altum-pt":     ("blue", "green", "red", "nir", "red_edge", "panchromatic", "thermal"),

    # DJI Mavic 3 Multispectral (M3M) — green / red / red-edge / NIR + a
    # separate RGB module (RGB ortho usually emitted as a sibling product).
    "m3m":          ("green", "red", "red_edge", "nir"),
    "mavic3m":      ("green", "red", "red_edge", "nir"),

    # Sentera 6X — six narrowband channels. NDVI-blue + the standard five.
    "sentera-6x":   ("blue", "green", "red", "red_edge", "nir", "ndvi_blue"),
}


def _resolve_band_order(camera_model: str) -> tuple[str, ...]:
    """Look up the camera's band order. Substring match on lowercased model."""
    key = (camera_model or "").lower()
    for k, order in CAMERA_BAND_ORDER.items():
        if k in key:
            return order
    raise ValueError(
        f"Unknown camera_model={camera_model!r}; not in CAMERA_BAND_ORDER. "
        f"Add the band order to the LUT before extracting."
    )


# ---- Public params --------------------------------------------------------


@dataclass
class MultispectralExtractionParams:
    """Operator-supplied params for one multispectral mission's extraction."""

    tile_size_px: int = DEFAULT_TILE_SIZE
    tile_overlap_px: int = DEFAULT_TILE_OVERLAP
    compute_indices: tuple[str, ...] = ("ndvi", "ndre", "gndvi", "savi", "mcari")
    savi_L: float = DEFAULT_SAVI_L
    output_dtype: str = "float32"

    # If True, treat the ortho's already-panel-referenced reflectance as
    # authoritative and skip the panel-DN division. False forces extraction-
    # time panel referencing (caller must supply panel image + values).
    ortho_is_already_reflectance: bool = True


# ---- Public API -----------------------------------------------------------


# ---------------------------------------------------------------------------
# Ortho window iteration
#
# ⛔ These six helpers did not exist. The extractor's TODO named them and the
# body raised, so `tnv agriculture` died after ZERO extractions and no
# agriculture run had ever completed. The stub pointed at
# `solar.ortho.extract_tiles` as the reference pattern -- which is ITSELF a
# stub that nothing calls, because solar ships through its per-frame R-JPEG
# path. There was no working ortho-tile extractor anywhere in the repo, so
# this is the first one rather than a copy of one.
# ---------------------------------------------------------------------------


def _iter_tile_windows(width: int, height: int, tile_px: int, overlap_px: int):
    """Yield ``(col_off, row_off, w, h)`` tiles covering the raster.

    Overlap is on the LEADING edge of each step so the final tile is clamped
    to the raster rather than running past it -- a window that extends beyond
    the image reads as a partial array and silently shrinks the denominator of
    every mean computed from it.
    """
    if tile_px <= 0:
        raise ValueError("tile_size_px must be positive, got %r" % tile_px)
    step = max(1, tile_px - max(0, overlap_px))
    for row_off in range(0, height, step):
        for col_off in range(0, width, step):
            w = min(tile_px, width - col_off)
            h = min(tile_px, height - row_off)
            if w <= 0 or h <= 0:
                continue
            yield (col_off, row_off, w, h)


def _read_window_bands(src, window, band_order: "list[str]") -> dict:
    """Read one window as ``{band_name: 2-D float32 array}``.

    ``band_order`` maps the file's 1-based band indices to canonical names.
    Bands the file does not carry are simply absent from the result -- the
    caller decides whether their absence matters, because which indices are
    computable depends on which bands exist (NDVI needs NIR; ExG does not).

    Nodata is converted to NaN rather than left at its sentinel. A nodata
    value of 0 read as reflectance 0 would drag every mean toward zero and
    look like crop stress.
    """
    import numpy as _np
    from rasterio.windows import Window

    win = Window(window[0], window[1], window[2], window[3])
    out: dict = {}
    for idx, name in enumerate(band_order, start=1):
        if idx > src.count:
            break
        arr = src.read(idx, window=win).astype("float32")
        nodata = src.nodatavals[idx - 1] if idx - 1 < len(src.nodatavals) else None
        if nodata is not None:
            arr = _np.where(arr == _np.float32(nodata), _np.nan, arr)
        out[name] = arr
    return out


def _apply_panel_reference(bands: dict, panel_reference_per_band: dict) -> dict:
    """Scale raw DN to reflectance using the panel reference, per band.

    Bands with no panel entry are returned UNCHANGED rather than scaled by a
    borrowed factor -- mixing calibrated and uncalibrated bands inside one
    index is worse than leaving the index uncalibrated, because the result
    looks like a reflectance and is not one.
    """
    if not panel_reference_per_band:
        return bands
    out = dict(bands)
    for name, arr in bands.items():
        ref = panel_reference_per_band.get(name)
        if ref:
            out[name] = arr / float(ref)
    return out


def _window_bounds(transform, window) -> tuple:
    """``(west, south, east, north)`` in the ortho's own CRS."""
    from rasterio.windows import Window, bounds as _win_bounds

    return tuple(
        _win_bounds(Window(window[0], window[1], window[2], window[3]), transform)
    )


def _pose_at_tile_centre(
    transform, window, crs, survey_rtk_fix: "bool | None" = None
) -> AgCapturePose:
    """A pose at the tile centre, in WGS84 lat/lon.

    ⚠️ ``alt_m_wgs84`` is 0.0, deliberately. An ortho is a stitched product
    with no single capture altitude, and inventing a plausible one would put a
    number into the record that no instrument produced. Downstream reads scale
    from ``gsd_m_per_px`` -- which IS real, being the ortho's own pixel size.

    ``survey_rtk_fix`` is the operator's RECORDED statement about the survey
    (``[agriculture.calibration].survey_rtk_fix``), not a per-tile
    measurement, because a tile does not have one. ``None`` means unrecorded,
    and the caller raises ``ortho_positional_accuracy_not_recorded`` rather
    than guessing either way.
    """
    west, south, east, north = _window_bounds(transform, window)
    cx, cy = (west + east) / 2.0, (south + north) / 2.0
    lon, lat = cx, cy
    try:
        if crs is not None and crs.to_epsg() != 4326:
            from pyproj import Transformer

            lon, lat = Transformer.from_crs(
                crs, "EPSG:4326", always_xy=True
            ).transform(cx, cy)
    except Exception:  # pragma: no cover - projection unavailable
        logger.warning(
            "could not reproject tile centre to WGS84 from %s; "
            "emitting native coordinates", crs,
        )
    return AgCapturePose(
        lat=float(lat), lon=float(lon),
        alt_m_wgs84=0.0, yaw=0.0, pitch=-90.0, roll=0.0,
        rtk_fix=bool(survey_rtk_fix),
    )


def _ortho_capture_midpoint(src):
    """Survey midpoint from the ortho's own tags, or None.

    ⛔ Returns None when the tag is absent rather than substituting "now".
    The midpoint gates the panel-capture staleness check; a wrong-but-present
    timestamp would make that check pass on exactly the surveys it exists to
    catch.
    """
    from datetime import datetime, timezone

    tags = src.tags() or {}
    for key in ("SURVEY_MIDPOINT_UTC", "TIFFTAG_DATETIME", "ACQUISITIONDATETIME"):
        raw = tags.get(key)
        if not raw:
            continue
        for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
                    "%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                dt = datetime.strptime(str(raw).strip(), fmt)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


def extract_multispectral_ortho(
    *,
    ortho_path: str | Path,
    panel_reflectance_image_path: Optional[str | Path],
    ambient: AgAmbient,
    field_context: AgFieldContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    data_classification: Optional[str] = None,
    params: Optional[MultispectralExtractionParams] = None,
) -> Iterator[AgricultureExtraction]:
    """Yield per-tile multispectral extractions over a stitched ortho.

    Parameters
    ----------
    ortho_path : Path
        Multi-band stitched ortho GeoTIFF. Band order is looked up from
        ``calibration["camera_model"]`` via ``CAMERA_BAND_ORDER``.
    panel_reflectance_image_path : Path | None
        Path to a calibration reflectance panel capture taken before /
        after the survey. None raises ``panel_reflectance_missing``
        (blocking).
    ambient : AgAmbient
        Environmental record.
    field_context : AgFieldContext
        Agronomic context (crop type, growth stage, etc.).
    calibration : dict
        See contract docstring. Multispectral requires panel-reference
        + DLS keys.
    tenant_id, site_id, mission_id : str
        Working-agreement #2 isolation IDs.
    data_classification : str | None
        ``"farmer_confidential" | "aggregated_anonymized" | "public"``.
        None applies the safe default and raises the non-blocking
        ``data_classification_default`` flag.
    params : MultispectralExtractionParams | None
        Override defaults.

    Yields
    ------
    AgricultureExtraction
        One per tile.

    Notes
    -----
    - The vendor SDK read of multi-band windows is stubbed below — the
      dispatch + band-name-to-index logic is wired so the extractor's shape
      is testable.
    - Vegetation indices are attached to ``data`` only for the indices for
      which all required bands are present in the ortho.
    """
    params = params or MultispectralExtractionParams()
    ortho_path = Path(ortho_path)
    panel_path = (
        Path(panel_reflectance_image_path)
        if panel_reflectance_image_path is not None
        else None
    )

    # SHA the inputs for audit.
    raw_sha256: dict[str, str] = {str(ortho_path): _sha256(ortho_path)}
    if panel_path is not None:
        raw_sha256[str(panel_path)] = _sha256(panel_path)

    # Resolve camera band order.
    camera_model = calibration.get("camera_model", "")
    band_order = _resolve_band_order(camera_model)

    # Panel-reference computation. Stubbed read; the blending math is
    # outlined for the implementer.
    panel_reflectance_values = calibration.get("panel_reflectance_values") or {}
    panel_capture_timestamp_utc = calibration.get("panel_capture_timestamp_utc")
    panel_reference_per_band: dict[str, "np.ndarray"] = {}
    if panel_path is not None and not params.ortho_is_already_reflectance:
        try:
            panel_reference_per_band = _compute_panel_reference(
                panel_path,
                band_order=band_order,
                panel_reflectance_values=panel_reflectance_values,
                dls_log=calibration.get("dls_irradiance_w_per_m2_per_band"),
            )
        except NotImplementedError:
            logger.warning(
                "Panel-reference SDK binding not wired; panel_path=%s. "
                "Yielding tiles with raw DN — downstream MUST treat as "
                "uncalibrated.", panel_path,
            )
            panel_reference_per_band = {}

    # data_classification default tracking — extractor knows whether the
    # safe default was applied so the non-blocking flag can fire.
    dc_default_applied = data_classification is None
    effective_dc = data_classification or "farmer_confidential"

    # Open the ortho. Stub the rasterio binding but write the dispatch.
    # Mirror solar's pattern: import rasterio inside the function so the
    # package stays importable without it.
    if rasterio is None:
        raise NotImplementedError(
            "rasterio binding required for multispectral ortho read — "
            "install rasterio and re-invoke."
        )

    with rasterio.open(ortho_path) as src:
        crs = src.crs
        transform = src.transform
        # The ortho's own pixel size IS the GSD -- measured, not derived from
        # an altitude. This is the quantity every downstream scale decision
        # should use.
        gsd = float(abs(transform.a))
        survey_midpoint = _ortho_capture_midpoint(src)
        crs_str = crs.to_string() if crs is not None else None

        # What the operator recorded about the survey's positioning. Absent
        # is a distinct state from False and must not collapse into it.
        survey_rtk_fix = calibration.get("survey_rtk_fix")

        emitted = 0
        for window in _iter_tile_windows(
            src.width, src.height,
            params.tile_size_px, params.tile_overlap_px,
        ):
            bands = _read_window_bands(src, window, list(band_order))
            if not bands:
                continue
            if panel_reference_per_band:
                bands = _apply_panel_reference(bands, panel_reference_per_band)

            # Only indices whose inputs are present. Asking for NDVI on a
            # camera with no NIR must yield NOTHING for NDVI, not a number
            # computed from a substituted band.
            vis = vi_module.compute_standard_vis(
                bands, indices=params.compute_indices, savi_L=params.savi_L,
            )

            data = {**bands, **vis}
            units = _build_units_dict(bands, vis)
            pose = _pose_at_tile_centre(
                transform, window, crs, survey_rtk_fix=survey_rtk_fix,
            )
            flags = quality.collect_frame_flags(
                pose=pose,
                ambient=ambient,
                field_context=field_context,
                calibration=calibration,
                provenance={"data_classification": effective_dc},
                modality="multispectral",
                gsd_m_per_px=gsd,
                panel_image_path=str(panel_path) if panel_path else None,
                panel_capture_timestamp_utc=panel_capture_timestamp_utc,
                survey_midpoint_utc=survey_midpoint,
                data_classification_default_applied=dc_default_applied,
            )
            if survey_rtk_fix is None:
                # Replaces the `rtk_lost` this path used to emit, which
                # asserted a fix had been lost when none was ever reported.
                flags = [f for f in flags if f != "rtk_lost"]
                flags = list(flags) + ["ortho_positional_accuracy_not_recorded"]
            if not panel_reference_per_band and not params.ortho_is_already_reflectance:
                # The panel binding is unimplemented, so these are raw DN.
                # Saying so is the difference between an uncalibrated index
                # and an index that claims to be reflectance-derived.
                flags = list(flags) + ["panel_reference_unavailable_raw_dn"]

            emitted += 1
            yield AgricultureExtraction(
                modality="multispectral",
                data=data,
                units=units,
                capture_timestamp_utc=survey_midpoint,
                capture_pose=pose,
                gsd_m_per_px=gsd,
                ambient=ambient,
                field_context=field_context,
                calibration=dict(calibration),
                crs=crs_str,
                geotransform=tuple(transform)[:6],
                tile_bounds=_window_bounds(transform, window),
                quality_flags=sorted(set(flags)),
                provenance={
                    "raw_paths": [str(ortho_path)]
                    + ([str(panel_path)] if panel_path else []),
                    "raw_sha256": _sha256(ortho_path),
                    "extractor_version": __version__,
                    "extractor_params": {
                        "tile_size_px": params.tile_size_px,
                        "tile_overlap_px": params.tile_overlap_px,
                        "compute_indices": list(params.compute_indices),
                        "savi_L": params.savi_L,
                        "ortho_is_already_reflectance":
                            params.ortho_is_already_reflectance,
                        "band_order": list(band_order),
                        "panel_reference_applied": bool(panel_reference_per_band),
                    },
                    "model_version": None,
                    "tenant_id": tenant_id,
                    "site_id": site_id,
                    "mission_id": mission_id,
                    "data_classification": effective_dc,
                },
            )

        if emitted == 0:
            # An ortho that produced no tile is a broken input, not an empty
            # field. Saying nothing here would let a zero-extraction run read
            # as "we looked and there was nothing".
            raise ValueError(
                "multispectral ortho %s yielded no tiles (%dx%d, %d band(s), "
                "tile_size_px=%d). Check the raster is not empty and that "
                "band_order matches the file."
                % (ortho_path, src.width, src.height, src.count,
                   params.tile_size_px)
            )


def extract_multispectral_frame(
    *,
    image_paths_per_band: dict[str, str | Path],
    panel_reflectance_image_path: Optional[str | Path],
    ambient: AgAmbient,
    field_context: AgFieldContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    data_classification: Optional[str] = None,
    params: Optional[MultispectralExtractionParams] = None,
) -> Iterator[AgricultureExtraction]:
    """Yield one ``AgricultureExtraction`` per per-frame multispectral capture.

    Parameters
    ----------
    image_paths_per_band : dict[str, Path]
        One per-band image path per canonical band name. The bands MUST be
        already aligned spatially — this function does not perform inter-
        band registration (the photogrammetry pipeline does).

    Other parameters mirror ``extract_multispectral_ortho``.

    Notes
    -----
    Rarely used in production — most ag work is on stitched orthos. Kept
    here for the in-field debug workflow where the operator wants to spot-
    check a single capture before letting the stitcher run.
    """
    params = params or MultispectralExtractionParams()
    panel_path = (
        Path(panel_reflectance_image_path)
        if panel_reflectance_image_path is not None
        else None
    )

    paths = {b: Path(p) for b, p in image_paths_per_band.items()}
    raw_sha256: dict[str, str] = {str(p): _sha256(p) for p in paths.values()}
    if panel_path is not None:
        raw_sha256[str(panel_path)] = _sha256(panel_path)

    # Validate band names against the canonical vocabulary.
    unknown = set(paths) - set(MULTISPECTRAL_CANONICAL_BANDS)
    if unknown:
        logger.warning(
            "Per-frame multispectral received non-canonical band names: %s",
            sorted(unknown),
        )

    dc_default_applied = data_classification is None
    effective_dc = data_classification or "farmer_confidential"

    # TODO: implement
    #   1. Read each per-band image to a float32 array (stubbed SDK call).
    #   2. Verify all bands share the same (H, W) — raise if not.
    #   3. Build / apply panel reference.
    #   4. Compute VIs.
    #   5. Assemble and yield AgricultureExtraction.
    raise NotImplementedError(
        "Per-frame multispectral band read requires camera-vendor SDK binding "
        "(MicaSense `micasense.image` / DJI Thermal SDK / Sentera FieldAgent "
        "API). Band alignment must be done upstream — this function refuses "
        "to align bands."
    )
    yield  # pragma: no cover


# ---- Internal helpers (stubs except where math is trivial) ---------------


def _compute_panel_reference(
    panel_image_path: Path,
    *,
    band_order: tuple[str, ...],
    panel_reflectance_values: dict,
    dls_log: Optional[dict],
) -> dict:
    """Return per-band panel reference arrays for reflectance retrieval.

    Algorithm outline:
      1. Read the panel capture file (a normal multispectral frame pointing
         at the calibration panel).
      2. For each band, extract the median DN over the panel ROI (the
         operator usually outlines the panel pixels in the capture metadata
         OR we run a simple bright-region segmenter — see README).
      3. The per-band reference is::
            ref(b) = panel_median_DN(b) / panel_reflectance_value(b)
         so that per-pixel reflectance is ``DN / ref``.
      4. If pre AND post panel captures exist, blend weighted by time
         distance from the survey midpoint.
      5. If a DLS log is present, scale each frame's DN by the ratio of
         its DLS reading to the panel-capture DLS reading before the
         division (the standard MicaSense workflow).
    """
    # TODO: implement
    raise NotImplementedError(
        "Panel-reference reflectance retrieval requires multispectral image "
        "read binding (MicaSense `micasense.image.Image` / similar). "
        "See README for the algorithm outline."
    )


def _build_units_dict(
    bands: dict, vis: dict, *, thermal_band_name: str = "thermal"
) -> dict[str, str]:
    """Assemble the per-key units dict for an AgricultureExtraction.

    - Bands -> "reflectance"
    - Indices -> "unitless"
    - Thermal-on-Altum band -> "celsius"
    """
    units: dict[str, str] = {}
    for name in bands:
        if name == thermal_band_name:
            units[name] = "celsius"
        else:
            units[name] = "reflectance"
    for name in vis:
        units[name] = "unitless"
    return units


def _sha256(path: Path) -> str:
    """Stream-hash a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "MultispectralExtractionParams",
    "extract_multispectral_ortho",
    "extract_multispectral_frame",
    "DEFAULT_TILE_SIZE",
    "DEFAULT_TILE_OVERLAP",
    "DEFAULT_SAVI_L",
    "REFLECTANCE_VALID_MIN",
    "REFLECTANCE_VALID_MAX",
    "CAMERA_BAND_ORDER",
]
