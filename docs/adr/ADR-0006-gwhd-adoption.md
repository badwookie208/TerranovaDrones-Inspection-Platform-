# ADR-0006: Adopt GWHD (Global Wheat Head Detection) as the first real-data training source for `PlantCounter`

- **Status**: Accepted
- **Date**: 2026-05-23
- **Domain**: Agriculture — `ml/inference/agriculture/`
- **Decision-makers**: Platform owner; cv-ml agent (training); compliance
  agent (license review — CC-BY 4.0 attribution discipline; supplier
  register §16 onboarding; IP framework §4.2 row refresh).

## Context

`PlantCounter` shipped at stage `-scaffold` with the training-script
Dataset (`PlantCountDataset.__getitem__`) raising
`NotImplementedError("pending dataset-format decision")`. The
dataset-format decision landed 2026-05-23 under **ADR-0003**, which
locked the `.npz`-per-tile contract — `input` (float32[3, H, W] RGB
in `[0, 1]`) + `density` (float32[1, H, W] sum of per-centroid
Gaussian kernels) + `plant_count_gt` (int64 scalar with the per-tile
invariant `round(sum(density)) == plant_count_gt`). The synthetic-v1
generator (`scripts/generate_agriculture_plant_counter_synthetic_dataset.py`)
advanced the head to `plant_counter-0.1.0-candidate` and demonstrated
the training pipeline composes end-to-end — useful for pipeline
validation, but the synthetic tiles are green ellipses on a soil
background and do NOT carry real lighting / soil-texture /
row-geometry / weed / lodging variance. The model card promotion
criteria require **real-data training on a documented dataset with
license + provenance recorded** before any further stage promotion.

**ADR-0005** (`Status: Proposed`, 2026-05-23) enumerated seven
candidate datasets and ranked GWHD top for first-adoption based on:
(a) CC-BY 4.0 — the only verified-verbatim permissive license in the
roster suitable for commercial deployment without per-engagement
license negotiation; (b) no per-tenant DPA negotiation needed; (c)
sufficient sample size (~6,000 images × 1024×1024 px / 300,000+
bounding-box annotations across 11 countries / 44 measurement
sessions); (d) bounding-box annotations adapt cleanly to the
density-map representation via the same Gaussian-kernel-per-centroid
synthesis the synthetic-v1 generator already uses. ADR-0005 also
flagged the dominant honest limitation: **GWHD is wheat-only**.
For the platform's US-Midwest priority (corn V3-V8 stand counts;
soybean V2-V4) GWHD is **pipeline-validation**, NOT crop-coverage-
complete; corn / soybean coverage requires Stage 2 per-tenant
operator-collected adoption per ADR-0005's two-stage plan.

This ADR documents the choice of GWHD as the first real-data
training source. It is **per-dataset adoption** — the IRSAD
precedent for solar from ADR-0001 — not a candidate-enumeration
ADR.

## Decision

Adopt the **Global Wheat Head Detection (GWHD) dataset** as the
first real-data training source for `PlantCounter`.

- **Source**: <http://www.global-wheat.com/>
- **License**: **CC-BY 4.0** — verified verbatim against the published
  Plant Phenomics paper at
  <https://spj.science.org/doi/10.34133/2020/3521852> and the arXiv
  pre-print at <https://arxiv.org/pdf/2005.02162> (**"The dataset is
  released under the Attribution License (CC BY 4.0)"**).
- **Citation**: David et al. (2020). *Global Wheat Head Detection
  (GWHD) dataset: a large and diverse dataset of high resolution RGB
  labelled images to develop and benchmark wheat head detection
  methods*. Plant Phenomics, 2020, Article 3521852.
  DOI <https://doi.org/10.34133/2020/3521852>. arXiv:2005.02162.
- **Content**: ~6,000 RGB images at 1024×1024 px; 300,000+ wheat-head
  bounding-box annotations; collected across 11 countries + 44
  measurement sessions. Diversity (cross-country / cross-session) is
  the headline feature and is the affordance for the held-out-session
  validation split per the Implementation plan below.
- **Local checkout**: `_external/GWHD/` (manual download per the
  Implementation plan; the operator must add `_external/` to
  `.gitignore` at the moment of clone if it has not already been
  gitignored — the IRSAD checkout under
  `_external/InfraredSolarModules/` is the precedent at the same
  level).
- **Attribution requirement (CC-BY 4.0)**: every artefact derived
  from GWHD (model card metrics + training-run summaries + per-tile
  MANIFEST.json + customer-facing deliverables when this model lands
  at `-prod`) MUST include the David et al. (2020) citation per the
  CC-BY 4.0 attribution clause. Operator + auditor reference line —
  paste verbatim into every derived artefact's provenance section:

  > Trained / derived from the Global Wheat Head Detection (GWHD)
  > dataset by David et al. (2020). *Global Wheat Head Detection
  > (GWHD) dataset: a large and diverse dataset of high resolution
  > RGB labelled images to develop and benchmark wheat head
  > detection methods*. Plant Phenomics, 2020, Article 3521852.
  > DOI 10.34133/2020/3521852. Used under the Creative Commons
  > Attribution 4.0 International License (CC BY 4.0).

## Adapter (scripts/adapt_gwhd_to_npz.py — design spec)

GWHD ships as bounding-box annotations (per-image CSV / JSON the
upstream distribution uses to enumerate per-image wheat-head boxes);
`PlantCounter` expects per-pixel Gaussian density maps per ADR-0003.
The adapter performs four jobs. The script itself is the **follow-on
workstream**; this ADR documents the design spec + a stable function
signature so the implementer has a contract to build against:

1. **Bounding-box → centroid.** For each annotation bounding box
   `(x_min, y_min, x_max, y_max)`, compute the centroid
   `(cx, cy) = ((x_min + x_max) / 2, (y_min + y_max) / 2)`. The
   centroid is the per-plant point annotation that the Gaussian
   kernel will be centred on — same pattern as the ADR-0003
   synthetic-v1 generator's `_gaussian_density_at` helper.
2. **Centroid → density map.** For each centroid, convolve a 2D
   Gaussian (σ matched to the wheat-head appearance radius for the
   GWHD resolution — empirically **σ ≈ 5-8 px** at 1024×1024
   source; the implementer SHOULD measure the average bounding-box
   short-edge across the corpus at adapter-implementation time and
   set σ to half that short-edge as a single platform-wide constant
   per ADR-0003's "fixed σ" precedent). Re-normalise each kernel
   over its in-tile support so the per-kernel mass equals exactly
   1.0 even at tile edges — preserving the per-tile invariant
   `round(sum(density)) == plant_count_gt` from ADR-0003.
3. **Tile from 1024×1024 → 256×256.** Deterministic non-overlapping
   4 × 4 = 16 tiles per source image; ~96,000 tiles after tiling
   (6,000 × 16). The density integral (total wheat-head count) is
   preserved across the tile split because each Gaussian kernel is
   re-normalised over its in-tile support per Step 2; a wheat-head
   bounding-box that straddles a tile boundary contributes mass to
   both tiles in proportion to the Gaussian's in-tile support, and
   `plant_count_gt` for each tile is computed as
   `int(round(density.sum()))` after the kernel placement — i.e.,
   the tile-local truth, not a re-projected fraction.
4. **Train / val / test split.** Honour GWHD's published cross-
   country / cross-session split if available (the dataset is
   designed for this — 44 measurement sessions across 11 countries
   is the diversity surface); otherwise stratify by
   `measurement_session` so that no session appears in both the
   train and validation sets. **The chosen split policy MUST be
   documented in the adapter's MANIFEST.json** alongside the per-
   session counts. This is the held-out-session affordance that
   gates the `-candidate` real-data-trained checkpoint advancement
   per the Implementation plan Step 5 below.

**Output**: `.npz` files at
`ml/training/agriculture/data/plant_counter_gwhd_v1/{train,val}/<tile_id>.npz`
matching the ADR-0003 schema exactly:

| Array | dtype | Shape | Role |
|---|---|---|---|
| `input` | float32 | `(3, H, W)` | RGB tile in `[0, 1]` (channel order `(red, green, blue)`; uint8 source divided by 255). |
| `density` | float32 | `(1, H, W)` | Sum of per-centroid normalised 2D Gaussians. Per-tile invariant: `round(sum(density)) == plant_count_gt`. |
| `plant_count_gt` | int64 | `()` (scalar) | Number of wheat-head centroids whose Gaussian-kernel mass falls within the tile (after Step 3 re-normalisation). |

**Stable function signature** (the implementer builds against this;
the orchestrator + Dataset loader inherit the ADR-0003 contract
unchanged):

```python
def adapt_gwhd_to_npz(
    gwhd_root: Path,            # _external/GWHD/ (the unzipped distribution)
    output_root: Path,          # ml/training/agriculture/data/plant_counter_gwhd_v1/
    sigma_px: float = 6.0,      # Gaussian σ in pixels at 1024x1024 source resolution
    tile_grid: tuple[int, int] = (4, 4),  # 4x4 non-overlapping tiles per source image
    split_by: str = "measurement_session",  # honour GWHD's published split if present
    seed: int = 42,             # ADR-0003 seed-parity
) -> dict:
    """Adapt GWHD bounding-box annotations to ADR-0003-compatible
    per-tile density-map .npz files. Returns the MANIFEST.json
    payload (dict)."""
```

**Sidecar MANIFEST.json** records: adapter version (`gwhd_v1`); seed;
σ_px; tile_grid; split_by; per-split counts (`n_train`, `n_val`);
per-tile invariant max abs error; the GWHD source URL + license +
citation (the same David et al. (2020) reference verbatim).

The adapter script is the follow-on workstream — this ADR documents
the **design spec + signature**, not the implementation. Per the
IRSAD precedent in ADR-0001 the actual adapter (`scripts/adapt_irsad_to_npz.py`)
runs after the ADR lands.

## Why GWHD (vs. alternatives)

- **CC-BY 4.0 verified verbatim**. The only candidate in the ADR-0005
  roster with a fully-permissive published license verified verbatim
  against both the Plant Phenomics paper and the arXiv pre-print.
  Operator IT lead onboards the dataset under the supplier-
  relationships framework §4.1 (Medium-risk research-data source per
  ADR-0005 Candidate 3 Supplier-relationships alignment subsection)
  **without** per-tenant DPA addendum; counsel review reduces to the
  CC-BY 4.0 attribution-discipline confirmation.
- **Sample size + diversity**. ~6,000 source images × 16 tiles = ~96,000
  per-tile training examples — comfortably above the ADR-0005
  Selection Criterion 1 floor of 1,000 tiles. 11-country / 44-session
  diversity supports the held-out-session validation split that the
  cv-ml hard rule on "different site than training data" requires.
- **Annotation completeness**. Bounding-box annotations adapt cleanly
  to the density-map representation via the same Gaussian-kernel-per-
  centroid synthesis the ADR-0003 generator already uses. No new
  adapter pattern to invent — the synthetic-v1 generator's
  `_gaussian_density_at` helper is the precedent.
- **No per-tenant negotiation**. Public-hosted CC-BY 4.0; operator IT
  lead onboards in ~4 hours (download + adapter run + training
  kick-off). No DPA addendum, no NDA, no per-deployment counsel
  review beyond the attribution-discipline confirmation.
- **Cost**: free (CC-BY 4.0 + public hosting) — comfortably under
  ADR-0005 Selection Criterion 8's USD 50,000 first-year cap.

### Rejected alternatives

- **Agriculture-Vision (ADR-0005 Candidate 1).** Higher volume +
  US-Midwest agronomic-pattern coverage, but **research-only by
  default** per Intelinair's Terms of Use. Adoption requires either
  a per-engagement commercial-use grant from Intelinair OR a
  restricted "research" workflow scope — both are slower than
  GWHD's CC-BY 4.0 path. Tagged in ADR-0005 as the second-most-
  realistic broad academic candidate, after the license-engagement
  work lands.
- **Per-tenant operator-collected (ADR-0005 Candidate 6).** Crop-
  coverage-correct (corn / soybean) but per-tenant proprietary;
  trained model is per-tenant, not cross-tenant. Forces every
  deployment to wait for the first per-tenant DPA addendum before
  any real-data training run is possible. Starting with GWHD lets
  the platform validate the loader + pre-processing + held-out-
  session harness against a real corpus before the per-tenant DPA
  dance begins.
- **TasselNet / MTC / MTDC / MTC-UAV (ADR-0005 Candidate 4).**
  Per-author license posture; commercial use requires direct contact
  with Prof. Zhiguo Cao. Maize-tassel-only coverage — appropriate
  for late-season corn but NOT for V3-V8 stand-count (the model
  card's primary use case).
- **Continued synthetic augmentation (ADR-0005 Candidate 7).** Per
  ADR-0003's "Negative consequences" + the cv-ml hard rule
  on held-out site validation: synthetic-only training cannot
  advance past `-candidate` regardless of corpus scale. Documented
  in ADR-0005 as the explicit fallback when Candidates 1-6 fail to
  land.

## Implementation plan

The actual training run is the follow-on workstream; this ADR
documents the DECISION + PLAN, not the implementation. The eight
steps below are the operator-side adoption playbook:

1. **Download GWHD** via `wget` / `curl` from
   <http://www.global-wheat.com/> (the GWHD competition portal +
   Kaggle competition channel + Dataset Ninja mirror are alternative
   distribution channels). Store the unzipped distribution at
   `_external/GWHD/` (gitignored — the operator adds `_external/`
   to `.gitignore` if not already present; IRSAD's checkout under
   `_external/InfraredSolarModules/` is the precedent).
2. **Author `scripts/adapt_gwhd_to_npz.py`** per the Adapter section
   above. Sibling to `scripts/adapt_irsad_to_npz.py` in shape +
   conventions; the function signature documented above is the
   stable contract.
3. **Generate**
   `ml/training/agriculture/data/plant_counter_gwhd_v1/{train,val}/`
   — ~96,000 per-tile `.npz` files (6,000 source × 16 tiles) +
   `MANIFEST.json` at the dataset root recording the adapter
   version, seed, σ_px, split policy, per-session counts, per-tile
   invariant max abs error, and the David et al. (2020) citation
   verbatim per the CC-BY 4.0 attribution clause.
4. **Train** via
   `python -m ml.training.agriculture.plant_counter_train` with cfg
   pointing at `data_root = _external/GWHD/processed` (the adapter
   output path). The training script's `PlantCountDataset` loader
   composes unchanged against the GWHD-derived `.npz` files — same
   schema as ADR-0003 synthetic-v1.
5. **Validate on the held-out-session subset** documented in the
   adapter's MANIFEST.json. Per the cv-ml hard rule and ADR-0005
   Selection Criterion 7, the held-out-session split is the
   `-candidate → -shadow` gate's preliminary affordance — but
   honest scope: session-level diversity is NOT site-level diversity
   in the customer-site sense the model card "Eval data" section
   requires for `-shadow` promotion (see Honest scope below).
6. **Emit `plant_counter-0.2.0-candidate` checkpoint** —
   real-data-trained candidate. NOT `-shadow`: wheat-only coverage
   + GWHD's session-level (rather than customer-site-level)
   validation surface mean the model stays at `-candidate`. The
   IRSAD precedent for solar (`hotspot_unet-0.2.0-candidate`) is
   the same pattern.
7. **Refresh model card**
   (`ml/cards/agriculture/plant_counter.md`) with real metrics +
   GWHD citation verbatim per the CC-BY 4.0 attribution clause +
   the held-out-session evaluation outcome. The "Pending production
   data plan" / "Real-data candidates" section is refreshed to
   reflect adoption (this ADR is cross-referenced; the planned
   `0.2.0-candidate` outcome is documented).
8. **Emit `change.merged`** audit event with
   `change_category = "model_version"` + ADR-0006 reference per
   `compliance/runbooks/change_management_procedure.md` §6.3 (model
   version stage progression). **No new audit-log event type** —
   the existing 21 `KNOWN_EVENT_TYPES` cover this lifecycle event
   via `change.merged` per the brief's hard constraint.

## Honest scope

- **Wheat only.** GWHD is large (~6,000 images / 300,000+ bbox), and
  diverse (11 countries / 44 sessions), but **WHEAT-ONLY**. The
  platform's US-Midwest customer footprint is corn / soybean
  dominant per `ml/cards/agriculture/plant_counter.md` "Eval data"
  slice table (corn V3-V5 / V6-V8 / soybean V2-V4 / 30" + 20" row
  corn). **Corn and soybean coverage are OUT OF SCOPE of GWHD** —
  no corn V3-V8 plant-stand annotations, no soybean V2-V4
  annotations, no specialty-crop annotations. GWHD adoption is
  pipeline-validation; not crop-coverage-complete. Corn / soybean
  coverage requires Stage 2 per-tenant operator-collected adoption
  per ADR-0005 Candidate 6.
- **Stays at `-candidate`.** Real-data-trained but not held-out-
  customer-SITE-validated. GWHD has session-level diversity, not
  customer-site diversity in the sense the model card "Held-out
  site protocol" requires ("train on Florida, test on Indiana — or
  any geographically disjoint set"). `-shadow` advancement requires
  held-out customer-site validation per the IRSAD precedent + the
  cv-ml hard rule on "different site than training data". The
  `plant_counter-0.2.0-candidate` checkpoint matches the
  `hotspot_unet-0.2.0-candidate` solar precedent — real-data trained
  but still subject to the held-out-site gate before `-shadow`.
- **Attribution discipline is non-negotiable.** Every derived
  artefact (MANIFEST.json + model card metrics + training-run
  summaries + customer-facing deliverables at `-prod`) carries the
  David et al. (2020) citation per the CC-BY 4.0 attribution clause.
  Without this, the platform violates CC-BY 4.0 §3(a)(1). The
  Decision section's verbatim citation paragraph is the canonical
  reference text.
- **No per-tenant negotiation needed.** CC-BY 4.0 + author-pre-
  distributed; operator IT lead onboards via supplier-relationships
  §4.1 (Medium-risk research-data source) without per-tenant DPA
  addendum. Counsel review reduces to the attribution-discipline
  confirmation per the Decision section above.
- **Cost**: free (CC-BY 4.0 + public hosting); operator-IT-lead time
  ~4 hours for download + adapter run + training kick-off.
- **Adapter is design-spec only in this ADR.** The function
  signature + four-step algorithm + output schema are documented
  here; the actual script lives in the follow-on workstream per
  Implementation plan Step 2. The implementer is bound by the
  signature contract; the algorithm is reference-grade not pseudo-
  code-grade. Per the IRSAD precedent (ADR-0001 →
  `scripts/adapt_irsad_to_npz.py`) the adapter's per-class /
  per-fallback details are decided at implementation time and
  documented in the script header docstring.

## Cross-references

- **ADR-0001** (`docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`)
  — IRSAD MIT adoption; the precedent for per-dataset adoption ADR
  shape + the two-stage `0.1.0-candidate → 0.2.0-candidate`
  versioning pattern this ADR inherits.
- **ADR-0003** (`docs/adr/ADR-0003-agriculture-plant-counter-dataset-format.md`)
  — the dataset-format ADR documenting the `.npz` per-tile schema
  (`input` + `density` + `plant_count_gt`) the GWHD adapter
  emits.
- **ADR-0005** (`docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md`)
  — the candidate-enumeration framework that flagged GWHD as the
  top first-adoption path; this ADR is the per-dataset selection
  ADR-0005 anticipated at its Verification section "Integration
  plan trace" Step 1 ("per-dataset ADR amendment, e.g., ADR-0006
  for GWHD").
- **Model card**: `ml/cards/agriculture/plant_counter.md` — the
  "Real-data candidates (future, under license review)" section is
  refreshed by this ADR's adoption + the planned `0.2.0-candidate`
  outcome.
- **Inference head**: `ml/inference/agriculture/models/plant_counter.py`
  — the consumer of the trained head's predictions; `forward()`
  expects `(B, 3, H, W)` and emits `{"density_map": Tensor[B, 1, H, W]}`,
  matching the adapter's output schema unchanged from ADR-0003.
- **Training scaffold**:
  `ml/training/agriculture/plant_counter_train.py` — the loader +
  training loop the GWHD-derived `.npz` files plug into via the
  unchanged ADR-0003 dataset contract.
- **Synthetic-v1 generator precedent**:
  `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`
  — the `_gaussian_density_at` helper is the precedent for the
  Adapter section Step 2 per-centroid Gaussian-kernel re-normalisation.
- **IRSAD adapter precedent**:
  `scripts/adapt_irsad_to_npz.py` — sibling adapter shape +
  convention the GWHD adapter mirrors.
- **IP framework**:
  `compliance/frameworks/intellectual_property.md` §4.2
  (training-data IP table) — agriculture plant-counter row is
  refreshed by this ADR to add GWHD as the adopted real-data corpus.
- **Supplier register**:
  `compliance/audit/supplier_register.md` §16 (training-data vendors)
  — GWHD authors row added by this ADR.
- **Change management procedure**:
  `compliance/runbooks/change_management_procedure.md` §6.3 (model
  version stage progression) — the change category for the
  `change.merged` audit event emitted at Implementation plan Step 8.
- **Audit-doc follow-up**:
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md` —
  thirty-sixth follow-up section appended by this ADR's
  documentation pass.
