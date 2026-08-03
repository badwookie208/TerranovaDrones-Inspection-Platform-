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

## ⛔ EXCLUDE BLOCK 085 FROM THE THRESHOLD DERIVATION (recorded 2026-08-03)

**The operator recalls block 085 being flown under CLOUD.** That contradicts the
`>1000 W/m²` in its `site.toml`, which was **pilot-reported, not pyranometer-measured**,
in a config that also carries `ambient_c_takeoff` / `rh_percent` / `pressure_hpa` all at
`0.0` — `acquisition_check` returns 4 findings, 2 errors on it.

**Not confirmable from data on disk**, and the memo should not pretend otherwise:
ΔT is truncated at the `SINGLE_CELL_DELTA_T_MIN_C = 10.0` gate, so the sub-10 K
population where low irradiance would show is invisible; the saved thumbnails are
per-crop normalised, so a flat scene is stretched back to full range; and the source
frames are no longer on the SD card. **Circumstantial only:** same detector and
aircraft, yet 085 yielded 3,366–6,591 detections against block 072's 197–434 (10–30×),
with a compressed ΔT upper tail (p90 15.5 vs 21.6; max 27.5 vs 31.8) and visibly
diffuse crops where 072's show crisp panel edges.

🔑 **Why this matters more than it looks: block 085 supplies BOTH worst numbers — the
57% and 101% band widths.** Those two runs would dominate any threshold derived from the
full set. Calibrating on a poor-conditions flight would repeat precisely the mistake the
RTK gate made when it was calibrated on a 52,000-detection run — **the second time on
this platform that bad input would have quietly set a threshold.**

**Valid-conditions runs only** (measured through the real `classify()` →
`cluster_anomalies()` path, band = the 1–3 m consumer-GPS uncertainty):

| run | count @2 m | band width |
|---|---|---|
| block-072-seg2 | 342 | **14%** |
| block-072 | 155 | **17%** |
| block-072-seg3 | 291 | **21%** |
| r1-full | 266 | **25%** |

Excluding 085, the valid set clusters in a coherent **14–25%** — a far better basis for
a threshold than a range polluted by 57% and 101%. ⚠️ Four runs from one site is still a
thin basis; state the sample size wherever the threshold is recorded.

*(Blocks 086 and 087 share the 2026-07-29 date but are unflown scaffolds with no
analysis output, so nothing else is contaminated.)*

## Open questions

1. 🔴 **The threshold is a judgment call and must be stated as one.** No standard gives a
   figure. Derive it from measurement across the existing runs rather than picking a
   round number, and record the derivation in the model card.
   ⛔ **But not from ALL runs — exclude block 085, per the section above.**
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
