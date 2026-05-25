# Model card: `hyperspectral_plume_detector`

Model version (current stage): `hyperspectral_plume_detector-0.1.0-scaffold`

## Intended use

Robust-background z-score thresholding of methane column-density maps
retrieved from airborne hyperspectral imagery (typically a SWIR push-broom
sensor with downstream retrieval producing ppm-m or mol-per-m^2 per pixel).
Emits one `MethaneDetection` per connected component above the area floor.

Primary use cases:

- Large-area aerial surveys (wide swath, single-pass coverage).
- Background mapping for area sources (landfills, abandoned wells).
- Cross-validation against OGI / TDLAS detections at the same site.

## Out-of-scope use

- Ground-level / handheld leak detection (the retrieval assumes a top-down
  optical path with documented solar / view geometry).
- Real-time detection: the retrieval upstream is too compute-heavy for
  on-aircraft inference at full swath; this detector is post-flight only.
- Anything that needs leak rate without `geo/` providing per-pixel ground
  area. `estimated_leak_rate_kg_hr` is intentionally `None` here.

## Training data

Not a learned model — robust statistical thresholding with parameters
(`config.HYPERSPECTRAL_Z_THRESHOLD`, `config.HYPERSPECTRAL_MIN_PIXELS`)
chosen to match documented retrieval noise statistics. As with the TDLAS
head, hyperparameter selection itself wants documented controlled-release
overflights for grounding.

## Eval data

Documented benchmark target: **Stanford METEC controlled-release dataset**
(METEC has hosted hyperspectral overflights; the eval harness assumes those
captures are co-registered to controlled-release events).

## Metrics

| Sensor       | Metric | Value | Notes |
|--------------|--------|-------|-------|
| Hyperspectral | pixel IoU | TODO post-training | per METEC release rate |
| Hyperspectral | instance F1 @ IoU 0.3 | TODO post-training | Hungarian-matched |
| Hyperspectral | instance precision | TODO post-training | |
| Hyperspectral | instance recall | TODO post-training | |
| Hyperspectral | calibration ECE | TODO post-training | peak-z confidence proxy |

## Known failure modes

- **Water-vapour cross-talk**: methane SWIR absorption features overlap
  partially with water-vapour bands; humid conditions inflate apparent column
  density. Retrieval upstream is supposed to correct for this but residual
  cross-talk shows up as broad low-z false positives.
- **Low SNR over dark targets**: dark surfaces (wet asphalt, fresh burn
  scars, deep water) reflect very little SWIR; the retrieval noise floor
  rises and the z-score is unstable. The `binary_opening` step partially
  mitigates this but cannot recover information that was never measured.
- **BRDF effects on slanted surfaces**: bidirectional reflectance variation
  on south-facing slopes near solar noon mimics column-density structure.
  Flag suspect detections with topographic context downstream.

## Regulatory note

Hyperspectral methane retrievals are accepted as supporting evidence under
EPA OOOOb 40 CFR 60.5371b for super-emitter quantification when paired
with retrieval provenance (wavelength calibration ID, RMSE in nm, retrieval
algorithm version). The contract enforces those fields; this detector
preserves them verbatim.

EPA's third-party notifier certification process (40 CFR 60.5371b(b))
requires the notification to include the quantified emission rate AND
associated 1-σ uncertainty bounds. Hyperspectral retrievals that have
been peer-reviewed and validated against controlled-release data
(Stanford METEC, Carbon Mapper) are the most common acceptable pathway;
unvalidated retrievals are NOT acceptable.

**Consequences of false negatives**: aerial hyperspectral is the highest-
coverage modality and is the most likely to catch super-emitter events
at orphaned / abandoned wells where ground LDAR is impractical. A miss
here is unlikely to be recovered by any other modality on the platform.

**Consequences of false positives**: each false-positive plume triggers
a ground-confirmation OGI pass; cost is bounded but non-trivial because
hyperspectral surveys are typically remote / wide-area and confirmation
requires crew mobilisation.

`-scaffold`-staged detections are blocked from customer-facing deliverables
by `tnv/methane.py`. Promotion follows the same gate as the other heads
(METEC eval + compliance sign-off + ADR).

## Maintainer / contact

TODO — assign before first non-scaffold release.
