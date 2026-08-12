# Make the review queue produce labels the platform can actually learn from

**Status:** **SCOPED, not started.** Three decisions owed (D-LOOP1..3).
**Date:** 2026-08-12
**Domain:** `tnv/review_queue.py`, `terranova_operator/screens/pipeline_panels/
review_adjudication.py`, `scripts/adapt_*_gold_set.py`, `scripts/adapt_*_to_npz.py`,
`ml/eval/solar/thermal/gold_set_pixel_eval.py`.
**Prompted by** the owner asking, after adjudicating 13 detections: *"is the
platform able to learn from the marked up images on the review queue for better
precision?"*

## The answer today is no, and the gap is precise

`grep` for any reader of `adjudications.json` outside the Qt panel and
`review_queue.py` itself returns **nothing**. `review_queue.py` says so in its
own scope note: the queue→gold-set append is *"a separate, harder step tackled
later in Workstream B."* `summarize_verdicts` even computes a **trainable**
count via `map_iec_to_gold_set` — the code anticipates the consumer that does
not exist.

⇒ Verdicts are captured durably, counted, displayed, and consumed by nothing.

## Three pipelines exist; the review queue is wired to none of them

| path | input | output | consumed by |
|---|---|---|---|
| `adapt_labelme_gold_set.py` | labelme polygons on exported renders | `<id>.gt.json` pixel GT | **eval** (`gold_set_pixel_eval.py`) |
| `adapt_block072_marks_to_gold_set.py` | **PNG renders with defects circled in magenta** | `<id>.gt.json` | **eval** |
| `adapt_permian_modules_to_npz.py` | labelme masks | npz training tiles | **training** (`train_module_segmenter_permian.py`) |

Two observations that decide the shape of this arc:

1. ⭐ **The owner's idea already has a working precedent — magenta and all.**
   `adapt_block072_marks_to_gold_set.py` exists to convert exactly "renders with
   defects circled in magenta" into committable ground truth. What is missing is
   doing it *inside* the app instead of via an export/re-import hand-off.
2. 🔴 **Marks currently feed EVALUATION, not training.**
   `HotspotUNet` is trained by `train_solar_hotspot_irsad*.py` and
   `train_solar_hotspot_synthetic.py` — **IRSAD (a public corpus) and synthetic
   tiles. It has never been trained on a single Permian frame.** The module
   segmenter *was* trained on field data
   (`adapt_permian_modules_to_npz.py` → `train_module_segmenter_permian.py`) —
   and the segmenter is the component that reached `-prod` while the hotspot head
   did not. That is not proof of causation, but it is the most striking
   difference between the two.

## ⛔ The queue as it stands cannot measure precision

The queue is ranked by |ΔT| and capped at 500, so on block 087 seg 1 it spans
**16.2–32.5 K only** — a *selected* sample. The owner's first 13 verdicts (12
rejected, 1 unsure, 0 confirmed, queue positions 0-12) therefore say something
sharp about the **top of the ΔT distribution** and **nothing** about the run's
precision.

`adapt_block072_marks_to_gold_set.py` already encodes this distinction and
refuses to blur it: stratum A is systematic (every 50th frame) and can carry
precision AND recall; stratum B is selected for containing faults, so "its fault
rate describes the picker, not the array". **They are never pooled.**

⇒ Same lesson as the count-stability finding earlier today
([[feedback-verify-premises-before-building]]): a number is only as good as the
population it was measured over. A precision figure needs a **systematic** sample
the current queue does not produce.

## 🔴 The discipline any in-app markup must inherit

From `adapt_block072_marks_to_gold_set.py`, and it is the hardest-won rule here:

> **A MISSING FRAME IS NOT A CLEAN FRAME.** The harness treats "in the MANIFEST
> but with no `.gt.json`" as a verified-clean negative — a frame in which a false
> positive was possible and did not occur. Those negatives are the denominator of
> precision. So a frame the operator never returned must **never** be written to
> the MANIFEST.

In-app markup makes this *easier to get wrong*, because the app knows which items
it showed and could plausibly infer "shown and not marked ⇒ clean". It must
instead record an explicit **reviewed-and-clean** act, distinct from
not-yet-reached. Same shape as the count-stability `None`: absent must never
render as a confident zero.

⚠️ **ADR-0032 is absolute here**: the imagery is confidential Ørsted data. Only
geometry, classes and **hashes** are committable — never a frame, crop, render or
npz. `adapt_labelme_gold_set.py` is deliberately incapable of copying a pixel;
anything built here must be too.

## Proposed shape

**PR-1 — the source-frame link (detect-time, batch with the next re-run).**
Persist the source `_T.JPG` / `_V.JPG` filename on each detection. Today
`frame_id` is a hash with no stored filename map, which is why joining detections
to frames needed a timestamp match. Cheap, but detect-only — it must ride along
with the `defect_bbox_crop_px` re-run (#643), not cost a second 1h20m pass.

**PR-2 — view the source photo.** With PR-1 the panel can open the full frame
with the module outlined (`pixel_polygon` is already whole-frame pixels and
`frame_hw` is stored). This is also what makes markup meaningful: shadows, row
edges and array geometry are invisible in a 256×256 crop.

**PR-3 — in-app magenta markup.** Draw regions on the crop or the full frame;
persist as pixel polygons in the `.gt.json` shape the eval harness already reads.
Reuses the two existing adapters' output contract rather than inventing a third.

**PR-4 — close the loop to EVAL.** Wire marked frames into a gold set and run
`gold_set_pixel_eval` against it. This is where a precision number first becomes
possible — and only for a systematically-sampled stratum.

**PR-5 — close the loop to TRAINING** (separate, and the bigger one). Field marks
→ npz tiles → hotspot retrain, mirroring the segmenter's path. ⚠️ Retraining on
operator-selected hard cases is a known way to skew a model; the sampling design
in D-LOOP2 governs whether this is safe.

## Decisions owed

**D-LOOP1 — eval first, or training first?** Eval is cheaper and answers "how bad
is it"; training is what the owner actually asked for ("better precision").
Recommendation: eval first, because without a trustworthy precision number there
is no way to tell whether a retrain helped.

**D-LOOP2 — how is the systematic stratum sampled?** Precision needs frames
chosen independently of ΔT. Block 072 used "every 50th frame". The current queue
cannot express that (see the `max_items` / |ΔT| ranking), so this is a real
addition, and it is the same population question as D-CS2.

**D-LOOP3 — what is a verdict worth without a mark?** The 13 existing verdicts
are rejections with no geometry. They can train a *classifier* ("this crop is not
a defect") but cannot supervise a *segmenter*. Decide whether verdict-only labels
are retained as a distinct, weaker class or whether markup becomes mandatory for
a label to count.

## Related

- `docs/scoping/gold-set-arc-2026-07-15.md` — Phase 1, the labelme path.
- `docs/scoping/rgb-shadow-gate-2026-08-12.md` — the sibling FP-reduction idea.
- #643 — the fault marker, which is the read-only half of this surface.
