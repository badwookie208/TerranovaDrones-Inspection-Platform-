# thermography/extract/methane

Methane radiometric extraction. Takes raw drone sensor data and produces
calibrated, georeferenced, model-ready output for `cv-ml` to detect plumes on.

## Files

| File | Purpose |
|---|---|
| `__init__.py` | Public API. Re-exports `MethaneExtraction`, the three `extract_*` entrypoints, and quality enums. |
| `contract.py` | **Canonical data contract** — `MethaneExtraction`, `WindVector`, `CapturePose`. cv-ml imports only from here. |
| `ogi.py` | OGI (cooled MWIR video) extraction. Background subtraction + motion compensation. Yields one `MethaneExtraction` per centre frame. |
| `tdlas.py` | TDLAS / laser methane (ppm-m point measurements) extraction. Yields one `MethaneExtraction` per survey leg, payload is a `GeoDataFrame`. |
| `hyperspectral.py` | SWIR cube CH4 column-density retrieval (matched filter). Yields one `MethaneExtraction` per swath. |
| `quality.py` | Frame-level quality flag detection + `BLOCKING_FLAGS` enum used by cv-ml to skip bad frames. |

## The contract cv-ml relies on

`MethaneExtraction` (see `contract.py`):

- `sensor_type`: `"ogi" | "tdlas" | "hyperspectral"` — branch on this for `data` shape.
- `data`: `np.ndarray (H,W)` for OGI / hyperspectral, `gpd.GeoDataFrame` for TDLAS.
- `units`: one of `ALLOWED_UNITS[sensor_type]`.
- `capture_timestamp_utc`, `capture_pose`, `wind`, `ambient`, `calibration`,
  `quality_flags`, `provenance`.
- `has_blocking_quality_issue()` — convenience for `cv-ml`'s filter.

All fields validated in `__post_init__`. Required-key violations raise at
construction time.

## Algorithmic choices and one-line rationale

- **OGI background subtraction**: temporal-median over a sliding window (default
  31 frames). Rationale: drone OGI surveys hover or slow-orbit; static scene
  cancels, turbulent plume signal survives. Falls back to frame-pair differencing
  on fast platform translation.
- **OGI motion compensation**: gimbal-telemetry homography (primary), ORB
  features (fallback). Rationale: telemetry is free, sub-pixel accurate at low
  parallax, and crucially does not lock onto the plume itself when the
  background is uniform sky (which ORB does).
- **Hyperspectral retrieval**: matched filter with whole-scene robust
  covariance. Rationale: CPU-fast, handles cluttered oil-pad surfaces, doesn't
  require a per-flight solar irradiance reference (we don't have a payload
  pyranometer yet). IMAP-DOAS path stubbed for when that hardware lands.
- **Wind ingestion**: attached at extraction time via fallback chain
  `onboard_anemometer -> nearest_met_station -> hrrr_forecast`. Recorded
  per-extraction with `source` so downstream uncertainty propagation can weight
  it. Missing wind sets `quality_flags=["wind_missing"]`; cv-ml may still
  detect, but flow-rate estimation is gated downstream.
- **Quality gating**: see `quality.BLOCKING_FLAGS`. Hard-blocks include
  `saturated`, `rtk_lost`, `nuc_stale`, `imu_glitch`,
  `reference_cell_check_failed`, `beam_alignment_check_failed`. Soft flags
  (`low_contrast_background`, `humidity_extreme`) propagate but don't block.

## Methane is NOT delta-T

The other thermography pipelines (solar, substation) report a temperature
delta against a reference and classify severity per IEC / NETA. **Methane
extraction here is absorption-based.** There is intentionally:

- no emissivity field on `MethaneExtraction`;
- no reflected apparent temperature;
- no severity tier (severity = `concentration x wind x distance`, computed
  downstream in `thermography/classify/methane.py`, which is not in this
  scaffold).

If you find yourself reaching for `epsilon` or `Trefl` here, stop — wrong
pipeline.

## Status

Scaffold only. Function bodies contain algorithm outlines as comments and raise
`NotImplementedError` at the integration points (vendor SDK reads, raycast
helpers, matched-filter math). Behaviour will be locked once cv-ml writes its
detector against the contract.
