# Model card: `soiling_detector`

Model version (current stage): `soiling_detector-0.1.0-scaffold`

## Intended use

Rule-based statistical detector for broad, low-magnitude warm regions on
solar PV thermal arrays — the signature of soiling (dust accumulation,
bird droppings, leaf litter). Emits `SolarDetection` records with
`head_key="soiling"`, `pattern_hint="random"`, signed `delta_t_c`, and
WGS84 polygon geometry.

This is intentionally not a learned model. The signature is well-defined
("low-pass residual > +1 °C, broad spatial extent, peak residual < 4 °C")
and a rule-based baseline is the correct first step per cv-ml working
agreement #2 ("baseline before fancy"). It is also a clean negative-class
provider for the hotspot head's training data once that lands.

## Out-of-scope use

- Sharp local hotspots — that is `hotspot_unet`'s job. The
  `SOILING_MAX_RESIDUAL_C = 4.0` ceiling explicitly excludes hotspot
  candidates from the soiling channel.
- IEC TS 62446-3 severity classification — single-sourced in
  `tnv/classify.py` (the soiling class is keyed off ΔT and either a
  `"soiling"` hint from the RGB cross-check or the panel-grid lookup).
- RGB cross-check against optical orthos for confirming soiling vs
  vegetation shading — that lives in `ml.inference.solar.rgb` (not
  shipped). For now we emit the thermal candidate and let downstream
  manual review confirm.

## Training data

N/A — rule-based. Thresholds (`SOILING_GAUSSIAN_SIGMA_PX`,
`SOILING_RESIDUAL_THRESHOLD_C`, `SOILING_MIN_AREA_PX`,
`SOILING_MAX_RESIDUAL_C`) are tuned on the eval set and promoted from
there.

## Eval data

Documented benchmark target: **NREL InfraRed Solar Module Anomaly Dataset
(IRSAD-like)**, soiling subset. The harness at
`ml/eval/solar/thermal/evaluate.py` is the only sanctioned way to
populate the metrics table below.

## Metrics

| Head    | Metric | Value | Notes |
|---------|--------|-------|-------|
| soiling | precision         | TODO post-tuning | low-magnitude broad regions |
| soiling | recall            | TODO post-tuning | recall-leaning; pair with RGB cross-check |
| soiling | F1                | TODO post-tuning | |
| soiling | mean per-region area (px) | TODO post-tuning | sanity-check broad-region prior |
| soiling | ΔT MAE (°C)       | TODO post-tuning | smaller-magnitude than hotspot |

## Known failure modes

- **Vegetation shading.** Persistent shadow patterns at low sun angle look
  identical to soiling on thermal alone. The IEC class slug is different
  (`vegetation_shading` vs `soiling`) and the downstream pipeline needs
  an RGB cross-check to disambiguate. This head will over-trigger on
  vegetation-shaded areas; flag for review.
- **Mid-day cell self-heating.** On a hot day every module is "warmer
  than the global median" by some margin and the residual threshold can
  fire on the bottom rows of east-row modules in the morning or top rows
  of west-row modules in the afternoon. The low-pass scale
  (`SOILING_GAUSSIAN_SIGMA_PX = 15`) is sized to be larger than a single
  module so this effect averages out, but watch the false-positive rate
  on missions captured near solar noon ±30 min in summer.
- **Hot soil ground reflection.** Bright dry soil under the south edge of
  modules can show as a warm strip that crosses the area gate. Same
  failure mode as the hotspot head; same RGB cross-check fix.
- **High-irradiance edge effects.** Module frame radiative warming
  contributes a 1-2 °C "halo" around every module under direct sun. With
  the residual threshold at +1 °C this can produce a low-signal-to-noise
  detection that is not soiling. The morphological opening helps but does
  not eliminate it.

## Regulatory note

Same asset-O&M framework as `hotspot_unet` (IEC TS 62446-3:2017,
IEC 62446-1:2016+AMD1:2018). Soiling severity is `"Low"` per
`[anomaly_classes.soiling]` in `config/iec_thresholds.toml`; the
recommended action is "Schedule cleaning" and the production derate is
~2 %. Soiling is NOT regulator-reportable in any U.S. jurisdiction the
platform serves; classification is `client-confidential` only.

The scaffold-stage gate in the next backend pass (`tnv/detect.py`) MUST
block this head's output from customer deliverables until promotion. The
underlying detector is rule-based and unlikely to produce dangerous false
positives, but the IRSAD-style evaluation has not yet happened and we
should not surface unverified results.

## Maintainer / contact

TODO — assign before first non-scaffold release.
