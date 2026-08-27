# Sub-module / bypass-diode detection — the 59% class

**Status:** **PR-1 DONE 2026-08-19 — and it moves the blocker.** On the critical
path by owner decision (D-UNGATE2 → NO: no report ships until this lands).

## 🔴 PR-1 RESULT: the class is IN THE IMAGERY. The DETECTOR is what cannot see it.

Measured 2026-08-19, two passes.

**(a) Over the 395 CONFIRMED defects** (the memo assumed zero existed; there are
now 1,075 adjudications). Hot-area fraction of the module — the crop IS one
module — at ≥ baseline+5 K:

| hot fraction | n | |
|---|---|---|
| <5% (single-cell-ish) | 215 | |
| 5–15% (a few cells) | 116 | |
| 15–28% | 58 | |
| **28–42% (~1/3, bypass diode)** | **5** | |
| 42–58% | 1 | |
| **58–75% (~2/3)** | **0** | |

⇒ only **1.3%** of confirmed defects have sub-string geometry, median hot
fraction **4.6%**. ⚠️ **A hypothesis worth recording as REFUTED:** 82% of
confirmed defects are labelled `multi_cell_hotspot`, and it looked like the class
might be hiding under that label. It is not — `multi_cell_hotspot` has a median
hot fraction of 5.6%, genuinely a few cells.

**(b) Over 9,092 MODULES, whether or not the head fired** — because
`hotspot_unet` is trained on IRSAD + synthetic HOTSPOT tiles, so its blindness
would look exactly like absence:

| | |
|---|---|
| modules with ~1/3 hot | **115 = 1.26%** |
| **Zeitview at this same site** | **1,155 / 115,276 = 1.00%** |
| their ΔT | median 20.2 K; **82% ≥ the IEC 10 K floor** |

⇒ **Two independent methods land within 0.26 points of each other.** The class is
present at roughly the rate the market reports, and the detector surfaces almost
none of it.

### What that changes

⛔ **The memo's PR-2 ("route candidates through the review queue") CANNOT WORK AS
WRITTEN.** The queue is built from `hotspot_unet` detections, and these modules
were never detected — they have no `detection_id`, no saved crops, no anomaly
record. Labelling cannot fix a detector's blindness, because the candidates never
reach the operator.

⇒ The blocker is **not labels**. It is that nothing produces a candidate. PR-2
must first MANUFACTURE queue items from the module scan.

### ⚠️ What PR-1 does NOT establish

`1.26%` is a **candidate** rate, not a fault rate. A contiguous ~1/3-module warm
region is also consistent with a shadow edge, partial soiling, or a crop
straddling a module boundary (registration is measured as imperfect — see
[`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md)). The agreement with Zeitview's 1.00% is
suggestive, **not confirmation**. Only adjudication settles it.

🔑 **Zero at 2/3 is unexplained.** A bypass-diode fault can be 1/3 or 2/3
depending on how many diodes fail, and Zeitview's family includes half-module
faults. Either 2/3 faults are genuinely rare here, or the heuristic misses them —
a 2/3 region may merge with the module edge and be dropped. Do not treat the
1/3-only result as the whole class.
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

**PR-2 — REWRITTEN 2026-08-19. Manufacture the candidates.** The original wording
("route the candidates through the review queue") assumed candidates exist as
detections. PR-1 showed they do not: these modules were never detected, so they
have no `detection_id`, no crops and no anomaly record, and the queue is built
from detections. Nothing to route.

### ✅ PR-2a ANSWERED 2026-08-19: STRUCTURAL. Build the emitter.

Of the **115** sub-string-geometry modules, matched to detections by
`(source_frame_name, module_key)`:

| | |
|---|---|
| hotspot_unet detected them | **12 (10.4%)** |
| **never detected at all** | **103 (89.6%)** |

⇒ **The head does not produce a number for ~90% of them.** That is the
`uniform_anomaly` situation, and the rule-based emitter in PR-2b is the right
design. It is NOT a recall or ranking problem, so a downstream classifier or a
threshold change cannot reach these.

🔑 **And the 12 it did find contribute nothing.** Three have been adjudicated and
**all three were REJECTED**. So the class currently yields ~zero confirmed
findings — consistent with PR-1's 5-of-395.

⚠️ **What this does and does not say.** It establishes that the head does not
fire on this GEOMETRY. It does NOT establish that the geometry is a fault — if
these are shadow edges or soiling, then not detecting them is CORRECT behaviour
and an emitter would manufacture 2,000 false positives per flight. **PR-2b must
not ship before a sample of candidates is adjudicated** (PR-2c's constants work
needs the same labels). The 89.6% is a fact about the detector; the fault rate is
still unmeasured.

### 🔬 PR-2a — the question it answered (kept for the reasoning)

`uniform_anomaly` is the precedent for a rule-based pass that emits detections
and reached `-prod`, and it exists because `HotspotUNet` is **structurally** blind
to outages — its docstring: *"it is not that the number is too small, it is that
no number is produced."*

⚠️ **That has NOT been shown here, and the two cases differ.** An outage is
uniformly warm so there is no internal structure to segment; a sub-string fault
DOES have internal structure, and the head demonstrably fires on a few (5 of 395
confirmed). So this may be **recall**, not blindness.

**Measure:** of the 115 sub-string-geometry modules PR-1 found, how many carried
ANY `hotspot_unet` detection?

* **mostly none** ⇒ structural, and a rule-based emitter is the right answer
  (the `uniform_anomaly` shape).
* **mostly detected but withheld/mis-ranked** ⇒ the fix is downstream — a
  classifier or a threshold — and building a new emitter would duplicate a head
  that already sees them. That is the `pattern_classifier` mistake this memo
  already warns about, one layer up.

🔑 `pattern_classifier` cannot solve either case on its own: it REFINES existing
detections, so it can relabel what was found and never surface what was not.

### PR-2b — emit candidates (only if PR-2a says structural)

* **Where:** `_detect_per_module` already iterates every module crop and has the
  °C array in hand. A rule-based check alongside the head, not a second pass.
* **Stage `-scaffold`.** Candidates MUST be unpublishable by construction;
  `_is_publishable_model_version` gives that for free. This is the one case where
  the scaffold taint is the desired behaviour rather than a trap.
* **Volume is a real constraint.** 1.26% of 159,660 modules ≈ **2,000 candidates
  per flight** against a review-queue cap of 500. Un-adjudicatable as-is, so
  PR-2b owes a ranking and a cap, and must say what it dropped — a silent
  truncation here would read as "that is all there were".
* **Dedup by `module_id`** against detections the head already made, or the same
  physical fault arrives twice under two model versions.
* ⛔ **Do NOT score these with `artifact_rejector`.** It is trained exclusively on
  `hotspot` head detections; sub-string candidates are out of distribution and
  its scores would be confident nonsense. Its card says one site, one flight,
  one head.

### PR-2c — the constants must be DERIVED

PR-1's heuristic used `baseline + 5 K` and a 28–42% area band. Both were chosen
to make a measurement, not to ship. Re-derive them against adjudicated labels,
and record what moves if they shift — the same discipline
[`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md) applied to `_GROUND_FOOTPRINT_FRAC`, whose
0.5 turned out to be 26x the observed signal.

### ✅ THE 2/3 GAP IS RESOLVED — 2026-08-20, and it was neither option

PR-1 found 115 modules at ~1/3 and **zero** at ~2/3, and this memo offered two
explanations: 2/3 faults are rare here, or the heuristic drops regions merging
with the module edge. **It was neither.**

PR-1 took its baseline from **the crop's own median**. Once more than half a
module is hot that median sits INSIDE the hot region, so `>= median + 5 K`
matches nothing and the fault vanishes. Detection dies exactly at 0.50:

| hot fraction | 0.33 | 0.42 | 0.48 | 0.50 | 0.58 | 0.67 |
|---|---|---|---|---|---|---|
| crop-median | 1/3 | 1/3 | — | — | — | — |
| frame-median | 1/3 | 1/3 | — | — | **2/3** | **2/3** |

⇒ The 2/3 band was **unreachable by construction**. It was never measured, so
its zero says nothing about the site.

🔴 **PR-1's 1.26% is therefore a LOWER BOUND** that structurally excludes every
two-string fault — and the comparison it rests on (Zeitview's 1.00% at the same
site) is a comparison of a one-string-only count against a number that presumably
includes both. The two methods agreeing to 0.26 points was partly luck.

⇒ `ml/inference/solar/thermal/submodule.py` takes the baseline from OUTSIDE the
module (`frame_panel_median_c`), which barely moves when one module is two-thirds
hot. The crop-median path survives only for single-crop analysis, with its 50%
ceiling pinned by a test.

🔑 **The general shape, worth carrying:** a threshold measured relative to a
statistic of the SAME data it is thresholding will fail once the signal grows
large enough to move that statistic — and it fails by finding NOTHING, which
reads as absence.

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

- [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) — where the 59% comes from.
- [`review-queue-learning-loop-2026-08-12.md`](review-queue-learning-loop-2026-08-12.md) — labels currently reach nothing;
  this arc is its first real consumer.
- [`ungate-the-deliverable-2026-08-12.md`](ungate-the-deliverable-2026-08-12.md) — D-UNGATE2 makes this the gate on
  shipping any report.


## 📣 EXTERNAL SIGNAL: three independent commercial sources lead with this class

**2026-08-20.** Owner-supplied competitor material, checked rather than assumed.
None of it proves the class is real at Permian — that still needs adjudication —
but it does say the class is commercially central to everyone else.

| source | what it says |
|---|---|
| **Scopito** (inspection SaaS) | `Diode` is a FIRST-CLASS annotation type in the product UI, beside `Hotspot` and `Cracked glass`. Their own demo report's written summary singles out diodes as the notable finding on that site. |
| **The Drone Life** (service co., 7.5 MW NJ site) | reports "diode multis" and short circuits among named findings; their largest single dollar line is a *low-severity multi-cell* class at $8,001/yr |
| **Zeitview** (PR-1, same Permian site) | 1.00% of modules — 1,155 / 115,276 |

⇒ A competitor's showcase report leads with the class this detector is
structurally blind to. That is not evidence the class is present here, but it
is evidence that shipping without it is a visible gap to anyone comparing
deliverables.

### 🔑 The uncomfortable adjacency

The Drone Life's biggest dollar line is **Cell Multi Low — 635 modules,
$8,001/yr of a $21,423 total**. A LOW-severity, multi-cell class carrying the
largest share of the customer's money.

Our nearest analogue is `warm_cell_monitor`: **4,286 of 5,837 detections on
block 087 sortie 1, and ZERO of them have ever been adjudicated.** It is
deprioritised in `queue_sort_key` by design, so it sorts to the bottom of every
review queue.

⇒ **Hypothesis, not finding:** the tier we have never labelled and actively sort
last may be the one carrying the largest share of a customer's dollar figure.
Testable with the 200-item monitor-tier queue built 2026-08-20. Their taxonomy
is not ours and one site is not a trend — but if it holds, our loss numbers are
not merely imprecise, they are incomplete.

Sources: [Scopito demo](https://www.youtube.com/watch?v=hHmS7F_6RQw) ·
[Drone Life inspection](https://www.youtube.com/watch?v=S7_TAve5aNw)


## 🔴 REFRAME 2026-08-20 — `substring` and `bypass_diode` ALREADY EXIST

Measured across every real flight on disk: this platform produces **four**
classes — `warm_cell_monitor` (35,511), `single_cell_hotspot` (12,719),
`multi_cell_hotspot` (1,422), `module_outage` (~36). **`substring` and
`bypass_diode` are defined in `tnv/classify.py` and have never been produced
once.** Every non-zero count for them comes from two hand-authored fixture sites.

⇒ This arc has been framed throughout as "the class is missing". It was never
missing. It is a **PRODUCER gap**: the class is defined, carried through
classify, and renderable by the report — and nothing assigns it.

**Before PR-2c, ask the question nobody has asked:** why does `substring` have no
producer? If nothing was ever written, the emitter is the right shape (with
derived constants). If a producer exists somewhere and never fires, that is a
different bug and the emitter is the wrong fix.

Full measurement: [`taxonomy-producer-gap-2026-08-20.md`](taxonomy-producer-gap-2026-08-20.md).

---

# Re-review of the 42 `bypass_diode` labels — 2026-08-22

**Trigger:** #692 found that 3 of the 42 confirmed `bypass_diode` labels were
adjudicated on module crops the warp had partly INVENTED (52%, 28%, 7%), and
those three were flagged for re-review before PR-2c derives constants from the
label set.

## 1. The three labels STAND

Measured by re-extracting each frame from the SD card, re-segmenting, and
re-running `hot_geometry` — once as the pipeline saw it, once with the
fabricated pixels excluded from both the hot mask and the area denominator.

| group | n | sub-string band found |
|---|---|---|
| clean diode labels | 39 | **2** (`one_third`) |
| fabricated diode labels | 3 | **0** |

At the clean group's 2/39 rate the expected count in 3 draws is **0.15**, so
finding zero is exactly what chance predicts. The three are statistically
indistinguishable from the rest. `8e07d1a7` (52% invented) in fact reads *more*
concentrated on real pixels than on the full crop — `largest_share` 0.54 → 0.76.

⇒ **No evidence the smear changed any of the three calls. Nothing revoked.**

⚠️ The first pass of this measurement was WRONG and its numbers should not be
quoted: it used `hot_geometry`'s crop-median fallback, which that function's own
docstring warns cannot see a fault covering more than half a module — precisely
the 0.58-0.75 two-thirds band. Re-run with `frame_panel_median_c` (the baseline
the emitter actually uses), it found 2 `one_third` cases the fallback missed.
The conclusion held; the evidence under it did not.

## 2. 🔴 Only 2 of 42 confirmed diode labels have sub-string geometry

The control group above is the real result. **4.8%** of the operator's confirmed
`bypass_diode` labels exhibit the 1/3-or-2/3 hot-band signature this arc is
built around — consistent with PR-1's 5-of-395 (1.3%) across all confirmed
defects.

⇒ **PR-2c would be deriving sub-module constants from TWO positives.** Whatever
the operator recognises as a bypass diode, it is not the geometry the emitter
looks for — or the band thresholds do not describe how the fault presents in
this imagery. Settle which before fitting anything.

Reads with the earlier measurement that all 42 sit at ΔT **4.06-9.97 K** while
`bypass_diode` is configured **15.0-30.0 K** — zero of 42 in range. Two
independent criteria, and the labels match neither.

## 3. ⛔ REFUTED — do not re-investigate: "the crops are badly framed"

Having looked at two of the three crops and seen wide vertical warm/cold banding
that read as row-edge and inter-row ground, I proposed that crop mis-registration
(the 0→−20 px offset drift; 80% of false positives being `ground`) was corrupting
the hot-fraction far more than any edge smear.

**Measured and false.** Warping the segmenter's own panel mask through the same
transform `crop_to_array` uses:

| | n | median panel coverage | <0.8 |
|---|---|---|---|
| diode-labelled crops | 42 | **0.950** | 5% |
| all modules, same frames | 492 | 0.975 | 11% |

The crops are overwhelmingly panel, and the diode-labelled ones are *better*
framed than the population by the <0.8 measure, not worse. The banding is panel
structure, not ground. **Framing is not the explanation for §2** — recorded so
the hypothesis is not raised again.
