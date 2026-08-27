# The uniform pass has a number — 92% recall, and 0 false positives on clean ground

**Status:** ✅ **FINDING — measured, not estimated.** **Date:** 2026-08-05.
Closes the gap [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md) named as *"the largest gap in the
evaluation"* and [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md) re-named as *"the top gap"*.

## Why it needed its own harness

`uniform_anomaly` cannot be expressed as a `ModuleScorer`. That interface hands a scorer
one module crop and asks for a score — the exact per-module framing this detector exists
to escape:

* **Its signal is temporal.** A module's excess is measured against a rolling baseline of
  neighbouring frames in capture order (±20). No single crop, and no single frame, can
  supply that.
* **Its decision is made on the run.** Modules are flagged, then linked within 3 m and
  reported only when a cluster covers ≥8 DISTINCT modules. A lone warm module is
  deliberately not reportable.

So the harness runs the **whole flight** — all 2,017 frames of `003_072b`, 101,119 module
observations — and scores only the labelled ones. Anything less hands the detector a
population it never sees in production: a sparse subset breaks both the rolling baseline
and the clustering, and would report a recall that is an artefact of the sampling.

**No projection anywhere.** Since #537 each `ModuleObservation` carries its `pixel_box`,
so a labelled frame's predictions are the boxes of *that frame's* modules that landed
inside a kept cluster, matched with the same `pixel_containment_prf` the seg-head gets.
Clustering happens in WGS84 because that is where the detector works, but only cluster
MEMBERSHIP crosses back — never a position. The two detectors' recall numbers are
therefore directly comparable.

## The result

| `excess_k` | recall, stratum B | recall, stratum A | **flag rate on CLEAN frames** |
|---|---|---|---|
| 3.0 | 96.0% (144/150) | 83.3% (20/24) | **0.00% (0/750)** |
| **4.0 — shipped** | **92.0% (138/150)** | **79.2% (19/24)** | **0.00% (0/750)** |
| 5.0 | 82.7% (124/150) | 79.2% (19/24) | **0.00% (0/750)** |

🔴 **The recall alone would have been misleading, and nearly was.** The uniform pass
flags **21% of every module it examines** on stratum B's frames (1,880 of 7,110). A
detector flagging a fifth of the array will match most marked polygons whatever it is
doing, so 92% against that base rate is ~4x enrichment, not near-perfection.

🟢🟢 **The clean frames settle it: 0 of 750 examined modules, at every threshold.** The
21% is not sprayed across the array — it is **concentrated entirely on frames the
operator marked**, and lands nowhere on the 18 frames carrying no marks. Those frames are
not bare ground either: 750 modules, ~42 per frame. **The ≥8-distinct-module cluster gate
is doing exactly what it was designed to do**, and the "precision comes from the RUN, not
the module" claim in `uniform_anomaly`'s own docstring now has evidence behind it from a
source that could have refuted it.

⚠️ **Two limits on that zero, and they matter:**

1. **n = 750 modules over 18 frames.** By the rule of three, zero observed failures puts
   the 95% upper bound near **0.4%**, not at zero. "Below what 750 modules can resolve"
   — not "never fires falsely".
2. **`precision_strict` (6.8%) is NOT a false-positive rate and must not be quoted as
   one.** A dead string's real extent runs past the part the operator outlined as
   readable, so most of the 258 "flags on unmarked area" on marked frames are very likely
   the same fault continuing beyond the ink. The clean-frame rate is the honest FP
   measurement; that is why it is reported separately.

## The platform's picture, both detectors, both strata

| | `hotspot_unet` | `uniform_anomaly` |
|---|---|---|
| recall, stratum A (systematic) | 33.3% (4/12) | **79.2% (19/24)** |
| recall, stratum B (enriched) | 7.8% (5/64) | **92.0% (138/150)** |
| marked hotspots found | **0 of 39** | — |
| flags on 18 verified-clean frames | 6 | **0** |

⇒ **The platform finds dead strings well and does not find hotspots at all.** That is a
far more specific statement than "the detector is mediocre", and it points the next work
at one class rather than at a model.

## Cross-checks run

* **Stratum A and B agree** on the direction and roughly on magnitude (79% vs 92%),
  from disjoint frame sets, one systematic and one enriched.
* **The sweep is stable**: 3/4/5 K move recall 96 → 92 → 83% on B while the clean-frame
  rate stays at zero. The answer does not depend on the threshold being right.
* ⛔ **The threshold was NOT tuned on the gold set.** 4.0 K is the shipped
  `DEFAULT_EXCESS_K`, chosen before these labels existed; the sweep is reported to show
  sensitivity, and a value picked because it maximised recall here would stop being a
  measurement.

## What this does NOT license

* **Not `-prod`.** One site, one operator, one labeller; `-shadow` needs a held-out site.
* **Region 3** (a 39x7 m outage) is in neither stratum — no frame centre passes within
  ~13 m of it.
* **"Unmarked" is not "absent".** The clean frames are frames the operator marked
  nothing on, which is the same negative the seg-head's precision uses and carries the
  same caveat.
* The 62 stratum-B frames that never came back are excluded, not clean — see
  [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md).

## Related

- [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md) — the labels, and the seg-head's side of this
- [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md) — the systematic stratum
- `ml/eval/.../stratum_{a,b}/uniform_eval_report.json` — the committed numbers
- `ml/inference/solar/thermal/uniform_anomaly.py` — the detector, and its design rationale
