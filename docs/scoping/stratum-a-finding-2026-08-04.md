# Stratum A scored — `-prod` is MODEL-blocked, and the failure is class-specific

**Status:** ✅ **FINDING — measured, not estimated.** The blind-labelled systematic
stratum has been scored through the production path. **Date:** 2026-08-04.

This is the question the `train-detectors` arc has been waiting on since July.

## The gold set

41 frames, every 50th of flight `DJI_202607311333_003_072b`, chosen by position alone
and labelled **blind** — no adjudication cards, overlays or `raw_anomalies.json`
consulted first, and `peeked.txt` is empty.

**All 41 came back**, which is what makes precision measurable at all:

| | count |
|---|---|
| frames with marks | 23 |
| **verified-clean frames (the precision denominator)** | **18** |
| polygons: `deadstring` | 24 |
| polygons: `reflection` (NON-defect, an FP probe) | 9 |
| polygons: `baddiode` | 7 |
| polygons: `hotspot` | 5 |

## The verdict

Scored against **only the 12 defects the seg-head is accountable for** — dead strings
belong to `uniform_anomaly`, and a hit on a reflection is a false positive, not a
success:

| threshold | precision | recall |
|---|---|---|
| **0.00 — the production path** | **18.2%** | **33.3%** (4/12) |
| 0.30 | 0.0% | 0.0% |
| 0.50 | — | 0.0% |

Threshold 0.00 *is* production: the score is the surviving verdict's confidence after
the ΔT floor, reflection and ground gates, and HotspotUNet's confidence is uninformative
(max ~0.5), so anything higher collapses to nothing.

⇒ **Block 072 has separable ≥10 K defects — the operator marked them and 7 cleared the
IEC floor in the 2026-08-02 measurement. The detector does not find them.**

**`-prod` is MODEL-blocked, not DATA-blocked.** That retires the July explanation, and it
is a *better* problem: a model is improvable without a customer flight.

## 🔑 The failure is class-specific, and the name is misleading

Every one of the 22 production detections, intersected against the full labelled set:

| landed on | count |
|---|---|
| **nothing the operator marked** | **16** |
| `baddiode` | 4 |
| `deadstring` | 1 |
| `reflection` (glint) | 1 |

**HotspotUNet finds no hotspots.** 0 of 5 marked hotspots; 4 of 7 marked bad diodes.

The model is not uniformly mediocre — it is **competent on the large structured
signature and blind to the small localised one it is named after.** That independently
corroborates the 2026-08-02 adjudication finding (bad diodes were the best class at
6/11), now on blind ground truth with a real clean-frame denominator.

⇒ **This reframes the unexplained ~59% precision ceiling as a per-class problem**, which
is a far more tractable target than "the detector is bad".

## The reflection gate is exonerated

Only **1 of 22** detections lands on marked glint, against 9 reflections labelled
specifically to catch this. The RGB reflection gate is doing its job — that hypothesis is
dead, and the FP problem lies elsewhere.

**73% of flags (16/22) land on unmarked area** — panel texture, not gate leakage.

## What is NOT measured here

* ⚠️ **The 24 dead strings are unscored.** The harness has no `uniform_anomaly` scorer,
  so the class that only began emitting on 2026-08-03 — and which is **more than half
  the marked polygons** — has no measurement. **This is now the largest gap in the
  evaluation**, and it matters because `uniform_anomaly` is a third gating component.
* **"Nothing" means UNMARKED, not definitively clean.** 45 polygons across 41 frames is
  thorough labelling, but a few of the 16 could be real faults the operator missed.
* One site, one operator, one labeller. This cannot license `-prod`; it retires the
  data-blocked explanation and localises the model problem.

## What follows

*(All three resolved 2026-08-05 — outcomes recorded inline.)*

1. ✅ **Build a `uniform_anomaly` scorer for the harness** — DONE (#539). It scores
   **79.2% (19/24)** here and **92.0% (138/150)** on stratum B, with **0 flags on the
   18 verified-clean frames**. The half of the ground truth that was unmeasurable is now
   the platform's strongest result.
2. ⛔ **"Attack the hotspot class specifically. 0/5 is not a tuning problem."** —
   **the first half was right, the second half wrong, and 0/5 was too small to tell
   which.** At 39 marks (this stratum plus B): the head **fires on 34 of them**; the IEC
   10 K floor declines every one, because they measure **2.2–8.4 K**; re-centring the
   crop on the mark moves ΔT by **−0.1 K**; and the 5 with no detection at all sit at or
   under the 2 K noise floor. **Not a tuning problem and not a model problem either —
   the class is floor-limited end to end.** What shipped instead is a sub-floor MONITOR
   tier (#540), so the platform stops being silent on warm cells the standard will not
   report. See [`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md).
3. ✅ **"Do not re-flight for this."** — still correct **for the platform**, now wrong
   **for one class**: the hotspot class's only remaining lever IS data, a block carrying
   genuinely ≥10 K single-cell hotspots. Dead strings need no such flight.

## Related

- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the acceptance criteria this answers
- [`train-detectors-arc-2026-07-13.md`](train-detectors-arc-2026-07-13.md) — the arc this unblocks
- `ml/eval/.../stratum_a/eval_report.json` — the committed numbers
