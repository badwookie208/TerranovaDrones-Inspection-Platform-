# Scoping — a hand-labelled gold set for the in-house solar hotspot detector

**Status:** **SCOPED, not built.** Decisions below are *proposals with
recommendations*, not settled calls — the open questions at the end are real.
**Date:** 2026-07-15. **Domain:** `ml/eval/solar/thermal/`, `ml/inference/solar/`,
R1 Permian validation.

## Why this exists now

`tnv detect` ran on real customer data for the first time on 2026-07-15 and
produced 260 raw detections over 20 real Permian frames. **We have no way to know
whether any of them are real.**

That was always going to be true, but it used to be somebody else's problem: the
train-detectors arc planned to score the in-house detector against **DJI Terra as
a reference oracle**. That oracle does not exist and never did
(`terra-premise-correction-2026-07-15.md`). `tnv/shadow.py` + `tnv shadow` (#378,
#380) are built around it.

So the gold set is no longer the "proper but expensive" option. **It is the only
option.** It is the thing that turns `hotspot_unet-0.2.0-candidate` into something
that could ever be `-prod`, and the only thing standing between us and shipping
detections nobody has checked.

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

**~39 frames is roughly the right number:**

- The 20-frame smoke run gave 260 raw detections ≈ 13/frame, but at ~5× overlap
  that is **~2.6 unique anomalies per independent frame**.
- 39 independent frames ≈ **~100 ground-truth anomalies**.
- **Precision** at ±10% (95% CI, p≈0.7) needs n ≈ 81 labelled detections. 39 frames
  yields ~500 raw detections — ample.
- **Recall** ±~9% at ~100 GT anomalies. Enough for a first honest figure; not
  enough to split by defect class.

**Effort: ~39 frames × 3–5 min ≈ 2–3.5 hours** of labelling. That is the real cost
and it is one afternoon, which is why this is worth doing rather than deferring
again.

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
off-the-shelf annotator (CVAT / Label Studio) plus a small importer to `.gt.json`
is far cheaper than adding imagery **and** a missed-detection vocabulary to the
Streamlit app. Note strategic priority #2 (fresh-hire operator UX) **does not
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

## Related

- `docs/scoping/terra-premise-correction-2026-07-15.md` — why the oracle vanished
- `docs/scoping/r1-permian-validation-runbook-2026-07-14.md` — the flight
- `docs/scoping/train-detectors-arc-2026-07-13.md` — the arc this unblocks
- `ml/cards/solar/thermal/hotspot_unet.md` — the promotion path that has been
  waiting on exactly this
