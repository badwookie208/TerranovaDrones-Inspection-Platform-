# Agriculture extraction

Radiometric and spectral extraction for the agriculture domain. Mirrors the
substation module's multi-modality / single-contract shape but extracts
per-band reflectance and vegetation indices, not Celsius.

## Why this lives under `thermography/`

Despite the package name, the `thermography` agent owns radiometric
extraction in general — including spectral calibration to reflectance. The
agriculture module's "physical quantities" are per-pixel reflectance and
the standard vegetation indices (NDVI, NDRE, GNDVI, SAVI, MCARI). The
agronomic interpretation (e.g. "this NDVI block triggers a tissue test")
lives downstream in cv-ml; this module is calibration + units + provenance.

## Three modalities, one contract

| Modality        | data shape                                            | units allow-list                                                  |
|-----------------|-------------------------------------------------------|-------------------------------------------------------------------|
| `multispectral` | `dict[band_name, (H, W) float32]` + optional VIs       | `reflectance`, `radiance_w_per_m2_sr_nm`, `celsius` (Altum), `unitless` |
| `hyperspectral` | `{"cube": (H, W, B) f32, "wavelengths_nm": (B,) f32}` | `reflectance`, `radiance`, `nm`                                   |
| `rgb`           | `{"red": (H, W), "green": (H, W), "blue": (H, W)}`    | `uint8`, `linear`                                                 |

`units` is a per-key dict that mirrors `data`'s keys exactly. cv-ml branches
on `modality` for the data-shape contract and on each `units[k]` for the
per-key semantics.

## Band-name vocabulary

cv-ml should never read EXIF / per-camera band-order; it reads band names.
This module owns the per-camera band-order LUT (`CAMERA_BAND_ORDER` in
`multispectral.py`). Vendor-specific extras (e.g. Sentera 6X's NDVI-blue)
are passed through with their vendor name and ignored by VI math.

| Camera                          | Band order in ortho                                                  |
|---------------------------------|----------------------------------------------------------------------|
| MicaSense RedEdge-MX            | `blue, green, red, nir, red_edge`                                    |
| MicaSense RedEdge-P             | `blue, green, red, nir, red_edge, panchromatic`                      |
| MicaSense Altum                 | `blue, green, red, nir, red_edge, thermal`                           |
| MicaSense Altum-PT              | `blue, green, red, nir, red_edge, panchromatic, thermal`             |
| DJI Mavic 3 Multispectral (M3M) | `green, red, red_edge, nir` (RGB module is a sibling product)        |
| Sentera 6X                      | `blue, green, red, red_edge, nir, ndvi_blue`                         |

A DJI M3M ortho will emit NDVI, GNDVI, SAVI, NDRE, MCARI:
- NDVI / SAVI: need `nir, red` -> present (yes)
- NDRE: needs `nir, red_edge` -> present (yes)
- GNDVI: needs `nir, green` -> present (yes)
- MCARI: needs `red_edge, red, green` -> present (yes)

A RedEdge-MX ortho will emit all five. A hypothetical four-band camera with
no red-edge would skip NDRE and MCARI automatically — `compute_standard_vis`
silently drops indices whose required bands are missing.

## Vegetation index math

Real implementations in `vi.py`. Formulas:

| Index  | Formula                                                                  | Notes                                                |
|--------|--------------------------------------------------------------------------|------------------------------------------------------|
| NDVI   | `(NIR - RED) / (NIR + RED + eps)`                                        | Range [-1, 1]; saturates above LAI ~3                |
| NDRE   | `(NIR - RE) / (NIR + RE + eps)`                                          | Range [-1, 1]; in-season N status                    |
| GNDVI  | `(NIR - GREEN) / (NIR + GREEN + eps)`                                    | Range [-1, 1]; less atmospheric-haze sensitive       |
| SAVI   | `((NIR - RED) / (NIR + RED + L + eps)) * (1 + L)`                        | L=0.5 default; better than NDVI at low canopy cover  |
| MCARI  | `((RE - R) - 0.2 * (RE - G)) * (RE / (R + eps))`                         | Daughtry 2000; less LAI-sensitive than NDRE          |

## Panel-reference reflectance retrieval (multispectral / hyperspectral)

For each band `b`:

```
reflectance(b)[y, x] = (capture_DN(b)[y, x] / panel_DN(b)) * panel_reflectance_value(b)
```

Pre- and post-survey panel captures are blended weighted by time-from-
midpoint. When a DLS log is present, per-frame irradiance is normalised
against the panel-capture irradiance before the division — this is the
standard MicaSense workflow and the only correct path when survey duration
exceeds a few minutes or thin cloud drifts through.

If the panel capture is missing, `panel_reflectance_missing` fires (blocking)
and no reflectance retrieval is emitted. If the panel capture is more than
`PANEL_REFLECTANCE_STALE_SECONDS = 300` seconds from the survey midpoint,
`panel_reflectance_stale` fires (non-blocking) and the extractor still
emits but with the staleness in `extractor_params`.

## Quality flags

See `quality.QUALITY_FLAGS` for the full enum. Blocking flags:

- `solar_irradiance_unstable` (survey-level — DLS CoV > 10 %)
- `panel_reflectance_missing` (multispectral / hyperspectral only)
- `wind_too_high` (> 5 m/s, leaves rolling)
- `saturated`
- `nuc_stale`
- `wavelength_cal_stale` (hyperspectral only)
- `rtk_lost`

Non-blocking but worth surfacing:

- `solar_elevation_too_low`, `solar_irradiance_unknown`
- `gsd_too_coarse_for_plant_count` (> 2.5 cm/px), `gsd_too_coarse_for_index_block` (> 10 cm/px)
- `growth_stage_unknown` / `growth_stage_too_early` (BBCH < 12) / `growth_stage_too_late` (BBCH > 89)
- `crop_type_unknown`, `field_context_incomplete`
- `ambient_too_cold`, `rh_too_high`
- `panel_reflectance_stale`
- `camera_model_mismatch` (EXIF / calibration disagreement)
- `motion_blur`, `gps_dropout`, `imu_glitch`
- `data_classification_default` (compliance default applied; non-blocking — safe behaviour)

## Compliance: farmer data classification

Every extraction carries `provenance["data_classification"]`:

- `farmer_confidential` (default, safest) — per-farm yield / vigor maps
- `aggregated_anonymized` — for cohort benchmark dashboards
- `public` — research plots with operator consent

When the caller omits the classification, the contract's `__post_init__`
applies the safe default via `setdefault` and the extractor raises the
non-blocking `data_classification_default` flag so the compliance scrub can
prompt the operator to confirm.

## Definition of done (for v1)

- [x] Contract types and post-init validation (M5 dict snapshot applied)
- [x] Per-modality extractor skeletons with vendor SDK calls stubbed
- [x] Quality flag enumeration with blocking subset
- [x] Real VI implementations (NDVI, NDRE, GNDVI, SAVI, MCARI + composite)
- [ ] Vendor SDK bindings (rasterio multi-band, MicaSense, BaySpec, etc.)
- [ ] Panel-reference implementation (multispectral + hyperspectral)
- [ ] Survey-level DLS-variance check wiring
- [ ] First end-to-end test on a captured field
