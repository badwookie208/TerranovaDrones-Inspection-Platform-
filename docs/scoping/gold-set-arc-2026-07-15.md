# Scoping — a hand-labelled gold set for the in-house solar hotspot detector

**Status:** ✅ **DONE + LANDED — PR #419 merged to main 2026-07-20.** Path:
SCOPED 2026-07-15 → BLOCKED same day (panel-seg gap) → UNBLOCKED by crop-to-module
(#412) → BUILT, LABELLED, RUN, and MERGED as the repo's sanctioned benchmark. The
design proposed below was executed essentially as written (per-module labels, pixel
space, containment matching, every-50th sampling); it now reads as the as-built
record. **Date:** 2026-07-15 (scoped) / 2026-07-20 (landed). **Domain:**
`ml/eval/solar/thermal/`, `ml/inference/solar/`, R1 Permian validation.

> ## ✅ WHERE IT LANDED (2026-07-20) — the arc's outcome
>
> **Merged (PR #419):** `ml/eval/solar/thermal/gold_set_pixel_eval.py` (pluggable-
> scorer harness) + `metrics.pixel_containment_prf` (one-to-one containment matcher —
> **not IoU**: no-RTK GPS error ~68 px and median detection ~29% of a module make
> IoU≥0.3 reject half of correct matches) + `scripts/adapt_labelme_gold_set.py` +
> `gold_sets/permian_r1_2026_07/` (**geometry-only** GT: 16 blind-labelled defects —
> 9 diode / 5 single_cell / 2 multi_cell — across 10 frames + 30 verified-clean; the
> confidential Ørsted frames are operator-supplied and never committed, ADR-0032).
> Labelling tool was **labelme** (CVAT dropped — no container runtime on the machine).
>
> **The number it was built to produce: the detector is NOT usable.** On real
> Permian, the seg-head `hotspot_unet-0.4.0` scores **1.4% precision** / 35.8% flag-
> rate / 68.8% recall. **Four** model attempts were then scored and all failed: IRSAD
> classifier (over-flags 100%), field-fine-tuned classifier (under-flags, recall 6%),
> one-class autoencoder (a trivial ΔT-peak baseline beat it). **Convergent conclusion:
> nothing separates these defects from healthy field modules because the GT defects
> are all thermally MILD (ΔT +2.8→+6.4 °C, below the IEC ~10 K actionable line). This
> block reads essentially healthy; the models were never the bottleneck — the data
> is.** `-prod` needs a flight with ACTIONABLE (≥10 K) defects to build and prove a
> detector against; the benchmark is ready to score it when that data exists.
>
> **The durable win is the benchmark itself** — it killed four model versions with
> honest, reproducible numbers and caught in-distribution metrics deceiving us every
> time. Everything that let it work is validated by the outcome: **per-frame pixel-
> space labelling sidestepped the no-RTK failure mode exactly as designed** (below).
> The diagnostic classifier/AE code was discarded (untracked, never committed);
> findings live in `project-train-detectors-arc` memory.
>
> **Correction carried from the original blocked note:** the "~140 anomalies/block ≈
> the site plan's 100–290" cross-check once quoted below was a **coincidence** (the
> detector was finding desert). A number agreeing with your prior is not evidence —
> a lesson the finished eval proved four more times over.

## Why this exists now

`tnv detect` ran on **all 1,973 real Permian frames** on 2026-07-15 — 1,973/1,973
extracted, 15m41s, 477 ms/frame, no crash — and produced **24,462 detections**
(12,432 hotspot, 12,030 soiling). **We have no way to know whether any of them are
real**, and the evidence below says most of them are not.

That was always going to be true, but it used to be somebody else's problem: the
train-detectors arc planned to score the in-house detector against **DJI Terra as
a reference oracle**. That oracle does not exist and never did
([`terra-premise-correction-2026-07-15.md`](terra-premise-correction-2026-07-15.md)). `tnv/shadow.py` + `tnv shadow` (#378,
#380) are built around it.

So the gold set is no longer the "proper but expensive" option. **It is the only
option.** It is the thing that turns `hotspot_unet-0.2.0-candidate` into something
that could ever be `-prod`, and the only thing standing between us and shipping
detections nobody has checked.

## What the full run actually showed (2026-07-15)

Two **distinct** failure modes surfaced. Keeping them apart is the whole point of
this section, because only one of them is the gold set's job.

### Failure mode 1 — the detector appears to over-fire by ~an order of magnitude

Your own site plan (from Ørsted's documentation) predicts **100–290 anomalies per
block** of 9,676 modules → **13,500–39,150 for the entire 420 MW / 1.31 M-module
site**.

This flight imaged somewhere between ~2 and ~10 blocks' worth of array (1,973
frames × ~4.5 m advance ≈ 8.9 km of path at a ~28 m swath; the exact figure depends
on line spacing we haven't reconstructed). It produced **11,285 unique anomalies at
the production dedup tolerance** — roughly what the **whole site** is predicted to
have, from a small fraction of it. Even at the most forgiving 10 m tolerance it is
770, still several times the top-end prediction for the ground covered.

The ΔT distribution agrees:

| ΔT | share of 24,462 |
|---|---|
| median | **7.32 °C** |
| ≥ 5 °C | 79.0% |
| **≥ 10 °C** | **18.8%** |
| ≥ 15 °C | 1.7% |
| ≥ 20 °C | 0.2% |

Industry practice treats **ΔT ≥ 10 K** as an actionable hotspot. **79% of
detections sit below that.** The detector looks like it is firing on thermal
texture, not defects. (Max ΔT is 59.18 °C — that tail is probably real signal, or a
genuinely hot object like an inverter or a vehicle.)

**Caveat, and it is the same caveat as everything else today:** this is *inference
from priors* (expected defect rate, IEC ΔT convention), not measurement. It is a
strong hunch, not a number. **Converting it into a number is exactly what the gold
set is for.** Do not quote "the detector over-fires 40×" as a fact; it is currently
somewhere between ~4× and ~50× and we cannot narrow it without labels.

### Failure mode 2 — the anomaly COUNT is tolerance-determined, not data-determined

This one is **not** a detector problem and the gold set will **not** fix it.

Unique-anomaly count as a function of the dedup tolerance, on the same 24,462
detections:

| tolerance | unique | dedup ratio |
|---|---|---|
| 0.5 m | 22,761 | 1.1× |
| 1.0 m | 18,932 | 1.3× |
| **2.0 m** ← `cluster_anomalies` default | **11,285** | 2.2× |
| 3.0 m | 6,588 | 3.7× |
| 5.0 m | 2,748 | 8.9× |
| 10.0 m | 770 | 31.8× |

**A 15× swing between 2 m and 10 m.** The count that would headline any inspection
report is set by a parameter, not by the plant.

The cause is the **no-RTK decision, and it has a cost we had not articulated**.
`tnv/cluster.py` merges at `DEFAULT_SPATIAL_TOLERANCE_M = 2.0` and its own docstring
justifies that by assuming *"adjacent-frame overlap at 40m AGL with 80% side overlap
covers ~0.2m steps"*. That assumption holds for an RTK flight. **This flight has
1–3 m GPS error — larger than the merge tolerance itself.** So:

- the same physical defect seen across ~5 frames scatters *wider* than the merge
  radius → **under-merges** → count inflates;
- genuinely distinct neighbouring modules ~1–2 m apart fall *inside* it →
  **over-merges** → count deflates and two defects become one.

Both at once, unpredictably. **This is a much stronger argument for the RTK module
than "coordinates are 1–3 m off"** — without RTK, cross-frame dedup does not work,
so the anomaly count is unreliable no matter how good the detector gets.

### Why this sharpens the gold-set design

**A per-frame, pixel-space gold set sidesteps failure mode 2 entirely.** Labelling
and matching inside a single frame never touches GPS, so detection quality can be
measured honestly *today*, on a non-RTK flight, while the count problem stays open.

That is a second, independent argument for the pixel-space recommendation below —
and it means this arc must be explicit about its own scope:

- **The gold set answers:** does the detector fire on real defects? (precision) What
  does it miss? (recall) At what ΔT threshold does precision become acceptable?
- **The gold set does NOT answer:** is the anomaly *count* right? That needs RTK, or
  a fundamentally different dedup (e.g. frame-to-frame feature matching rather than
  GPS proximity). **Separate arc. Do not let a good F1 be read as a trustworthy
  count.**

## The contract already exists — and has never been used

This is the important finding, and it should shape everything below.

**`ml/eval/solar/thermal/evaluate.py` already consumes a gold set.** It expects a
`pairs_dir` of `<id>.extraction.pkl` (a pickled `SolarThermalExtraction`) beside
`<id>.gt.json`:

```json
{
  "polygons":      [GeoJSON Polygon, ...],   // WGS84
  "delta_t_c":     [float | null, ...],      // signed °C
  "pattern_hints": ["single_cell", ...],     // IEC class slugs, optional
  "capture_ts":    "2026-05-20T12:00:00Z"    // optional
}
```

It runs the real `detect()`, buckets per head, and emits `eval_report.json`. Its
own docstring says **"Do NOT fabricate performance numbers anywhere in this
harness."**

**`ml/eval/solar/thermal/metrics.py::hotspot_instance_f1`** is a real
implementation: Hungarian (`linear_sum_assignment`) optimal one-to-one matching on
polygon IoU, default threshold 0.3, returning precision / recall / f1 / matched /
unmatched_pred / unmatched_gt. `delta_t_mae` skips `None` correctly.

And the model card (`ml/cards/solar/thermal/hotspot_unet.md`) already names this
harness **"the only sanctioned way to populate any future row in the metrics
table"**, and its stage-promotion path already prescribes: *"hand-annotate the
inference outputs… commit the eval to `ml/eval/solar/thermal/<date>/`."*

**There are zero `.gt.json` files in the repo.** The format is specified,
documented, sanctioned, wired to a real matcher — and unused.

So this arc is **not** "design a gold-set format". It is: *produce labels, and
build the two missing pieces that stand between a human and a `.gt.json`.*

## The one thing that must not be got wrong

**Precision is cheap. Recall is not. Only recall requires labelling blind.**

- Review the detector's 260 outputs and mark each right/wrong → **precision only**.
  You learn nothing about what it *missed*, because you never looked anywhere it
  didn't point.
- To measure **recall**, a human must exhaustively label every anomaly in a set of
  frames **without seeing the detector's output first**, and then compare.

This matters more than usual here because **the existing review UI can only do the
cheap one.** `frontend/app.py` + `frontend/review_data.py` are a working
human-in-the-loop app (folium map, filterable table, atomic sidecar writes to
`<site>/analysis/<domain>_review.json`, audit-logged, with history). But its
vocabulary is `approved | rejected | pending` **on detections the model already
proposed**. There is structurally no way to record *"there is a defect here and the
model said nothing."*

A precision-only number is exactly the kind of half-truth that reads as validation
and isn't. If we ship "precision 0.82" with no recall, we have learned that when it
fires it is often right, and nothing whatsoever about how much of the plant it
silently skips — which for an O&M inspection is the number the customer actually
cares about.

**Label blind, then compare. Not the other way round.**

## What's missing (and one active landmine)

| # | Gap | Notes |
|---|---|---|
| a | **Real image crops — 0% built** | Nothing anywhere crops real imagery around a detection. `RawAnomaly.thermal_thumbnail` / `rgb_thumbnail` are pure pass-through and come out `None` (confirmed: 0/260 populated on the real run). |
| b | **No imagery in the review UI** | `frontend/app.py` contains zero references to `thumbnail`. A labeller sees a map pin and a table row. They cannot see what they are judging. |
| c | **No missed-detection vocabulary** | See above. Blocks recall entirely. |
| d | **Zero `.gt.json` instances** | The contract is unused. |
| e | **No `<id>.extraction.pkl` convention for real captures** | `evaluate.py` expects pickled extractions paired by id; nothing produces that layout from a site run. |

> ### ⚠️ LANDMINE — `scripts/regenerate_sample_report.py`
> The **only** code in the repo that writes to `analysis/thumbnails/` draws
> **procedurally-generated synthetic art**: `_generate_rgb_thumbnail` paints a fake
> 6×4 panel grid; `_generate_thermal_thumbnail` paints a radial hot blob whose
> radius is keyed off `anomaly.priority`; `_spot_position` picks the location from
> `hash(anomaly.id)`. It exists to make the demo bundle look right.
>
> **It must never come near the gold set.** A labeller shown a hash-derived blob
> would be labelling our own imagination — the identical failure mode as the
> synthetic Terra fixture. Any crop work must read the real `_T` / `_V` frames.

## Proposed sizing (the arithmetic, so it can be argued with)

**Frame sampling — take every ~50th frame.**

The flight is 1,973 frames at 80/80 overlap. Consecutive frames advance ~20% of the
~22.5 m along-track footprint ≈ **~4.5 m**, so frames ~5 apart are already
spatially independent. Every 50th frame is ~225 m apart — comfortably independent,
and spreads ~39 frames across the whole ~8.9 km flight path.

**~39 frames is roughly the right number** (revised against the full-run numbers,
which are better evidence than the 20-frame extrapolation):

- The full run gives **24,462 detections / 1,973 frames = 12.4 detections per
  frame**. 39 frames → **~484 predictions** for the matcher to adjudicate.
- **Precision** at ±10% (95% CI) needs n ≈ 81 predictions. 484 is ample — precision
  will be the *tightly*-bounded number, which is convenient, because if failure
  mode 1 is real then precision is the number that will be embarrassing.
- **Recall** is the binding constraint, and its size depends on the true anomaly
  count per frame — which is exactly what we don't know. If the detector really
  over-fires ~10×, true anomalies are ~1–2 per frame → 39 frames ≈ **40–80 GT
  anomalies** → recall ±~10–15%. Adequate for a first figure; **not** enough to
  split by defect class.
- **If GT comes in far below ~40**, extend the sample (every 25th frame → ~79
  frames) rather than reporting a recall with a CI wider than the estimate.

**Crucially, nobody adjudicates 484 detections by hand.** Label the GT blind, then
`hotspot_instance_f1` derives precision *and* recall by Hungarian matching. The
human cost is exhaustive GT labelling only.

**Effort: ~39 frames × 3–5 min ≈ 2–3.5 hours.** One afternoon, which is why this is
worth doing rather than deferring again — especially now that the full run suggests
the answer may be "this detector is not usable", which is a cheap thing to find out
and an expensive thing to discover after shipping.

**The sample must be systematic (every Nth), never cherry-picked.** Picking
interesting-looking frames is how you get a flattering number that means nothing.

## Coordinate frame — label in PIXEL space, not WGS84

The `.gt.json` contract says WGS84 polygons. **I think that's wrong for this
flight**, and it's the sharpest open design question here.

- **This flight has no RTK.** GPS accuracy is ~1–3 m. At 4.4 cm/px that is **~68
  pixels** — vastly larger than a module (~1–2 m). Georeferenced GT would be
  smeared by an error far bigger than the objects being matched.
- `pixel_polygon_to_wgs84` currently logs *"falling back to flat-earth per-frame
  projection (APPROXIMATE — suitable for review-UI only, not survey-grade)"* on
  every real frame.
- Evaluation is **per-frame** anyway (`evaluate.py` pairs one extraction to one
  gt). Nothing needs a global frame.

If GT and predictions are both labelled/measured in the same frame's pixel space,
IoU is exact and no projection error enters. If both go through the *same*
projection the errors correlate and IoU mostly survives — but pixel space is
simpler and honest.

**Recommendation:** extend `.gt.json` with an explicit `coordinate_frame:
"pixel" | "wgs84"` field rather than silently reinterpreting the existing one.
`hotspot_instance_f1` is pure `(pred_polys, gt_polys)` and does not care, so the
change is at the harness boundary only.

## Proposed phases

**Phase 1 — real crops + frame renders.** A script that, for the sampled frames,
writes the real thermal frame (colorized from actual °C, with a fixed, recorded
scale) beside its `_V` RGB pair. No detections drawn. This is the blind-labelling
substrate. Must read real frames; see the landmine above.

**Phase 2 — labelling.** *Recommend: do not build a UI.* For ~39 frames, an
off-the-shelf annotator plus a small importer to `.gt.json` is far cheaper than
adding imagery **and** a missed-detection vocabulary to the Streamlit app.
**Use labelme** — settled for the segmentation corpus on 2026-07-15, already
installed and configured (ADR-0032): local, `pip`-installable, no Docker/WSL needed
on this machine, and it does **not** embed image data in its JSON unless asked,
which is what keeps labels committable while the imagery is not. CVAT was the first
choice and was dropped once the machine turned out to have no container runtime;
**cvat.ai's cloud was rejected outright** — it would upload a customer's array
imagery to a third-party SaaS. Note strategic priority #2 (fresh-hire operator UX) **does not
apply** — the labeller here is the ML engineer, not a field operator, so a dev
tool is appropriate. Revisit if gold-setting becomes routine per model version.

**Phase 3 — pair + evaluate.** Emit `<id>.extraction.pkl` + `<id>.gt.json`, run
the existing `ml/eval/solar/thermal/evaluate.py`, commit the result to
`ml/eval/solar/thermal/2026-07-xx/`. **This is the step the model card has been
waiting for.** No new metrics code — `hotspot_instance_f1` already exists.

**Phase 4 — decide.** The number will be what it is. A first honest F1 on real data
is the deliverable; a *good* F1 is not the goal.

## What a gold set can and cannot tell us

**Can:** precision / recall / F1 for HotspotUNet on real Permian thermal data; ΔT
MAE (we now have real radiometric °C, so ΔT can be derived from the labelled
polygon rather than hand-typed).

**Cannot:** generalization. **One site, one day, one aircraft, one module type, one
season, one solar angle.** A good number here does not license `-prod` across a
fleet — it licenses "not obviously broken on West Texas fixed-tilt in July".
Say that out loud in the model card when the row is added.

## Anti-goals

- **Do not gold-set the soiling head.** `soiling_detector-0.1.0-scaffold` is a
  scaffold, not a model. It produced 93 of the 260 detections. Labelling its output
  measures nothing. Same for `pattern_classifier-0.1.0-scaffold`.
- **Do not label from the detector's proposals.** Precision-only; see above.
- **Do not use the synthetic thumbnail path.**
- **Do not cherry-pick frames.**
- **Do not re-point `tnv/shadow.py` at the gold set.** It is point-based haversine
  matching within a 5 m tolerance — meaningless when GPS error is 1–3 m — and
  `ml/eval` is the sanctioned path with real polygon IoU. shadow.py's fate stays
  open pending a real third-party detector; it is not the gold-set harness.

## Open questions

1. **Who labels, and does one labeller suffice?** A single labeller has no
   inter-rater agreement, so we would not know how good the *ground truth* is.
   Labelling a ~10-frame subset twice (or by a second thermographer) bounds it. Is
   that worth the extra hour?
2. **Is pixel-space GT acceptable**, or does something downstream genuinely need
   WGS84 GT? (See above — I believe pixel, but the contract says otherwise.)
3. **What counts as one anomaly?** A 3-cell hotspot cluster: one polygon or three?
   The IRSAD training corpus is per-module chips; the detector emits per-blob. This
   decides whether the matcher's 0.3 IoU threshold is generous or brutal, and it
   must be pinned *before* labelling, not after.
4. **Does the 0.3 IoU threshold survive contact with reality?** It is the metrics
   default and was never exercised against a real label.
5. **Do we label defect *class*** (single-cell / multi-cell / diode / PID), or just
   "anomaly present"? Class labels are much more work and the detector currently has
   one credible head. Suggest: anomaly-only for R1, class later.
6. **Where does the gold set live?** It is derived from **confidential Ørsted
   imagery** (the site plan is already kept out of the repo). Crops of a customer's
   array are customer data. Committing `.gt.json` polygons may be fine; committing
   crops probably is not. Needs a call before Phase 1 writes anything.
7. **Should the gold set also fix a ΔT operating threshold?** 79% of detections are
   below the 10 K industry convention. A gold set makes precision-vs-ΔT plottable,
   so the honest output may be less "F1 = x" and more "at ΔT ≥ N, precision is
   acceptable and recall costs you M%". That is arguably a *more useful* deliverable
   than a single F1, and it is nearly free once labels exist. It also raises whether
   ΔT thresholding belongs in the model or in `tnv/classify.py` severity.
8. **Does the count problem block `-prod` independently of the gold set?** Failure
   mode 2 means the anomaly count is unreliable on any non-RTK flight regardless of
   detector quality. If a customer deliverable leads with a count, then a good F1
   is **necessary but not sufficient** for `-prod`. Someone should decide whether
   `-prod` promotion is gated on RTK, on a dedup rework, or neither.

## Related

- `docs/scoping/terra-premise-correction-2026-07-15.md` — why the oracle vanished
- `docs/scoping/r1-permian-validation-runbook-2026-07-14.md` — the flight
- `docs/scoping/train-detectors-arc-2026-07-13.md` — the arc this unblocks
- `ml/cards/solar/thermal/hotspot_unet.md` — the promotion path that has been
  waiting on exactly this
