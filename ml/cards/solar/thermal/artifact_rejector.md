# Model card: `artifact_rejector`

Model version (current stage): `artifact_rejector-0.1.0-candidate`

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

500 operator adjudications of Permian block 087 sortie 1 (2026-08-11 flight,
adjudicated 2026-08-13). After dropping 2 `unsure`: **100 real defects, 398
artifacts** (317 `ground`, 80 `reflection`, 1 `edge`) across **376 source
frames**.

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
| CV AUC | **0.961** (sd 0.004 over 8 seeds) |
| label-permuted control | **0.506** |

| real-defect cost | artifacts caught | queue precision |
|---|---|---|
| — | — | 20.1% |
| 2% | 35.4% | 27.6% |
| 5% | 80.4% | 54.9% |
| 10% | 97.0% | 88.2% |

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

- ⚠️ **Features were designed and selected against this same 500-label set**, so
  0.963 carries optimism only a second site can price. **No held-out adjudicated
  site exists** — block 087 seg2/seg3 and `permian-r1-full` have queues but no
  labels. This is the single biggest reason it stays `-candidate`.
- **One site, one flight, one time of day.** The artifact mix here is 80%
  ground; a site on gravel, grass or rooftop has a different one, and the RGB
  dirt features are tuned to tan/brown desert.
- **Solar hotspot head only.** All 500 labels are `head_key="hotspot"`, and all
  5,834 hotspot detections in this flight have ΔT ≥ 0 — so the model has never
  seen a cold-signature defect (string/module outage) and must not be applied to
  the `uniform` post-pass, which is exactly where those live.
- **Scores, not calibrated probabilities.** Use the ordering; do not read 0.30 as
  "30% likely an artifact" without a calibration study.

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
