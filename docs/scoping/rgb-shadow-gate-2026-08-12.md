# Use the visible crop to reject shadow, not just dirt and glint

**Status:** **SCOPED, not started.** One decision owed (D-SHADOW1).
**Date:** 2026-08-12
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py`,
`ml/inference/solar/thermal/detect.py::_gated_module_verdict`.
**Prompted by** the owner asking whether the RGB photos could help check for
shadows.

## The gap is real and the codebase already measured it

Three gates run on every detection. Two use the visible crop, one does not:

| gate | signal | rejects |
|---|---|---|
| `is_specular_reflection` | **RGB** near-white saturation-collapsed patch, or a non-physical peak (>85 °C) | glint |
| `is_ground_crop` | **RGB** tan/brown hue in two brightness bands | bare desert / inter-row dirt |
| shadow | **thermal only** — crop median vs the frame's panel median (`detect.py:477-482`) | inter-row shadow |

And `detect.py:474-476` already records the measurement that makes this worth
doing:

> *"Verified NOT redundant with the RGB gates: of the operator's 4 shadow
> findings on block 072, three are still `kept` once the ground gate has run with
> a real visible crop, and only one is caught as `ground`."*

⇒ RGB currently contributes **nothing** to shadow rejection, and there is a
4-finding baseline any new rule can be tested against.

## Why RGB is the right signal for shadow specifically

A shadow is a *photometric* feature: in the visible band it is a region of low
value at roughly unchanged hue, usually with a hard, straight edge cast by the
tracker torque tube. Thermal cannot separate "cold because shadowed" from "cold
because it is a genuinely cool module" without a reference, which is exactly why
the current gate needs the frame's panel median.

## 🔴 The trap this must not fall into, already documented

`is_ground_crop`'s docstring records a rejected approach and the reason:

> *"Deliberately NOT a baseline-temperature test — that was measured to drop real
> hot modules… Re-confirmed 2026-08-02 from the opposite direction:
> operator-CONFIRMED faults sit further below their frame's module median
> (-11.2 K) than ordinary detections do (-2.9 K), so 'this crop reads cold' is a
> signature of a real defect as much as of shadow, and cannot be used to
> reject."*

⇒ **Coldness is not evidence of shadow.** A shadow rule that keys on temperature
— including the existing thermal gate — is at risk of rejecting exactly the
confirmed faults it should keep. That argues the RGB predicate should be able to
stand *on its own photometric evidence*, and that the two should be evaluated
against each other rather than stacked without measurement.

⚠️ Both existing RGB gates **fail open** (`visible_crop_bgr is None ⇒ False`), and
a shadow gate must too: never reject a real module for lack of RGB.

## Proposed shape

**PR-1 — measure before building.** Run the existing 4 operator shadow findings
plus a control set of confirmed faults through a candidate RGB predicate and
report how each is classified. The block 072 marks are on disk and the harness
(`shadow_rule_eval`, referenced at `crop_thumbnails.py:78`) already exists for
the thermal rule — reuse it rather than inventing a second evaluation.

**PR-2 — the predicate**, only if PR-1 shows separation: low V at stable H in the
visible crop, co-located with the thermal hot footprint (the same
footprint-domain matching `is_ground_crop` mode 2 uses, and for the same reason —
`peak_temp_c` is a whole-crop statistic, so slicing the centre would test a
different region than the one that produced it).

**PR-3 — decide the relationship to the thermal gate**: replace, or add. See
D-SHADOW1.

## Decision owed

**D-SHADOW1 — does the RGB rule replace the thermal shadow gate or supplement
it?** Supplementing is safer but compounds false rejections, and the -11.2 K
finding above says the thermal rule is operating on a signal that also marks real
defects. Replacing is cleaner but must clear the same 4-finding bar first. This
needs PR-1's measurement before it can be answered — do not decide it in advance.

## Sizing note

This reduces false positives **at detection time**, which is narrower than the
review-queue learning loop but independent of it: it does not need labels, a
retrain, or a flight. On block 087 seg 1 the operator rejected 12 of the top 13
detections, so FP reduction is where the detector's usable precision currently
sits — but ⛔ **none of those 13 were adjudicated as `shadow`**, so this arc is
not yet known to address them. Establish that it does before prioritising it over
[[review-queue-learning-loop-2026-08-12]].

## Related

- `docs/scoping/review-queue-learning-loop-2026-08-12.md` — the labels half.
- `crop_thumbnails.py::is_ground_crop` — the pattern to copy (two modes, matched
  domains, fail-open, and an explicitly rejected alternative recorded in place).
