# The sub-string emitter has never constructed a record

**Status:** SCOPED. One owner decision (D-SM1) before it can be repaired.
**Date:** 2026-08-25, found while replacing the geometry estimator.
**Reads with:** `ml/inference/solar/thermal/submodule.py`,
`ml/inference/solar/thermal/detect.py` (`_emit_submodule_candidate`),
`ml/inference/solar/thermal/record.py`, `tests/test_submodule_geometry.py`.

## What is wrong

`_emit_submodule_candidate` landed in #687 (2026-08-20) behind
`SUBMODULE_EMISSION_ENABLED = False`. It raises on the **first** candidate it is
ever asked to build, for four independent reasons. Verified by direct call
2026-08-25, not by reading:

| # | Fault | Fires |
|---|---|---|
| 1 | `pixel_polygon_to_wgs84` is imported **inside `predict()`**, so a module-level function cannot resolve it | `NameError`, first projected box |
| 2 | `save_thermal_crop` / `save_bgr_crop`, same mechanism | `NameError`, whenever `thumbnail_dir` is set |
| 3 | `confidence=None` — the emitter passes None deliberately, the record requires a number in `[0, 1]` | `ValueError`, every candidate |
| 4 | `head_key="submodule"` is not in the record's closed set (`hotspot`, `pattern`, `soiling`, `uniform`) | `ValueError`, every candidate |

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

`tests/test_submodule_geometry.py::test_the_emitter_still_cannot_construct_a_record`
now pins this. It goes RED the moment the path is repaired — that is deliberate.
Whoever repairs it deletes that test and updates this memo.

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
calling `hot_geometry` directly, with no emission. ⚠️ Costs nothing today, and
defers the decision until adjudication says the class is worth emitting.

### Recommendation

**(c) now, (a) when emission is actually wanted.** Nothing needs the emitted
records yet: the class is `-scaffold`, cannot reach a customer, and the open
question is still whether these candidates are real at this site — which
adjudication answers from crops, not from records. When that answer arrives,
(a) is the right shape, and faults 1, 2 and 4 are a half-hour of mechanical
repair alongside it.

## What is NOT open

The estimator. It is measured, mutation-tested, and its constants have met
labels. This memo is about the pipe it would flow through, which is separately
broken.
