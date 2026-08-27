# Replace the binary RTK gate with a count-stability gate

**Status:** **SCOPED. Measurement SHIPPED. D-CS2 is DECIDED and shipped —
option (b), exclude the monitor tier (#639, `REPORTABLE_POPULATION =
"reportable_non_monitor"`). The threshold is still BLOCKED, now on a KNOWN-GOOD
RUN — i.e. on the detector reaching `-prod` — not on a decision and not on
another flight. Block 087 was flown and did NOT unblock it.**

⚠️ **Corrected 2026-08-22.** This status line, and the D-CS2 bullet near the end,
claimed the decision was still owed. It was not: **#639 shipped the code and this
prose in the SAME COMMIT**, with `count_stability.py` reading "(D-CS2, decided
2026-08-12)" while this file said a decision was outstanding. They contradicted
each other for ten days. The CODE is authoritative — `reportable_anomalies` has
excluded the monitor tier since #639. Anyone reading only this memo would
re-ask a settled question; on 2026-08-22 I did exactly that.
**Date:** 2026-08-03, materially updated 2026-08-10 and **2026-08-12** — read the
LAST block first; the 2026-08-10 "one flight unblocks BOTH" claim is half-refuted.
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

| run | count @2 m | band width | detector state |
|---|---|---|---|
| ~~block-072-seg2~~ | ~~342~~ | ~~14%~~ | ⛔ **SUPERSEDED — see below** |
| block-072 | 155 | 17% | ⚠️ stale |
| block-072-seg3 | 291 | 21% | ⚠️ stale |
| r1-full | 266 | 25% | ⚠️ stale |

⛔ **THIS TABLE IS NOT A THRESHOLD BASIS. Every row was measured on detections that
predate the current detector.** See the section immediately below.

## ⛔ RE-MEASURE ON CURRENT DETECTIONS — the numbers above are stale (2026-08-03, later)

Block-072-seg2 (flight `003_072b`, the gold-set flight) was re-detected on current code
with the corrected `[acquisition]` config. Same flight, same frames, same aircraft:

| | before | after |
|---|---|---|
| hotspot detections | 434 | **1,379** |
| uniform detections | 0 (pass never ran) | **14** |
| segmenter | 0.1.0 | **0.2.0** |
| **band width** | **±14%** | **±44%** |

**The band tripled on the same flight.** So the 14–25% range above describes a detector
that no longer exists. All four rows were measured on pre-re-detect output; only seg2 has
been refreshed, and the other three would likely move the same way.

⇒ **Re-detect every candidate run before deriving any threshold.** Mixing current and
stale output would produce a threshold calibrated against a detector state that is
already gone — the third time on this arc that stale input nearly set a number (after the
RTK gate's 52k-detection calibration and the block-085 conditions).

### 🔑 And the run got BETTER while getting LESS stable

This is the sharpest evidence yet for the trap recorded above, arriving from the opposite
direction. The re-detected run is unambiguously *better*: the promoted segmenter examines
~2.5× more modules per frame, and the uniform pass found a **70-module cluster** — a dead
string the per-frame head cannot see by construction. The ΔT distribution barely moved
(p50 12.5 → 12.9) and the marginal 10–12 K share actually **fell** from 40% to 35%, so
the extra detections are not noise squeaking over the floor.

**A more capable detector produced a less stable count.** Stability and quality are not
merely "different"; here they moved in *opposite* directions. Any gate on this statistic
would have scored the improved run as worse.

⇒ Reinforces, from both sides, that this must be **additive and never a quality proxy**:
a stable count is not a good count, and an unstable count is not a bad detector.

### Also: a third component now blocks publishability

`uniform_anomaly-0.1.0-candidate` appears in detections for the first time, so the
gate now sees **hotspot + segment + uniform**. Earlier analysis in this arc said two.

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
  the binding constraint ([`segmenter-held-out-site-2026-08-03.md`](segmenter-held-out-site-2026-08-03.md)).
* **The other unpublishable reasons** — blocking quality flags, zero extractions, non-prod
  extractor — are untouched.
* This does not make any current Permian run deliverable on its own. It removes **one**
  of two structural blockers; the segmenter is the other.

## Related

- `tnv/cluster.py` — `DEFAULT_SPATIAL_TOLERANCE_M`, `NO_RTK_SPATIAL_TOLERANCE_M`,
  `derive_spatial_tolerance_m`
- [`frame-to-frame-matching-arc-2026-07-29.md`](frame-to-frame-matching-arc-2026-07-29.md) — matching alone was measured NOT to fix
  the count; this is a different lever on the same problem
- [`segmenter-held-out-site-2026-08-03.md`](segmenter-held-out-site-2026-08-03.md) — the other structural blocker


---

# UPDATE 2026-08-10 — this is now the only route to a customer deliverable

## What changed: the owner has no RTK hardware

On 2026-08-03 this memo asked whether a binary RTK block was worth defending.
On 2026-08-10 the owner stated plainly: **there is no RTK.** That converts the
question from a design preference into the whole revenue path.

⛔ **Consequence, verified in `tnv/detect.py::_build_unpublishable_reasons`:**
every flight, on any block, with any detector, produces `deliverable_unpublishable/`
for as long as the RTK reason stands. Promoting the extractor to `-prod` does
NOT clear it — the RTK check is a separate condition on a separate variable.

⚠️ And it contradicts the platform's own product design in two places:
* `docs/scoping/rtk-tier-2026-08-03.md` opens with the owner's framing, **"RTK as
  a paid upsell rather than a hard requirement"** — an upsell needs the standard
  tier to have a product, and today it has none;
* `tnv/customer_pdf/schema.py` makes `STANDARD_GPS_M` ("meter-grade — consumer
  GPS / source-image EXIF GPS") a **first-class customer-facing accuracy tier**,
  reported per finding. The deliverable was designed to carry exactly the
  accuracy this aircraft produces.

## ⭐ The measurement this gate needs NOW EXISTS

When this memo was written, the swing had to be measured by hand. Since then
`tnv/count_stability.py::assess_count_stability` ships and `tnv/analyze.py`
records `count_stability` into `summary.json` on every run — the count at the
working tolerance and at both ends of the run's position-uncertainty band.

🔑 It is **REPORTED, NOT GATED, and that was deliberate**: the change that first
measures a thing should not also gate on it. Returns `None` on an empty run
rather than a fabricated "0% variation", which would read as *stable*.

⇒ **The gate is one decision away from buildable.** Design: scoped here.
Measurement: shipped. Missing: a threshold.

## 🔴 The threshold needs a KNOWN-GOOD run, and that is the same blocker as `-prod`

A threshold cannot be cut from the runs on disk. Block 085 is excluded for the
reasons already recorded above (conditions suspect, pilot-reported irradiance).
Block 072's segments sit in the over-flagging regime, so there is no healthy
baseline to draw a line against — calibrating on what exists would repeat the
mistake the RTK dedup tolerance made when it was derived from a
52,000-detection run.

⭐⭐ **THE SEQUENCING INSIGHT, AND IT IS THE POINT OF THIS UPDATE: one flight
unblocks BOTH.** A clean flight on 086/087 — 75 ft, measured pyranometer,
contact-probe reading, per the capture checklist in
[[project-train-detectors-arc]] — simultaneously:
  * satisfies the extractor's `-prod` criterion ("a flight beyond the two it was
    derived from"), and
  * supplies the first known-good `count_stability` sample to cut a threshold
    from.

So the no-RTK problem and the `-prod` problem are **not two waits**. They are one
flight, followed by two decisions.

## What must STAY blocked regardless

* **Detector-quality gates.** The trap named above stands: a stable count is not
  a good count, and swing-only gating rewards under-detection. This replaces the
  RTK *reason* only; the `-prod` model-stage gate is untouched.
* **A precise headline count.** Even a passing run should state the tolerance
  used, the swing, and the location-accuracy tier — the deliverable already has
  bracket machinery (`annual_loss_usd_max`, `has_loss_range`) for exactly this.
* **Silence about accuracy.** `STANDARD_GPS_M` must appear on the finding, not
  be omitted because it is less impressive than `RTK_CM`.

## The decision owed (D-CS1)

> Does a run with a MEASURED, in-threshold count swing and an explicitly stated
> meter-grade accuracy tier constitute a deliverable report?

That is a liability and positioning judgement, not a technical one — which is
why it sits here and not in code. It is also inseparable from the pricing
conversation, since the answer defines what the standard tier IS.

⚠️ Note what is NOT being asked: nobody is proposing to deliver a precise count
at 1-3 m accuracy. The gate is right about that harm. The question is whether a
count delivered AS A RANGE, with its accuracy stated, is a product.


---

# UPDATE 2026-08-12 — the flight happened, and it did NOT unblock the threshold

## The measurement

Block 087 flew 2026-08-11 under passing IEC conditions (wind 3.58 m/s, irradiance
981.6 W/m², ambient 35.28 °C). `tnv.analyze.run` was run on all three sorties on
2026-08-12, so `count_stability` now exists on disk for a known-conditions flight
for the first time. Measured through the real `classify()` → `cluster_anomalies()`
path, band = the documented 1–3 m consumer-GPS uncertainty:

| sortie | detections | 1 m | 2 m | 3 m | band_fraction |
|---|---|---|---|---|---|
| block-087 seg1 | 5,837 | 2,944 | 1,682 | 829 | **1.121** |
| block-087 seg2 | 8,118 | 4,235 | 2,501 | 1,227 | **1.101** |
| block-087 seg3 | 946 | 579 | 379 | 270 | **0.728** |

⛔ **Block 072's segments measured 110–130%. Block 087 measures 110–112%.** The
new flight sits in the *same* regime as the runs this memo excluded for being in
it. **There is still no healthy baseline to cut a threshold against**, and the
2026-08-10 sequencing claim above — "one flight unblocks BOTH" — held for the
extractor half (the contact reading happened; see
[`absolute-temperature-stability-2026-08-11.md`](absolute-temperature-stability-2026-08-11.md)) but **is refuted for this half.**

## 🔴 WHY: the statistic is measuring a population the deliverable does not count

`tnv/analyze.py:219` calls `_apply_clustering(site_dir, cfg, classified)` where
`classified = delivered + withheld` (line 197) — every anomaly in the run, of
every class. But the customer-facing "anomalies found" count is defined in
`tnv/production_loss.py:187-188` as `severity != "Reject"` **and**
`class_slug != MONITOR_CLASS_SLUG`, and the publishability split at
`analyze.py:175-184` further restricts what reaches a customer to findings from
a `-prod` component.

Those are three different populations, and on block 087 they are enormously
different:

| sortie | ALL (what the stat ships today) | REPORTABLE (non-monitor) | DELIVERED (`-prod` only) |
|---|---|---|---|
| seg1 | 5,837 → **1.121** | 1,551 → **0.644** | 3 → 0.000 |
| seg2 | 8,118 → **1.101** | 2,064 → **0.581** | 3 → 0.000 |
| seg3 | 946 → **0.728** | 236 → **0.417** | 0 → None |

🔑 **74% of block 087's detections are the MONITOR tier.** The `warm_cell_monitor`
count matches `by_pattern_hint.sub_floor_single_cell` in `detect_summary.json`
exactly on all three sorties (4,286 / 6,054 / 710) — confirmed by the numbers
agreeing, not assumed from the mapping at `classify.py:84`. `production_loss.py`'s
own comment records the same shape on block 072: **289 of 370 records, 78%.**

⇒ The threshold would be cut against a number **the deliverable never prints.**
Excluding the monitor tier nearly halves the band (58–64% vs 110–112%), which
does not by itself produce a passable run — but it makes the statistic describe
the quantity the gate's own wording is about ("the anomaly count ... must not be
delivered to a customer as a precise figure").

## ⚠️ And the DELIVERED column is the trap, in its purest form

Today `hotspot_unet` is `-candidate`, so 5,834 of seg1's 5,837 detections are
withheld and the deliverable count is **3 findings, band_fraction 0.000** —
perfectly stable, and completely meaningless. A gate reading that column would
pass the run on the strength of having found almost nothing. This is exactly the
failure the memo's original trap section names, now observed rather than
predicted.

🟠 Related, same shape, weaker evidence: **seg3 has both the worst coverage and
the best-looking stability.** Its `coverage.measured_over_expected` is 0.376
against seg1's 0.646 and seg2's 0.749, and it carries an explicit
`coverage_warning` (panel fill 0.38× expected) plus 46.5% scene-flagged frames.
It also posts the lowest band fraction on both populations. ⚠️ n=3 and the
ordering is **not** clean — on the REPORTABLE population seg2 (0.581) beats seg1
(0.644) despite higher coverage — so this is suggestive, not a demonstrated
correlation. Do not build on it; do not exclude seg3 on it either without
re-measuring.

## What this changes

* ⛔ **Do not derive a threshold from block 087.** On the population the statistic
  currently uses, it is in the same regime the memo already ruled unusable.
* ✅ **D-CS2 — DECIDED AND SHIPPED in this same PR (#639), despite the wording
  below having survived as "owed" until 2026-08-22.** *Which population should
  `assess_count_stability` measure?* The answer is **(b) exclude the monitor
  tier**, matching `production_loss`'s definition of "anomalies found". The
  alternatives were (a) leave it over everything — a forward-looking property of
  the run once `hotspot_unet` reaches `-prod`; and (c) measure the delivered set,
  degenerate while the head is `-candidate` and a trap, since it would reward a
  run for finding almost nothing. The rule and its derivation live in
  `count_stability.reportable_anomalies`, beside `REPORTABLE_POPULATION`, so the
  label and the filter cannot drift apart — see that docstring, not this memo,
  for the authoritative statement.
* ✅ **The measurement machinery itself is sound.** `assess_count_stability` ran
  through the production path on three real sorties without incident and returned
  `None` correctly on the empty delivered set rather than a fabricated 0%.
* ⏭️ **The no-RTK deliverable remains blocked**, and is now blocked on a decision
  plus a detector, not on another flight. Flying again changes nothing here while
  74% of detections are sub-floor and the hotspot head is `-candidate`.

## ⚠️ A residual mismatch this does NOT close, and why that is acceptable

`summary.json` for block 087 seg 1 now reads `anomaly_count: 3` beside
`count_stability.count_at_tolerance: 756`. Those are still different populations:
`analyze.py:198` computes the headline via `summarize(delivered, lm)` — the
`-prod`-only set — while `count_stability` covers reportable findings **including
withheld ones**, by the deliberate choice above. A report rendered today would
therefore print "3 findings" in its headline and "522-1018 findings across a
1-3 m dedup tolerance" in its location-accuracy section (`tnv/report.py:338-346`).

Three reasons this is left alone rather than "fixed":

1. It is **strictly better than before** — the same mismatch previously read 3
   against 829-2944.
2. It is **latent**: every block 087 run is `unpublishable`, so no customer report
   renders. The gap is visible only on internal review output, where the coverage
   statement already explains what was withheld.
3. ⭐ **It is exactly co-extensive with the `-candidate` state.** The moment
   `hotspot_unet` reaches `-prod`, `delivered` and `reportable` become the same set
   and both numbers agree in population without any further change. Aligning them
   now would mean gating on the degenerate 3-finding set.

⏭️ If a report is ever rendered for human consumption while a major head is still
`-candidate`, the location-accuracy section should say which population its range
covers. Not scoped here — flagging it so it is not discovered as a surprise.

## Where the threshold actually stands (measured 2026-08-22)

On the shipped population (`reportable_non_monitor`), block 087's three sorties
read band fractions **0.417 / 0.581 / 0.644** — the count still swings 42-64%
across the 1-3 m dedup tolerance. That is not a figure any deliverable can print
as precise, so the gate is doing its job.

⇒ The threshold remains underivable, and the blocker is unchanged in substance:
it needs a KNOWN-GOOD RUN, which needs the detector at `-prod`. Flying again does
not help while the head is `-candidate`.

⚠️ A count-free deliverable sidesteps this entirely — the gate's stated harm is a
count "delivered to a customer as a precise figure", and a triage list makes no
such claim. See [`screening-product-2026-08-22.md`](screening-product-2026-08-22.md).
