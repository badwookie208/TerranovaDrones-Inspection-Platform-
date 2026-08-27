# Stratum B scored — the hotspot blindness holds at 5x the sample

**Status:** ✅ **FINDING — measured, not estimated.** **Date:** 2026-08-05.
Companion to [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md); the two strata are **never pooled**.

## The gold set

The operator marked the enriched stratum — 198 frames selected because they sit over
the four operator-marked fault regions. **136 came back, carrying 264 polygons:**

| class | polygons | accountable detector |
|---|---|---|
| `deadstring` | **150** | `uniform_anomaly` |
| `reflection` (NON-defect, an FP probe) | 50 | — |
| `hotspot` | 34 | `hotspot_unet` |
| `baddiode` | 30 | `hotspot_unet` |

⛔ **Stratum B measures RECALL ONLY and the harness now refuses to print a precision
number for it.** Its frames were chosen for containing faults, so there is no
verified-clean frame in which a false positive could have been observed; any precision
computed here describes the frame picker. Stratum A remains the only stratum with a
precision denominator.

### The 62 frames that did not come back are NOT clean

The operator's own account: *"some were nothing found and the others I couldn't tell."*
Two different things, and not separable from outside. They are recorded verbatim in the
MANIFEST and **excluded** — a can't-tell frame may hold a real fault, and promoting one
to "verified clean" is exactly the inflation the converter exists to prevent.

⚠️ It also caps what this stratum can say: recall is measured over the faults that were
marked, not over the faults that are there.

## 🔴 The seg-head: the hotspot blindness is confirmed at 5x the sample

Scored through the production path against only the 64 defects `hotspot_unet` is
accountable for:

| | stratum A (systematic) | **stratum B (enriched)** |
|---|---|---|
| accountable recall | 33.3% (4/12) | **7.8% (5/64)** |
| **`hotspot`** | **0 / 5** | **0 / 34** |
| `baddiode` | 4 / 7 | 5 / 30 |
| flags on unmarked area | 16 of 22 | 49 of 62 |

🔴🔴 **0 of 34 marked hotspots.** Stratum A's 0/5 was a five-sample result that could
have been luck; at 34 it is not. **HotspotUNet finds no hotspots** — the class it is
named after — while finding bad diodes at a modest rate. The failure is class-specific,
not a uniformly mediocre model, and this is now the single best-evidenced statement about
the detector.

🟢 **The reflection gate is exonerated a second time.** 1 of 62 flags lands on marked
glint, against 50 reflections labelled specifically to catch that — the same result
stratum A gave at 1 of 22. The false positives are not gate leakage.

## The harness was measuring the wrong thing, and the fix is the reusable part

Three defects, all of which inflated or deflated a number that had already been quoted:

1. **The class vocabulary was hard-coded to R1's trio** (`single_cell`, `multi_cell`,
   `diode`). Block 072 labels `deadstring`, `baddiode`, `hotspot`, `reflection`, so
   **every per-class recall it printed for this block was `null`** — the classes the
   block was flown for went unreported while three absent ones printed `0/0`.
2. **Non-defect probes counted as faults to find.** The 50 `reflection` marks entered the
   recall denominator, so the detector was charged for correctly ignoring glint — and a
   hit on marked glint would have scored as a **success**.
3. **Every detector was charged for every class.** The seg-head was scored against 150
   dead strings it cannot structurally see (HotspotUNet segments hot regions *within* a
   crop; a uniform fault offers it none).

Together those produced a headline of **4.9% recall** for stratum B. The accountable
number is **7.8%**, and the difference is measurement, not tuning.

✅ **Fixed at the harness level, not per report:** the eval now reads `class_vocabulary`,
`non_defect_classes` and `accountable_detector` from the gold set's own MANIFEST, so a
new vocabulary needs no code change. Precision is reported **two ways** — strict (a flag
outside the accountable classes is an FP, the convention stratum A's headline used) and
`any_real_defect` (a flag on any real fault counts, whoever owns the class). The gap
between them is mis-attribution rather than error, and naming it is cheaper than
arguing about it.

✅ **Stratum A re-scored through the new path reproduces its committed headline exactly
— 33.3% recall, 18.2% strict precision.** That number was previously an ad-hoc
calculation; it is now derived from committed code.

## What is NOT measured here

* **Precision.** By construction — see above.
* **Region 3.** The 39x7 m dead-string outage got zero frames: no frame CENTRE passes
  within ~13 m of it, so it is imaged only off-centre. Stated, not widened away.
* **The 62 un-returned frames**, per the operator note above.
* ⚠️ **The 150 dead strings — 57% of everything marked here.** They belong to
  `uniform_anomaly`, and the harness has no scorer for it, so the largest labelled
  uniform-fault set the platform has is currently unmeasurable. **This is the top gap**,
  and stratum B is the stratum that can close it (#537: 14 anomalies over 2,017 frames
  vs 41 sampled gives stratum A ~0.3 expected hits).
* One site, one operator, one labeller. This does not license `-prod`.

## Related

- [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md) — the systematic stratum, and the precision number
- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the acceptance criteria
- `ml/eval/.../stratum_b/eval_report.json` — the committed seg-head numbers
