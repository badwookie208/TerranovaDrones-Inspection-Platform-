# Model card: `corona_detector`

Model version (current stage): `corona_detector-0.1.0-scaffold`

## Intended use

Detection of corona / partial-discharge sites on substation equipment
using solar-blind UV (240-280 nm) photon-count maps. Consumes the
`(H, W)` float32 photon-count-per-minute array from
`thermography.extract.substation.extract_uv_frame` (Ofil DayCor or
CoroCAM payload).

Emits `SubstationDetection` records with `head_key="corona"`,
`discharge_intensity` (total photons/min over the discharge region),
and a corona-severity slug (`minor` / `major` / `critical`) bucketed
from `CORONA_DISCHARGE_THRESHOLDS`. `component_class` is `"unknown"` on
every record (corona maps to a discharge site, not a single named
component); cross-modality registration with a concurrent component
classifier pass is the upgrade path for component attribution.

Primary use cases:

- Locating contaminated insulators and damaged sheds in advance of
  thermal hotspot development.
- Pre-confirming whether a "warm hardware" thermal finding is in fact
  electrical (corona-active) vs purely conductive heating.
- Operator training and field-confirmation workflows.

## Out-of-scope use

- Pre-storm planning where rain / wet conditions saturate UV photon
  counts. The upstream `rh_high_corona_suppression` quality flag
  (not blocking but advisory) signals this.
- Identification of the specific failed component (use a concurrent
  RGB / thermal pass with the `component_classifier`).
- Quantitative discharge severity per NETA — NETA does NOT define
  corona tiers; the bins here are scaffold-grade vendor-empirical
  defaults and must NOT be cited to regulators without per-utility
  calibration evidence.
- Quantitative regulatory or warranty reporting while the version
  stage is `-scaffold` / `-candidate` / `-shadow`.

## Training data

TODO — the scaffold is statistical, not learned. A learned variant is on
the candidate-stage roadmap; data acquisition requires:

- Operator-confirmed corona sites with concurrent UV imagery and the
  matching load context.
- Negative examples (UV imagery of corona-free equipment at the same
  voltage class) — usually easy to collect.
- Solar-reflection negatives (specular glint off polished hardware
  that LOOKS like a discharge signature to a naive intensity test).

NERC CIP classification of the resulting labelled dataset is non-
trivial — bay-level UV imagery is BCSI-adjacent at minimum. The
`compliance` agent must sign off on the data-classification before any
training-data ingestion.

## Eval data

Documented benchmark target: **IEEE PES Substation Inspection
benchmarks**, UV-confirmed corona subset. The harness at
`ml/eval/substation/evaluate.py` is the only sanctioned way to populate
the metrics table below.

## Metrics

| Metric                       | Value              | Notes                                                  |
|------------------------------|--------------------|--------------------------------------------------------|
| Instance F1 @ IoU 0.3        | TODO post-training | Hungarian-matched polygon F1 over corona records       |
| Corona-intensity MAE (ph/min)| TODO post-training | aggregate `corona_severity_mae`                        |
| Corona-tier agreement        | TODO post-training | exact-match per `neta_tier_confusion_matrix.agreement` (re-used scaffolding; tier labels are corona-specific) |

## Known failure modes

- **Solar glint mistaken for discharge.** Specular reflections of
  direct sunlight off polished hardware (polished aluminium connectors,
  galvanised steel) can saturate the photon counter in a way that
  superficially resembles a small discharge site. The upstream
  `solar_blind_window_violation` blocking flag catches the worst
  cases; the per-region scaffold heuristic catches some additional
  cases by requiring the region to be sub-equipment-scale. Cross-check
  against a concurrent thermal capture is the operational backstop.
- **Integration window too short for low-rate corona.** Slow / intermit-
  tent corona (early-stage insulator contamination) requires integrat-
  ion windows of tens of seconds. The scaffold accepts whatever the
  extractor supplies; if the operator chose a 1-second integration the
  detector will miss low-rate sites entirely. The integration window
  is recorded on the extraction's `calibration["gain_setting"]` and
  the review-UI should surface it alongside any corona detections.
- **BCSI/CEII filtered before review.** Per the substation NERC CIP
  gate in `tnv/substation.py`, corona detections on imagery classified
  `BCSI` / `CEII` / `unknown` will NOT publish to the customer-facing
  deliverable directory. They land in `deliverable_unpublishable/`
  with an explicit `nerc_cip_blocks_publish` reason. Operators must
  reclassify the imagery (with utility sign-off) before re-running.
- **High humidity suppresses signal.** Above ~75% RH the corona signal
  is suppressed by ionised water; recall drops materially. The
  `rh_high_corona_suppression` quality flag is advisory.
- **Scaffold thresholds are vendor-empirical.** `CORONA_DISCHARGE_
  THRESHOLDS` are order-of-magnitude defaults; per-utility tuning is
  required before any production deployment.

## Regulatory note

- **ANSI/NETA MTS-2019** does NOT define corona severity tiers. The bins
  used here (`minor` / `major` / `critical`) are CV-ML-internal and
  scaffold-grade. They MUST be re-calibrated per-utility against
  confirmed corona sites before any deployment, and the deployed
  thresholds MUST be documented in the utility-specific site config.
  TODO: per-utility calibration evidence with sign-off from operator
  protection-engineering group before any -prod release.
- **IEEE Std 4-2013** (Standard Techniques for High-Voltage Testing) is
  the relevant standard for discharge measurement methodology; the
  scaffold does NOT claim IEEE 4 compliance. IEEE 4 does not specify
  intensity bins in photons/min — vendor (Ofil DayCor / CoroCAM)
  application notes are the practical basis for the order-of-magnitude
  defaults.
- **IEC 60270** (High-voltage test techniques — partial discharge
  measurements) is the partial-discharge measurement standard; UV
  corona imaging is a SCREENING tool that may indicate PD activity but
  does not satisfy IEC 60270's instrumented PD measurement
  requirements. UV findings must be characterised as "indication of
  discharge activity warranting further test", not "PD measurement".
- **NERC CIP-011-3** — corona imagery is uniquely sensitive because it
  reveals the substation's electrical-stress condition, which can be
  used to plan an attack on a weakened asset (CEII per 18 CFR § 388.113
  is the operative classification). The default classification for
  corona captures should be `BCSI` (or `CEII` when the imagery captures
  the bay context) unless the operator can affirmatively certify
  `"public"` (rare). Per the platform-wide gate, scaffold-stage records
  MUST NOT be surfaced to customers.
- **Consequences of false positives.** A false-positive corona finding
  triggers an urgent truck roll, often involving an outage to permit
  ground-level inspection. False positives are operationally expensive
  but not asset-damaging. Bias the detector toward precision over
  recall at high severities, and gate `critical` slugs behind a
  cross-modality confirmation step in the operator workflow.
- **Consequences of false negatives.** A missed corona site can
  progress to flashover under contamination + wet weather, leading to
  forced outage. Cost is similar to a missed thermal anomaly but the
  failure pathway is faster (insulator surface degradation accelerates
  once PD is sustained).

## Maintainer / contact

TODO — assign on candidate-stage promotion.
