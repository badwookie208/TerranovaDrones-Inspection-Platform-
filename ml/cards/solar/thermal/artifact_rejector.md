# Model card: `artifact_rejector`

Model version (current stage): `artifact_rejector-0.2.0-candidate`

*(0.1.0 = trained on the first 500 labels, shipped #657. 0.2.0 = retrained on
all 898, 2026-08-17. The version moved because the training corpus nearly
doubled and its composition changed — see Training data.)*

## Intended use

Scores an **existing** `SolarDetection` with **P(artifact)** — the probability
that it is a field artifact (bare ground, sun glint, an edge band) rather than a
real module defect. It emits no detections of its own; `detect` stamps the score
onto records the `hotspot` head already produced.

**The only consumer today is the review queue's ORDER.** `tnv/review_queue.py`
sorts most-likely-real first instead of by |ΔT|.

## 🔴 Out-of-scope use — it does not reject anything

Despite the name, at `-candidate` **nothing is dropped on this score.**
`_gated_module_verdict` does not consult it and `_build_unpublishable_reasons`
does not either. Ordering a queue cannot lose a defect; rejecting can. Turning it
into a gate is an owner decision on a measured defect-loss cost, and needs
held-out validation this model does not yet have.

Also out of scope:
- **ΔT, severity or IEC class** — it consumes those, it does not produce them.
- **Anything on a non-solar domain**, and anything at a site whose ground is not
  Permian desert (see Limitations).

## Training data

**900 operator adjudications** of Permian block 087 sortie 1 (2026-08-11 flight),
in two batches. After dropping 2 `unsure`: **396 real defects, 502 artifacts**
(373 `ground`, 87 `reflection`, 24 `edge`) across **585 source frames**.

🔴 **THE CORPUS IS SELF-SELECTED, AND THAT BOUNDS EVERY NUMBER BELOW.** The first
500 (adjudicated 2026-08-13) were the top 500 by |ΔT|; the second 400
(2026-08-17) were selected **by this model's own score** after v0.1.0 shipped.
That is the active-learning loop working as designed, but it means the corpus
over-represents exactly what the model was already confident about, and is not a
random sample of the 5,837 flagged detections. **Cross-validated figures on it
overstate performance on the full population.**

⚠️ `reflection_artifact` is a *confirmed* verdict but its config entry reads
`label = "Reflection artifact (FALSE POSITIVE)"`, `severity = "Reject"`. It is
trained as an **artifact**, whatever the verdict field says.

🔴 Inputs are module crops in **real °C**, regenerated from the source frames.
The saved `*_thermal.png` thumbnails are NOT usable: `save_thermal_crop` applies
a per-crop p2–p98 stretch, which across 400 crops leaves p99 and p100 with
**sd 0.0** (constant features) and turns every percentile into a position within
that crop's own range rather than a temperature. A model trained on those and
served real °C degrades silently. Regeneration is possible because
`source_frame_name` (#651) and `module_id` identify the crop; the re-key control
is that regenerated crop medians match the recorded `baseline_temp_c` within
0.5 K for **97.0%** of detections, median error 0.000 K.

## Evaluation

**Frame-grouped** 5-fold CV — detections in one frame share lighting, row
geometry and segmenter behaviour, so a detection-level split leaks.

| | |
|---|---|
| CV AUC (898 labels) | **0.982** (sd 0.001 over 8 seeds) |
| label-permuted control | **0.500** |

| real-defect cost | artifacts caught | precision |
|---|---|---|
| — | — | 44.1% (corpus base rate) |
| 2% | 84.3% | 83.1% |
| 5% | 93.0% | 91.5% |
| 10% | 97.2% | 96.2% |

⚠️ **The precision column is against the CORPUS base rate of 44.1%, not a
production queue's.** It is not comparable to the v0.1.0-on-500 figures (base
rate 20.1%), because the corpus itself changed. Do not read the improvement from
54.9% to 91.5% as a gain in the world.

### 🔑 The ONE unbiased number, and it is lower

Before the second batch entered training, v0.1.0 (fit on the first 500 only) was
scored against those 400 items **it had never seen**:

| | |
|---|---|
| **held-out AUC** | **0.897** |
| held-out queue precision | **74.2% real**, against 20.1% under |ΔT| ordering |
| 5% real lost | 45.6% of artifacts caught |
| 10% real lost | 65.0% caught |

⇒ **the re-ranking benefit is PROVEN on unseen data — 20.1% → 74.2%.** ⇒ the
REJECTION trade is roughly half what cross-validation promised (45.6% vs 80.4%
at 5% cost), which is the direct argument for staying ranking-only.

⚠️ Even 0.897 is not a clean population estimate: those 400 were the items the
model itself ranked into the top 500, so the range is restricted by the model's
own output, which deflates AUC. It is a lower bound, not a like-for-like number.

⏭️ **The measurement still missing is a RANDOM sample** of the 5,837, adjudicated
without regard to score. Nothing else gives an unbiased precision and AUC over
the real population.

Re-ranking effect: the top 50 of the block-087 queue become **50/50 real**
(2/25 and 7/50 under |ΔT| ordering); half the real defects arrive after **50**
items instead of 348, 80% after **85** instead of 435.

🔑 **|ΔT| is not a weaker key, it is an actively bad one** — AUC **0.337**
against these labels, i.e. anti-predictive, because bare August desert outruns
the modules so the hottest detections are disproportionately ground. `confidence`
is also anti-predictive (0.391).

### The frame median is production's, not a convenient stand-in

`rec_base_rel` is `baseline_temp_c` minus **`median(temp[mask > 0])`** — the frame
panel median `detect` feeds the rejector. The first version of the training script
used the median of per-module BASELINES instead. Measured over 30 frames the two
differ by mean **−0.29 K, sd 0.94 K**, against a feature whose whole signal is the
1.4 K gap between real (+0.10) and ground (−1.32): a small bias, but scatter
two-thirds of the signal, and completely invisible — train and serve would have
meant different things by the same feature. The script now REQUIRES the panel
medians as an argument and yields NaN for a frame it lacks, rather than falling
back to the quantity the argument exists to prevent.

(Correcting it moved CV AUC 0.963 → 0.961, inside the seed spread, and improved
every operating point slightly.)

## Limitations

- ⚠️ **Features were designed and selected against the first 500 labels.** That
  optimism has now been PRICED once: CV said 0.961, held-out said **0.897**, a
  drop of 0.064. Assume a similar gap sits on the current 0.982.
- ⚠️ **The corpus is self-selected** (see Training data) and **no held-out
  adjudicated site exists** — block 087 seg2/seg3 and `permian-r1-full` have
  queues but no labels. These are the two biggest reasons it stays `-candidate`.
- **One site, one flight, one time of day.** The artifact mix here is 80%
  ground; a site on gravel, grass or rooftop has a different one, and the RGB
  dirt features are tuned to tan/brown desert.
- **Solar hotspot head only.** All 500 labels are `head_key="hotspot"`, and all
  5,834 hotspot detections in this flight have ΔT ≥ 0 — so the model has never
  seen a cold-signature defect (string/module outage) and must not be applied to
  the `uniform` post-pass, which is exactly where those live.
- **Scores, not calibrated probabilities.** Use the ordering; do not read 0.30 as
  "30% likely an artifact" without a calibration study.

## ⛔ Tried and rejected: pretrained CNN embeddings (2026-08-17)

Probed once torchvision became available on the operator box. Same protocol —
frame-grouped 5-fold CV over the same 898 labels, PCA fit INSIDE each fold, a
label-permutation control beside every figure.

| variant | CV AUC | permuted |
|---|---|---|
| **hand features (shipped, 54)** | **0.982** | 0.506 |
| thermal embedding, resnet18 (512) | 0.969 | 0.510 |
| rgb embedding, resnet18 (512) | 0.843 | 0.498 |
| both embeddings (1024) | 0.969 | 0.512 |
| hand + thermal embedding | 0.990 | 0.485 |
| hand + both embeddings | 0.990 | 0.515 |

⛔ **NOT ADOPTED.** Embeddings alone are WORSE than the hand features. Combining
buys **+0.008**, measured on the same self-selected corpus that already inflates
every figure here, against a real cost: a resnet18 forward per detection (~5,800
per flight), torchvision in the inference path, and a pretrained-weights download
on every operator box. The gain is smaller than the optimism already known to be
present.

🔑 Two findings worth keeping:

* **The hand features are near-saturating.** A generic ImageNet embedding of the
  thermal crop reaches 0.969 alone, almost matching 54 features designed for this
  problem. Little headroom is being left on the table by hand-crafting.
* **RGB is weak, for the third independent time.** 0.843 against thermal's 0.969.
  The dirt-window gates measured 0.44–0.62
  (`docs/scoping/ground-gate-ceiling-2026-08-13.md`) and the feature ablation said
  the same. The thermal channel carries the signal; the visible channel does not.

⚠️ The thermal crop was fed to the network through a FIXED physical mapping
(kelvin above the crop's own median ÷ 20 K), never a per-crop percentile stretch.
Using a stretch there would have reintroduced the exact defect that invalidated
two earlier measurements in this arc, disguised as ordinary preprocessing.

⇒ **The binding constraint is the CORPUS, not the model class.** A random-sample
batch is worth more than another architecture.

## Fail behaviour

`from_pretrained` returns **`None`** when the checkpoint is missing — unlike
`ModuleSegmenter`, which raises. The segmenter decides which pixels every head
sees, so its absence must stop a run; this decides a queue's order, and a run
that cannot rank is still correct. The queue then keeps |ΔT| ordering and
`artifact_score` stays `None` on every record.

`None` means **not scored**. It must never be coerced to 0.0, which asserts
"certainly a real defect". Unscored items sort *after* scored ones rather than
mixing.

A checkpoint whose `feature_names` disagree with `FEATURE_NAMES` is **refused**
rather than used — a silent column mismatch would feed every tree the wrong
feature and still return confident scores.

## Provenance

- Trained by `ml/training/solar/thermal/train_artifact_rejector.py`, which calls
  the same `extract_features` inference uses, so train and serve cannot drift.
- `HistGradientBoostingClassifier(max_depth=3, max_iter=300, learning_rate=0.06,
  l2_regularization=1.0, class_weight="balanced", random_state=0)`, 54 features.
- Findings behind it: `docs/scoping/ground-gate-ceiling-2026-08-13.md`,
  `docs/scoping/block087-adjudication-results-2026-08-13.md`.

## Promotion criteria (to `-prod`, i.e. to being allowed to reject)

1. Held-out validation on a **different site or flight** the features were not
   selected against — AUC and the cost curve re-derived, not carried over.
2. An owner decision on the acceptable real-defect loss, recorded with the
   operating threshold it implies. (5–10% stated acceptable 2026-08-13; the
   threshold it maps to is only meaningful once (1) exists.)
3. A calibration check if any consumer reads the score as a probability.
4. Evidence it does not fire on cold-signature defects, which its training set
   contains none of.
