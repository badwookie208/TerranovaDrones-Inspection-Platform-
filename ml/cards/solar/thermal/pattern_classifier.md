# Model card: `pattern_classifier`

Model version (current stage): `pattern_classifier-0.1.0-scaffold`

## Intended use

Second-stage spatial-pattern classifier for solar PV thermal defects. Runs
in **refinement mode** as the orchestrator's default: it consumes the
`SolarDetection` records emitted by `hotspot_unet` and refines the
`pattern_hint` from the coarse `"single_cell"` / `"hotspot_cluster"`
binary into the full IEC-aligned taxonomy that `tnv/classify.py` needs:

- `"single_cell"`
- `"sub_string"`        (bypass-diode signature)
- `"full_string"`       (string outage)
- `"full_module"`       (module outage)
- `"hotspot_cluster"`   (multi-cell)
- `"linear"`            (cell-row crack / busbar)
- `"random"`            (diffuse / unstructured)

A `"unknown"` fallback is emitted when softmax confidence falls below the
floor; the projection to `RawAnomaly` then emits empty `pattern_hints` and
`tnv/classify.py` falls through to its ΔT-only path.

A standalone mode exists for ablation only and is **not** wired into the
orchestrator.

## Out-of-scope use

- ΔT estimation — the originating `hotspot_unet` record carries that.
- IEC TS 62446-3 severity classification — single-sourced in
  `tnv/classify.py`.
- Geometry projection — the hotspot head's polygon is preserved through
  refinement.
- Soiling — that is `soiling_detector`'s job; the soiling head emits
  detections in its own channel and does not pass through this refiner.
- Quantitative reporting while the version stage is `-scaffold`,
  `-candidate`, or `-shadow`.

## Training data

TODO — see `hotspot_unet.md`. Candidate datasets are the same, with the
caveat that **pattern labels must be IEC-class-aligned**, not free-form.
Field captures with operator polygons typically do not carry pattern
labels at the granularity we need; synthetic or carefully-curated public
data is the more likely path.

License and provenance must be documented for every source.

## Eval data

Documented benchmark target: **NREL InfraRed Solar Module Anomaly Dataset
(IRSAD-like)**. The harness at `ml/eval/solar/thermal/evaluate.py` is the
only sanctioned way to populate the metrics table below.

## Metrics

| Head    | Metric | Value | Notes |
|---------|--------|-------|-------|
| pattern | per-class precision | TODO post-training | seven classes |
| pattern | per-class recall    | TODO post-training | |
| pattern | macro F1            | TODO post-training | imbalanced; macro is the honest one |
| pattern | confusion matrix    | TODO post-training | full 7x7 in eval report |
| pattern | post-refinement IEC class agreement | TODO post-training | vs `tnv/classify.py` ground-truth runs |

## Known failure modes

- **Sub-string vs single-cell confusion.** When a single hot cell sits at
  one end of a sub-string, the spatial signature can look like a bypass-
  diode pattern. ΔT magnitude is the disambiguator (sub-string is
  15-30 °C, single-cell is 20-50 °C) but the pattern head does not see
  ΔT directly. The combined `tnv/classify.py` pipeline catches this via
  fall-through ordering (bypass-diode first); document it.
- **Geometric override aggressiveness.** The "aspect ratio > 4 -> linear"
  override (in `_geometric_hint_override`) can fire on a long thin
  detection that is actually a multi-cell cluster along a tilt-row edge.
  Tune the threshold against IRSAD.
- **Untrained-classifier randomness.** While the classifier remains at
  `-scaffold` stage with random weights, the softmax outputs are
  unreliable and the geometric override carries most of the signal. Do
  not promote stage suffix until per-class precision and recall both
  exceed the documented gate.
- **Low-confidence fall-through to `"unknown"`.** When this triggers, the
  downstream `tnv/classify.py` runs the ΔT-only fallback ordering. This
  is by design but is not optimal; expect a measurable correctness gap
  vs the same images run with a stronger pattern classifier.

## Regulatory note

Same regulatory framework as `hotspot_unet`. The version-stage suffix on
the refined `SolarDetection.model_version` carries the format
`"<hotspot-version>+refine:<pattern-version>"`. The downstream
scaffold-stage gate in `tnv/detect.py` MUST split on `"+"` and check the
originating (left) head's stage; a `-scaffold` originator must remain
blocked from customer-facing deliverables regardless of refiner stage.

Promotion gates are the same as `hotspot_unet`'s.

## Maintainer / contact

TODO — assign before first non-scaffold release.
