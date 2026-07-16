# Crop-to-module → classify — the architecture the detector always needed

**Status:** **DECIDED (architecture) + PHASE 0 SETTLED + SCOPED (execution).** The
architecture is the owner's call, 2026-07-15; Phase 0(a) and 0(b) are both decided
(#405 + the decision box below). The remaining execution is proposals with
recommendations and the open questions are real. **Date:** 2026-07-15. **Domain:**
`ml/inference/solar/thermal/`, `ml/training/solar/thermal/`, `tnv/detect.py`.

## The decision

**Production solar detection becomes: segment modules → crop each module →
classify the crop.** Not: run a full-frame U-Net and mask afterwards.

This is option 5 of `panel-segmentation-gap-2026-07-15.md`, chosen over the cheap
full-frame mask. The reasoning:

**HotspotUNet was trained on one module filling a 256×256 input.** Feeding it full
640×512 frames where a module is ~25×50 px is not a masking oversight — it is using
the model in a shape it was never built for, and it is why 100% of 24,462 real
detections landed on hot desert. A mask fixes the *content* mismatch (no more
ground) but **leaves the ~10× scale mismatch untouched**. Crop-to-module fixes both,
because a cropped module resized to 256×256 **is** the training distribution.

It also pays three debts at once:

* **`module_id` falls out naturally.** Today every detection has `module_id=None`
  and ingestion reports `mapped=0`. If detection *is* per-module, identity is not a
  post-hoc georeference join — it is the unit of work. This also retires the
  reserved-and-never-implemented `PANEL_GRID_SUPPLIED` flag.
* **It matches the gold set's chosen label unit** (one polygon per affected module)
  and the containment matcher, so evaluation and production finally agree on what
  an anomaly *is*.
* **It matches IEC reporting**, which is per-module. You replace a module, not a blob.

**Cost, stated plainly:** module segmentation stops being a filter and becomes a
**hard prerequisite**. Nothing detects until segmentation works. And a missed module
is a silently un-inspected module — see the gate gap below.

> ## ✅ Phase 0(a) RESOLVED 2026-07-15 — stamp the segmenter into `model_version`
>
> Owner's call: compose the segmenter version into the record's `model_version` as
> a `segment:` component, so the **existing** gate catches it.
>
> **It already works — with no behaviour change.** The gate's suffix test is
> **prefix-agnostic by construction**: a `"<role>:"` prefix cannot alter what a
> string *ends with*, so `"hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-scaffold"`
> was correctly rejected before anything was written. That property was
> **accidental, untested, and undocumented** — a plausible "tighten the parser to
> known roles" refactor would silently skip unrecognised roles, and **a skipped
> component is an ungated one**. It is now documented and locked by
> `tests/test_detect.py` (mutation-checked: the allow-list refactor fails 5 tests).
>
> `_combine_model_versions` grows a `segmenting=` role and its docstring's stale
> claim is fixed — it said downstream parsers "check the originating (left)
> component", when in fact **every** component is checked.
>
> **⚠️ The mechanism was never the weak link — the STAMPING is.** Nothing yet
> forces the segmenter version to reach `_combine_model_versions`; forget it and
> the gate is blind again, silently. **When Phase 3 lands, the segmenter version
> must arrive via a keyword-only parameter with NO default** — the discipline
> working-agreement #2 already applies to `tenant_id`/`site_id`/`mission_id`, where
> omission is a `TypeError` at the boundary rather than a silent hole.
> `segmenting=None` must mean "no segmenter ran", never "I forgot". **That
> enforcement is the open half of Phase 0(a) and lands with the crop path.**

## 🔴 The gap that must be settled first: the publishability gate is blind here

`tnv/detect.py::_build_unpublishable_reasons` iterates **emitted records** and reads
`d.model_version` (`:680-690`). `_is_publishable_model_version` (`:638`) requires
every component to end in `-prod`.

**A segmenter upstream of the heads emits no `SolarDetection`. Its version string
never reaches the gate. The gate is structurally incapable of seeing it.**

So a `-scaffold` segmenter could decide **which pixels every `-prod` head ever
sees**, and the run would be marked publishable. That inverts the gate's whole
purpose. And the failure is the worst kind: a module the segmenter misses is never
classified, produces no detection, and therefore **cannot appear in any count of
what went wrong**. It is invisible by construction.

There is no precedent to copy. `_is_publishable_extractor_version` (`:667`) gates
the *extractor* version, so the machinery for "a non-record-emitting component
blocks publication" exists in spirit — but nothing covers an upstream model.

**This should be decided before the segmenter is built, not after.** Options: extend
the gate with a segmenter-version check mirroring the extractor one; or stamp the
segmenter version into every `SolarDetection.model_version` as another `+refine:`-
style component so the existing gate catches it for free (the parser already splits
on `+` and strips prefixes). The second is cheaper and reuses a tested path.

## What the real data says (read before designing the segmenter)

From the 2026-07-14 Permian flight, at 4.4 cm/px:

* **The scene is three-way, not two.** Hot sunlit desert (~55–70 °C, bright and
  heavily textured) · **the shadow under each tracker row is the COLDEST thing in
  frame** (~28–32 °C) · modules are **mid** (~40–45 °C).
* ⚠️ **So "panels are cold" is not merely dangerous, it is factually wrong.** The
  shadow is colder than the panels. A temperature-threshold mask fails twice: it
  deletes the hotspots *and* selects the shadow.
* **Module boundaries are crisply resolvable** — clear dark inter-module lines,
  modules ~25 px across, rows rectilinear. Instance segmentation is feasible on
  this data.
* **Single-axis trackers.** This flight was ~12:47 local (near solar noon) so rows
  are near-horizontal. **A morning or afternoon flight will present a different
  tilt, foreshortening, and shadow geometry.** Any segmenter validated only on this
  flight is validated at one sun angle.

## Approach: train a module segmentation model (owner's call, 2026-07-15)

Chosen over classical CV. Classical (edges → rows → periodic subdivision) is a day's
work and brittle across tracker angle, season, soiling, and site; a learned
segmenter is the site-general answer and **the labels are cheap** — "is this a
module" is unambiguous, fast to draw, and needs no thermography expertise, unlike
defect labels.

### Conventions it must follow (all established; do not invent)

| Concern | Established convention |
|---|---|
| Framework | torch 2.12 (`requirements.txt:21`). No TF, no `segmentation_models_pytorch`. |
| Architecture | **Hand-rolled U-Net, copy-pasted per domain — deliberately.** `_version.py:34-42` documents the choice: "the cost is six lines of duplication; the benefit is package-level isolation between domains." Three already exist (`hotspot_unet`, `crop_stress_segmenter`, `ogi_plume_unet`). Copy the blocks; do not import across domains. |
| Data on disk | `ml/training/solar/thermal/data/<corpus>_v1/{train,val}/tile_*.npz`, each `{image: float32 HxW, mask: uint8 HxW}` + `MANIFEST.json` at corpus root. **Never committed** (`.gitignore:10-11`); re-creatable from a `scripts/adapt_*_to_npz.py`. |
| Trainer | Two layers: in-package trainer with **no `__main__`** + a `scripts/train_*.py` driver owning `main()`. AdamW + CosineAnnealingLR + AMP, seed 42. |
| Checkpoints | `ml/training/solar/thermal/checkpoints/<name>-<semver>-<stage>.pt`. **Committed** (~30 MB for a base_channels=32 U-Net); per-epoch `epoch_*.pt` gitignored. |
| Model contract | `from_pretrained(weights_path=None)` → module-relative default, `torch.load(weights_only=True)`, `.eval()`; **never** silently random-init. Keyword-only `tenant_id`/`site_id`/`mission_id` with no defaults (working agreement #2). |
| Card | Convention-by-example (`hotspot_unet.md`) — no template exists. Metrics **only** from `ml/eval/solar/thermal/evaluate.py`. |
| Promotion | `docs/templates/candidate-promotion-checklist.md` is binding. |
| New dataset | **Needs a new ADR** (next free: **ADR-0032**), with license verified verbatim on the host page at commit time. Our labels are self-generated from customer imagery, which is a *different* licensing question than IRSAD's — see open Q5. |

### The shape problem it creates

**There is no slot for a non-head model.** Every model under `ml/inference/**` emits
`SolarDetection` records stamped with a `head_key`, is registered in
`_version.py::MODEL_VERSION_REGISTRY`, and is dispatched by `_construct_head`
(`detect.py:53-86`, which raises on unknown keys). `crop_stress_segmenter` *sounds*
like a preprocessing segmenter and is not — it is a detection head (`head_key=
"crop_stress"`).

A model that returns **masks, not detections** has no existing home. That is a real
design decision, not a naming one, and it is entangled with the gate gap above.

> ## ✅ Phase 0(b) DECIDED 2026-07-15 — the segmenter is a PEER, not a head
>
> **`ModuleSegmenter` lives at `ml/inference/solar/thermal/models/module_segmenter.py`,
> is registered in `MODEL_VERSION_REGISTRY` under a `"segment"` key, is constructed by
> its own `_get_segmenter()` singleton (NOT `_construct_head`), is called by the solar
> orchestrator `ml/inference/solar/thermal/detect.py::detect()` before the heads, and
> its version is stamped into every emitted detection via
> `_combine_model_versions(segmenting=...)` (already built, #405).**
>
> **Why — each point is evidence, not taste:**
>
> * **It must NOT be a head.** A module is not a defect. Making it emit
>   `SolarDetection` to buy gate coverage would turn **every module into a
>   "detection"** and corrupt every count the platform reports. That alone decides it.
> * **It cannot live in `thermography/`.** That layer never imports `ml/` (verified).
>   A torch model in the extractor inverts the layering. Note the consequence: the
>   reserved `panel_grid_unresolved` flag (`thermography/extract/solar/quality.py:66`)
>   can be *raised* by the extractor but never *resolved* there — it stays a feedback
>   channel, not a home.
> * **A non-head registry entry has precedent.** `flight_ops/_version.py::
>   MODEL_VERSION_REGISTRY` holds `AdapterVersion` for **drivers** (dji_msdk, mavlink,
>   skydio) keyed by a `REGISTRY_KEY` class attribute. The registry pattern already
>   generalises past heads; solar simply hasn't used it that way yet.
> * **Adding a key to solar's registry is safe.** Solar reads it only by explicit key
>   (`tnv/detect.py:1367-1369`, `ml/inference/solar/thermal/detect.py`). It never
>   iterates.
>
> **⚠️ The trap this decision must defuse.** `tnv/agriculture.py:774` **does** iterate
> its registry — `{head: str(REGISTRY[head]) for head in REGISTRY}`, commented *"all
> heads"*. **In agriculture, the registry MEANS heads.** Once solar's registry holds a
> non-head key, anyone copying that idiom across silently relabels the segmenter as a
> head in `model_versions_would_have_used`. Assumed-but-unstated invariants are exactly
> what cost this arc four separate bugs today.
>
> **So the decision carries two obligations, and they are not optional:**
>
> 1. **Add an explicit `HEAD_KEYS: frozenset[str]` to
>    `ml/inference/solar/thermal/_version.py`.** "Which registry keys are heads" becomes
>    a stated fact with one source of truth, instead of "every key, presumably".
>    Anything wanting the heads asks `HEAD_KEYS`; anything wanting versions asks the
>    registry.
> 2. **Lock it with a drift guard** asserting the exact key set and that
>    `HEAD_KEYS ⊆ MODEL_VERSION_REGISTRY` — so adding a model forces a deliberate
>    choice about whether it is a head, rather than inheriting one by default.
>
> **Also:** `model_versions_would_have_used` (`tnv/detect.py:1367`) must gain the
> segmenter. A run summary that omits the model deciding which pixels were ever looked
> at is not a summary of that run.
>
> **Rejected alternatives.** *Make it a head* — corrupts defect counts (above).
> *A separate `SEGMENTER_VERSION_REGISTRY`* — semantically tidier, but a second
> mechanism to keep in sync for one entry, and `HEAD_KEYS` buys the same clarity for
> less. *Host it in `thermography/`* — layering violation.

## Proposed phases

**Phase 0 — ✅ BOTH SETTLED 2026-07-15.** (a) stamp the segmenter version as a
`segment:` component (#405 — mechanism locked + tested; the *enforcement*, a
keyword-only param with no default, lands with Phase 3). (b) the segmenter is a
**peer component, not a head** — see the decision box above, including the two
non-optional obligations (`HEAD_KEYS` + its drift guard). **Phase 1 may start.**

**Phase 1 — labels.** Export frames (`scripts/export_gold_set_frames.py` already
does this: every Nth, fixed shared °C scale, `_V` pair, refuses to write in-repo),
label rows in **labelme** (not CVAT — no Docker/WSL on the machine, and cvat.ai's
cloud would upload customer imagery to a SaaS; see ADR-0032), import to npz tiles via
a new `scripts/adapt_*_to_npz.py` written against a REAL export.
**Label more frames than the gold set's 40** — segmentation wants coverage of tracker
angles and row geometry, not statistical independence. **Include frames from other
flights and sun angles if any exist**, or accept the single-sun-angle caveat loudly.

**Phase 2 — train + eval the segmenter.** Instance or semantic-plus-subdivision (open
Q1). Its own metrics, its own card, its own ADR, `-candidate` stage.

**Phase 3 — rewire detect to crop-then-classify.** `source_type="rjpeg_frame"` grows
a segment → crop → resize-to-256 → per-module `predict` path. Emit one detection per
*defective* module with a real `module_id`.

**Phase 4 — NOW the gold set is informative.** `gold-set-arc-2026-07-15.md` unblocks:
per-module labels + containment matching finally score a per-module detector. This is
the first honest precision/recall number the platform will ever have.

## Open questions

1. **Instance segmentation, or semantic mask + geometric subdivision?** Modules are
   periodic within a row, so a "panel row" semantic mask plus periodic subdivision may
   be far cheaper than instance seg — and more robust, since it exploits the regularity
   instead of relearning it. But it assumes uniform module pitch and breaks at row
   ends, gaps, and the interior O&G pads the site plan flags.
2. **Does crop-to-module actually fix HotspotUNet?** It aligns the input distribution;
   it does **not** guarantee the model is any good — IRSAD's weak, MAD-threshold-
   synthesised masks are still what it learned from (`adapt_irsad_to_npz.py:165`), and
   the model card is explicit that a hand-annotated set is the only honest measure.
   **This arc removes an excuse, not necessarily a defect.** Phase 4 is what answers it.
3. **What happens to the soiling + pattern scaffolds?** They produced 12,030 of 24,462
   detections. Are they in scope for crop-to-module, or should they be disabled until
   they are real models? Running scaffolds in production at all deserves a decision.
4. **How is a missed module surfaced?** A module the segmenter misses is silently
   un-inspected and cannot appear in any defect count. Coverage ("we inspected N of M
   modules in frame") probably needs to become a first-class, reported number — this is
   the same class of problem as the gate gap.
5. **Licensing/ADR for self-labelled customer imagery.** ADR-0001 pattern assumes a
   public dataset with a verifiable licence. Our labels derive from **confidential
   Ørsted imagery**. What exactly is committed — masks only? Does ADR-0032 record a
   customer-data provenance instead of a licence? Settle before Phase 1 writes tiles.
6. **One sun angle.** Everything we know is from 12:47 local on one July day. Tracker
   tilt changes row geometry through the day. What is the honest scope caveat, and does
   it gate `-prod` independently?

## Phase 3b outcome — measured 2026-07-16 (as-shipped)

Wired and verified end-to-end on all 61 real hand-labelled frames, real segmenter +
real hotspot head (PRs on `feat/module-segmenter`).

**The original failure is gone.** Desert frames now yield 0 modules and 0
detections. The full-frame path put 100% of 24,462 detections on hot ground; that
specific mode is closed.

**HotspotUNet is still not usable, and now we can say so precisely.**

| | |
|---|---|
| modules examined | 2,425 |
| flagged defective | **1,407 (58.0%)** |
| ΔT of flagged | p10 3.87 / **p50 7.08** / p90 11.99 °C |
| confidence of flagged | p10 0.16 / **p50 0.34** / p90 0.42 |

A real site runs **1–3%**. Open question 2 predicted exactly this — *"removes an
excuse, not necessarily a defect"* — and it is now measured rather than argued.
Note the confidences: the model is **not** confident (p50 0.34, p90 0.42, nothing
near 1.0). It is not finding defects and asserting them; it is unsure about
everything and passing anyway, because nothing downstream asks it to be sure.

### Three findings for Phase 4, in priority order

1. **ΔT means something different now, and nobody re-derived it.**
   `HOTSPOT_DELTA_T_MIN_C = 2.0` gates on `peak - baseline`, where baseline is the
   **ring around the hotspot inside the crop** (`hotspot_unet.py:422-440`). The
   crop is now ONE MODULE, so that ring is *the rest of the same module* — the
   threshold silently changed from "hotter than neighbouring modules" to "hotter
   than its own body". A healthy module clears 2 °C on busbars and frame edges
   alone; hence p50 = 7.08 °C on modules that are probably fine. **IEC TS 62446-3
   ΔT is module-vs-neighbouring-module.** The baseline should be the row's median
   module temperature, not an intra-module ring. This is the most likely single
   cause of the 58%, and it is a consequence of cropping — the ring was defensible
   on an ortho.
2. **ΔT max = 230.92 °C is not physically possible.** No panel is 231 °C above its
   own baseline. Suspects: `crop_to_array`'s `BORDER_REPLICATE` at frame edges, a
   crop overlapping sky/horizon, or a radiometric artefact surviving `_celsius`.
   Whatever it is, it is not a hotspot, and it is currently a delivered `delta_t_c`.
3. **Confidence is unused.** p90 = 0.42 means a confidence gate at even 0.5 would
   drop everything. Either the head's confidence head is uncalibrated (likely — it
   is trained on IRSAD's weak MAD-thresholded masks) or it is telling the truth and
   we are ignoring it. The gold set decides which.

### Bug found by running it (fixed in part 2)

Frame `DJI_20260120153858_1157_T` — 0.73% panel, essentially bare desert — produced
**65 "modules"**. The segmenter emitted three slivers 8.9–12.2 px deep against a
real row's ~54 px; all cleared `MIN_ROW_AREA_PX`, and being the only blobs in frame
they **set the median themselves**. Pitch collapsed 54 → 5.6 px and a 190 px sliver
was sliced into 34 modules. Speckle became inventory.

Root cause: the pitch derivation was purely **self-referential** — it asks the blobs
how deep a row is and the blobs answer. That tolerates *some* rows being wrong and
fails completely when *none* are right, which is precisely the bare-desert case.
Fixed with the one absolute anchor available: at 4.4 cm/px a 2.28 m module is
~51.8 px, so an 11 px blob is not a row (bound 0.5–1.6× expected; real rows measure
0.99–1.29×). The pitch is still **derived** from the mask — 27.3 px measured vs ~26
predicted from GSD, and the mask is the more accurate of the two — the GSD only
*bounds* it. Generalises: the bound also refuses a 2-up portrait tracker (~2.0×)
rather than silently slicing every module at twice its width.

### Known limits, recorded not solved

- **Phase is not aligned.** Subdivision starts at the row's end, not at a true
  module boundary, so a crop can straddle two modules — and HotspotUNet was trained
  on *centred* single modules. Visible as drift along the row in `module_boxes.png`.
  Fixable by cross-correlating the row's intensity profile against a comb of
  period = pitch. **Not done, and it plausibly contributes to the 58%.**
- **Uniform pitch is assumed** — real rows have gaps, end-of-row hardware, and the
  site plan's interior O&G pads.
- **Soiling still runs full-frame on rjpeg** (open question 3 is still open).
- **Coverage is still not a reported number** (open question 4). A module the
  segmenter misses is un-inspected and cannot appear in any count.

### Behaviour change

An rjpeg frame with **no usable segmenter now SKIPS hotspot** rather than falling
back to full-frame. That fallback is not a degraded mode, it is a measured wrong
answer. Emitting nothing is honest; emitting 24k confident falsehoods looks like a
working detector.

## Related

- `panel-segmentation-gap-2026-07-15.md` — the finding that forced this; option 5 chosen
- `gold-set-arc-2026-07-15.md` — blocked until Phase 3; its design already assumes per-module
- `r1-permian-validation-runbook-2026-07-14.md` §5 — the run that exposed it
- `ml/cards/solar/thermal/hotspot_unet.md` — documents the single-module-crop input distribution
- `docs/templates/candidate-promotion-checklist.md` — binding for any new `-candidate.pt`
