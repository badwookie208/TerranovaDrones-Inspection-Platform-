# Module crop phase alignment — the crops are on the wrong modules

**Status:** **SCOPED, not decided.** Measured cause, proposed fix, open questions are
real. No code written. **Date:** 2026-08-02. **Domain:**
`ml/inference/solar/thermal/module_crops.py`.

## The finding that forces this

Chasing why 9 of 11 operator-confirmed **bad diodes** produce `no_detection`, the same
box geometry re-centred on the operator's mark was compared against the crop the
pipeline actually produced:

| | median |
|---|---|
| pipeline crop, max − median | **2.4 K** |
| same box, re-centred on the mark | **12.5 K** |
| improved by re-centring | **10 of 11** |
| offset, crop centre → actual fault | **1.77 m** |

Hot fraction in the mark-centred crop is **4–38%** — precisely a bad diode heating ~⅓
of a module. **The signal is present, localised and strong. The pipeline crops the
wrong place**, handing the head 2.4 K where 12.5 K was available.

This is the largest single recall gap measured on the platform. It needs no new flight,
no new labels, and no threshold decision — it is a correctness fix.

## Mechanism, read from the code not the memo

`module_crops_from_mask` subdivides each row's `cv2.minAreaRect`:

```python
n = int(round(long_side / pitch))
step = long_side / n
start = -long_side / 2.0 + step / 2.0
```

**Two distinct error sources, which prior notes conflated as "phase" — and the
measurement below says the SECOND one dominates:**

1. **PHASE.** Subdivision starts at the *rect's end*, which is wherever the mask
   stopped — not a module boundary. A mask that over- or under-runs the true row end by
   δ shifts *every* crop in that row by δ. Bounded by half a pitch, **≈0.57 m**.
2. **PERIOD.** `step = long_side / n` inherits the mask's length error. If `long_side`
   is wrong by δ, `step` is wrong by δ/n and the error **accumulates along the row** —
   unbounded at the far end, and worse on long rows.

The measured offsets separate accordingly: **4 at ≤1.5 m** (phase-scale), **3 at
1.7–1.9 m** (≈ one module, phase + accumulation), and **4 at 3.2–6.6 m** — too large
for either, so those faulty modules were most likely never segmented at all. **Phase
and period explain ~7 of 11; segmenter recall owns the rest.** This work must not be
sold as fixing all eleven.

## ⚠️ PREMISE CHECKED FIRST — and it moved the plan

Open question 2 below asks whether the inter-module gap is even resolvable at 3.3 cm/px.
Measured on 16 real rows (autocorrelation of the row's depth-averaged °C profile):

**✅ 14 of 16 rows show a clear autocorrelation peak near the module pitch.** The comb
estimator has real periodic structure to lock onto; the approach is viable.

🔴🔴 **But the peak is at 32–35 px, while the assumed pitch is 37.5 px** — i.e. the
true inter-module spacing measures **≈0.99 m against the hardcoded
`MODULE_SHORT_M = 1.13 m`. A ~12% error, in the same direction on every row.**

That single number reframes the fix. Over a 20 m row the current code produces
`n = round(20 / 1.13) = 18` crops of 1.11 m, laid over modules really spaced ~0.99 m:
**drift ≈0.12 m per module, ~1.2 m by the tenth** — which is exactly the 0.5–1.9 m
offsets measured on the bad diodes. **Phase is bounded at 0.57 m and cannot explain
them; accumulated period error can, and does.**

⇒ **PERIOD IS THE DOMINANT TERM, NOT PHASE.** The phases below are reordered
accordingly. This also connects to
`multi-site-generalisation-2026-07-30.md` Tier 1, which already lists hardcoded module
geometry as debt — this is that debt, costing real detections at the home site.

⚠️ Not yet established: whether 0.99 m is the true module width (the site's modules may
simply not be 1.13 m), a GSD error, or off-nadir foreshortening. **The fix should
measure the period from the data rather than replace one hardcoded constant with
another** — that way it is right regardless of which explanation holds, and it travels
to a site with different modules.

## Proposed fix

Modules have dark inter-module gaps, so the row's intensity profile along its long axis
is periodic. Estimate the phase (and optionally the period) from the data instead of
inheriting it from the mask's extent:

1. Sample the frame's °C along the row's long axis, averaged across the row depth →
   a 1-D profile.
2. Cross-correlate against a comb of period = pitch; take the offset maximising
   correlation as the phase.
3. Apply that offset to `start`. Optionally refine `step` from the autocorrelation peak
   — **recommended as a separate step**, since period and phase can be validated
   independently and period changes `n`, which changes the module count.

**Fallback is load-bearing:** when the correlation is flat (uniform row, heavy soiling,
a clipped fragment) the estimator must return "no confident phase" and the current
behaviour must stand. A confidently wrong phase is worse than an arbitrary one, because
it would move crops that are currently right.

## What this breaks, and why it needs an A/B

⚠️ **Every count moves.** `ModuleCrop.index_in_row` feeds `module_key` ("r0m3"), which
feeds `module_id`. Re-phasing renumbers modules, so:

* frame-to-frame tracks (`frame_tracks.json`) re-associate,
* uniform-warm clustering sees different module identities,
* `n_distinct_modules` — and therefore the **loss model** — shifts,
* any stored adjudication that references a `module_id` is invalidated (the v5/v6 card
  sets among them).

So this follows the segmenter-promotion pattern: measure on a held-out set, then a
full block-072 A/B before promotion, and state plainly that pre-change counts are not
comparable to post-change ones.

## Acceptance criteria — decided in advance

**Primary.** Median offset from crop centre to the operator's mark, over the 36
confirmed faults. Baseline **1.77 m**. Target **< 0.6 m** (half a module pitch), which
is the best any phase fix can achieve by construction.

**Secondary.** Within-crop `max − median` on the 11 bad diodes. Baseline **2.4 K**,
ceiling **12.5 K** (the mark-centred measurement — a re-phased crop cannot beat a
perfectly centred one).

**Regression, all required.**
* The 4 operator-marked fault regions must still be found by the uniform pass.
* v6's confirmed-real findings must survive.
* Block-072 count delta reported, not silently absorbed.
* Bare-desert frames must still yield 0 crops.

⛔ **Do not score this on the frames used to develop it.** The 36 marks are the
acceptance set; if the estimator is tuned against them, it needs a held-out split first.

## Phases

* **PR-0 — measurement harness.** Script that reports crop-centre-to-mark offset across
  the 36 marks and within-crop contrast on the 11 bad diodes. Encodes the baselines
  above. No behaviour change. *This lands first so the fix has a scoreboard.*
* **PR-1 — PERIOD from the data.** Derive the pitch per row from the autocorrelation
  peak instead of `MODULE_SHORT_M / gsd`, with the GSD bound retained as a sanity range
  (`plausible_rows` already anchors scale; keep it). This is the dominant term and it
  changes `n`, so the module count moves — that is the point, and it is why the A/B
  exists. ⚠️ Reordered from "conditional" after the premise check.
* **PR-2 — PHASE.** Comb correlation for the offset applied to `start`, with a
  confident-fallback to current behaviour. Bounded at 0.57 m, so it only matters once
  period is right; doing it first would have been polishing the smaller term.
* **PR-3 — block-072 A/B + promotion**, mirroring the segmenter promotion.

## Open questions

1. **Phase per row, or per frame?** Rows in one frame share a tracker geometry, so a
   frame-level phase would be more robust to a weak individual row — but rows at
   different distances from nadir have different apparent pitch. Recommend per-row with
   a frame-level fallback; measure before assuming.
2. ~~**Is the inter-module gap resolvable at 3.3 cm/px?**~~ ✅ **ANSWERED before
   scoping: yes, 14 of 16 rows show an autocorrelation peak at pitch** — and the peak
   sits at ~0.99 m against the hardcoded 1.13 m, which is what reordered the phases.
   ⏭️ Successor question: **is 0.99 m the true module width, a GSD error, or
   foreshortening?** Deriving the period from data sidesteps needing the answer, but a
   site with genuinely different modules will need it.
3. **What confidence threshold retains current behaviour?** Needs the distribution of
   correlation peak heights across real rows.
4. **Do we renumber `index_in_row` or preserve it?** Renumbering is more correct and
   invalidates stored `module_id`s; preserving is a lie about which module is which.
   Recommend renumbering and treating it as a breaking change to `module_id`.

## Related

- `crop-to-module-arc-2026-07-15.md` — where subdivision came from; carried this as
  "PHASE IS NOT ALIGNED (known, unsolved)" and "plausibly contributes to the 58%"
- `train-detectors-arc-2026-07-13.md` — the detector arc this unblocks
- `ml/cards/solar/thermal/module_segmenter.md` — the 4 of 11 offsets >3 m are segmenter
  recall, not phase, and belong to that model's story
