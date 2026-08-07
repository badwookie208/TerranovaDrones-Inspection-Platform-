# Model card: `module_segmenter`

Model version (current stage): `module_segmenter-0.2.0-candidate`

> **Read first — this component emits no detections and is therefore the easiest
> thing in the pipeline to be wrong invisibly.** It answers "where are the panels in
> this frame" and returns a **binary mask**. Every downstream head only ever sees
> pixels this mask kept. A panel it fails to mask produces no crop, no detection, no
> review card and no line in any count — the failure appears nowhere in the output,
> as an absence. It is version-stamped into each detection's `model_version` as a
> `segment:` component (`_combine_model_versions`) precisely because that is the only
> way the publishability gate can see a component that emits no records of its own
> (#405).

## Intended use

Upstream stage of the crop-to-module architecture
(`docs/scoping/crop-to-module-arc-2026-07-15.md`): segment panel **rows** in a
640×512 DJI M3T R-JPEG thermal frame, so `module_crops_from_mask` can subdivide each
row along its long axis into per-module crops for the classifying heads.

It exists because the platform had no answer to "where are the panels" at all, and
the consequence was measured: on the 2026-07-14 Permian flight **100% of 24,462
detections landed on hot desert** — not one on a panel
(`docs/scoping/panel-segmentation-gap-2026-07-15.md`).

## Out-of-scope use

- **Module instance segmentation.** The label unit is a **row**, not a module.
  Modules are recovered downstream by subdividing a row at a derived pitch; the
  phase of that subdivision is not aligned to true module boundaries (known,
  unsolved — see the arc memo).
- **Defect detection.** A mask is not an anomaly. `hotspot_unet` and
  `uniform_anomaly` decide what is wrong with a module.
- **Any site other than 2W Permian.** See "Known failure modes" — the
  normalisation makes this model's behaviour a function of the whole scene, and
  every frame it has ever seen is one desert site.
- **Survey-grade geometry.** Mask polygons carry no georeferencing; real geometry is
  rebuilt from the module's box in frame pixels through the frame's own pose.

## Input

Per-frame **p1–p99 percentile normalisation to [0,1]** (`NORM_PCTL = (1.0, 99.0)`),
applied identically by `ModuleSegmenter.normalise`, by
`scripts/adapt_permian_modules_to_npz.py` and by
`scripts/adapt_block072_rows_to_npz.py`. **These three must not drift** — a train/serve
input mismatch is exactly the bug #413 existed to fix on the hotspot head.

Normalisation is structural, not hygiene: **a January panel is colder than July
ground** (scene means 22.4 vs 40.3 °C). An absolute-°C input teaches "warm = panel",
which is true in July and inverts in January. The mask must come from *structure*.

The same trap has a second face, recorded because it is the obvious "fix": **do not
threshold on temperature to find panels.** Panels are not the coldest thing in frame
— the shadow under each tracker row is (~28–32 °C vs the panels' ~40–45 °C). A
cold-threshold mask selects the shadow *and* deletes the very hotspots the pipeline
exists to find.

## Architecture

4-stage U-Net, `base_channels=16` (half of `HotspotUNet`'s 32). Panel rows are
high-contrast, rectilinear and repetitive; the corpus is dozens of frames. More
capacity buys memorisation, not generalisation.

`segment()` thresholds at **0.6**, not 0.5: a threshold sweep (2026-07-25) showed 0.6
cuts bare-ground boundary speckle ~30× (257 px vs 7,722) at negligible cost to true
coverage. ⚠️ The trainer's in-loop `evaluate()` thresholds at **0.5** on
pre-normalised tiles — **a different number for the same weights.** Only
`scripts/eval_module_segmenter_vs_truth.py`, which goes through `segment()`, is
comparable to the numbers below.

## Training data

**0.2.0 (current default) trains on BOTH corpora — 73 frames.** This is not a
convenience; see the ablation below.

- `ml/training/solar/thermal/data/permian_modules_v1` (ADR-0032) — 49 train / 12 val,
  labelme polygons. **83% January**: diagonal rows, panels colder than ground.
  **17 of its 49 training frames are bare desert with an all-zero mask**, on purpose —
  "ground is not a panel" is the lesson the hotspot head never learned, and BCE over
  those frames is where it gets learned.
- `ml/training/solar/thermal/data/block072_rows_v1` (ADR-0032) — 24 train / 9 val,
  operator-drawn row outlines. July, horizontal rows, and **it contains the faults**.
  ⚠️ **Zero bare-ground frames.**

🔴 **THE ABLATION IS THE LOAD-BEARING RESULT, not the retrain.** Trained on
`block072_rows_v1` **alone** — the newest, most relevant, fault-carrying corpus, and
the intuitive choice — the model **beats the July bar** (IoU 0.819, recall 0.927) *and*
paints panels onto **4 of 4** held-out bare-ground frames, up to **55% of a frame**,
while its January IoU collapses 0.882 → 0.387. That is the original desert-firing
failure resurrected, and **a val split with no negatives in it is structurally blind to
it**. Both corpora, always.

**0.1.0 (superseded 2026-08-02, retained as lineage)** trained on
`permian_modules_v1` only.

Loss: **Dice + BCE** (not the focal-Tversky `hotspot_train` uses, which is tuned for
tiny rare blobs). Augmentation is mandatory at this corpus size: random square crop
plus the full dihedral group, so "row" is learned as a structure rather than as a
direction.

**Confidentiality:** tiles are derived from confidential customer imagery (ADR-0032)
and are **never committed**. `MANIFEST.json` is, and carries the seed, split policy,
per-frame sha256 and honest-scope caveats; the corpus is rebuilt from the SD card via
the adapter.

## Eval data

`ml/training/solar/thermal/data/block072_rows_v1` (ADR-0032) — **the first ground
truth this model has ever been measured on.** The platform owner outlined panel
**rows** on 33 block-072 July frames (167 row shapes, 33/33 files), in magenta ink on
the raw `_T.JPG`: the only colour with **zero** natural pixels on a false-colour DJI
preview, measured over 40 frames.

Split: **whole-frame**, stratified by the fault classes each frame contains. Whole
frames because tiles from one frame share ground, sun and row geometry — a patch or
pixel split leaks. **9 frames held out.**

⚠️ **The ink does not touch the radiometry.** It lives in the JPEG preview; the
thermal APP segments survive an editor round-trip. Verified directly: the extracted
°C arrays are **bit-identical** between marked and unmarked copies (max |ΔT|
**0.0000 K** across 24k ink pixels on all 9 held-out frames), and re-scoring on the
unmarked originals reproduces the metrics exactly. Without that check, a model that
learned to trace the operator's pen would score beautifully.

## Metrics

**9 held-out block-072 frames, scored through `segment()` at its served threshold
0.6.** Committed verbatim at
`ml/training/solar/thermal/checkpoints/eval_module_segmenter_block072_val.json`
(0.2.0) and `..._val_0.1.0.json` (0.1.0). Reproduce with
`scripts/eval_module_segmenter_vs_truth.py`.

| metric | 0.1.0 (superseded) | **0.2.0 (current)** |
|---|---|---|
| IoU | 0.548 | **0.806** |
| **recall** | 0.613 | **0.959** |
| precision | 0.839 | 0.835 |
| per-frame recall (min / med / max) | 0.31 / 0.67 / 0.82 | 0.92 / 0.96 / 0.99 |
| recall **inside** operator-marked faults | **0.302** | **0.954** |
| recall elsewhere | 0.675 | 0.960 |
| → at a fault it finds | **45%** as much panel | **99%** |

**Selection: the LAST epoch, not the best-val epoch.** The val split above *is* the
reported bar, so keeping the epoch that scores best on it would be selecting on the
test set. Nothing in these numbers was chosen by them.

🟢 **What 0.2.0 fixes.** 0.1.0's failure shape was HIGH PRECISION, POOR RECALL, **worst
exactly where a fault is** — it did not hallucinate panels, it failed to find them, and
at a fault it found 45% as much panel as elsewhere. That is what training on a
fault-free corpus predicts: of `permian_modules_v1`'s 40 labelled frames, **0 contain a
module more than 8σ above its neighbours** (strongest anywhere: 6.1), while marked bad
diodes run +17.5 K peak against neighbours spanning ~2 K. **This was the binding
constraint on the whole detector** — a fault the segmenter never emits is invisible to
every head at every threshold, and no threshold change can recover it. 0.2.0 closes it:
recall at a fault is now within 1% of recall everywhere else.

⚠️ **Precision did not improve** (0.839 → 0.835) and was not expected to. 0.1.0's
problem was never that it painted things that were not panels.

⚠️ **Known regression, bounded.** On held-out bare ground 0.2.0 paints **1,334 px**
(0.4% of one frame in four) where 0.1.0 painted none. Measured through the consumer
rather than by pixel count: that becomes **2 blobs** past `MIN_ROW_AREA_PX`, **0**
survive `plausible_rows`, and therefore **0 module crops**. The GSD-anchored depth
bound absorbs it — which is what it was added for.

⚠️ **Untested: JULY bare ground.** The block-072 flights start and end on-array, so no
off-array frames exist on disk; every bare-ground frame above is January. A deliberate
transit capture on a future flight is the only way to close this.

## Known failure modes

- **Per-frame percentile normalisation makes the mask a function of the whole
  scene.** Controlled test (3 real frames, 188 modules; add a known ΔT to real pixels
  and re-run): heating **only the ground** — every module pixel untouched — destroys
  **99.5%** of the mask. Heating a single module alone drops its survival from 97% to
  22–50%. Both effects are real; the scene-composition one is the more dangerous.
  ⚠️ **Do not "fix" this at inference only** — the model was trained with these
  percentiles, and an inference-only change recreates the train/serve mismatch #413
  existed to fix. A real fix needs retraining.
- **Season and orientation.** Trained 83% on January (diagonal rows, −3..40 °C),
  served on July (horizontal rows, 22..54 °C).
- **Bare-ground speckle.** Mitigated downstream, not here: `plausible_rows` bounds the
  row depth against the GSD, after speckle in a bare-desert frame was sliced into 65
  "modules" (a 190 px sliver at a self-derived 5.6 px pitch). The segmenter is still
  free to emit the speckle; the consumer is what refuses it.
- **Contrast polarity is unmeasured off-site.** Per-frame normalisation preserves
  *sign*. A site where panels are HOTTER than ground is a polarity this model has
  never seen. See `docs/scoping/multi-site-generalisation-2026-07-30.md` Tier 2b.

## Downstream effect (block-072 A/B, 2026-08-02)

Same 1,455 frames, same code, segmenter checkpoint the only difference. The segmenter
feeds every head, so its metrics are not the whole story — this is what the platform
actually does differently:

| | 0.1.0 | 0.2.0 |
|---|---|---|
| module observations | 29,834 | **75,290** |
| modules per frame (a frame holds ~110) | 20.5 | **51.7** |
| hotspot detections | 197 | 1,004 |
| hotspot flag rate | 0.66% | **1.33%** (a real site runs 1–3%) |
| operator-marked fault regions covered | 3 / 4 | 3 / 4 |

⚠️ **Detections grew ×5.1 while coverage grew ×2.5**, and the growth is **not**
concentrated in the confirmed fault regions (×3.6 there). This comparison supports
**no precision claim in either direction** — the 4 marked regions are not exhaustive
ground truth for the block. Region 4 is missed by both versions (pre-existing).

**RESOLVED 2026-08-02 — the flag-rate doubling is COMPOSITION, not degradation.**
40 frames, both segmenters, every crop routed through the production
`_gated_module_verdict`:

| crop set | n | flag rate |
|---|---|---|
| shared (both arms) | 509 | 1.18% -> **1.18%** (flat) |
| **new-only (0.2.0 recovered it)** | 1,773 | **2.59%** |
| lost (0.1.0 only) | 176 | 1.70% |

New-only crops are **78% of all crops** and flag at **1.8x the shared rate**; had they
flagged at the shared rate the sample yields ~40 detections instead of 66. 
Two expectations DROPPED on measurement: (a) "new crops are frame-edge junk" -- edge
crops fall **53.9% -> 31.1%** and new-only are only 26.3% edge, so the new mask is MORE
interior; (b) "the extra flags are weak" -- dT distributions are near-identical
(p10 10.2 -> 10.5, p50 13.3 -> 14.2) and new-only crops supply ~86% of the new arm's
detections, so they are the same strength.

⚠️ **STILL OPEN: why the newly-found modules flag 1.8x more.** Either they are
**enriched in real faults** -- the designed effect, since 0.1.0's recall inside marked
faults was 0.302 vs 0.675 elsewhere, so what it missed is disproportionately faulty --
or they are **intrinsically harder modules** yielding more false positives. Reading 1
has the stronger prior but is NOT proven here, and the 4 marked regions are not
exhaustive ground truth so they cannot arbitrate. **Resolution is operator
adjudication of a sample of new-only detections.**


⚠️ **Counts feed the loss model.** Any loss figure from a pre-0.2.0 run is not
comparable to one taken after it.

## Stage promotion criteria

Stages: `scaffold` → `candidate` → `shadow` → `prod`.

| To | Criteria | Status |
|---|---|---|
| `candidate` | Training pipeline composes end-to-end; loadable via `from_pretrained()`; real-data training on a documented corpus. | ✓ 0.1.0 (`permian_modules_v1`) and 0.2.0 (`permian_modules_v1` + `block072_rows_v1`), both ADR-0032. 0.2.0 additionally has held-out evaluation against **operator-drawn ground truth**, which 0.1.0 never had. |
| `shadow` | **Held-out-SITE** evaluation. The corpora here are **one site, three flights, one aircraft, one operator, one labeller (no inter-rater agreement)** — two seasons and two tracker tilts, which is the failure mode most likely to bite first, but *not* site-general. | **Pending**, and gated on data that does not exist yet: a second site. |
| `prod` | Shadow-mode evidence over ≥1 customer-site flight, output logged but not surfaced. | Blocked on `-shadow`. |

`-candidate` is **not** a deployment posture. Every detection carrying a
`segment:module_segmenter-0.2.0-candidate` component is unpublishable by the gate, by
construction and on purpose.

## Version history

| version | date | corpus | held-out IoU / recall | note |
|---|---|---|---|---|
| 0.1.0-candidate | 2026-07-16 | `permian_modules_v1` | 0.548 / 0.613 | **SUPERSEDED 2026-08-02.** Retained on disk as lineage. Went blind at faults (45% of elsewhere-recall). |
| **0.2.0-candidate** | **2026-08-02** | + `block072_rows_v1` | **0.806 / 0.959** | Current default. Fault blindness closed (99%). |

### How 0.2.0 was selected — and which file it actually is

0.2.0 came out of a **two-arm comparison**, both 60 epochs, run 2026-08-02. The
training records are committed alongside the weights:

| arm | corpora | own-val IoU / P / R | record |
|---|---|---|---|
| A | `block072_rows_v1` only | 0.817 / 0.855 / 0.948 | `training_run_module_segmenter_20260802T140706Z.json` |
| **B — promoted** | both corpora | 0.797 / 0.817 / **0.970** | `training_run_module_segmenter_20260802T142207Z.json` |
| (timing) | both | 0.318 / 0.318 / 0.998 | 1-epoch smoke run, `...20260802T140120Z.json` — not a result |

⚠️ **Arm A scored HIGHER on its own validation split and was still not chosen.** That
split is block-072-only, so its numbers are not comparable to B's; B trains on both
sites' corpora and wins on **recall** (0.970 vs 0.948), which is the metric that
matters here — a module the segmenter misses is one the crop-to-module head never gets
to look at. The held-out table above (0.806 / 0.959) is the comparable measurement:
nine held-out block-072 frames scored through `segment()` at its served threshold.

🔑 **Each record names a checkpoint file you will not find in the repo.** The trainer
writes `*.new.pt` deliberately, so a run can never land on served weights, and
`.gitignore` excludes those. Arm B's checkpoint was promoted by copy:

```
module_segmenter-armB-both.new.pt  ==  module_segmenter-0.2.0-candidate.pt
sha256 d42c97d98012f779…            (verified byte-identical, 2026-08-07)
```

Without that line the committed record reads as an experiment that went nowhere,
rather than as the training provenance for the segmenter now in the `-prod` stack.

## Reproducing

```bash
# rebuild the corpora (needs the SD card; tiles are never committed)
python scripts/adapt_permian_modules_to_npz.py --export-dir "<...>"
python scripts/adapt_block072_rows_to_npz.py

# train on BOTH corpora, held-out bar from block-072
python scripts/train_module_segmenter_permian.py --epochs 60 \
    --data-root ml/training/solar/thermal/data/permian_modules_v1 \
    --data-root ml/training/solar/thermal/data/block072_rows_v1 \
    --val-root  ml/training/solar/thermal/data/block072_rows_v1

# score through the SERVED path against the operator's outlines
python scripts/eval_module_segmenter_vs_truth.py --checkpoint <ckpt> --frames val
```

⚠️ **Train on both corpora.** `block072_rows_v1` contains **zero** bare-ground frames.
Trained on it alone the model beats the July bar *and* paints panels onto **4 of 4**
held-out bare-ground frames, up to **55% of a frame** — the original desert-firing
failure, resurrected, and invisible to a val split with no negatives in it. Measured,
not feared (#497).

⚠️ **Score on frames the model never trained on.** The 33 marked frames are training
data now; scoring a retrain on them is circular, and that circularity is what made the
DJI Terra work worthless.

## Maintainer / contact

TerranovaDrones platform owner. Arc memo:
`docs/scoping/crop-to-module-arc-2026-07-15.md`. Corpus provenance: ADR-0032.
