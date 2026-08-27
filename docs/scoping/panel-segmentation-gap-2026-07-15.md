# The detector has no idea where the panels are — and never did

**Status:** **FINDING (settled + measured). FIX NOW DECIDED — see below.**
**Date:** 2026-07-15. **Domain:** `ml/inference/solar/thermal/`, `tnv/detect.py`,
R1 Permian validation.

> ## ✅ RESOLVED — owner chose **option 5: crop-to-module → classify** (2026-07-15)
>
> Not the full-frame mask. A mask fixes the *content* mismatch and **leaves the ~10×
> scale mismatch untouched**; crop-to-module fixes both, because a cropped module
> resized to 256×256 **is** the training distribution. It also makes `module_id` fall
> out naturally and aligns production with the gold set's per-module label unit.
>
> **Module segmentation is therefore a hard prerequisite, not a filter** — and the
> approach chosen is to **train a module segmentation model** (option 4), not
> classical CV. Full scoping, conventions, phases and open questions:
> **`docs/scoping/crop-to-module-arc-2026-07-15.md`**.
>
> 🔴 **That memo also records a gap found while scoping: the publishability gate is
> structurally blind to an upstream segmenter** (it reads `model_version` off emitted
> records; a segmenter emits none). A `-scaffold` segmenter could decide which pixels
> every `-prod` head ever sees. **Settle that before building.**

## The finding

`tnv detect` ran on all 1,973 real Permian frames and produced 24,462 detections.

**Every single one is on the ground. Not one is on a panel.**

| Measurement | Value |
|---|---|
| Detections with peak temp ≥ 51.2 °C | **100%** (24,462 / 24,462) |
| p99 of the entire scene | 51.8 °C |
| Median detection peak | **64.4 °C** |
| Max detection peak | 120.5 °C |
| Panels (the *dark*, cool strips in a render) | ~28–45 °C |

This is physics, not a bug in the temperatures: bare West Texas caliche at midday
in July runs far hotter than an elevated, actively-generating PV module. **The
panels are the coolest large objects in the frame.** The detector is a
hottest-region finder, so it finds the desert, every time, with total consistency.

**It is visible by eye in a single render.** Load any frame from the export in
`scripts/export_gold_set_frames.py`: cool dark panel rows, blazing bright ground.
This cost ten minutes of looking. It was not found by 3,014 passing tests.

## Root cause: two train/serve mismatches, either one fatal

**HotspotUNet was never given a chance.** From `scripts/adapt_irsad_to_npz.py:29`
and the model card's own data table:

|  | Training (IRSAD) | Production (`rjpeg_frame`) |
|---|---|---|
| **Content** | a single-module crop — **100% panel**, no ground, no road, no sky | a 640×512 frame that is *mostly ground* |
| **Scale** | one module resized **24×40 → 256×256** — a module fills the whole input | a module is **~25×50 px** in a 640×512 frame — **~10× smaller** |

The model card already states the input distribution is *"IRSAD's single-module-crop
input distribution"* and that the median prediction covers **~33% of the 256×256
input**. A model trained to paint a third of its input, handed a frame containing
~250 modules and a lot of desert, will paint a third of the desert. Our observed
p90 detection is 11 m² and the max is 147 m² (~60 modules) — **exactly what that
predicts.**

**Nothing masks the frame.** There is no panel segmentation anywhere in the
platform. Searched: `panel_seg`, `segment_panel`, `panel_mask`, `module_mask`,
`roi_mask`, `find_panels`, `detect_panels` — no implementation. The near-misses:

* `tnv/masking.py` — **unrelated.** ISO 27001 *data* masking (coordinate-precision
  reduction, pseudonymisation) for export privacy. The name is a trap.
* `ml/inference/solar/thermal/config.py:85` — `PANEL_GRID_SUPPLIED: bool = False`,
  a **reserved flag**, hardcoded False. And it is for *reverse-geocoding a
  `module_id` onto a detection after the fact*, **not** for restricting where the
  detector looks.
* `thermography/extract/solar/quality.py:66` — `panel_grid_unresolved`, *"reserved
  for cv-ml feedback; not raised by extractor"*. The architecture anticipated a
  component to resolve the panel grid. It was never specified beyond a flag name,
  and `cv-ml` turns out to be an *agent role*, not a module.

So: the design always assumed something would establish where the panels are. That
something does not exist, and the gap was invisible because the detector was only
ever run on IRSAD chips (which are entirely panel) and synthetic fixtures.

## ⚠️ The trap: do NOT mask by temperature

The obvious cheap fix is "panels are cold, so mask to cold pixels."

**This would delete the defects.** A hotspot is by definition a *hot* pixel on a
panel. A cold-threshold mask removes precisely the thing we are looking for, and
would do so while producing a beautiful, plausible, empty result.

**Any mask must be derived from structure, not temperature** — find the panel
*rows/areas* (rectilinear, regular, sharply-edged) and then include **everything**
inside them regardless of how hot it is.

## Why this blocks the gold set

[`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md) (#402) is still the right instrument, but it is **not
the next step**. Labelling 40 frames for 3 hours to discover that a ground-detector
has ~0 precision on panels is spending an afternoon to confirm one image. **The
gold set becomes informative only once the detector is looking at panels.**

The gold set's own design survives intact (per-module labels, pixel space,
containment matching) — it is the *timing* that changes.

## Options for the fix (not decided)

**1. Structural segmentation on the thermal frame.** Panels are rectilinear,
regular, sharply-edged, and mostly-uniform in these frames. Classical CV
(edges → Hough/morphology → row polygons) could plausibly find the rows without a
model, and structure-based means hot defects inside a row survive. Cheapest. Risk:
classical CV is brittle across sites, seasons, tracker angles, and soiling.

**2. Segment the RGB pair, project onto the thermal.** The `_V` frame shows panels
unambiguously (dark blue rectangles vs tan desert) and we already pair the frames.
Risk: **T↔V registration.** The M3T's thermal (640×512) and visible (4000×3000)
sensors have different FOVs and are physically offset — mapping one to the other
needs a homography/calibration we do not have. Parallax at 30 m is small but not
zero.

**3. Georeferenced panel grid from the site plan.** We have Ørsted's authoritative
layout. **Blocked by the same thing as dedup:** no RTK → 1–3 m GPS error → cannot
align a grid to 1.1 m modules. See the R1 runbook §5b.

**4. Train a panel/not-panel segmentation model.** Proper and site-general. Note
the labels are **far cheaper than defect labels** — "is this panel" is unambiguous,
fast to draw, and needs no thermography expertise. Could reuse the exact
export + annotator pipeline built for the gold set (labelme; ADR-0032).

**5. ⭐ Architectural: crop-to-module → classify, matching how the model was
trained.** The deepest option and possibly the right one. HotspotUNet expects *one
module filling its input*. Feeding it full frames is not a masking oversight — it is
using the model in a shape it was never built for. If the pipeline instead
segmented panels → cropped each module → ran the chip-shaped model per module, the
train/serve distributions would finally match, `module_id` would fall out naturally
(fixing `PANEL_GRID_SUPPLIED` and the `mapped=0` problem), and per-module detection
would align with the gold set's chosen label unit and with IEC reporting.
This makes panel segmentation a **hard prerequisite**, not a filter — and it changes
what "in-house detection" means. **This should be decided before building option 1**,
because option 1 is a patch on an architecture that may be wrong.

## Corrections to the record

* **The R1 runbook §5a says the detector "appears to over-fire by ~an order of
  magnitude (~4× to ~50×)". That is wrong and too kind.** It fires exclusively on
  ground; precision on panels is ≈ 0. Corrected in the same change as this memo.
* **The "~140 anomalies/block, a striking match to the site plan's 100–290" from the
  20-frame smoke run was a COINCIDENCE.** It was hedged as "consistency, not
  validation" — correctly — but it was still a number that felt reassuring for
  several hours while the detector was finding desert. **Recorded here so nobody
  rediscovers that false comfort.** A number agreeing with your prior is not
  evidence; it is the most dangerous kind of noise.

## What is NOT in question

Everything below the detector held up. Real °C (validated on hardware), real
GPS/pose/XMP distance, the publishability gate, the quality gates, 1,973/1,973
frames at 477 ms/frame with no crash. **The temperatures in the renders are visibly
correct physics.** This is a single missing component in an otherwise sound
pipeline — which is why it is worth fixing rather than despairing over.

## Open questions

1. **Option 5 first?** Is running a chip-trained model on full frames a bug to
   patch or an architecture to correct? This gates everything else.
2. **Does a panel mask alone fix the scale mismatch?** Probably not — masking the
   ground leaves modules at ~25×50 px against a model trained at 256×256 per
   module. Masking may be necessary but insufficient.
3. **Is IRSAD the right training corpus at all** for nadir full-field inspection, or
   is it a per-module QA corpus we adopted because it was free and MIT-licensed?
   (ADR-0001 chose it; that decision predates any real flight data.)
4. **Do we need T↔V registration as platform capability?** Option 2 needs it, and so
   would any future RGB-informed defect work.
5. **How much of this would a 4.4 cm/px vs 3.3 cm/px flight change?** A module at
   75 ft would be ~33×66 px — still ~8× off the training scale. Probably not enough
   to matter, but worth knowing before re-flying.

## Related

- `docs/scoping/gold-set-arc-2026-07-15.md` — right instrument, blocked on this
- `docs/scoping/r1-permian-validation-runbook-2026-07-14.md` — §5 records the run
- `ml/cards/solar/thermal/hotspot_unet.md` — documents the single-module-crop input
  distribution without connecting it to the production path
- `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` — chose IRSAD, pre-real-data
