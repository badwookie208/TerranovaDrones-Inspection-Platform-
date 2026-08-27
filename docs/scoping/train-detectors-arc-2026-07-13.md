# Train-the-Detectors Arc — bring in-house defect detection to production

> ## 📍 CURRENT STATE — 2026-08-05. Everything below this block is history.
>
> **Both detectors are now measured against blind ground truth, with a real negative
> control. The arc's question is no longer "is the detector any good" but "which
> class".**
>
> | | `hotspot_unet` | `uniform_anomaly` |
> |---|---|---|
> | recall, stratum A (systematic) | 33.3% (4/12) | 79.2% (19/24) |
> | recall, stratum B (enriched) | 7.8% (5/64) | **92.0% (138/150)** |
> | marked hotspots found | **0 of 39** | — |
> | flags on the 18 verified-clean frames | 6 | **0 of 750 modules** |
>
> **⇒ The platform finds dead strings well and does not find hotspots at all.**
>
> 🔑 **And "does not find hotspots" is NOT a model failure.** The head fires on **34 of
> 39** marked hotspots; the IEC 10 K single-cell floor declines every one, because they
> measure **2.2–8.4 K**. Re-centring each crop on the operator's own mark moves ΔT by
> **−0.1 K**, so that reading is real and not a crop artefact. The 5 the head misses
> entirely sit at or under the **2 K radiometric noise floor** — a perfect head would
> move at most 1 of them, and only into the monitor tier.
> ⇒ **The hotspot class is floor-limited END TO END. Its lever is DATA — a block with
> genuinely ≥10 K single-cell hotspots — not a retrain.** That is a **one-class** gap:
> dead strings are already served.
>
> **Shipped 2026-08-05:** stratum B labelled + both strata scored per accountable
> detector (**#538**); a `uniform_anomaly` scorer, so both detectors are reproducible
> from committed code (**#539**); a sub-floor **MONITOR tier** so the platform stops
> being silent on warm cells the standard will not report (**#540**).
>
> **Then the reporting half, same evening (#542–#546).** Detection was no longer the
> weakest link — what the report SAID about a detection was:
>
> * action labels were built from a loop index, so a **P0** safety-tier outage
>   printed as "P1" and a fourth class produced a nonexistent "P4" (**#542**);
> * the monitor tier entered `anomaly_count`, which feeds the **YoY delta, dashboard
>   rollup and CMMS payload** — every site's first re-flight would have shown a large
>   spurious increase (**#543**);
> * an LBD-scale outage was priced from a module count **capped by a 21 × 17 m
>   frame**, understating the most expensive class 10–16× (**#545/#546**).
>
> 🔴 **Every one was CI-green and found by rendering a report and reading it.**
> Details, plus the site-topology anchor (one inverter = one block ≈ 9,700 modules)
> and a retracted premise about LBD fragmentation:
> **[`outage-sizing-and-report-fidelity-2026-08-05.md`](outage-sizing-and-report-fidelity-2026-08-05.md)**.
>
> **Still true, and not softened by any of the above:** one site, one operator, one
> labeller — this does not license `-prod`, and `-shadow` needs a held-out SITE.
>
> Findings: [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md), [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md),
> [`uniform-scorer-finding-2026-08-05.md`](uniform-scorer-finding-2026-08-05.md), [`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md),
> [`outage-sizing-and-report-fidelity-2026-08-05.md`](outage-sizing-and-report-fidelity-2026-08-05.md).
> The gold set that produced them: [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md).

**Status (2026-07-20 — SUPERSEDED by the block above; the "the data is the bottleneck"
conclusion held until block 072 was labelled, and is now a per-class statement):**
⏹️ **CONCLUDED 2026-07-20 — no usable detector on this data; the
benchmark to build one is landed.** The arc ran end-to-end: crop-to-module shipped
(#412), a blind gold set + pixel-space eval was built and MERGED (PR #419), and
FOUR detector attempts (seg-head `hotspot_unet-0.4.0`, IRSAD classifier, field-fine-
tuned classifier, one-class autoencoder) were all scored on real Permian and all
failed — best precision **1.4%**. **Root cause: this block's defects are thermally
mild (all < 10 K ΔT, below the IEC actionable line); it reads essentially healthy,
and the models were never the bottleneck — the data is.** `-prod` now needs a flight
with ACTIONABLE (≥10 K) defects; the merged benchmark (see
[`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md)) is ready to score the next detector against it. Phase 0
COMPLETE + merged (#377–#380). **Date:** 2026-07-13; materially corrected 2026-07-15;
concluded 2026-07-20. **Domain:** solar + substation ML (`ml/inference/*`).

> ## ⛔ 2026-07-15 — this memo's core premise is FALSE. Read this first.
>
> This memo asserts that production defects come from **DJI Terra**, and frames
> the whole arc as moving in-house ML from `candidate` toward `prod`, validated
> against Terra as the reference oracle.
>
> **DJI Terra has no PV thermal inspection capability in any version. It never
> emits a defect CSV. There is no Terra oracle, and there never was.** The
> evidence — DJI's own function matrix, the installed 5.2.8 binary, a real flight
> processed through it, and the repo's own self-described-synthetic fixture — is
> in **`docs/scoping/terra-premise-correction-2026-07-15.md`**.
>
> **What inverts:**
> - **In-house HotspotUNet is not a someday-replacement for Terra. It is the only
>   detector we have.** The arc is the critical path to having *any* production
>   detection — which is why it un-pauses.
> - **D2's "Terra as the practical oracle" is void**, and with it the
>   Terra-validation gate. `tnv/shadow.py` + `tnv shadow` (#378, #380) have
>   nothing real to compare against. **Validating detection quality without an
>   oracle is now an open problem** — likely manual review against raw imagery to
>   start.
> - **PR ε' is the critical path**: `dirp_measure_ex` → real °C per frame →
>   `source_type="rjpeg_frame"` → HotspotUNet is the *entire* detection chain.
>   Its `libdirp` blocker is **gone** — DJI Thermal Analysis Tool 3 ships the
>   binary, and the °C formula was validated on a real 2026-07-14 Permian frame
>   on 2026-07-15 (22.46–53.59 °C). `dirp_measure` returns int16 **deci-Celsius**,
>   ÷10, **no Kelvin term** — the postscript's outline below that subtracts 273.15
>   is wrong by ~273°. Prefer `dirp_measure_ex` (float32 °C directly).
> - **Still genuinely gated:** honest `-prod` promotion metrics on flight volume;
>   substation corona (UV camera).
>
> The D1–D6 decisions below are preserved as written for provenance. **Read every
> "Terra" in them as a phantom.** Phase 0 shipped CI-green because every test
> mocked or synthesized the Terra side — green over invented fixtures proves only
> that the code parses what we imagined.

The D1–D6 decisions below still hold *except where the correction above voids
them*, and two "gaps" this memo implied were buildable turned out otherwise on
reading the code (see the Phase-0 postscript).

> ## Phase 0 postscript (2026-07-13, after shipping the harness) — READ BEFORE reopening
>
> Phase 0 (shadow-mode harness + gate enforcement) shipped: **#377** publishability
> gate at the deliverable boundary, **#378** comparison core `tnv/shadow.py`
> (Terra as reference oracle), **#379** faithful port of the backend Terra parser
> into `tnv/terra_ingest.py` (the operator package is import-isolated from
> `terranova.backend`), **#380** the `tnv shadow` runner + `analysis/shadow_comparison.json`.
>
> **Two corrections to this memo's framing, verified by reading the code:**
>
> 1. **D3's "radiometric ΔT post-step" is a NO-OP on the production ortho path.**
>    `detect()` passes `temp_array = extraction.data`, which on the
>    `validated_ortho` path is a *validated radiometric orthomosaic in °C*
>    (Terra/Pix4D radiometrics baked in), and `hotspot_unet.detect` samples
>    peak/baseline straight from it — so `delta_t_c` is **already a real
>    radiometric ΔT** (and ΔT is relative, so emissivity/atmospheric error
>    largely cancels). The `[10,50]°C remap` in the model card is a **training-
>    data adapter** for the non-radiometric IRSAD chips, *not* the inference path;
>    it affects the model's **detection quality** (where it fires), which is the
>    D1/D2 fine-tune concern — gated on real customer flights. The shadow harness's
>    ΔT metrics are meaningful on the ortho path.
>
> 2. **The R-JPEG `_invert_dji_radiometric` is code-complete, not a stub.** It
>    lives in `thermography/extract/substation/thermal.py` (shared with solar
>    `rjpeg.py`): SDK loader, `_build_dji_measurement_params` (pure + tested),
>    pressure scaling, provenance, capture-time, and the deliberate
>    `NotImplementedError`-when-SDK-absent guard are all implemented and tested
>    (tests mock the SDK). The **only** unimplemented piece is `_run_dji_inversion`'s
>    native ctypes call sequence, **deliberately deferred to "PR ε'"** because it
>    needs the native `libdirp` binary (DJI developer-portal download, not pip)
>    **and** real DJI R-JPEG fixtures to validate. Latent bug to fix when it's lit
>    up: the docstring says `dirp_measure` returns *uint16* decikelvin but the
>    outline uses `c_int16`/`np.int16`. Do **not** write it blind — unvalidatable
>    native code risks silently-wrong temperatures → wrong severity → wrong reports.
>
> **Net:** the arc's remaining work is gated on (a) real customer flight volume
> for the honest `-prod` metric + detection-quality fine-tune, and (b) the DJI
> Thermal SDK binary + real R-JPEGs for the per-frame inversion. Phase 0 is the
> clean paused boundary. **Lesson: these were validation-gated, not
> implementation-gaps — read the code before scoping ML "next" work.**

## The one-paragraph reframe

This is **not a greenfield ML build**. The training infrastructure is already
built and *proven end-to-end*: a working training loop, an eval harness with a
hard "no fabricated metrics" rule, a model registry with a
`scaffold → candidate → shadow → prod` lifecycle + a gate that blocks anything
below `prod` from customer deliverables, dataset ADRs, and provenance manifests.
`HotspotUNet` is already trained on real public data (IRSAD) and sits at
`0.2.0-candidate`. So the arc is "advance the candidate detectors across the
prod line and stand up the rest" — and the long pole is **data + validation,
not ML engineering**.

## Why this exists (and why it's an investment, not a gap-fix)

Today the platform does NOT detect raw anomalies in-house. Production solar
defects come from **DJI Terra** (a commercial tool): a flight is processed in
Terra → Terra exports thermal anomalies → the backend ingests them
(`app/ingestion/pipeline.py` via `scan_terra_folder` + `parse_defects`) and does
the valuable part — classify into the IEC TS 62446-3 taxonomy (`tnv/classify.py`),
assign severity, map to modules, compute estimated $ loss, report. Substation
defects are **batch-ingested** (`POST /inspections/{id}/substation-defects`,
`defect_service.batch_ingest_substation_defects`), operator/external-provided.

So the product works without in-house detection. Training the detectors buys:
- **(a) Terra independence** — remove the per-flight dependency + cost on a
  commercial tool (which is a competitor — Raptor Maps).
- **(b) Full-stack ownership / differentiation** — "our own detection model."
- **(c) Capabilities Terra does poorly** — soiling, substation corona/partial-
  discharge, component classification.

It is an investment weighed against customer-facing features, and its
prod-promotion loop is **gated on real customer flight data the platform doesn't
have yet** (see Blockers). Do NOT rush it speculatively.

## Current state (grounded — verified 2026-07-13)

Registry (`ml/inference/solar/thermal/_version.py`): stages
`scaffold | candidate | shadow | prod`; downstream must refuse to publish any
`SolarDetection.model_version` whose stage is not `prod`.

| Detector | Stage | Reality |
|---|---|---|
| **HotspotUNet** (solar) | `0.2.0-candidate` | Trained synthetic → IRSAD (real, MIT, 20K chips; ADR-0001) → also evaluated on a 2nd real set (Mendeley/Pruthviraj). Pixel F1 ≈ **0.73** on positive-class chips — but on **weak labels** (thresholded masks, not hand-drawn), which the card says is NOT a basis for `-shadow`. Checkpoints + `training_run_irsad.json` + MANIFEST present. |
| **PatternClassifier** (solar) | `0.1.0-scaffold` | `raise NotImplementedError("weights not yet trained")`. Second-stage refiner on hotspot; a cheap geometric prior currently overrides it. |
| **SoilingDetector** (solar) | `0.1.0-scaffold` | `NotImplementedError`. No dataset chosen yet. |
| **Component classifier** (substation) | started | HuggingFace `andrzejdd` dataset + adapter + eval script + a `checkpoints/component` dir. Furthest substation head. |
| **ThermalAnomaly / Corona / Vegetation** (substation) | scaffold | `NotImplementedError`. Corona needs **UV-camera data** → hardware-gated (ties to Move #3 EL). |

What already exists to reuse: adapters (`scripts/adapt_irsad_to_npz.py`,
`adapt_huggingface_andrzejdd_to_npz.py`, synthetic generators), training scripts
(`scripts/train_solar_hotspot_irsad.py`), eval scripts
(`scripts/eval_solar_hotspot_*`, `eval_substation_component_*`), the eval harness
(`ml/eval/solar/thermal/evaluate.py`), and the ADR + model-card process.

What does NOT exist yet: **any shadow-mode runner** (grep confirms only the
registry references the stage), hand-annotated ground-truth eval sets, a
radiometric-calibration path, and any wiring of `ml/inference` into the
production backend ingestion (Terra is the only production path today).

## Load-bearing decisions (resolve via AskUserQuestion when picked up)

| # | Decision | Options (recommendation) |
|---|---|---|
| **D1** | Ground-truth labeling for the eval sets (the prod gate needs real, not weak, labels) | (a) In-house operator draws polygons on real ortho tiles [slow but free, builds a private asset]; (b) Labeling vendor [$; faster]; (c) **Use Terra output as pseudo-ground-truth for shadow comparison + a small hand-labeled "gold" set to calibrate** — RECOMMEND (c): pragmatic, you already ingest Terra, and a few hundred gold tiles set the honest threshold. |
| **D2** | Validation / promotion oracle | (a) Compare in-house vs **Terra** on real flights, promote when it matches/beats Terra (Terra as practical oracle — but Terra isn't perfect truth); (b) Compare vs **hand-labeled ground truth** only (rigorous, slower); (c) **Both — Terra for volume/shadow, gold set for the honest metric that gates prod** — RECOMMEND (c). |
| **D3** | Radiometric path (severity/loss keys off absolute ΔT; current checkpoints are non-radiometric normalized intensity) | (a) Retrain on radiometric ΔT tiles; (b) Keep the intensity model + compute ΔT/severity in a separate calibrated post-step from the radiometric ortho — RECOMMEND (b) for v1 (decouples detection quality from calibration; matches the existing `thermography/extract` radiometric path). |
| **D4** | Scope + sequencing | (a) **Solar-only first** — push hotspot to prod, then pattern + soiling; (b) Solar + substation-component in parallel; (c) Everything incl. corona — RECOMMEND (a): hotspot is furthest, highest-value, and corona is hardware-blocked. |
| **D5** | Prod-promotion timing vs customer data | (a) Build the shadow harness + advance candidates on public data NOW, but **formally gate `-prod` promotion until real inspection volume exists**; (b) wait entirely until first customers — RECOMMEND (a): the enabling software + candidate improvements don't need customers; only the honest prod metric does. |
| **D6** | Primary goal (shapes head priority) | (a) **Terra replacement** (cost/independence → hotspot first); (b) **Terra augmentation** (soiling + substation corona, which Terra lacks → differentiation); (c) both, phased — RECOMMEND (c) with (a) first. |

## Phase decomposition (each phase = its own small-bite arc)

- **Phase 0 — shadow-mode harness + gate enforcement** (software, no customer
  impact, no new data). Run the in-house detector *alongside* Terra on ingested
  flights, log both to a comparison store, surface nothing to customers. Wire
  the registry's scaffold/candidate gate into `tnv/detect.py` / the backend so a
  non-`prod` detection can never reach a deliverable. **The enabler; safest
  first PR; unblocks everything.**
- **Phase 1 — HotspotUNet → `shadow` → `prod`**: build a small hand-labeled gold
  eval set (D1), run the eval harness for an honest supervised metric, add the
  radiometric severity post-step (D3), shadow-compare vs Terra (D2), promote when
  criteria met.
- **Phase 2 — remaining solar heads** (PatternClassifier, SoilingDetector):
  choose datasets, train via the proven hotspot recipe, eval, shadow, promote.
  Parallelizable.
- **Phase 3 — substation** (component first — data exists; then thermal-anomaly;
  **corona gated on UV-camera hardware** → coordinate with Move #3 EL).
- **Cutover** — flip promoted (`-prod`) detectors into production ingestion with
  Terra as fallback/comparator; keep Terra as the baseline until a detector
  demonstrably beats it.

## Dependencies + blockers

- **Real customer flight data** — prerequisite for honest `-prod` promotion (per
  ADR-0001's "real customer-site flight evaluation" follow-up). Platform is
  pre-first-paying-customer, so prod promotion is **gated on inspection volume**
  arriving (same shape as other "wait for customers" items). Candidate-quality
  work on public data is NOT blocked.
- **Labeling capacity** (D1) — time or $ for the gold eval set.
- **Substation corona = hardware** (UV camera / Ofil/CoroCAM data) → gated, ties
  to Move #3 EL's hardware track.
- **Compute** — training these small UNets/classifiers is cheap (already done
  locally); no cloud-GPU dependency at current data scale.

## Governance (cv-ml hard rules — non-negotiable)

- **No fabricated metrics** — every number in a model card or customer
  deliverable must come from a real run of `ml/eval/.../evaluate.py` against
  documented ground truth (enforced by the harness's own docstring).
- **Scaffold/candidate gate** — nothing below `-prod` may appear in a customer
  deliverable; the promotion criteria live in each model card.
- **Dataset license + provenance** — every training source needs an ADR with
  license verified + a MANIFEST (the IRSAD/ADR-0001 pattern).

## Strategic alignment + anti-priorities

- **Priority 1 (solar + substation focus):** direct — this deepens both. **Solar
  + substation ONLY.** The methane/agriculture heads are also scaffolded but are
  strategic anti-priorities (no new investment) — do NOT train them in this arc.
- **Priority 3 (robust backend):** the shadow harness + gate enforcement +
  registry discipline all reinforce it.
- **Anti-priority within this arc:** don't chase a fancier architecture
  (chip-classifier + tile-segmenter, two-stage pretrain) before the simple
  candidate→prod path is proven; don't promote on weak labels; don't train
  methane/ag.

## Effort estimate (rough)

- **Phase 0** (shadow harness + gate): ~1 focused arc, pure software, no data.
- **Phase 1** (hotspot→prod): ML work is days; the **gold-label eval set + real-
  flight shadow loop is the real cost** (weeks + labeling effort/$; partly gated
  on customer flights).
- **Phases 2–3**: per head, days of ML *if* the dataset exists; substation corona
  blocked on hardware.
- **Bottom line:** the code is the small part. **Data acquisition + honest
  validation is the arc.**

## Cross-references

- `ADR-0001-solar-hotspot-irsad-dataset.md` (dataset choice + provenance),
  `ADR-0002-substation-thermal-anomaly-dataset-format.md`
- `ml/inference/solar/thermal/_version.py` (registry + stage gate),
  `ml/eval/solar/thermal/evaluate.py` (no-fabricated-metrics rule)
- `ml/cards/solar/thermal/*.md`, `ml/cards/substation/*.md` (per-head promotion
  criteria)
- Move #3 EL ([`competitive-el-inspection-arc-2026-06-28.md`](competitive-el-inspection-arc-2026-06-28.md)) — shares the
  substation UV/corona hardware dependency
- `docs/scoping/strategic-direction-2026-06-23.md` (solar+substation focus this
  arc respects)
