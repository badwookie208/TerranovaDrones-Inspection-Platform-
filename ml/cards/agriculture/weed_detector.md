# Model card: `weed_detector`

> ## Stewardship status (2026-06-21)
>
> Agriculture is in platform stewardship mode per [ADR-0025](../../../docs/adr/ADR-0025-platform-focus-solar-substation.md). This head's `0.1.0-scaffold` stage is preserved; promotion paths remain valid but are NOT actively advancing. Reactivation requires ADR-0025 supersession.

Registry key: `weed`
Canonical version string: `weed_detector-0.1.0-scaffold`

## Intended use

Statistical Excess Green (ExG) + connected-component shape descriptor head
for weed mapping on high-resolution RGB orthos. Operator-supplied crop-row
polygons (`row_polygon_geojson`) are used to subtract in-row crop ExG
signal from the weed mask; without rows, all vegetation is treated as weed
(over-count).

Output is one `AgricultureDetection` per surviving connected component, with
`weed_class` ∈ {`broadleaf`, `grass`, `unknown`} and
`weed_coverage_fraction` (component area / bounding-box area). Severity is
binned on the coverage fraction.

This head is **not yet learned**. A learned successor (small detection-style
network on RGB chips, fine-tuned from a public weed-vs-crop dataset such as
DeepWeeds or CropDeep) will supersede it; the registry stage will move
through `candidate` / `shadow` at that point.

Intended consumers:
- Spray prescription map generation (only at `prod`; scaffold blocked).
- Pre-emergent vs post-emergent recommendation workflow.

## Out-of-scope use

- NOT a weed species identifier. The head emits a `broadleaf` vs `grass`
  shape-class only; species ID would require a multi-class fine-tuned
  visual model.
- NOT a herbicide-resistance assessment tool.
- NOT for invasive-species reporting at the regulatory level (USDA APHIS,
  state department of ag). Those workflows demand species-level ID with a
  human-in-the-loop confirmation step the platform does not provide.

## Training data

N/A for the statistical baseline — `WEED_EXG_THRESHOLD` and
`WEED_BROADLEAF_ECCENTRICITY_MAX` are scaffold defaults documented in
`ml/inference/agriculture/config.py`. The learned successor's training
dataset is TODO; candidates:
- DeepWeeds (CSIRO, 2019): 17.5k labelled weed-species images. License:
  CC BY 4.0 (commercial OK with attribution).
- CropDeep (UAV crop / weed): license check pending.

Per cv-ml hard rule: confirm license + provenance before any training run.

## Eval data

Held-out site protocol applies once the learned successor lands. For the
statistical baseline, eval is over operator-labelled coverage fractions
on real fields (cross-tenant labels prohibited).

## Metrics

| Metric                                   | TODO  |
| ---------------------------------------- | ----- |
| Coverage fraction Pearson r              | TODO  |
| Broadleaf classification F1              | TODO  |
| Grass classification F1                  | TODO  |
| Held-out-site coverage MAE               | TODO  |

| Slice                                    | F1   |
| ---------------------------------------- | ---- |
| corn pre-V6 (open canopy)                | TODO |
| corn post-V8 (closed canopy)             | TODO |
| pigweed-dominant field                   | TODO |
| foxtail-dominant field                   | TODO |
| rosette-form weed scene                  | TODO |

## Known failure modes

- **ExG misses purple/red anthocyanin-rich weeds**: red-stem amaranth and
  similar species have anthocyanin pigmentation that suppresses the ExG
  signal. The current threshold misses them entirely. Mitigation: the
  learned successor will train on RGB chips of these species explicitly.
- **Broadleaf-vs-grass eccentricity heuristic fails for rosette weeds**:
  early dandelion, plantain, and other rosette forms project low-
  eccentricity components AND grass-like spread patterns; the head
  classifies them as `broadleaf` even when the agronomic recommendation
  diverges. Mitigation: same — learned model on rosette-positive set.
- **In-row crop misclassified as weed without row mask**: without
  `row_polygon_geojson`, every ExG-positive pixel inside a crop row is
  counted as weed coverage. Operator MUST supply row geometry for any
  production use; the scaffold logs a clear warning.
- **Soil moisture / wet residue confounds ExG threshold**: wet soil + green
  residue can lift ExG above threshold for non-vegetation pixels.
  Mitigation: pre-process with a residue mask (out of scope for scaffold).
- **GSD coarser than 0.025 m/px**: individual weeds smaller than the
  9-pixel bounding-box threshold are dropped. The upstream
  `gsd_too_coarse_for_plant_count` flag covers this for very coarse
  captures.

## Compliance / privacy note

Same `data_classification` carry-through. Weed-pressure data is generally
`farmer_confidential` because it correlates with chemical-input spend.

**Regulatory note on invasive-species disclosure**: certain weed
species are regulated as noxious or invasive under federal **7 CFR
Part 360** (USDA APHIS Federal Noxious Weed Regulations) and state
analogues (e.g. Iowa Code § 317.1, California Food and Agricultural
Code § 5004). Detection of a regulated species MAY trigger a notice-
to-operator obligation depending on the tenant's location — but the
platform's `weed_class` is a coarse shape descriptor (`broadleaf` /
`grass`), NOT species ID, and CANNOT satisfy any regulatory-disclosure
test on its own. Any species-level identification must be made by a
human expert; the platform does not auto-publish to APHIS or any state
ag department.

**The `weed_detector-0.1.0-scaffold` row MUST NEVER leave the tenant
boundary.** Backend's publish gate rejects any detection whose
`model_version` stage component equals `"scaffold"`.

## Maintainer / contact

TODO.
