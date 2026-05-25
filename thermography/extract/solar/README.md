# thermography/extract/solar

Solar PV thermal radiometric extraction. Takes raw drone thermal data
(per-frame DJI R-JPEG or a validated radiometric orthomosaic) and produces
calibrated, georeferenced, model-ready arrays in degrees Celsius for `cv-ml`
to detect panel-level anomalies on.

This module is a **bridge / canonicalisation layer**, not a from-scratch
reimplementation. It deliberately reuses:

- `tnv.ingest._read_exif` and `tnv.ingest.audit_folder` — EXIF audit gate
  for R-JPEG missions (camera model, emissivity, reflected apparent temp).
- `tnv.validate.validate_ortho` — radiometric ortho validation gate
  (single-band float32 in °C, GSD <= IEC TS 62446-3 limit, value-range
  plausibility).

Severity classification (`tnv/classify.py`) and production-loss estimation
(`tnv/production_loss.py`) live downstream of `cv-ml`; this module does not
import or call them.

## Files

| File | Purpose |
|---|---|
| `__init__.py` | Public API. Re-exports `SolarThermalExtraction`, `extract_rjpeg`, `extract_ortho`, the IEC threshold constants, `QUALITY_FLAGS`, `BLOCKING_FLAGS`. |
| `contract.py` | **Canonical data contract** — `SolarThermalExtraction`, `SolarCapturePose`, `SolarAmbient`, `SolarCalibration`, `SourceType`. cv-ml imports only from here for typing. |
| `rjpeg.py` | DJI R-JPEG per-frame extraction. Yields one `SolarThermalExtraction` per image (full thermal array, no CRS). Wraps the DJI Thermal SDK for the Planck-equation inversion; stubbed with `NotImplementedError` at the SDK call. |
| `ortho.py` | Validated-ortho extraction. Gated by `tnv.validate.validate_ortho` (raises `OrthoValidationError` on fail). Yields 1024 x 1024 tiles with 64-px overlap, each with `crs` + `geotransform` + `tile_bounds`. |
| `quality.py` | `QUALITY_FLAGS`, `BLOCKING_FLAGS`, IEC threshold constants, and `collect_environment_flags(ambient, calibration, gsd)` that emits the matching flag strings per IEC 62446-1 / IEC TS 62446-3. |

## The contract cv-ml relies on

`SolarThermalExtraction` (see `contract.py`):

| Field | Type | Notes |
|---|---|---|
| `source_type` | `"rjpeg_frame" \| "validated_ortho"` | branch on this for spatial-context fields |
| `data` | `np.ndarray (H, W) float32` | calibrated °C, same shape for both paths |
| `crs` | `str \| None` | EPSG string for ortho; `None` for R-JPEG |
| `geotransform` | `tuple[float, ...] \| None` | rasterio-style affine (a,b,c,d,e,f) for ortho tiles |
| `tile_bounds` | `tuple[minx, miny, maxx, maxy] \| None` | precomputed bounds in CRS units (ortho only) |
| `gsd_m_per_px` | `float` | ground sample distance |
| `capture_timestamp_utc` | `datetime` | UTC capture time |
| `capture_pose` | `SolarCapturePose \| None` | R-JPEG only |
| `ambient` | `SolarAmbient` (frozen) | IEC validity gates: irradiance, wind, RH, T |
| `calibration` | `SolarCalibration` (frozen) | ε, Trefl, camera model, calibration ID |
| `quality_flags` | `list[str]` | subset of `QUALITY_FLAGS` |
| `provenance` | `dict` | required: `raw_paths`, `raw_sha256`, `extractor_version`, `extractor_params`, `model_version` (None), `tenant_id`, `site_id`, `mission_id` |

`__post_init__` enforces required-key invariants, non-empty tenant /
site / mission IDs (working agreement #2), and CRS/geotransform/tile_bounds
presence for the ortho path.

`SolarThermalExtraction.has_blocking_quality_issue()` returns True if any
flag is in `BLOCKING_FLAGS`. cv-ml should skip detection on those but still
surface them in the review UI.

## Standards basis

- **IEC 62446-1 §10.2** — irradiance >= 600 W/m^2 and wind <= 4 m/s required
  for a quantitative thermal inspection.
- **IEC TS 62446-3 §6.4** — GSD <= 5 cm/px (3 cm/px preferred) for
  cell-level anomaly detection.
- **IEC TS 62446-3 Annex A** — emissivity 0.85 default for AR-coated PV
  glass; manufacturer-specific values up to ~0.90.
- **IEA PVPS T13-10 §4.3** — emissivity guidance, NUC handling for
  microbolometers.

These are encoded as module constants in `contract.py`
(`IEC_MIN_IRRADIANCE_W_PER_M2`, `IEC_MAX_WIND_M_S`,
`IEC_TS_62446_3_MAX_GSD_M_PER_PX`) and the flag-emission logic in
`quality.collect_environment_flags`. Downstream code MUST import the
constants from here, not redefine them.

## This BRIDGES to tnv/validate.py and tnv/ingest.py

Solar is the one domain where importing from `tnv/` is the right
architectural call. The relationships:

- `ortho.extract_tiles()` calls `tnv.validate.validate_ortho(ortho_path)`
  and raises `OrthoValidationError` if `passed == False`. We never
  duplicate the validator's checks (single-band float32, CRS presence,
  GSD <= IEC limit, value-range plausibility).
- `rjpeg.extract_frame()` reads EXIF via `tnv.ingest._read_exif` (surfaced
  here as the public `read_exif()`). Camera-model recognition uses
  `tnv.ingest.KNOWN_THERMAL_CAMERAS` and `_camera_model_from_exif`. We do
  not duplicate `tnv.ingest.audit_folder` — that audit is a separate gate
  the operator runs before extraction.

We intentionally do NOT import from `tnv/classify.py` or
`tnv/production_loss.py` — those are downstream of cv-ml output.

## Algorithmic choices and one-line rationale

- **R-JPEG inversion via DJI Thermal SDK**: the SDK applies the Planck-equation
  (R, B, F, O) inversion with the operator's `ε`, `Trefl`, `Tair`, `RH`,
  `distance` and returns the per-pixel array in centi-Kelvin -> we convert
  to °C float32. Rationale: vendor-blessed numerical model with the
  per-camera calibration coefficients embedded in each R-JPEG; no
  reimplementation risk.
- **Refuse the 8-bit rendered preview**: if the SDK is missing we raise
  `NotImplementedError` rather than reading the visible JPEG. Reading
  `cv2.imread(thermal.jpg)` and treating pixel values as temperatures is
  the single most common bug in drone thermography pipelines — see the
  Level III thermography brief.
- **Tile size 1024 x 1024 with 64-px overlap**: large enough to fully resolve
  a PV module many times over (1.7 x 1.0 m at 3 cm/px ≈ 57 x 33 px); small
  enough to batch several tiles per GPU forward pass. The 64-px overlap
  preserves module-edge context for detections that straddle a seam.
- **Emissivity default 0.85**: IEC TS 62446-3 Annex A's conservative
  recommendation for AR-coated PV glass. Operator override via
  `site.toml -> [acquisition].emissivity` flows in through
  `SolarCalibration.emissivity`.
- **Reflected apparent temperature default = ambient air temp**: for
  outdoor daytime PV at solar elevation > 30° the sky-radiance
  contribution is small and `Trefl = Tair` is the accepted convention.
  Values within 0.5 °C of 25.0 °C raise `reflected_temp_missing` because
  25.0 °C is the factory default and the operator almost certainly
  forgot to update it.
- **Mission-level ambient + calibration on every extraction**: per-frame
  ambient drift on a single-leg mission is below the IR sensor's noise
  floor; carrying one record across all frames keeps the contract
  uniform between R-JPEG and ortho paths.

## Blocking flag list

`solar.quality.BLOCKING_FLAGS`:

- `irradiance_too_low` (< 600 W/m^2; ΔT signal not trustworthy per IEC 62446-1)
- `wind_too_high` (> 4 m/s sustained; convective cooling washes signal)
- `gsd_too_coarse` (> 5 cm/px; per IEC TS 62446-3)
- `radiometric_validation_failed` (ortho gate failed)
- `saturated` (gain mode wrong; values clipped)
- `nuc_stale` (microbolometer NUC > 5 min ago)
- `rtk_lost` (sub-metre attribution lost)

Non-blocking flags propagate (e.g. `ambient_too_cold`, `ambient_too_hot`,
`emissivity_out_of_range`, `cloud_shadow_transit`,
`partial_module_in_frame`) — the operator may still want to see detector
output for context even if the inspection cannot be billed against the
IEC report.

## Status

Scaffold. Function signatures, dataclass fields, contract invariants, and
quality-flag emission are complete. Function bodies are stubbed at:

- DJI Thermal SDK call in `rjpeg.extract_frame` (`NotImplementedError`).
- GSD computation in `rjpeg._compute_gsd_m_per_px` (DEM lookup pending).
- Pose construction in `rjpeg._pose_from_exif` (DJI XMP namespace mapping).
- Per-tile read body in `ortho.extract_tiles` (rasterio window read).

Behaviour locks once cv-ml writes its detector against the contract.

## Future work

FLIR R-JPEG support (Vue Pro, Boson, T-series) is a future
`thermography/extract/solar/flir_rjpeg.py` using `flirpy`. The contract
type does not change.
