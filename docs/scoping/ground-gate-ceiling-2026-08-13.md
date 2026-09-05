# The ground problem cannot be fixed by a hand-tuned gate — but a LEARNED one gets most of the way

**Status:** MEASURED, 2026-08-13. This CLOSES the hand-tuned-gate line of attack
and **supersedes [`registration-robust-rgb-gates-2026-08-13.md`](registration-robust-rgb-gates-2026-08-13.md) (PR-3a/3b)**.
**Evidence:** all 500 block-087 adjudications (100 real, 380 artifacts, 2 unsure),
scored against the crops and records actually on disk.

## The headline, and a correction to my own number

[`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) records that precision would be
**55.2%** with a working ground gate. That is an upper bound on a **perfect**
gate. Measured against the labels, **no single feature and no hand-tuned
threshold gets near it** — but a learned model over many crop features does.

A logistic model over the **six record-level features** — absolute baseline,
frame-relative baseline, hot-region border contact, footprint dirt, ΔT, peak —
scores cross-validated AUC 0.815 and reaches only **23.6%** precision at a 2%
real-defect cost.

🔴 **CORRECTED, same day: that is a ceiling on THOSE SIX FEATURES, not on the
crop.** A gradient-boosted tree over **42** features — hot-region geometry at two
rank thresholds, band structure, radial concentration, HSV moments, texture, plus
the record fields — scores **frame-grouped CV AUC 0.938**:

| real-defect cost | artifacts caught | precision |
|---|---|---|
| — | — | 20.1% (today) |
| **2%** | 45.0% | **30.9%** |
| **5%** | 69.1% | **43.6%** |
| **10%** | 85.4% | **60.8%** |

Stability: **sd 0.004 across 8 CV seeds** (0.932–0.944). Dropping the frame-level
detection-count feature costs 0.004, so it is not the driver. 🔑 **Label-permuted
control: 0.489** — the CV machinery leaks nothing.

⇒ The 55.2% counterfactual is **reachable**, at a 10% real-defect cost. What is
NOT reachable is reaching it with a hand-tuned threshold on any single feature.
⏭️ **The cost is an OWNER decision**: this arc's historical bar was 0.5%
wrongly-rejected panels, and every row above exceeds it.

## Every route tested, and what it scored

🔴 **THE FOUR RGB-DIRT ROWS ARE REGISTRATION-CONFOUNDED AND ARE RETRACTED
(2026-09-05).** Every one was computed on an RGB crop indexed by the thermal
footprint while the two cameras were ~96 visible px apart. Re-scored on the same
labels through the shipped path with #812 applied, changing one boolean and
nothing else, they read **centre 0.629, border 0.776, whole 0.775, footprint
0.813** — and the arm with the correction switched off reproduces this table
(0.465 / 0.451 / 0.441 / 0.618), which is what licenses the comparison. Both
wrong-direction decoys sit at chance and the dose-response peaks exactly at the
zero-free-parameter prediction. See
[`rgb-dirt-signal-was-registration-2026-09-05.md`](rgb-dirt-signal-was-registration-2026-09-05.md).

✅ **The RESCOPE below is unaffected and was right for a reason this does not
touch**: no hand-tuned threshold on this feature met the 0.5% wrongly-rejected
bar, and a learned rejector over rich crop features is the way. A better feature
makes that conclusion stronger, not weaker.

AUC is ground-vs-real; 0.5 is no signal.

| candidate | AUC | verdict |
|---|---|---|
| RGB dirt, crop **centre** | 0.431 | ⛔ none — and *below* 0.5 |
| RGB dirt, **border ring** | 0.444 | ⛔ none. This was PR-3a option 2 |
| RGB dirt, whole crop | 0.441 | ⛔ none |
| RGB dirt at the **exact** footprint | 0.624 | weak |
| …dilated +20 / +40 / +60 px | 0.610 / 0.597 / 0.566 | ⛔ **dilating makes it WORSE** — PR-3a option 1 |
| thermal shape: elong / span / area / compact / fill | 0.478–0.541 | ⛔ none |
| thermal **border contact** | 0.673–0.734 | best single crop feature |
| **absolute baseline** | 0.770–0.788 | best overall, but see cost |
| baseline − frame module median | 0.655–0.745 | weaker than absolute |
| six record features (logistic, CV) | 0.815 | the hand-feature ceiling |
| **42 crop+record features (GBM, frame-grouped CV)** | **0.938** | ⭐ the rescope rests on this |

**Erosion rules are refuted separately.** "Reject if the hot region is not inside
an eroded central box" catches 37.2% of ground at 12% real loss; "reject if the
defect bbox touches the crop edge" catches 96.5% of ground but **loses 73% of
real defects** — because real hotspots sit at module edges as often as ground
does. There is no geometric margin that separates them.

## 🔑 Why the RGB gates were never going to work

⛔ **THIS WHOLE SUBSECTION IS RETRACTED — both of its claims (2026-09-05).**
"Mode 2 barely fires" was measured at **65.5% of all firings** (#816), and
"independent of registration" is refuted: mode 2's own quantity, dirt at the
thermal footprint, has median **0.2489 under the legacy mapping and 0.0011
under the corrected one**. It was as registration-dependent as it is possible
for a statistic to be. Left as written:

**Mode 2's threshold is 26× the observed signal.** Median footprint dirt on a
`ground` crop is **0.019**; `_GROUND_FOOTPRINT_FRAC` is **0.5**. Only 30 of 317
ground crops reach it. Mode 2 barely fires — and that is **independent of
registration**. The registration defect is real (see
[`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md)) but it is **not** what stops this gate working.

⚠️ So the causal story in [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — "the
gates that would remove them are the ones the registration defect breaks" — is
**wrong**. The gates would not remove them at any registration, because the dirt
evidence does not distinguish the two populations.

## The baseline ban: right conclusion, wrong recorded reason

`is_ground_crop`'s docstring bans a temperature-based ground test, citing:
*"operator-CONFIRMED faults sit further below their frame's module median
(−11.2 K) than ordinary detections do (−2.9 K)"* (from
[`crop-to-module-arc-2026-07-15.md`](crop-to-module-arc-2026-07-15.md), measured 2026-08-02).

🔴 **That does not reproduce here.** On block 087, n=398, stable across
min-detections-per-frame filters of 2/3/5/10:

| group | baseline − frame module median |
|---|---|
| REAL | **+0.10 K** |
| ground | **−1.32 K** |

Opposite direction, and two orders of magnitude smaller. The 2026-08-02 figure
came from different data, before the module-crop phase-alignment work, with an
unrecorded sample size.

✅ **The ban still holds — for a better reason.** At the bar this project has
actually enforced (the crop-to-module arc licensed the shadow band *only*
because wrongly-rejected panels stayed at 0.5% — "a wrongly rejected module is an
UN-INSPECTED module"), a baseline floor buys **nothing**:

| real-defect cost | ground caught |
|---|---|
| 2% | **0.0%** |
| 5% | 18.7% |
| 10% | 61.0% |

⇒ Keep the ban; fix the justification. The cost argument holds; the −11.2 K
figure should not be cited again without re-deriving it.

## Where the signal actually is

🔴 **An earlier draft of this memo concluded the discriminating information lies
OUTSIDE the crop, because no hand feature found it. That was wrong** — the
42-feature model reads 0.938 from the crop alone. The information is in the crop;
it is just distributed across texture, hot-region geometry and colour moments
rather than concentrated in any one measurable a threshold can be set on.

What this still rules out: it is **not** simply "the segmenter masked ground as a
module". Ground-labelled crops are only ~15% dirt by area, so the box is largely
*on* a module; the hot region is an inter-row strip the box also caught.

⏭️ Untested and worth knowing: whether adding true array context (the source
frame, row geometry) beats 0.938. #651 made that context available to the
operator; nothing measures whether a model needs it.

## ⇒ The rescope

**Stop hand-tuning gates** — no single feature or threshold works, and the six
record-level features top out at +3 points. **A learned rejector over rich crop
features reaches +10 to +40 points** and is the path to take.

**Use the 500 adjudications as TRAINING DATA** — which is what Workstream B
built the review queue for ([`automation-and-active-learning-arc-2026-07-20.md`](automation-and-active-learning-arc-2026-07-20.md)).
A learned false-positive rejector over the crop *pixels* can use texture and
context that hand-features discard, and 380 labelled negatives against 100
positives is a real signal. ⚠️ It needs held-out validation by FRAME (not by
detection — neighbouring detections in one frame are not independent), and it
must be staged `-candidate` like every other head.

⛔ Do **not** start the RGB shadow gate. It is a third footprint-indexed gate
resting on the same premise this memo just refuted.

## Related

- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — the labels. ⚠️ Its 55.2%
  counterfactual and its causal attribution are corrected here.
- [`registration-robust-rgb-gates-2026-08-13.md`](registration-robust-rgb-gates-2026-08-13.md) — SUPERSEDED by this.
- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — the registration defect is real and
  separately true; it is just not the cause of the ground problem.
