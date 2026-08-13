# Sub-module / bypass-diode detection — the 59% class

**Status:** **SCOPED, not started.** Now on the critical path by owner decision
(D-UNGATE2 → NO: no report ships until this lands).
**Date:** 2026-08-12
**Domain:** `ml/inference/solar/thermal/models/pattern_classifier.py`,
`tnv/classify.py::PATTERN_TO_CLASS`, `config/iec_thresholds.toml`.
**Origin:** the competitor benchmark
([[competitor-deliverable-benchmark-2026-08-12]]).

## Why this is the class that matters

Zeitview's Module Basic deliverable for the SAME site, 1,958 findings over
115,276 modules:

| family | count | share |
|---|---|---|
| **Sub-module / diode** (incl. half-module, shorted diode) | **1,155** | **59%** |
| String outage | 549 | 28% |
| RGB only | 222 | 11% |
| Short circuit | 27 | 1.4% |
| Hot spot | 5 | 0.26% |

The `-prod` `uniform_anomaly` stack covers string outages (28%). `hotspot_unet`
targets the 0.26%. **Nothing currently delivers the 59%.**

## ⛔ THE DETECTOR ALREADY EXISTS. Read this before designing anything.

`pattern_classifier.py` is a second-stage classifier over `HotspotUNet`
detections, and its vocabulary names the target explicitly:

> ``"sub_string"`` — **1/3 or 2/3 of a module hot (bypass-diode signature)**

plus `full_module`, `linear` (cell-row crack / busbar), `hotspot_cluster`,
`full_string`, `random`, and `unknown` for low confidence.
`tnv/classify.py::PATTERN_TO_CLASS` already maps `"substring" → "bypass_diode"`.

**This is the platform's own version of the 59% class, built and unused.** The
2026-08-09 G8 arc nearly rebuilt a catalog that already existed; do not repeat it
here.

## Why it delivers nothing today

1. **It is `pattern_classifier-0.1.0-scaffold`** — untrained. Every block 087 run
   records `by_head_key.pattern = 0` and lists it only under
   `model_versions_would_have_used`.
2. **Even if run, it would BLOCK publication.** `_is_publishable_model_version`
   requires EVERY component to end in `-prod`: a prod head refined by a scaffold
   classifier is explicitly not publishable
   (`"hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-scaffold"` → False).
   So enabling it without training would make things worse, not better.
3. 🔴 **It carries a known latent trap.** Per the 2026-08-09 derived-number audit
   (#606), the classifier's `confidence_floor = 0.4` is justified by a comment
   that the 2026-07-31 range widening silently falsified, and **the trap arms
   when trained pattern weights ship** — i.e. exactly when this arc lands.
   ⚠️ Re-derive that floor as part of training; do not inherit it.

⇒ The work is **training and validating**, not building.

## What training needs — and the honest blocker

`hotspot_unet` is trained on **IRSAD (public) + synthetic tiles** and has never
seen a Permian frame; `module_segmenter` was trained on real field data and is
the component that reached `-prod`. That contrast is the case for training this
on real data too.

🔴 **But the label problem is unchanged: there are ZERO confirmed detections.**
Block 087 stands at 12 rejected, 1 unsure, 0 confirmed. A sub-string classifier
needs examples of sub-string faults, and nothing in the corpus is labelled as
one.

Three routes, in increasing order of independence:

**(a) Operator adjudication of the existing queue.** The review surface now marks
where the head fired (#643) and records rejection reasons in the gates'
vocabulary. ⚠️ But the queue is |ΔT|-ranked and spans 16.2–32.5 K on seg 1, which
is a SELECTED sample — fine for finding examples, useless for a rate.

**(b) Targeted re-queue for the sub-string signature.** A 1/3-or-2/3-of-a-module
thermal pattern is geometrically distinctive and does not need a trained model to
FIND candidates — a shape/area heuristic over existing detections could surface
them for labelling. Cheap, works on flights already flown.

**(c) The competitor's list.** ⛔ **NOT without checking the Ørsted agreement.**
Their findings are Zeitview's work product; reading the deliverable to understand
the bar is not the same act as ingesting their labels as training data. Flagged
because it is the obvious shortcut and the obvious mistake.

## Proposed shape

**PR-1 — measure the gap honestly.** How many existing block 087 detections carry
a sub-string-like geometry (1/3 or 2/3 of a module, contiguous)? A shape pass
over `defect_bbox_crop_px` (now persisted, #643) plus module geometry. Output: a
candidate count and a labelling queue. **No model.**

**PR-2 — label them.** Route the candidates through the review queue so the
operator's verdicts are the training labels. Requires the queue to accept a
non-|ΔT| ranking — the same gap D-LOOP2 names in
[[review-queue-learning-loop-2026-08-12]].

**PR-3 — train and evaluate.** Follow `module_segmenter`'s path
(`adapt_permian_modules_to_npz.py` → `train_module_segmenter_permian.py`), which
is the one that worked. Re-derive `confidence_floor` from data.

**PR-4 — promote, scope-limited.** Same discipline as the uniform stack:
`PROD_VALIDATED_LOCATION_PREFIXES` keeps it from travelling on single-site
evidence.

## What must NOT happen

* ⛔ **Enabling the scaffold classifier to make reports look fuller.** It would
  block publication anyway, and a scaffold refining a prod head is exactly the
  taint `_is_publishable_model_version` exists to catch.
* ⛔ **Inheriting `confidence_floor = 0.4`** — its justification is already known
  to be expired.
* ⛔ **Training on the competitor's labels** without a contractual answer.
* ⛔ **Treating a selected sample as a rate.** The |ΔT|-ranked queue can find
  examples; it cannot measure how common they are.

## Related

- `competitor-deliverable-benchmark-2026-08-12.md` — where the 59% comes from.
- `review-queue-learning-loop-2026-08-12.md` — labels currently reach nothing;
  this arc is its first real consumer.
- `ungate-the-deliverable-2026-08-12.md` — D-UNGATE2 makes this the gate on
  shipping any report.
