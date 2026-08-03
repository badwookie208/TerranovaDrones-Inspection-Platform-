# Replace the binary RTK gate with a count-stability gate

**Status:** **SCOPED, not decided.** No code. **Date:** 2026-08-03.
**Domain:** `tnv/detect.py::_build_unpublishable_reasons`, `tnv/cluster.py`.

**Prompted by an owner observation:** a pilot performing a post-commissioning
inspection on an older Mavic **without RTK**. Non-RTK thermal PV inspection is routine
industry practice, which makes a binary RTK block worth re-examining rather than
defending.

## What the gate actually claims

```
"No RTK fix (rtk_absent_acknowledged): this run's anomaly coordinates are ~1-3 m
 GPS-grade, not RTK. The anomaly count is tolerance-dependent (dedup merge distance
 materially changes the count) and must not be delivered to a customer as a precise
 figure."
```

So the stated harm is **not** "RTK is required by a standard" — IEC TS 62446-3 does not
require it. The harm is **an unstable headline count**. The mechanism is real: modules
are 1.13 m wide (`MODULE_WIDTH_M`), non-RTK GPS error is 1–3 m, so position error
exceeds module pitch and dedup cannot reliably distinguish "one defect seen in five
overlapping frames" from "five defects".

## 🔴 But the measurement says the instability is DENSITY-driven, not RTK-driven

Count vs dedup tolerance, measured 2026-08-03 on real on-disk runs. **All four are the
same non-RTK aircraft at the same site**, so RTK is held constant:

| run | detections | 0.5 m | 1 m | 2 m | 3 m | swing |
|---|---|---|---|---|---|---|
| block-072 | 197 | 190 | 164 | 147 | 135 | **1.4×** |
| r1-full | 292 | 290 | 279 | 250 | 185 | **1.6×** |
| block-085-seg3 | 169 | 165 | 135 | 91 | 74 | **2.2×** |
| block-085-seg2 | **6,591** | 5,781 | 3,194 | 1,146 | 278 | **20.8×** |

The ~15× figure the gate cites was measured on Permian R1 **when the detector emitted
52,126 detections** — densely packed false positives, where everything is within
tolerance of everything else. After the FP gates shipped, sparse runs swing 1.4–2.2×.

⇒ **The gate is blocking on a symptom that largely went away.** And it blocks by the
wrong variable: an *RTK* flight with a bad detector would produce a 20× swing and sail
straight through, because the check never looks at stability at all.

## Two things that already exist and de-risk this

1. **Location accuracy is already a first-class, reported tier.**
   `tnv/customer_pdf/schema.py` defines `RTK_CM`, **`STANDARD_GPS_M`**, `FLIGHT_LOG_M`,
   `DB_APPROX`, `MANUAL`, `UNRESOLVED`. A non-RTK finding is already labelled
   meter-grade — the deliverable makes no silent precision claim.
2. **Locatability does not rest on coordinates.** `Finding` carries `component_id`,
   `component_type`, `source_image`, `source_frame` and `pixel_position`. A repair crew
   navigates by asset identity and a marked frame, not by walking to a lat/lon. The
   1.13 m-module-vs-3 m-error objection is largely answered by the deliverable's own
   design.

## Proposed gate

Replace the binary RTK check with a measurement of the actual harm:

1. Cluster at several tolerances across the plausible GPS-error band.
2. Compute the swing (`max/min` cluster count).
3. **Swing within threshold** → publishable, with the tolerance used, the swing, and the
   location-accuracy tier stated on the deliverable.
4. **Swing over threshold** → unpublishable, naming the swing.

This passes a clean non-RTK flight on merit, and — importantly — **starts catching RTK
flights with unstable counts**, which the current gate cannot.

## ⚠️ The trap this must not fall into

**A stable count is not a good count.** A detector that finds three things has a
perfectly stable count. Swing-only gating would *reward under-detection* and would have
passed the very runs the platform spent July learning to distrust.

⇒ This gate must be **additive, never a replacement for detector-quality gates**. The
model-stage gate (`-prod` on every component) stays exactly as it is; this only replaces
the RTK reason. Pair it with the coverage denominator already in `detect_summary` so
"stable" cannot be achieved by finding nothing.

## Open questions

1. 🔴 **The threshold is a judgment call and must be stated as one.** No standard gives a
   figure. Recommend deriving it from measurement across the existing runs rather than
   picking a round number, and recording the derivation in the model card.
2. 🔴 **Re-measure faithfully first.** The table above pooled all classes; the real
   `cluster_anomalies` groups by `class_slug` and unions **within** class, which merges
   less. Real swings are therefore likely *smaller* than shown — the argument gets
   stronger, but the numbers must be re-derived with the actual function before any
   threshold is set. **Do not set a threshold from the table above.**
3. **Is swing the right statistic?** `max/min` is sensitive to the endpoints of the
   sweep. A slope, or the count at the RTK-derived tolerance ± its uncertainty, may be
   more honest. Worth one experiment.
4. **Compliance sign-off.** Relaxing a customer-facing gate is an owner + compliance
   decision, not an engineering one. The audit event already records
   `spatial_tolerance_m` + dedup ratio, so the evidence trail exists.
5. **Does the count even need to be the headline?** An alternative is to report findings
   without a precise total, or with an explicit range. That sidesteps the whole problem
   and may be the more honest deliverable regardless of gating.

## What this does NOT change

* **Model stages.** Every component must still reach `-prod`; `module_segmenter` remains
  the binding constraint (`segmenter-held-out-site-2026-08-03.md`).
* **The other unpublishable reasons** — blocking quality flags, zero extractions, non-prod
  extractor — are untouched.
* This does not make any current Permian run deliverable on its own. It removes **one**
  of two structural blockers; the segmenter is the other.

## Related

- `tnv/cluster.py` — `DEFAULT_SPATIAL_TOLERANCE_M`, `NO_RTK_SPATIAL_TOLERANCE_M`,
  `derive_spatial_tolerance_m`
- `frame-to-frame-matching-arc-2026-07-29.md` — matching alone was measured NOT to fix
  the count; this is a different lever on the same problem
- `segmenter-held-out-site-2026-08-03.md` — the other structural blocker
