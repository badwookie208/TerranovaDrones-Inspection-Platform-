# The reflection gate was fitted on its own false negatives, and #812 moved its firing rate 57%

**Status:** 🔴 **MEASURED, 2026-09-05. The gate is DEMOTED to annotating** —
the same move [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md)'s sibling arc made for
`is_ground_crop` in #732.
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py::is_specular_reflection`,
dropped at `detect.py::_gated_module_verdict`.
**Evidence:** 3,065 pre-filter verdicts from 300 block-087 frames, four mappings
on identical crops; plus the provenance of the 156 labels the constants were fitted to.

---

## Two findings, independent of each other, either sufficient

### 1. The fitting sample is the complement of the gate's acceptance region

Both thresholds were tuned against "156 operator-labelled reflections". Those
are `SolarDetection` records — crops that **survived** `is_specular_reflection`
and were then called reflections by an operator. Every reflection the gate
*caught* returned `None, "reflection"`, never became a detection, and cannot
appear in `adjudications.json`.

So the sample is, by construction, **the gate's own false negatives.**

The circularity is visible in the recorded justification. `_GLINT_MAX_FOOTPRINT_FRAC_OF_CROP`
moved 0.35 → 0.75 on the grounds that *"41% of the 156 operator-labelled
reflections have a footprint over 0.35 of the crop"* and *"the old value
discarded 64 of 156 known reflections for free"*. Under a 0.35 ceiling every
reflection above 0.35 was vetoed and therefore **survived to be labelled**. The
41% is not a property of reflections at this site; it is the old ceiling's own
value read back out of the sample it created. The 64 are in the labelled set
*because* they were discarded.

⚠️ **A cross-fit does not fix this**, and this file asks for one elsewhere.
Cross-validation corrects optimism from re-using data; it cannot correct a
sample whose membership was decided by the parameter being fitted. Every fold
inherits the same censoring. And the bias has a fixed direction — the only
reflections you can ever see are the ones you currently miss — so re-fitting on
survivors always argues for widening.

Timing confirms it rather than resting on the argument: the 156 labels are
present in `adjudications.json.pre-module-id-backfill` (2026-08-21); the
ceiling moved on 2026-08-26. The labels were produced by a detect run under the
**old** gate.

### 2. #812 moved the firing rate 57%, and nothing measured it

3,065 verdicts, 300 frames, same crops, same verdicts, one boolean changed:

| arm | fires | rate |
|---|---|---|
| legacy (`skew_px=None`) | 177 | 5.77% |
| **corrected (shipped today)** | **278** | **9.07%** |
| perpendicular decoy | 180 | 5.87% |
| wrong-sign decoy | 39 | 1.27% |

Disagreement set: legacy deletes / corrected keeps **15**; corrected deletes /
legacy keeps **116**; agree on 2,934 of 3,065 (95.73%).

The 116 crops the corrected mapping newly deletes have **median ΔT 16.87 K,
range 2.01–192.66**, hints `single_cell` 89 / `hotspot_cluster` 27. A
capture-skew correction with zero free parameters is not supposed to change
what a gate deletes by half again. That it did means the constants were
compensating for a displacement that no longer exists — and #812 is already
merged, so this is live.

---

## What the decoys do and do not show here

⛔ **The decoy control does NOT transfer from the AUC work.** For an AUC a decoy
has a fixed reference — chance is 0.5 whatever content it lands on — which is
why negated and perpendicular both sat near 0.44 while the corrected arm rose to
0.775. A **rate** has no such reference: a decoy's firing rate is simply
whatever the content it lands on produces.

Measured, and it is not a small effect: the negated arm lands on materially
brighter content (mean V 138.5 against 121–128 for the other three) and fires
39 times against legacy's 177 — a swing larger than anything the real
correction produced. The perpendicular arm fires 180 against legacy's 177, i.e.
**indistinguishable from doing nothing**, while moving the window just as far.

⇒ For a binary rate, use a dose-response and report per-arm content covariates.
The decoys are recorded here as descriptive, not as a control.

## And a premise of mine that was wrong

I sized this measurement expecting ρ ≈ 0.72 and ~20× clustering, carried over
from the adjudication-label work. Measured for *this* endpoint: frame ICC
**0.152** on `rgb_gate_hint`, **0.080** on a glint proxy over 4,000 crops —
design effect ≈ **2.3**, not 20. The penalty is ~3×, in my favour. A design
effect is a property of the statistic and the grouping, not of the site.

---

## The decision

**Demote to annotating.** `is_specular_reflection` returning True now sets
`rgb_gate_hint="reflection"` and the module continues through every remaining
gate, exactly as `is_ground_crop` has since #732.

⛔ **This is not "the gate is wrong".** It may well be right. The point is that
nothing here has ever been able to tell, because the gate destroyed the evidence
that would say. Annotating makes the population observable for the first time —
the crop becomes a record with an id, a score, a queue entry and an
adjudication — while `gate_counts` still records how often it fires.

**The cost, stated rather than discovered later.** A glint in the sub-floor
monitor band used to be deleted; it now becomes a flagged `warm_cell_monitor`
finding, and monitor findings reach the customer. `tests/test_detect_crop_to_module.py`
pinned the old behaviour with the reasoning *"a sun glint that happens to be
sub-floor is an artifact, not a monitor finding"* — which is still correct. What
changed is what the project is willing to pay for it: deleting the crop bought
that protection at the price of the only evidence that could ever falsify the
gate. The owner chose the same posture #732 chose for `ground`, which is the
larger population (80% of this site's false positives are ground against
reflection's 19%). ⚠️ The protection that remains is the flag, and the test now
pins that an emitted glint is never UNMARKED.

## What must happen before the constants are trusted again

1. Adjudicate a blinded, draw-ordered sample of the crops the gate would have
   deleted. Roughly 150 gives ±7.3 pp on their real-defect rate; 50 gives ±12 pp
   and is probably enough to decide. The holdout-order queue machinery already
   exists and one queue can serve this and the ground gate's open +154% question.
2. Re-derive `_GLINT_FOOTPRINT_FRAC` and `_GLINT_MAX_FOOTPRINT_FRAC_OF_CROP` on
   post-#812 crops **against labels drawn with the gate disabled**, frame-disjoint.
3. Only then consider restoring any delete authority.

⚠️ Note what does *not* go away under any result: the constants were fitted on a
sample the constants censored. That is a property of how the sample was drawn,
not of what the gate does, so it survives every possible outcome of (1) and (2)
until the draw itself changes.

## Related

- [`rgb-dirt-signal-was-registration-2026-09-05.md`](rgb-dirt-signal-was-registration-2026-09-05.md) — the sibling finding on the
  ground gate, and where this gate was first flagged as sharing the defect.
- [`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md) — the #732 precedent and its argument.
- `docs/adr/ADR-0034-visible-crop-mapping-provenance.md` — the stamp that would
  have made the 57% firing-rate change visible when it happened.
