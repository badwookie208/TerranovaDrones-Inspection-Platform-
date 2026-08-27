# `uniform_anomaly` finds the dead strings — and can now be scored properly

**Status:** ✅ **FINDING + enabling change.** **Date:** 2026-08-04.
Companion to [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md), which measured the *hotspot* head.

## The finding: the dead-string detector works

Stratum A marks **10 frames with a dead string**. Checking those against the 14
uniform anomalies the 2026-08-03 re-detect emitted, comparing frame GPS to anomaly
footprint — **both natively lat/lon, so nothing is projected**:

| | |
|---|---|
| deadstring-marked frames inside a uniform footprint | **9 / 10** |
| unmarked frames also inside a footprint | 14 / 31 |

**90% of the dead strings the operator marked were covered.** Set against the hotspot
head's 0/5 on hotspots, the platform's picture is now specific rather than general:

> **It finds dead strings well and hotspots not at all.**

⛔ **The 14/31 figure is NOT a precision number and must not be quoted as one.** A
uniform anomaly is a *spatial extent* — a dead string spans ~34 m, so many frames
overfly it while the operator marked only those where it read clearly. Frame-level
coverage overcounts an extended fault by construction. The detector emits **14
anomalies**, not 23 frame-claims.

## Why a real precision number was impossible — and the fix

`ModuleObservation` carried `lat, lon, median_temp_c, frame_order, frame_id` and **no
pixel geometry**, so `to_detections` emitted `pixel_polygon=None` on every uniform
record. The gold set is pixel-space. **The 24 dead-string polygons — more than half of
stratum A's ground truth, for a component that began gating publishability on
2026-08-03 — were simply unmeasurable.**

⛔ **The tempting shortcut was to project the gold set into lat/lon. That is the exact
mistake that produced a spurious 1.66 m offset on 2026-08-02** — the projection was
ours, not the pipeline's. Measure in the coordinate system the marks already live in.

**This change carries pixel geometry through instead:**

* `ModuleObservation` gains optional `pixel_box` + `frame_hw`, populated in
  `detect.py` where the crop box is already in scope.
* `to_detections` emits `pixel_polygon` as the extent of that anomaly's modules **in
  the primary frame only** — the same frame `frame_id` names, so record and geometry
  agree. An anomaly spans many frames; blending them would produce a box describing
  none of them.
* Absent boxes leave `pixel_polygon` unset rather than fabricating one — the ortho
  path has no pixel geometry to give.
* The WGS84 `geometry` is untouched; the punchlist and YoY paths consume it.

## What this unlocks, and what it still needs

The harness can now match uniform detections against pixel ground truth. **But a
scored number still needs a re-detect**, because the on-disk detections predate this
change and carry `pixel_polygon=None`.

⚠️ **And stratum A is the wrong stratum for this detector.** 14 anomalies across 2,017
frames against 41 sampled frames gives ~0.3 expected frame-level hits — which is why
**0 of 14** uniform detections name a stratum-A frame. **Stratum B (198 frames selected
inside fault regions) is the stratum that can measure uniform**, and it is unlabelled.

⇒ Sequence: re-detect → label stratum B → score uniform against it.

## Related

- [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md) — the hotspot head's 0/5, and `-prod` being
  model-blocked
- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the two-stratum design, and why B measures recall
