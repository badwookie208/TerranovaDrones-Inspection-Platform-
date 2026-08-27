# 500 adjudicated detections, block 087 — what the labels say

**Status:** MEASURED, 2026-08-13. The first field-labelled corpus the platform
has ever had.
**Source:** `sites/permian-block087-2026-08-11/review_queue/adjudications.json`
(500/500 of the queue, zero unadjudicated), adjudicated by the owner in the
operator GUI.
**Model under test:** `hotspot_unet-0.4.0-candidate` +
`module_segmenter-0.2.0-prod`.

## ⚠️ What this sample IS, before any number is read

The review queue is **|ΔT|-ranked and capped at 500 of 5,837 flagged**. Its
range is **16.2 – 32.5 K**. So this is the **top 8.6% by ΔT**, not a random
sample. Every figure below describes the detector's *best* slice. Nothing here
measures the other 5,337, and nothing here measures recall — there is no
independent census of the real defects on block 087, so **only precision is
knowable from this corpus.**

## The headline

| | |
|---|---|
| adjudicated | **500** (0 left) |
| confirmed | 118 |
| rejected | 380 |
| unsure | 2 |
| **real module defects** | **100** |
| **precision on the top-500 slice** | **20.1%** |

The platform's own readout says precision **23.7%**. That counts the 18
detections confirmed as `reflection_artifact`, whose entry in
`config/iec_thresholds.toml` reads `label = "Reflection artifact (FALSE
POSITIVE)"`, `severity = "Reject"`, `production_derate = 0.0`. A class the
config calls a false positive must not count as a hit. **20.1% is the honest
number**; see "Owed fixes" below.

The 100 real defects are all trainable: `multi_cell` 71, `single_cell` 27,
`diode` 2. `summarize_verdicts` already reports `trainable=100`,
`unmappable=18` — that part is correct and needs no change.

## 🔴 Why the detections are wrong — 80% is ONE cause

| rejection reason | n | share of the 398 false positives |
|---|---|---|
| **ground** | **317** | **80%** |
| reflection (incl. the 18 confirmed-as-artifact) | 80 | 20% |
| edge | 1 | 0.3% |

Counterfactual on this same slice:

| | precision |
|---|---|
| today | 20.1% |
| if the ground gate worked | **55.2%** |
| if ground **and** reflection worked | **99.0%** |

⚠️ **CORRECTED 2026-08-13 (same day) — read [`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md)
before using the counterfactual below.** The 55.2% is an upper bound on a
**perfect** gate. Measured against these labels, no crop-level feature or
combination reaches it: the ceiling is **~24% precision** at an acceptable
false-rejection cost. And the causal attribution below is **wrong** — the gates
would not remove these detections at any registration, because the RGB dirt
evidence does not distinguish ground from real (AUC 0.43-0.62).

⇒ **The thermal head is not the problem.** It is finding real thermal anomalies;
almost everything it gets wrong is an artifact that a working RGB gate is
supposed to remove. The 99% is an upper bound assuming perfect gates and is not
attainable, but it bounds the prize, and the prize is the whole `-prod` gate.

This is the predicted consequence of
`docs/scoping/crop-registration-2026-08-12.md`, now measured at scale rather
than inferred from 72 modules: `is_ground_crop` mode 2 and
`is_specular_reflection` both index the RGB crop **by the thermal hot
footprint**, and the two crops were measured not to frame the same patch. The
two gates that are supposed to remove 397 of these 398 are indexing the wrong
pixels.

## 🔴🔴 ΔT is ANTI-predictive in this range

AUC against the operator's labels (0.50 = no signal, 1.00 = perfect,
**below 0.50 = the feature points the wrong way**):

| feature | AUC |
|---|---|
| `baseline_temp_c` | **0.782** |
| `peak_temp_c` | 0.608 |
| **`delta_t_c`** | **0.337** |
| **`confidence`** | **0.391** |

Per band:

| \|ΔT\| | n | precision |
|---|---|---|
| 15–20 K | 296 | 27.0% |
| 20–30 K | 201 | 18.6% |
| ≥30 K | 3 | 33.3% |

**Precision falls as ΔT rises.** Physically this is not mysterious — bare
Permian desert in August is far hotter than a module, so the hottest things in
frame are disproportionately ground, not defects.

⛔ **This kills "raise the ΔT threshold until the population is clean" as a
route to `-prod`.** That strategy operates precisely inside 16–32 K, and inside
16–32 K the ordering runs backwards. Raising the floor buys *more* ground, not
less. The `-prod` blocker was never a threshold that had not been found; there
is no such threshold on this axis.

⚠️ **Scope limit, stated so it is not over-read:** the corpus starts at 16.2 K,
so this measures the ordering *within the tail*. It does **not** show ΔT is
anti-predictive globally — below 16 K there are no labels. What it does settle
is the specific plan above, which lives entirely in the measured range.

`confidence` at 0.391 is the **0.4-floor** problem from
`project-derived-number-audit` arriving in the data: the distribution is
median 0.40 / p90 0.95 for real and false alike. The model's own confidence
carries no usable information about whether it is right.

## What DOES separate them

`baseline_temp_c`, AUC **0.782** — the single usable signal in the emitted
record. Real defects sit on a module, so the crop's baseline is module
temperature (median 55.4 °C); ground-contaminated crops read cooler (52.3 °C).

It is **not sufficient alone**: the best single threshold (`baseline ≥ 57.4 °C`)
reaches only **47.6% precision at 20% recall**. Worth carrying as a *feature*,
not as a gate.

Everything else is collinear noise: `pattern_hint`, `class_slug`, `severity`
and `priority` are all derived from the same upstream call and split
88/12 on real vs 366/32 on false — the same ratio, i.e. no signal. All 500 come
from one head and one model version.

False positives are only mildly frame-concentrated (50% of them from 30% of the
376 frames; 65 frames are clean), so a per-frame reject heuristic is not the
answer either.

## Owed fixes

1. **Precision must not count `reflection_artifact`.** `summarize_verdicts`
   treats every `confirmed` as a hit, including a class the config marks
   `severity = "Reject"`. Small PR; the GUI readout currently overstates by
   3.6 points. Note `trainable`/`unmappable` are already right — only
   `precision` is wrong.
2. **The panel should probably not offer `reflection_artifact` under
   *confirmed* at all** — it is a rejection wearing a class picker, and it
   already has a home as rejection reason `reflection`. Owner call, because it
   changes the label vocabulary the operator works in.

## What this changes about the critical path

[`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) was scoped as cleanup behind the RGB shadow
gate. It is now **the** blocker: it gates 80% of the observed error, and both
gates that would remove that error are the ones it breaks. It should run before
the shadow gate, before sub-module/diode detection, and before any further ΔT
threshold work.

⚠️ **These are operator judgements from a 256×256 crop pair, not independent
verification.** Earlier in this arc a confident ground-contamination claim was
refuted by direct measurement, so the `ground` calls specifically deserve a
spot-check. That is now cheap: #651 opens the full source frame from the review
panel, so a sample of the 317 can be checked against the whole picture.

## Related

- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — the cause, now measured at scale.
- `project-permian-r1-validation` — the `-prod` data bar this speaks to.
- [`rgb-shadow-gate-2026-08-12.md`](rgb-shadow-gate-2026-08-12.md) — ⛔ still do not start first.
- [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) — their hot spots are 0.26%
  of findings; ours are ~100% of what we look for, and 80% of what we return is
  ground.
