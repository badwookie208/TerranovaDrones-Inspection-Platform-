# Module crop phase alignment — the crops are on the wrong modules

> # ⛔⛔ RETRACTED 2026-08-02, the same day it was written
>
> **The crops were never on the wrong modules. The measurement was.**
>
> Everything below was derived from a crop-to-mark offset of **1.66 m**, obtained by
> locating the operator's marks through a **lat/lon round-trip**. Measured in the
> coordinate system the crops and the marks both already live in — frame pixels — the
> same crops, the same marks, the same checkpoint:
>
> | | pixel space | via lat/lon |
> |---|---|---|
> | total offset | **0.25 m** | 1.66 m |
> | along-row | 0.21 m | 0.33 m |
> | across-row | **0.06 m** | 1.30 m |
>
> The crops land within a quarter-metre of the marked fault and are **100% panel**.
> Corroborated independently against the operator's own ROW outlines (also
> projection-free): the mask's centreline is off by **+0.01 m** over 149 rows.
>
> The **12.5 K "ceiling"** was inflated by the same error — it was a crop placed 1.3 m
> away. Honest re-centring gives **4.3 K → 6.6 K**, a real but modest gain.
>
> **So there is no alignment problem to fix**, and the phase work this memo scoped was
> built and deliberately **not shipped** (`feat/crop-phase-alignment`): it moved the
> metric it could move from 0.33 m to 0.30 m and changed nothing that mattered.
>
> ✅ **CONFIRMED A THIRD TIME, 2026-08-05, on the blind gold set** (a set that did not
> exist when this was written, so it could have refuted it): crop-centre-to-mark offsets
> measure **p50 0.33 m** across 76 marked hotspots and bad diodes, and re-centring each
> crop on its mark changes ΔT by a **median −0.1 K** — for bad diodes too, where the
> 2026-08-02 measurement had shown +10.1 K. Whatever placement debt existed appears to
> have been paid by the segmenter retrain (#498). ⚠️ Different mark sets, so not a clean
> A/B — but **do not build PR-1 without re-measuring first**; on current evidence there
> is nothing left for it to recover.
>
> **Where bad diodes actually stand — and the premise dies here too.** Re-measuring
> recall with the marks in pixel space, **bad diodes are the BEST class: 6 of 11 kept**
> by the real production gate. The claim that started this memo — *9 of 11 bad diodes
> produce `no_detection`* — was the same projection artifact: it scored whichever crop
> sat nearest a mis-projected point. There was never a bad-diode gap.
>
> Across all 36 confirmed faults the head fires on **22 (61%)**; **7 are kept**, and 15
> are declined by the **IEC 10 K single-cell floor** because their ΔT is genuinely
> 2.7–9.1 K. The 12 `no_detection` are mostly **dead strings (7)**, which HotspotUNet
> cannot see by design and the uniform-warm post-pass handles.
>
> ⇒ The binding constraint is the **IEC floor**, not head recall — the same place the
> July gold-set re-run landed. `-prod` is **DATA-blocked**, not geometry- or
> model-blocked.
>
> **The lesson worth keeping:** *prefer the coordinate system the thing under test
> already lives in.* The crops live in frame pixels and so did the marks; converting to
> lat/lon to compare them added ~1.3 m of error and nothing else. Two independent
> projection-free checks both said the pipeline was fine.
>
> `scripts/eval_module_crop_alignment.py` now measures in pixel space and keeps the
> superseded numbers in `SUPERSEDED_LATLON_BASELINE` so the error stays legible from
> the code. **The rest of this memo is retained as the reasoning that was wrong**, not
> as a plan.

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

⛔⛔ **CORRECTION (same day, PR-0): my "12% period error" was WRONG, and it was my own
approximation that was wrong, not the code.** I computed the assumed pitch as
`MODULE_SHORT_M / gsd` = 37.5 px. **The code does not do that** — `derive_pitch_px`
infers pitch from the row's measured DEPTH times the module aspect ratio, and on real
rows it returns ~31.6 px. Measured properly by calling it:

| derived ÷ measured period, 27 real rows | |
|---|---|
| median | **0.958** |
| p10 / p90 | **0.907 / 1.673** |

So the derived pitch is typically within ~4% and slightly BELOW the true period — not
12% above. **The claim that period dominates does not survive.** Phase is bounded at
0.57 m; a 4% period error over a 20 m row is ~0.8 m; neither alone explains the 1.77 m
median offset, and both contribute.

🔎 **What IS real in the period story: the TAIL, not the median.** p90 = 1.673 means
some rows get a pitch 67% wrong, and that error accumulates along the row. A row whose
depth the mask got wrong gets a pitch wrong by the same factor. So period still needs
fixing — for the tail, not the typical case.

⇒ **Phases revert to PHASE first, PERIOD second** (the original ordering), and the
period fix is justified by its tail rather than by a systematic bias that does not
exist. **Both are needed; neither alone closes 1.77 m.**

📌 The general lesson, and it is the third time today: **I approximated what the code
does instead of calling it.** The approximation happened to be close enough to look
plausible and was off by enough to invert a conclusion.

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
* **PR-1 — PHASE.** Comb correlation for the offset applied to `start`, with a
  confident-fallback to current behaviour. `step` and `n` untouched, so the module
  COUNT does not move — the smallest blast radius, and it isolates phase from period.
* **PR-2 — PERIOD from the data.** Use `estimate_row_period_px` per row instead of the
  depth-derived pitch, keeping the GSD bound as a sanity range. Justified by the **tail**
  (p90 = 1.673, i.e. some rows 67% wrong), not by a systematic bias — the median is 0.958.
  Changes `n`, so the module count moves and the A/B is mandatory.
* **PR-3 — block-072 A/B + promotion**, mirroring the segmenter promotion.

## Open questions

1. **Phase per row, or per frame?** Rows in one frame share a tracker geometry, so a
   frame-level phase would be more robust to a weak individual row — but rows at
   different distances from nadir have different apparent pitch. Recommend per-row with
   a frame-level fallback; measure before assuming.
2. ~~**Is the inter-module gap resolvable at 3.3 cm/px?**~~ ✅ **ANSWERED: yes** — 27
   real rows give an autocorrelation peak with height 0.169-0.836 (median 0.413)
   against 0.08-0.16 for pure noise, so the estimator has real structure to lock onto
   and a usable confidence threshold at ~0.25.
3. ~~**What confidence threshold retains current behaviour?**~~ ✅ **ANSWERED: ~0.25**
   on the normalised autocorrelation peak, retaining 25 of 27 real rows while excluding
   noise (0.08-0.16). ⚠️ The FIRST confidence metric — peak over mean-in-window — scored
   noise 2.2-3.9 and real rows 3.4-3.7, i.e. it could not tell them apart at all. Caught
   by a unit test in PR-0, before it could gate anything.
4. **Do we renumber `index_in_row` or preserve it?** Renumbering is more correct and
   invalidates stored `module_id`s; preserving is a lie about which module is which.
   Recommend renumbering and treating it as a breaking change to `module_id`.

## Related

- [`crop-to-module-arc-2026-07-15.md`](crop-to-module-arc-2026-07-15.md) — where subdivision came from; carried this as
  "PHASE IS NOT ALIGNED (known, unsolved)" and "plausibly contributes to the 58%"
- [`train-detectors-arc-2026-07-13.md`](train-detectors-arc-2026-07-13.md) — the detector arc this unblocks
- `ml/cards/solar/thermal/module_segmenter.md` — the 4 of 11 offsets >3 m are segmenter
  recall, not phase, and belong to that model's story
