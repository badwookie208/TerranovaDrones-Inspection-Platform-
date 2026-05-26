# Model card: `tdlas_plume_detector`

> ## Stewardship status (2026-06-21)
>
> Methane is in platform stewardship mode per [ADR-0025](../../../../docs/adr/ADR-0025-platform-focus-solar-substation.md). This head's promotion paths (per ADR-0008 / ADR-0019 / ADR-0023 / ADR-0024) remain valid + cite-able but are NOT actively advancing. The 77th-follow-up defensive typed guard + ADR-0024's Option α pre-design remain in place; the head stays at `0.1.0-scaffold`. Reactivation requires ADR-0025 supersession.

Model version (current stage): `tdlas_plume_detector-0.1.0-scaffold`

## Intended use

Density-based clustering (DBSCAN) of tunable-diode-laser-absorption-spectroscopy
(TDLAS) ppm-m point measurements to identify spatially coherent plume
candidates along a survey leg. Used in conjunction with on-board GPS / RTK
pose to convert a vector of ppm-m hits into one polygon per plume candidate,
with cluster statistics carried in the `back_traced_source_candidates`
field of each `MethaneDetection`.

Primary use cases:

- Linear pipeline-right-of-way surveys where the drone flies a transect and
  TDLAS samples the column integrated concentration at each point.
- Source localisation when a known leak area must be narrowed down by
  triangulating from multiple TDLAS passes.

## Out-of-scope use

- Imaging-based plume visualisation (use the OGI head).
- Standalone rate quantification: ppm-m is path-integrated, not mass-flow.
  Mass conversion needs wind speed/direction and beam path length.
- Indoor or stagnant-air leak detection — DBSCAN's metric assumption breaks
  down without normal advection.

## Training data

Not a learned model — DBSCAN with documented hyperparameters
(`config.DBSCAN_TDLAS_EPS`, `config.DBSCAN_TDLAS_MIN_SAMPLES`). No training
data is required, but **hyperparameter selection** itself needs documented
data: METEC TDLAS overflights at known release rates, ideally spanning the
super-emitter to low tier.

## Eval data

Documented benchmark target: **Stanford METEC controlled-release dataset**.
Eval is run by the same harness at `ml/eval/oil_gas/methane/evaluate.py`.

## Metrics

| Sensor | Metric | Value | Notes |
|--------|--------|-------|-------|
| TDLAS  | instance F1 @ IoU 0.3 | TODO post-training | Hungarian-matched |
| TDLAS  | instance precision | TODO post-training | |
| TDLAS  | instance recall | TODO post-training | |
| TDLAS  | rate MAE (kg/hr) | TODO post-training | requires upstream classifier |
| TDLAS  | confidence-vs-recall calibration | TODO post-training | n/(n+5) is uncalibrated |

## Known failure modes

- **Beam misalignment**: the optical retroreflector path can drift in flight
  vibration. The contract's `calibration.beam_alignment_check_passed` field
  must be `True`; if not, the upstream quality gate will block.
- **Reflective surfaces causing path-length ambiguity**: water, polished
  metal, and ice produce specular returns that confuse the path-length
  calculation, inflating apparent ppm-m. Co-located OGI confirmation is
  recommended on suspect points.
- **Low ppm-m near the detection limit**: clusters that depend on
  near-noise-floor hits give unstable cluster boundaries; the
  `n_points / (n_points + 5)` confidence proxy partially compensates but is
  **not calibrated**. Treat low-confidence TDLAS detections as candidates,
  not findings, until the eval calibration map ships.
- **Yaw-only motion through a stationary plume** produces serpentine clusters
  that DBSCAN tends to split. A larger `eps` recovers them but inflates FPs
  in dense survey patterns. Tune per-mission with the field operator.

## Regulatory note

TDLAS path-integrated detections inform but do not by themselves satisfy
the quantification requirement of EPA OOOOb super-emitter notifications
(40 CFR 60.5371b(b)(2) requires the third-party notification to include
a quantified emission rate in kg/hr **and** associated uncertainty bounds
e.g. 1-σ). Mass conversion from ppm-m requires wind speed/direction and
beam path length — that step lives in `thermography/classify/methane.py`
and the operator's wind-station record, not here.

TDLAS data is increasingly accepted as a regulator-grade **detection**
record under PHMSA 49 CFR 192 (the 2025-01-17 final LDAR rule explicitly
permits instrument-based leak detection meeting the 5 ppm-at-5-ft
sensitivity standard) and EPA Subpart OOOOb, but only when the
calibration and beam-alignment provenance is preserved end-to-end. The
contract enforces this via required calibration fields; this detector
preserves the provenance verbatim into each `MethaneDetection`.

**Consequences of false negatives**: same as the OGI head — missed
super-emitter events expose the operator to the OOOOb 5-day investigation
clock if a third-party notifier later identifies the event. TDLAS's
spatial discriminator advantage (path-integrated point sampling vs OGI's
qualitative imagery) makes it the preferred modality for the cleanest
quantification chain; missed detections here are particularly costly.

**Consequences of false positives**: each false-positive cluster triggers
a follow-up OGI / handheld TVA confirmation pass; bounded cost.

As with the OGI head, `-scaffold`-staged detections are blocked from
customer-facing deliverables by `tnv/methane.py`. Promotion to
`-candidate` / `-shadow` / `-prod` follows the same gate (METEC eval +
compliance sign-off + ADR).

## Maintainer / contact

TODO — assign before first non-scaffold release.
