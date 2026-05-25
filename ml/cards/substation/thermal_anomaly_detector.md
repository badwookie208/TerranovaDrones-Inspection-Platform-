# Model card: `thermal_anomaly_detector`

Model version (current stage): `thermal_anomaly_detector-0.1.0-scaffold`

## Intended use

Per-component thermal anomaly detection on substation thermal-radiometric
extractions, with NETA Table 100.18 severity tiering against a phase
reference at >=30% load. Consumes:

- A calibrated `(H, W)` float32 °C array from
  `thermography.extract.substation.extract_thermal_frame`.
- A list of `SubstationDetection` records emitted by the
  `component_classifier` head on the same extraction.

Emits NEW `SubstationDetection` records with `head_key="thermal_anomaly"`,
populated `peak_temp_c` / `phase_reference_temp_c` / `delta_t_phase_c` /
`delta_t_ambient_c`, and a NETA `severity_tier` slug (`monitor`, `minor`,
`major`, `critical`, or `none`) — or `severity_tier = None` when the
NETA load gate / ε reliability gate / phase-reference availability
short-circuits.

Primary use cases:

- Producing utility O&M punch-list candidates with defensible NETA
  severity tagging.
- Feeding the `thermography/classify/substation.py` standards-aligned
  justification packet (separate module; not in this scaffold).
- Audit-grade evidence packages for utility-customer questionnaires.

## Out-of-scope use

- Corona / partial discharge — see `corona_detector`. Thermal cannot
  detect partial discharge at typical drone-inspection distances.
- IEEE 1584 arc-flash incident energy calculation. Severity tiers map
  to NETA condition tiers, not to incident-energy categories. Arc-flash
  hazard analysis is operator IFC territory.
- Vegetation encroachment severity — see `vegetation_encroachment`.
- Inspections under conditions that violate ISO 18434-1 (wind > 5 m/s,
  solar reflection without check). Upstream blocking flags refuse those
  at the orchestrator.
- Quantitative regulatory or warranty reporting while the version stage
  is `-scaffold` / `-candidate` / `-shadow`.

## Training data

The detector itself is rule-based; what gets trained is the per-class
ΔT bias-correction head in
`ml/training/substation/thermal_anomaly_train.py`. The dataset-format
decision (previously `pending`) landed 2026-05-23 under
**ADR-0002**: `docs/adr/ADR-0002-substation-thermal-anomaly-dataset-format.md`.

### Synthetic v1 (`thermal_anomaly_synthetic_v1`)

- **Generator**: `scripts/generate_substation_thermal_anomaly_synthetic_dataset.py`
  (deterministic seed = 42; platform-owner copyright).
- **Scale**: 800 train + 200 val per-sample `.npz` tiles at
  `ml/training/substation/data/thermal_anomaly_synthetic_v1/{train,val}/`.
- **Per-sample contract**:
  - `features` — float32 of shape `(19,)` matching
    `ThermalAnomalyBiasCorrectionHead.FEATURE_DIM` (5 raw scalars +
    4-way `inspection_load_class` one-hot + 10-way
    `component_class` one-hot).
  - `target` — float32 scalar; GT corrected `delta_t_phase_c`.
  - `severity_class_id` — int64 in [0..4] matching the NETA fused
    tier index from `ml/inference/substation/config.py`.
- **Class imbalance** (realistic): none 45 % / monitor 30 % /
  minor 15 % / major 7 % / critical 3 %.
- **License posture**: platform-owner copyright; in-repo generator;
  deterministic seed = full provenance. See
  `compliance/frameworks/intellectual_property.md` §4.2 row.
- **Honest scope**: synthetic data lacks the bias signal the head is
  supposed to learn; the head will converge to the identity function
  on this corpus. Synthetic-only training reaches `-candidate` stage
  only — `-shadow` / `-prod` require real operator-confirmed O&M
  records keyed by bay + date + SCADA load context, gated on utility
  data-sharing agreements (`compliance` owns the legal review).

Required inputs for each real-data training sample (future):

- Per-component pair (defect candidate + phase reference) feature
  vector — see `ThermalAnomalyBiasCorrectionHead.FEATURE_DIM = 19`.
- Operator-confirmed ground-truth `delta_t_phase_c` (from utility O&M
  records keyed by bay + date).
- Load context (load_percent + inspection_load_class) at the capture
  time — joinable from SCADA only if contractually authorised.

The real-data acquisition pipeline is gated on utility data-sharing
agreements (`compliance` owns the legal review).

### Pending — production data plan (real-data adoption framework)

The real-data candidate roster + selection criteria + integration
plan have been authored under **ADR-0004**:
`docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md`
(`Status: Proposed`, 2026-05-23). The ADR enumerates six candidate
datasets (EPRI Power Delivery Inspection Imagery; academic
publication-accompanying substation infrared datasets; **per-tenant
operator-collected utility O&M imagery — most-realistic first
path**; NIST / IEEE general thermal imagery test suites; FLIR /
Teledyne FLIR vendor-bundled reference imagery; continued
synthetic-data augmentation as fallback) with per-candidate license
posture, BCSI / CEII implications per NERC CIP-011-3 + CIP-004-7 +
18 CFR § 388.113, and the supplier-relationships §4.1 onboarding
requirements (SOC 2 / ISO 27001 + NDA for commercial vendors).

**Honest scope**: ADR-0004 PROPOSES the framework; it does NOT make
the selection. The selection requires operator IT lead onboarding +
platform owner cost approval + per-tenant counsel review (where
utility-tenant data is the candidate source) + compliance sign-off
on the License + Authorisation Trail row in
`compliance/frameworks/intellectual_property.md` §4.2. The
synthetic-data fallback (the ADR-0002 generator) continues to be the
default training source until real-data adoption lands. Advancement
to `-shadow` requires held-out-site validation per the cv-ml hard
rule.

## Eval data

Documented benchmark target: **IEEE PES Substation Inspection
benchmarks**, NETA-tagged defect subset. The harness at
`ml/eval/substation/evaluate.py` is the only sanctioned way to populate
the metrics table below.

## Metrics

| Metric                          | Value              | Notes                                                              |
|---------------------------------|--------------------|--------------------------------------------------------------------|
| Instance F1 @ IoU 0.3           | TODO post-training | Hungarian-matched polygon F1 over thermal-anomaly records          |
| NETA tier exact-match agreement | TODO post-training | from `neta_tier_confusion_matrix.agreement`                        |
| NETA tier per-tier precision    | TODO post-training | row-normalise the confusion matrix                                 |
| NETA tier per-tier recall       | TODO post-training | column-normalise the confusion matrix                              |
| ΔT_phase MAE (°C)               | TODO post-training | core severity input field                                          |
| ε-correction RMSE residual (°C) | TODO post-training | residual after the two-pass approximation; quantifies its honesty  |

## Known failure modes

- **Phase-reference ambiguity when bay has only single-phase visible.**
  When the capture frame contains only one of the three phases, the
  scaffold heuristic ("next-highest peak among other components of the
  SAME class in this extraction") returns no peer; `phase_reference_temp_c`
  is `None` and the NETA tier is `None`. The record still flows as an
  audit candidate, but no severity is issued. A multi-frame phase
  reference (looking back at recent frames of the same bay) is the
  candidate-stage upgrade.
- **Two-pass ε approximation breakdown for reflective surfaces.** The
  Stefan-Boltzmann inverse used for the per-component °C re-derivation
  ignores reflected apparent temperature (Trefl) and atmospheric
  transmission. For high-ε materials (painted steel, porcelain) the
  approximation is fine. For low-ε materials (polished aluminium,
  polished copper, galvanised steel, stainless steel dull) the error
  blows up — which is exactly why `UNRELIABLE_MATERIALS` (ε < 0.40) is a
  HARD gate that refuses to issue a severity tier rather than relying on
  the approximation.
- **Low-load conditions hiding incipient defects.** NETA Table 100.18
  is anchored to >=30% load. At lower load the ΔT signal is below the
  noise floor for many defect classes. The `NETA_LOAD_REFERENCE_PERCENT
  = 30.0` gate refuses to issue a tier rather than emit a false-negative-
  prone "no defect" reading; the record carries `severity_tier = None`
  and the review-UI surfaces the load-too-low reason.
- **Bay-name vs bay-id mismatch.** `capture_pose.bay_name` is the
  human-keyed string; `load_context.bay_id` is the canonical registry
  ID. When operators mis-key the bay (substation walk-around without
  RTK), the detection can land in the wrong bay's context. The
  `rtk_lost` upstream blocking flag is the primary backstop.
- **Scaffold has no learned bias correction.** The detector is pure
  rule-based at `-scaffold` stage; `from_pretrained` raises
  `NotImplementedError`. Expect systematic bias in ΔT until the
  candidate-stage bias-correction head is trained on per-utility data.

## Regulatory note

- **ANSI/NETA MTS-2019 §9, Table 100.18** is the standards basis for the
  severity tiers. NOTE: Table 100.18 defines TWO comparison frames, not
  one:
    - ΔT vs similar component at similar load (phase reference):
      1-3 °C / 4-15 °C / >15 °C (three tiers only).
    - ΔT vs ambient air: 1-10 °C / 11-20 °C / 21-40 °C / >40 °C
      (four tiers).
  The platform's `NETA_SEVERITY_TIERS` constant is a fused four-tier
  encoding spanning both frames; downstream regulator-facing outputs
  MUST disclose which reference frame produced the tier. See the
  detailed audit note in `ml/inference/substation/config.py`.
  **The fusion has not been signed off by a NETA-side reviewer yet —
  flagged TODO in config.py.**
- **IEC 62271 series** drives the high-voltage switchgear component
  taxonomy (closed-set component classes the detector emits).
- **ISO 18434-1:2019** (Condition monitoring and diagnostics — general
  procedures, thermography) is the inspection-conditions standard:
  wind ≤ 5 m/s, NUC freshness, solar reflection check. The upstream
  extraction's blocking flags enforce these; this head refuses to run
  on a frame with any blocking flag.
- **ASTM E1934-99a(2021)** (Standard Guide for Examining Electrical
  and Mechanical Equipment with Infrared Thermography) — solar
  reflection check requirement near solar noon, applied upstream.
- **IEEE 62.2-2016** (IEEE Guide for Diagnostic Field Testing of
  Electric Power Apparatus) is the broader diagnostic-test reference.
- **IEEE Std 1584-2018** (arc-flash incident energy) is consumed only
  as background context for the operator-facing severity messaging;
  the detector itself does not compute incident energy.
- **NERC CIP-011-3** (Cyber Security — Information Protection) — every
  emitted record carries `nerc_cip_classification` propagated unchanged
  from the upstream extraction; this head never produces a BCSI/CEII
  classification. Retention per the utility's CIP-011 / CIP-008
  schedule; platform default is encrypted-at-rest + access-logged with
  3-year minimum retention. Scaffold-stage records MUST NOT be surfaced
  to customers — the `tnv/substation.py` publishability gate enforces
  this.
- **18 CFR § 388.113** (FERC Critical Energy/Electric Infrastructure
  Information rule) — defines CEII as "specific engineering,
  vulnerability, or detailed design information about proposed or
  existing critical infrastructure that ... could be useful to a person
  in planning an attack on critical infrastructure." Substation thermal
  imagery that reveals component condition AND identifies the bay /
  voltage class meets the CEII test.
- **Consequences of false negatives** (utility legal-team language):
  A missed major / critical finding on energised substation equipment
  can translate to unplanned outages (MW-scale economic impact for the
  utility, potential firm-load loss obligations under NERC TPL-001),
  and in the hottest defect classes asset destruction (transformer
  fires, bushing flashover) with insurance / liability exposure. False
  positives are far cheaper (a confirmation visit) — bias the detector
  toward recall in any cost-of-failure tuning, but keep the explicit
  "no tier" path open so unqualified candidates do not generate false
  confidence.

## Maintainer / contact

TODO — assign on candidate-stage promotion.
