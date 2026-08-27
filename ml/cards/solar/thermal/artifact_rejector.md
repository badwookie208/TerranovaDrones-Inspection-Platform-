# Model card: `artifact_rejector`

Model version (current stage): `artifact_rejector-0.3.0-candidate`

*(0.1.0 = trained on the first 500 labels, shipped #657. 0.2.0 = retrained on
all 898, 2026-08-17. 0.3.0 = retrained 2026-08-19 on 673 labels so a suppression
threshold could be measured on 392 the model never saw. The version moves when the
training corpus or its composition changes — see Training data.)*

## Intended use

Scores an **existing** `SolarDetection` with **P(artifact)** — the probability
that it is a field artifact (bare ground, sun glint, an edge band) rather than a
real module defect. It emits no detections of its own; `detect` stamps the score
onto records the `hotspot` head already produced.

Two consumers:

1. **The review queue's ORDER** — `tnv/review_queue.py` sorts most-likely-real
   first instead of by |ΔT|, which the 500 block-087 adjudications measured to be
   ANTI-predictive (AUC 0.337).
2. 🔴 **SUPPRESSION FROM THE DELIVERABLE** — `tnv/suppression.py` withholds
   findings scoring at or above the checkpoint's `suppression_threshold`. **This
   score decides what a customer is shown.**

⚠️ **This card said the opposite until 2026-08-27.** It read *"The only consumer
today is the review queue's ORDER"*, under a heading *"🔴 Out-of-scope use — it
does not reject anything"*, and had done since #681 made the gate live. The
document most likely to be read before touching this model described a
customer-facing gate as inert. The claim was true of `-candidate` when it was
written; what changed is that suppression stopped waiting for `-prod`.

## What it still does NOT do

`_gated_module_verdict` does not consult this score, and
`_build_unpublishable_reasons` does not either. Note the ordering consequence:
the detect-layer gates (`is_specular_reflection`, `is_ground_crop`) run BEFORE
this model, so a crop they drop is never scored, never reaches the review queue,
and can never be adjudicated — this model cannot rescue it.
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

### 🔑 THE UNBIASED NUMBERS (2026-08-19) — these supersede everything above

400 detections drawn **uniformly at random** from the 1,551 reportable
detections, two disjoint batches (seeds `20260818`, `20260819`), all adjudicated.
n=392 after dropping 8 `unsure`. Full write-up:
`docs/scoping/unbiased-rejector-validation-2026-08-19.md`.

| | |
|---|---|
| **population precision** | **29.6%** (95% CI 25.1–34.1), 116 real / 276 artifacts |
| **clean AUC** | **0.958** (95% CI 0.932–0.984) |

The AUC is from a model trained on the 673 selected-corpus labels with the
**entire random sample held out** — 116 positives at the true base rate.

| real-defect cost | artifacts caught | precision |
|---|---|---|
| — | — | 29.6% |
| **5%** | **84.1%** | **71.4%** |
| **10%** | **97.1%** | **92.9%** |

🔑 The random sample also gives the selected queues a baseline: **|ΔT| ordering
is 0.68× baseline — WORSE than random** — while the rejector's ordering is
**2.51×**.

🔴 **CORRECTION.** Two AUCs recorded here earlier (0.897 "held out", 0.826
"model-unseen") were biased **LOW**, not high. The first was measured on items
the model had SELECTED into its top-500 (restricted range); the second on the
complement of training, which the model had already depleted of real defects —
6% base rate against a 29.6% population. **The 0.064 gap recorded as "priced
optimism" on 2026-08-17 was evaluation-set bias, not optimism.** The tell was
that base-rate mismatch, which is impossible in a genuine random sample.
⇒ To evaluate on a population, hold out a random sample of it BEFORE training;
never evaluate on whatever the model did not happen to select.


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

## 🔴 Threshold re-derived 2026-08-23 — and why the old one was wrong

The persisted `artifact_score` values in `sites/permian-block087-2026-08-11` were
**stale**: produced by an earlier model, carrying no `artifact_rejector_version`,
and reproducing **31%** suppression against this card's **48%**. The ranking that
would have shipped was not the ranking this card describes.

All 5,837 records were re-scored with this checkpoint (ids preserved — a
`tnv detect` re-run would have minted new `uuid4` ids and orphaned all 1,275
adjudications). The re-score reproduces this card **exactly**: 1780/4286 (42%),
964/1408 (68%), 59/140 (42%), 2803/5837 (48%).

**On the corrected scores the shipped threshold was not honouring its own cost.**
0.906601 lost **8.3%** of real defects, against a stated 5%.

The cost/benefit curve on the n=392 holdout (uniform random, excluded from
training, fresh scores, 120 real / 272 artifacts):

| cost | threshold | real lost | artifacts caught | precision after |
|---|---|---|---|---|
| 5% | 0.998025 | 6/120 | 37.1% | 40.0% |
| 8% | 0.979818 | 9/120 | 73.5% | 60.7% |
| *(old 0.906601)* | — | *10/120 = 8.3%* | *87.1%* | *75.9%* |
| **10%** | **0.734324** | **12/120** | **95.2%** | **89.3%** |
| 15% | 0.446595 | 18/120 | 96.7% | 91.9% |

There is a **cliff between 8% and 10%**, and 5% sits on the wrong side of it.
The owner re-decided the cost to **10%** on 2026-08-23; the checkpoint now
carries `suppression_threshold = 0.7343239124519392`.

⚠️ The base rate moved **29.6% → 30.6%** (116 → 120 real over the SAME 400 ids).
Post-hoc RELABELLING from the #692 crop-fabrication re-review, not selection —
the id set matches 400/400.

⚠️ Top-N precision on that holdout, now measurable: **100%** at top-10/25/50,
98.7% at 75, **94.0%** at 100, 73.3% at 150, 55.5% at 200. Read the small
numbers as small — 50/50 is 100% of fifty samples, interval roughly 93-100%.

⚠️ The cliff may be a property of THIS site's artifact mix (80% ground, tan/brown
desert), not of the model. It has not been seen anywhere else.


## Limitations

- ⚠️ **Features were designed and selected against the first 500 labels.** An
  earlier version of this card priced that optimism at 0.064 (CV 0.961 vs
  "held-out" 0.897). ⛔ **That was wrong** — see the CORRECTION above: the 0.897
  was itself biased low by evaluation-set selection. Against a proper random
  holdout the model reads **0.958**, so the residual feature-selection optimism
  is NOT quantified and should not be assumed small.
- ⚠️ **The TRAINING corpus is self-selected** (see Training data). The 2026-08-19
  random sample fixes the EVALUATION but not the training set, which is still
  the top-|ΔT| 500 plus 400 the model chose itself.
- 🔴 **One site, one flight — this is now the single reason it stays
  `-candidate`.** No other adjudicated site exists; block 087 seg2/seg3 and
  `permian-r1-full` have queues but no labels. Promotion criterion 1 asks for a
  different SITE or FLIGHT, and 0.958 says nothing about whether these features
  transfer.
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
2. ✅ **PARTLY MET.** Owner accepted 5–10% real-defect loss (2026-08-13), and
   the 2026-08-19 random sample maps that to real operating points on the
   correct population: **5% → 84.1% of artifacts caught, precision 71.4%**;
   **10% → 97.1%, precision 92.9%**. ⚠️ Both are for BLOCK 087. The threshold
   must be re-derived, not carried over, once (1) exists.
3. A calibration check if any consumer reads the score as a probability.
4. Evidence it does not fire on cold-signature defects, which its training set
   contains none of.


## v0.3.0-candidate (2026-08-19) — the SHIPPING model, and the first with a threshold

Retrained for one reason: **to pair a model with a suppression threshold measured
on data that model never saw.** `tnv.suppression` withholds findings scoring at
or above it from the deliverable, so the number decides what a customer is shown.

| | |
|---|---|
| trained on | **673** selected-corpus labels |
| held out | the **392** adjudicated random-sample labels, entirely excluded |
| held-out AUC | **0.963** |
| held-out base rate | 29.6% |
| **suppression_threshold** | **read from the checkpoint — see "The owner decision" above** |

⚠️ **This table carried `0.906601`, and "the owner's accepted cost is 5% of real
defects", until 2026-08-27 — contradicting this same card's own cost section.**
Both were the 2026-08-19 state. The owner re-decided the cost to **10%** on
2026-08-23 and the threshold was re-derived to match, but only the cost section
was updated. One quantity written in two places drifted, and the
stale copy was the one sitting under the heading "the SHIPPING model".

⇒ The number is deliberately NOT restated here. It lives in the checkpoint, which
`tnv/suppression.py` reads directly; a card that repeats it can only go stale
again. Its provenance — cost, holdout size, AUC, base rate, resulting precision —
is stored beside it in the artifact.

🔴 **WHY 673 AND NOT ALL 1,065.** A threshold is a cutoff on ONE estimator's
score distribution. Measured against a model trained on a superset of the same
labels it silently means something else — and the error is invisible, because a
suppressed finding is by definition never shown to anyone. So the shipping model
is the one the threshold was measured against, at the cost of 392 training rows.
The threshold is stored IN the checkpoint for the same reason, alongside its
provenance (cost, holdout size, AUC, base rate, resulting precision).

⚠️ **A column-order bug nearly shipped here.** The training helper returns its
54 features SORTED ALPHABETICALLY; `FEATURE_NAMES` is the order
`extract_features` emits at inference. Same names, same count, different order —
so every count-based check passes, the loader's own name comparison passes, and
every tree would have been fed the wrong feature while still returning confident
scores. Reordering changed the threshold from 0.927862 to 0.906601, which is the
size of the error that was about to be invisible.

🔑 **Reproduction of the published numbers came FIRST.** Before deriving any
threshold, the split was re-run and checked against this card: 392 held out, 673
train, 29.6% base rate, 116 real / 276 artifacts, AUC 0.962 against the recorded
0.958 (CI 0.932-0.984). Only then was the operating point taken. A threshold
derived from a split that did not reproduce would have been a number contradicting
the card that justified it.

The °C crop cache this needs had decayed to 396 crops — skewed to `confirmed`
only, so the random sample retained 106 of 400 and every one was a real defect.
It was regenerated from the SD card through the production extractor: **1,074
crops**, control agreement median **+0.000 K**, 93.3% within 0.5 K against the
recorded `baseline_temp_c`.


## 🔴 POPULATION CAVEAT (2026-08-19) — do not quote the operating point for a whole run

The held-out numbers (85.5% of artifacts caught, precision 29.6% -> 73.3%) were
measured on a random sample of the **1,551 REPORTABLE** detections. A full run is
a different population.

The 2026-08-19 end-to-end run of block 087 sortie 1 produced **5,837**
detections, of which **4,286 are `warm_cell_monitor`** — a sub-floor tier the
review queue deprioritises and the adjudicated corpus barely contains. Against
that set the threshold behaves differently:

| class | total | would suppress | rate |
|---|---|---|---|
| `warm_cell_monitor` | 4,286 | 1,780 | 42% |
| `single_cell_hotspot` | 1,408 | 964 | **68%** |
| `multi_cell_hotspot` | 140 | 59 | 42% |
| **all** | **5,834** | **2,803** | **48%** |

48% against the ~60% a 29.6%-real population would predict. The gap is the
population, not the model: monitor-tier findings were never in the labels that
set the threshold, so its behaviour on them is extrapolation.

⇒ Quote 73.3% precision for the REPORTABLE tier only. For a whole run, the
honest statement is that the operating point has not been measured on
monitor-tier detections.
