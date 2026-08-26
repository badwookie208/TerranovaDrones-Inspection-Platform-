# The sub-string emitter has never constructed a record

**Status:** ✅ **CLOSED 2026-08-25.** D-SM1 decided (a); all four fatals
repaired, and **emission is now ON** — see "Emission turned on" at the end for
the measured before/after.
**Date:** 2026-08-25, found while replacing the geometry estimator.
**Reads with:** `ml/inference/solar/thermal/submodule.py`,
`ml/inference/solar/thermal/detect.py` (`_emit_submodule_candidate`),
`ml/inference/solar/thermal/record.py`, `tests/test_submodule_geometry.py`.

## What is wrong

`_emit_submodule_candidate` landed in #687 (2026-08-20) behind
`SUBMODULE_EMISSION_ENABLED = False`. It raised on the **first** candidate it was
ever asked to build, for four independent reasons. Verified by direct call
2026-08-25, not by reading — **all four are now fixed:**

| # | Fault | Fired | Fix |
|---|---|---|---|
| 1 | `pixel_polygon_to_wgs84` imported **inside `predict()`**, so a module-level function cannot resolve it | `NameError`, first projected box | imported in the emitter's own body |
| 2 | `save_thermal_crop` / `save_bgr_crop`, same mechanism | `NameError`, whenever `thumbnail_dir` is set | same |
| 3 | `confidence=None` — the emitter passes None deliberately, the record required a number in `[0, 1]` | `ValueError`, every candidate | `Optional[float]`, still a REQUIRED parameter |
| 4 | `head_key="submodule"` not in the record's closed set | `ValueError`, every candidate | added to `HeadKey` / `_VALID_HEAD_KEYS` |

⚠️ **Fault 2 needed its own test.** It only fires when `thumbnail_dir` is set, so
a repair verified with `thumbnail_dir=None` would have left those two names
exactly as unresolvable as before — the branch referencing them never runs. That
is the same gap that hid all four in the first place.

Confirmed directly:

```
_emit_submodule_candidate.__globals__:
  pixel_polygon_to_wgs84   False
  save_thermal_crop        False
  save_bgr_crop            False
SUBMODULE_HEAD_KEY = "submodule"   valid: False
```

## 🔴 Why no test caught it

Emission is flag-gated off, and **every existing test stops at
`_submodule_band`** — the helper that decides *whether* to emit. Nothing had
ever called the function that does the emitting. The gate that made the feature
safe also made its breakage invisible, and the two tests that look like they
cover the emitter (`test_the_emitter_sends_that_exact_hint`,
`test_a_band_name_would_NOT_route_anywhere`) assert on the SOURCE TEXT and on a
translation table, never on a constructed record.

A test pinned the breakage so it went RED on repair; it has served its purpose
and is replaced by `test_the_emitter_constructs_a_record` and four siblings that
call the emitter with the gate BYPASSED. 🔑 **That is the durable lesson: a flag
that makes a feature safe also hides whether the thing behind it works.**

## ⚠️ A figure that cannot be true

`tests/test_submodule_geometry.py` and the PR-1 notes carry:

> Measured 2026-08-20: with emission enabled a 20-frame run produced ~2,048
> detections — at least ~100 per frame against a 4.6/frame baseline — and had to
> be killed after 377 MB of thumbnails.

That cannot describe this code path: it dies before the first record, and the
thumbnails are written by the two functions it cannot resolve. Either the figure
came from a different build, or it counted `_submodule_band` HITS rather than
emitted detections.

🔑 **It is also no longer the rate.** Swept 2026-08-25 over 1,973 real modules
from 40 frames of the same flight, with the current constants:

```
frames 40   modules 1973 (49.3/frame)
CANDIDATES  47 = 2.38% of modules, 1.2/frame (p90 3, max 6)
bands       one_third 34 · two_thirds 9 · half_cut 4
```

1.2 per frame against a 4.6/frame detection baseline, extrapolating to ~1,600
candidates across all 1,372 frames of the flight **before** frame-to-frame dedup
collapses the several views of each module. That is a queue-shaped number, not a
flood — so the recorded reason for keeping emission off no longer holds, and the
real reason is the four faults above.

## What the estimator now measures

Replaced 2026-08-25 (widest hot COLUMN RUN, not largest 2-D blob), against 42
operator-labelled `bypass_diode` faults and 118 rejected adjudications from the
same site:

| estimator | labels | controls | enrichment |
|---|---|---|---|
| 2-D connected components (PR-1) | 2/42 (4.8%) | 0/118 | — |
| column projection (now) | **22/42 (52.4%)** | 2/118 (1.7%) | **30.9x** |

`_HOT_DELTA_K` 5.0 → 3.0 is worth 16 of the 22, at no cost in controls.
`MIN_LENGTH_FILL` 0.75 vs 0.60 has identical recall and **half** the false
positives. `TWO_THIRDS_BAND` and `HALF_LENGTH_FILL_BAND` fire on ZERO labels but
are 13 of the 47 candidates in the field sweep above — the shapes occur, and no
adjudicated verdict exists on either.

## D-SM1 — owner decision: what confidence does a RULE report?

Fault 3 is the only one that is not a mechanical repair. The emitter's comment
argues, correctly, that *"a fabricated 1.0 here would be indistinguishable from a
model that was certain"*. But `SolarDetection.confidence` is a required float in
`[0, 1]`, and relaxing it is not local:

* `detect.py:542` `max(dets, key=lambda d: d.confidence)` — `TypeError` on None
* `detect.py:560` and `record.py:688` `float(self.confidence)`
* `frame_match.py:160` sorts on a tuple containing it
* `pattern_classifier.py:346` passes it through

**(a) Make `confidence` Optional across the solar path.** Honest — a rule has no
confidence — but it touches five call sites plus every downstream consumer of
`RawAnomaly`, and each has to decide what "unscored" means for it. ⚠️ The
platform already has one absent-is-not-zero convention (`artifact_score=None`
means KEEP), so this would be consistent with it.

**(b) Give rule-based heads a sentinel value, documented as not a probability.**
Cheap, and exactly the thing the emitter's comment warns against: it is
indistinguishable from a confident model at every surface that reads the number.

**(c) Leave emission off and treat the rule as a measurement tool only.** It is
already doing useful work as one — every figure in the table above came from
calling `hot_geometry` directly, with no emission.

## Decision — (a), 2026-08-25

⚠️ **This reverses the recommendation first written in this memo, which was
"(c) now, (a) later".** That rested on a premise I had not checked: that
deferring costs nothing because *"adjudication answers from crops, not from
records"*. It does not.

`tnv/review_queue.py` builds the queue from `analysis/anomalies.json`, which is
projected from detections. **A module with no detection cannot enter the queue.**
And the rule's whole purpose is the modules the head is blind to — 103 of the 115
in PR-2a produced no detection at all. So under (c) the 13 `two_thirds` and
`half_cut` candidates in the sweep, and every future one, can never be
adjudicated. (c) is not a deferral; it is a permanent block on the measurement
that would settle whether this class is real at this site — the class that is
59% of the value and the recall gap the screening product is stuck behind.

### Why (a) is cheap enough to pay for now

The blast radius is smaller than this memo first stated, verified 2026-08-25:

* **`RawAnomaly` does not carry `confidence` at all** — `to_raw_anomaly` omits it
  deliberately ("the legacy pipeline does not consume them"). So no customer
  surface changes.
* **`tnv/classify.py` computes its OWN confidence** (`_confidence_for`) from the
  anomaly. The number a customer reads is not this field.
* `detect.py:542/560` is `_module_verdict`, which runs over a HEAD's detections
  inside a crop. A rule candidate is constructed directly and never passes
  through it.

What actually needs work is therefore four things, not five:

1. `record.py` — `confidence: Optional[float]`, validation accepts None, `to_dict`
   guards the `float()`;
2. `record.py` — add `"submodule"` to `_VALID_HEAD_KEYS` (fault 4);
3. `frame_match.py:160` — `primary` sorts on `(delta_t_c, confidence, id)`, so an
   unscored candidate in a mixed group raises `TypeError`. Unscored must sort
   LAST, matching the convention `artifact_score` and `tnv/screening.py` already
   use: absent is "never measured", never "certainly real";
4. `detect.py` — the two `NameError`s (faults 1 and 2): move the three
   `predict()`-local imports so `_emit_submodule_candidate` can resolve them.

And (b) stays rejected for the reason the emitter's own comment gives: a sentinel
is indistinguishable from a confident model at every surface that reads it.

### What this decision did not authorise (superseded 2026-08-25)

Turning `SUBMODULE_EMISSION_ENABLED` on — a separate call, made below.

## 🔴 A fifth defect the repair uncovered

Adding `submodule` to the head-key set exposed that `detect_summary.json`'s
`by_head_key` was a **hand-written three-key dict** — `hotspot`, `pattern`,
`soiling` — so it never reported `uniform` either. Since 2026-08-06 `uniform` is
the component that produces the ONLY `-prod` records a run emits, and
`frontend/report.py` renders these counts as pills. **A run whose entire
deliverable was 7 uniform outages showed the customer three zeroes and nothing
else.**

⚠️ `tests/test_gate_sees_uniform_records.py` already existed for a bug with the
SAME symptom — the publishability gate running before the uniform post-pass —
and its own docstring says "the `by_head_key` detection audit sat in the same
window and was undercounting for the same reason". That fix was applied to the
audit EVENT and not to the summary FILE.

🔑 **The generator: an ordering bug and an enumeration bug produce the same
symptom, and fixing the first makes the second harder to see, because the
obvious explanation is now accounted for.** Now derived from `_VALID_HEAD_KEYS`
via `tnv.detect._by_head_key_summary`, with every valid key present at an
explicit 0 so "found nothing" stays distinguishable from "never counted".

## What is NOT open

The estimator. It is measured, mutation-tested, and its constants have met
labels. And emission: see above.


## ✅ Emission turned ON — 2026-08-25

Decided against a real A/B, not the estimate. Same 60-frame subset of block 087,
run twice through `tnv detect` + `tnv.analyze`:

| | emission OFF | emission ON |
|---|---|---|
| detections | 102 | 135 |
| `hotspot` | 101 | **101 — unchanged** |
| `submodule` | 0 | 33 (0.55/frame, max 5 in a frame) |
| delivered / withheld | 1 / 101 | **1 / 134** |
| `annual_revenue_loss_usd` | 229.0 | **229.0 — unchanged** |
| publishability reasons | (unpublishable) | **identical** |

⚠️ **0.55/frame, not the 1.2/frame of the earlier sweep.** The sweep measured
every module; the emitter only runs on the HEAD-BLIND branch, so a module the
head already found cannot produce a candidate. Dedup against the head is free
and structural, which was the reason for scoping it there.

All 33 classify as `bypass_diode` / High, all 33 are withheld, and the report's
coverage section names `bypass_diode` among the withheld classes. 26 of the 33
reach the review queue; the other 7 are dropped by the >5% fabricated-crop gate
(#692), which is correct.

🔑 **`two_thirds` outnumbers `one_third` in the field, 18 to 8** — against ZERO
`two_thirds` in the 42 operator labels. That is the band PR-1 measured as absent
and 2026-08-20 showed to be unreachable by construction. It is now reachable,
and it is the majority. Whether those are real faults is exactly what
adjudication now gets to answer.

### Three more carry-stops fixed on the way

The band reached `solar_detections.json` and stopped. Turning emission on
without these would have shipped the feature while withholding its only product:

1. **`ReviewItem` had no `submodule_band`** — the queue JSON showed
   `pattern_hint: sub_string` with no way to say which band.
2. **The operator panel enumerates facts by hand** — it would not have displayed
   the field even once the queue carried it.
3. 🔴 **The candidate's `model_version` did not stamp the segmenter.**
   `_combine_model_versions` is the publishability gate's only sense organ, and
   its own docstring says a model whose version does not reach it "is not gated
   at all". Inert while the rule is `-scaffold`; it ARMS on promotion, when
   `submodule_geometry-1.0.0-prod` would pass the gate while a `-candidate`
   segmenter decided which pixels the rule ever saw.

## ⏭️ Still open: the adjudicator is shown `conf 0.95`

`tnv.classify._confidence_for` returns **0.95** for "a specific pattern hint
matched and ΔT in range". For these candidates the hint IS the rule's own
`sub_string`, selecting the class that same hint produced — so the corroboration
is circular, and the number is being computed from one opinion counted twice.

It cannot reach a customer (withheld), but it reaches the ADJUDICATOR, which is
the judgment this whole change exists to collect. The review panel now labels it
`class conf 0.95 (rule — no model score)` rather than a bare `conf`, which stops
it reading as "the model is 95% sure this is real".

⚠️ **The heuristic itself is deliberately NOT changed.** `_confidence_for` is
shared and customer-facing, and `sub_string` can also arrive from
`pattern_classifier`, where the hint IS independent of ΔT and the corroboration
is genuine. Distinguishing those two cases is an owner decision, not a quiet
edit. **D-SM2**, if it is worth making at all — it may not be, now that the
review surface says what the number means.
