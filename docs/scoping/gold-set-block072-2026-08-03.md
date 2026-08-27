# Gold set on block 072 — the block that may already clear the IEC floor

**Status:** ✅ **DELIVERED AND ANSWERED (2026-08-05).** Both strata are labelled,
committed and scored per accountable detector; the question this scope existed to answer
is answered. **Date:** 2026-08-03; closed 2026-08-05. **Domain:**
`ml/eval/solar/thermal/gold_sets/`.

> ## ✅ What it produced — read this before the scope below
>
> | | stratum A (systematic, 41 frames) | stratum B (enriched, 136 of 198) |
> |---|---|---|
> | polygons | 45 | 264 |
> | `hotspot_unet` recall | 33.3% (4/12) | 7.8% (5/64) |
> | `uniform_anomaly` recall | 79.2% (19/24) | **92.0% (138/150)** |
> | flags on the 18 verified-clean frames | seg-head 6 | uniform **0 of 750 modules** |
>
> **Both load-bearing questions in this scope were answered as scoped, not around.**
> The strata were built and scored **separately and never pooled** (#511, #512, **#538**),
> and the gold set **records which detector is accountable per class** — which mattered
> more than expected: the harness had been charging the seg-head for 150 dead strings it
> cannot structurally see, and counting 50 non-defect glint probes as faults to find.
>
> **The verdict it was built for: `-prod` is MODEL-blocked, not DATA-blocked — and that
> then split by class.** `uniform_anomaly` finds dead strings well; `hotspot_unet` finds
> **0 of 39 marked hotspots**, because every one measures 2.2–8.4 K against a 10 K IEC
> floor. **The hotspot class is floor-limited end to end**
> ([`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md)), so its lever is a block carrying genuinely
> ≥10 K single-cell hotspots — a **one-class** data gap, not a platform one.
>
> ⚠️ **Unchanged by any of this:** one site, one operator, one labeller. This does not
> license `-prod`, and `-shadow` still needs a held-out SITE.
> ⚠️ **Region 3 is in neither stratum** — no frame centre passes within ~13 m of it.
> ⚠️ Stratum B's 62 un-returned frames are "some nothing found, some couldn't tell"
> (operator, verbatim in the MANIFEST) — **excluded, never counted as clean**.
>
> Findings: [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md), [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md),
> [`uniform-scorer-finding-2026-08-05.md`](uniform-scorer-finding-2026-08-05.md), [`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md).

## Why this, and why now

`-prod` is **DATA-blocked**: it needs a block with **separable ≥10 K defects**. That
verdict came from the `permian_r1_2026_07` gold set, where **every** ground-truth defect
measured **+2.8–6.4 K** — all under the IEC single-cell floor — producing 6.2% recall.
The conclusion was that the detector was being asked to find things the standard says
are not reportable.

**Block 072 is a different proposition.** It was recon-targeted at known faults, and
measured 2026-08-02 in pixel space through the real production gate, its 36
operator-confirmed faults score:

| class | kept | below_floor | no_detection | other |
|---|---|---|---|---|
| **baddiode (11)** | **6** | 2 | 1 | 1 reflection, 1 ground |
| hotspot (15) | 0 | 11 | 4 | |
| deadstring (7) | 0 | 0 | 7 | |
| reversepolarity (3) | 1 | 2 | 0 | |
| **total (36)** | **7** | 15 | 12 | 2 |

**7 detections clear the floor at ΔT 10.0–18.4 K.** The R1 block had none. So the
question `-prod` has been waiting on — *is there a block whose defects are separable?* —
may already be answered by imagery on disk, and answering it needs **a gold set, not
another flight**. Faults here are also **perishable** (the O&M crew repairs between
visits; the dead string on block 066 was fixed between recon and flight), so this data
cannot be recreated later.

## What already exists

* **36 operator-confirmed faults**, magenta ink on 37 `D:/DCIM/to_mark/*_T<class>.png`,
  classes `hotspot` / `baddiode` / `deadstring` / `reversepolarity`, all in flight
  `DJI_202607311333_003_072b` (2,017 `_T` frames, 1:1 `_V`).
* **Per-fault measurements** in `marked_measurements.csv` (ΔT median/p90/max vs healthy
  in-frame modules, extent, class).
* The **eval harness** (`ml/eval/solar/thermal/gold_set_pixel_eval.py`) and the
  `permian_r1_2026_07` format to copy: per-frame `<frame>.gt.json` with
  `coordinate_frame: "pixel"`, polygons, classes, `source_thermal_sha256`, plus a
  MANIFEST carrying provenance and the clean-frame list.
* Marks are already **pixel-space polygons** — connected components of the ink. No
  projection is required, and none should be introduced.

⇒ The labelling is largely done. What is missing is **structure**, and one part of that
is not optional.

## 🔴 The load-bearing gap: these frames are cherry-picked

The 37 marked frames were chosen **because they contain faults**. A gold set built from
them alone measures **recall only** — precision would be meaningless and flattering,
because there are no verified-clean frames in which a false positive can occur. R1 got
this right: 40 frames sampled **every 50th**, of which 10 carried defects and **30 were
verified clean**, recorded as negatives.

**So this gold set must have two strata, scored separately and never pooled:**

* **A — SYSTEMATIC (the honest metric).** Every 50th frame of `003_072b` ⇒ ~40 frames,
  labelled blind, faults *and* cleans. Yields precision AND recall with no selection
  bias. This is the number that may move `-prod`.
* **B — ENRICHED (recall on known faults).** The 37 operator-marked frames. Answers "of
  faults we KNOW are there, how many are found", which is what the ≥10 K question needs.
  **Reported separately, always, with its selection stated.**

⛔ Pooling A and B would inflate the fault rate and produce a precision figure that
describes neither.

## 🔴 The second load-bearing question: which detector is being scored?

R1 predates the uniform-warm post-pass. The platform now has **two detectors with
disjoint competencies**, and tonight's measurement shows it plainly: **all 7 dead strings
produce `no_detection` from the hotspot head — by design.** HotspotUNet segments hot
regions *within* a crop, so a uniformly hot module offers it no internal structure. The
uniform pass is what catches those (4/4 on the marked faults).

**Scoring uniform faults against the hotspot head would understate the platform by
construction.** The gold set must record, per defect, **which detector is accountable**,
and report per-detector metrics:

| class | accountable detector |
|---|---|
| hotspot, baddiode | `hotspot_unet` (localised) |
| deadstring, reversepolarity | `uniform_anomaly` (whole-module) |

A single pooled recall number across both would be the same category error as scoring a
smoke alarm on whether it detects burglars.

## Acceptance — what this is allowed to conclude

**The question:** does block 072 contain defects that are *separable at the IEC single-
cell floor*, and does the shipped pipeline find them?

* **If stratum A shows usable precision AND stratum B shows the ≥10 K faults are
  found** ⇒ `-prod` is no longer data-blocked on this evidence, and the remaining gate is
  the model card's `-shadow` criteria (held-out SITE), which block 072 does **not**
  satisfy — it is the same site.
* **If stratum A precision is poor** ⇒ the blocker moves from data to model, which is a
  conclusion the R1 gold set genuinely could not support because its defects were all
  sub-floor.

⛔ **This gold set cannot license `-prod` on its own.** One site, one operator, one
labeller. It can only retire the *data-blocked* explanation.

## Blindness — what it means, and where it still applies

**Blind labelling means the labeller marks defects BEFORE seeing what the detector
found.** It matters because a labeller who reads the detections first gets **anchored**:
primed to confirm what was flagged, and not primed to hunt where the model stayed silent.
The ground truth becomes partly a copy of the predictions, and recall then looks
excellent *by construction* — in the limit, if every mark came from a detection, recall
is 100% and means nothing. R1 states its blindness for exactly this reason.

### Stratum B (the 37 marked frames): NOT blind, but independent — and it is measurable

The marks were drawn **after** the first adjudication round (the marked-set note reads
*"36 real faults vs 10 reflections (was 1 vs 4)"*, referencing the v4 card results), so
the operator had seen detector output. Strictly, not blind.

**But anchoring is testable, and the test clears these marks.** If they were copied from
detections, nearly every mark would sit on one. Measured in pixel space through the real
gate:

* **12 of 36 marks have NO detection at all**, including **all 7 dead strings** — which
  the hotspot head cannot produce **by design** (it segments hot regions *within* a crop;
  a uniformly hot module offers none)
* 15 more are `below_floor` — detected internally, never surfaced as findings
* only **7** correspond to something the pipeline actually reports

**A labeller copying the detector's output could not have produced 7 dead strings and 4
hotspots it never flagged.** The marks contain faults the detector is structurally
incapable of showing.

⇒ Record stratum B as *"operator-marked after seeing v1–v4 adjudication output;
independence evidenced by 12 of 36 marks having no corresponding detection"*. State it;
do not claim blindness it does not have.

### Stratum A: blindness is still achievable, and this is where it counts

The ~40 systematically sampled frames **have not been labelled, and their detections have
not been looked at.** So stratum A can be genuinely blind, and it is the stratum whose
precision and recall could move `-prod`.

⛔ **Operating rule when labelling stratum A: work from the raw thermal renders only. Do
NOT open adjudication cards, detection overlays, or `raw_anomalies.json` for those frames
first.** That single discipline is what makes the resulting numbers evidence rather than
an echo. If it is broken for any frame, mark that frame anchored rather than discarding
the whole stratum.

## Phases

* **PR-0 — converter + manifest.** `scripts/adapt_block072_marks_to_gold_set.py`:
  ink → connected components → polygons → `<frame>.gt.json` + MANIFEST, with
  `source_thermal_sha256` per frame. Geometry only (ADR-0032); no imagery committed.
* **PR-1 — stratum A labelling.** The systematic sample needs the operator to label ~40
  frames blind, including confirming the cleans. **This is the human step and the real
  cost** (~1–2 h by the R1 precedent).
* **PR-2 — score + report.** Run `gold_set_pixel_eval.py` per stratum and per detector;
  commit `eval_report.json`; update the model cards.

## Open questions

1. ~~**Were the 072 marks drawn BLIND to detector output?**~~ ✅ **ANSWERED 2026-08-03
   — not blind, but demonstrably independent.** See the section below; it is settled and
   testable rather than recalled.
2. **Label unit for multi-module faults.** R1 used **one polygon per affected module**. A
   dead string spans ~30 modules and was marked as one region. Split to modules (matches
   R1, and matches how `n_distinct_modules` bills) or keep as-drawn (matches what the
   operator meant)? Recommend **split**, recording the region id, so per-module recall is
   comparable across gold sets.
3. **Class vocabulary.** 072 uses `hotspot/baddiode/deadstring/reversepolarity`; R1 uses
   `diode/single_cell/multi_cell`. A mapping is needed, and it is not clean —
   `deadstring` and `reversepolarity` have **no R1 equivalent** because that flight had
   none. Recommend extending the vocabulary rather than forcing a mapping, and recording
   the schema version.
4. **Which flight?** All 36 marks are in `003_072b`. `002_072` and `004_072c` cover the
   same block and could supply the systematic stratum, but mixing flights mixes sun angle
   and tracker tilt. Recommend `003_072b` alone.
5. **Does the 2.5 cm/px difference matter?** R1 flew 4.4 cm/px; 072 is 3.3 cm/px. Metrics
   are per-module so this should be neutral, but it is an unstated assumption in any
   cross-gold-set comparison.

## Related

- `ml/eval/solar/thermal/gold_sets/permian_r1_2026_07/README.md` — the format and the
  blind-labelling discipline to copy
- [`crop-to-module-arc-2026-07-15.md`](crop-to-module-arc-2026-07-15.md) — the corrected recall table this rests on
- [`train-detectors-arc-2026-07-13.md`](train-detectors-arc-2026-07-13.md) — the arc `-prod` belongs to
- ADR-0032 — confidential customer imagery: geometry only, never frames
