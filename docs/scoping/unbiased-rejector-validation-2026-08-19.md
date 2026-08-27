# The rejector, measured on a uniform random sample

**Status:** MEASURED, 2026-08-19. The first unbiased evaluation this model has
had, and it **corrects two figures I previously reported as honest**.
**Evidence:** 400 detections drawn uniformly at random from the 1,551 reportable
(non-monitor) detections of Permian block 087, in two disjoint batches (seeds
`20260818` n=150, `20260819` n=250), all adjudicated. 8 `unsure` dropped ⇒ n=392.

## Why a random sample was needed at all

Every earlier figure was bounded by a corpus that selected itself: the first 500
labels were the top-500 by |ΔT|, the next 400 were chosen **by this model's own
score**. Drawing 150 and then 250 from the remainder is equivalent to one uniform
draw of 400 without replacement, so the batches pool into a single valid sample —
26% of the reportable population.

## 1. Population precision: 29.6%

| | |
|---|---|
| real defects | 116 |
| artifacts | 276 |
| **precision** | **29.6%** (95% CI 25.1–34.1) |
| extrapolates to | ~459 real defects among the 1,551 reportable |

The 150-only estimate was 29.1% (CI 21.7–36.4); pooling tightened it, and the two
agree closely.

🔑 **This finally gives the two selected queues a baseline:**

| queue | real | vs baseline |
|---|---|---|
| top-500 by \|ΔT\| | 20.1% | **0.68× — WORSE THAN RANDOM** |
| top-500 by rejector score | 74.2% | **2.51×** |

⇒ |ΔT| ordering was not merely a weak key. Working that queue front-to-back was
worse than picking detections at random, which is what "anti-predictive
(AUC 0.337)" means in practice. And the re-ranking's benefit is now measured
against something real rather than against the thing it replaced.

## 2. Clean AUC: 0.958

Trained on the 673 selected-corpus labels with **the entire random sample
excluded**, then scored on it. 116 positives at the true 29.6% base rate.

**AUC = 0.958, 95% CI 0.932–0.984.**

| real-defect cost | artifacts caught | precision |
|---|---|---|
| — | — | 29.6% |
| 2% | 24.3% | 35.1% |
| **5%** | **84.1%** | **71.4%** |
| **10%** | **97.1%** | **92.9%** |

At the 5–10% loss the owner accepted (2026-08-13), precision runs **71.4% to
92.9%** from a 29.6% baseline. ⚠️ This model saw 673 labels against the shipped
v0.2.0's 898, so the deployed model should be no worse.

## 🔴 3. Two numbers I previously reported were biased LOW, and how

| estimate | evaluation set | AUC | what was wrong |
|---|---|---|---|
| CV | self-selected corpus | 0.982 | optimistic — the usual direction |
| "held out" | items the model **SELECTED** into its top-500 | 0.897 | **restricted range** — the model's own ranking bounded the population |
| "model-unseen" | random items **not in** training | 0.826 | **depleted** — the model had already pulled most real defects into training, leaving a 6% base rate against a 29.6% population |
| **holdout** | **the whole random sample** | **0.958** | — |

⇒ **The 0.064 "optimism" I recorded on 2026-08-17 was not optimism. It was
evaluation-set bias, in the direction that makes a model look WORSE.** Both
intermediate sets were distorted by the model's own selection.

🔑 **The tell was a base-rate mismatch: 6% real in a subset drawn from a 29.6%
population.** That is impossible in a genuine random sample, and chasing it is
what found the error. Any time an evaluation subset's base rate does not match
its parent population, the subset was selected by something — check what.

⇒ **Corollary, and the reusable rule: to evaluate a model on a population, hold
out a random sample of that population BEFORE training. Do not evaluate on
whatever the model did not happen to select** — that complement is defined by a
criterion correlated with the label.

## What this settles, and what it does not

✅ The model is real: 0.958 with a tight CI, 116 positives, correct base rate.
✅ The ranking's 2.51× enrichment is measured against a proper baseline.
✅ The rejection cost curve is on the right population at last.

⛔ **Still one site, one flight, one time of day.** Promotion criterion 1 asks
for a different SITE or FLIGHT, and nothing here speaks to whether these features
transfer to gravel, grass or a rooftop array. The artifact mix at block 087 is
~80% bare desert ground; the RGB dirt features are tuned to tan/brown desert.

## Related

- `ml/cards/solar/thermal/artifact_rejector.md` — carries these numbers.
- [`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md) — why a learned model at all.
- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — the first 500 labels.
