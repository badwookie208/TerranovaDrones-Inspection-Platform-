# Crop-to-module → classify — the architecture the detector always needed

**Status:** **AS-SHIPPED.** The architecture landed, and as of 2026-08-02 the
segmenter it depends on has been retrained, measured against real ground truth and
promoted. What remains is not engineering — it is one human adjudication.
**Opened:** 2026-07-15. **Last updated:** 2026-08-02. **Domain:**
`ml/inference/solar/thermal/`, `ml/training/solar/thermal/`, `tnv/detect.py`.

---

## STATE AS OF 2026-08-02 — read this block first

**Served:** `module_segmenter-0.2.0-candidate` (#498), alongside #497 (multi-corpus
trainer + honest eval harness) and #499 (ground-gate shadow fix). All merged; zero
open PRs.

**On the 9 block-072 frames held out of training, scored through `segment()` at 0.6:**

| | 0.1.0 | **0.2.0** |
|---|---|---|
| IoU | 0.548 | **0.806** |
| recall | 0.613 | **0.959** |
| precision | 0.839 | 0.835 |
| recall **inside** operator-marked faults | **0.302** | **0.954** |
| → at a fault it finds | 45% as much panel | **99%** |

🟢 **The fault blindness is closed — that was the binding constraint on the whole
detector.** A fault the segmenter never emits is invisible to every head at every
threshold, and no threshold change can recover it.

🟢 **What it had been costing, from the block-072 A/B** (same 1,455 frames, same code,
checkpoint the only difference): **20.5 → 51.7 modules examined per frame**, against a
true **~110**. Every head, the loss model and the review queue had been computing over
roughly **a fifth of the array**. Hotspot flag rate 0.66% → **1.33%**, i.e. into the
**1–3%** band a real site runs — the old model was *under*-flagging because it was
barely looking.

⛔ **THE ONE OPEN QUESTION, and code cannot answer it.** Newly-recovered modules flag
at **2.59%** against **1.18%** for modules both versions found, and the shared set is
*exactly flat* — so 100% of the increase is composition. Either those modules are
enriched in real faults (the designed effect: what 0.1.0 missed is disproportionately
faulty) or they are a new false-positive source. The 4 operator-marked regions are not
exhaustive ground truth and cannot arbitrate it.

### Recall on 36 operator-confirmed faults — measured in PIXEL space (2026-08-02)

⚠️ **Every earlier recall figure for this arc went through a lat/lon round-trip and is
wrong** — it scored whichever crop sat nearest a mis-projected point. Re-measured with
the operator's marks located in frame pixels, through the real production gate:

| class | kept | below_floor | no_detection | other |
|---|---|---|---|---|
| **baddiode (11)** | **6** | 2 | 1 | 1 reflection, 1 ground |
| hotspot (15) | 0 | **11** | 4 | |
| deadstring (7) | 0 | 0 | **7** | |
| reversepolarity (3) | 1 | 2 | 0 | |
| **total (36)** | **7** | 15 | 12 | 2 |

*(strict = nearest crop only; best crop within one module gives 9/36.)*

🟢 **The head FIRES on 22 of 36 (61%)**, and **bad diodes are the strongest class at 6 of
11 kept**. The earlier "1 of 36" and "9 of 11 bad diodes produce nothing" are both
retracted — artifacts of the projection, not of the detector.

🔴 **What stops the rest is the IEC 10 K single-cell floor, not detection.** 15 findings
are declined there; hotspots are 11 of them, with real ΔT of **2.7–9.1 K** — genuinely
sub-threshold, so the platform is declining them CORRECTLY. Detections that clear the
floor run ΔT 10.0–18.4 K (median 11.8).

🔎 The 12 `no_detection` are **7 dead strings** — HotspotUNet segments hot regions
*within* a crop, so a uniformly hot module offers no internal structure. That is by
design; the uniform-warm post-pass is what catches them (4/4 on the marked faults).

⇒ **The binding constraint is the IEC floor, not head recall** — the same conclusion the
July gold-set re-run reached by a different route. **`-prod` is DATA-blocked: it needs a
block with separable ≥10 K defects.** ⛔ Do not lower the bar.

⏭️ **NEXT: the blinded adjudication set, already built.**
`D:\DCIM\block072_adjudicate_v5\` — 22 cards, three shuffled and indistinguishable
classes (12 new-only / 6 shared / 4 known-real controls), `_key.csv` sealed until the
verdicts are in. The controls are a check on the CARD, not on the operator: if known
faults come back "not real", the format is broken and no verdict counts. ~30–45 min.

⚠️ **Two asks that need a FLIGHT, not a commit:** a deliberate **transit capture** so
July bare ground can be tested at all (these flights start and end on-array, so every
negative we hold is January), and an **oblique or second-heading pass** over flagged
regions — the field's answer to specular glint is acquisition geometry, not a
post-hoc filter, and a nadir lawnmower survey has too little angular diversity for any
specular test to work.

✅ **Open question 4 (coverage) CLOSED 2026-08-02** — #501 added the measurement, #502
the absolute reference and the warning. Both the refuted flight-relative design and the
wide-band calibration are recorded under Q4, so neither gets re-derived.

📌 **Method note worth carrying forward.** Conclusions in this arc that were wrong on
first measurement and were caught only by a control: the crop-size story (my harness
had the ground gate failing open), the green-vegetation story (0.0% of ground pixels
actually read as green), and the v5 card layout (the subject box was buried under
another overlay). Each is corrected in place below rather than quietly rewritten.

---

## The decision

**Production solar detection becomes: segment modules → crop each module →
classify the crop.** Not: run a full-frame U-Net and mask afterwards.

This is option 5 of [`panel-segmentation-gap-2026-07-15.md`](panel-segmentation-gap-2026-07-15.md), chosen over the cheap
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

**Phase 4 — NOW the gold set is informative.** [`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md) unblocks:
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
   **🟡 STILL OPEN 2026-08-02, and now precisely scoped.** With the segmenter fixed the
   excuse is fully spent: the mask is no longer the limiting factor (recall 0.959, and
   0.954 at faults). What the hotspot head does with a *correct* crop is exactly what
   the v5 blinded adjudication set measures. **Note what did NOT happen:** the flag
   rate on modules both segmenters found is unchanged (1.18% → 1.18%), so a better mask
   bought no per-module improvement — as predicted, it removed the excuse only.
3. **What happens to the soiling + pattern scaffolds?** They produced 12,030 of 24,462
   detections. Are they in scope for crop-to-module, or should they be disabled until
   they are real models? Running scaffolds in production at all deserves a decision.
   **✅ SOILING RESOLVED 2026-07-25 (#438):** suppressed on the per-frame rjpeg path
   (kept on the validated-ortho path) — soiling is an array-population/visible-domain
   signature that no per-frame threshold can separate from row-edge / irradiance /
   emissivity confounders; see the dated entry below. **Pattern** is a `-scaffold` that
   `_get_head` already skips (no weights), so no separate decision is needed until it
   has real weights.
4. **How is a missed module surfaced?** A module the segmenter misses is silently
   un-inspected and cannot appear in any defect count. Coverage ("we inspected N of M
   modules in frame") probably needs to become a first-class, reported number — this is
   the same class of problem as the gate gap.
   **✅ RESOLVED 2026-08-02 (#501 measurement + #502 alarm), with its limits named.**
   The A/B measured the shipped segmenter examining **20.5 modules per frame against a
   true ~110** — an ~81% silent miss that appeared in **no** output field and was
   invisible until two checkpoints ran side by side. `detect_summary.json` now carries
   a `coverage` block: `panel_area_fraction`, `cropped_area_fraction`, an
   `expected_panel_area_fraction` from the site's own nameplate
   (`capacity_mw / module_w_dc` x module footprint, over the flight's bounding box),
   and a `coverage_warning` outside a wide 0.4–2.5 band.

   ⛔ **A flight-RELATIVE rule was tried first and REFUTED** — "flag frames far below
   the flight median" fires **8/50 under the broken segmenter and 8/50 under the good
   one**, because the under-masking is uniform and the median moves with it. It is
   structurally blind to this failure. Do not retry it.

   ⚠️ **The band is wide because the reference is coarse, and that was measured too.**
   The nameplate expectation agreed to 2% on one flight segment — luck. Across the
   three 2026-07-31 segments of block 072 the same nameplate gives 0.343 / 0.230 /
   0.534 (a **2.3x swing** driven by how much ground each path enclosed) while measured
   fill holds at 0.275–0.353. Good runs span **0.63–1.54**; the broken segmenter lands
   at **0.13–0.29**. The gap is real, the precision is not, and the band does the work.
   Calibrated on 3 good runs of ONE block; it warns and never gates.

   🔴 **What is still NOT knowable per run, and is stated in the emitted JSON:** panels
   the mask never found (that is segmenter RECALL, needs ground truth via
   `scripts/eval_module_segmenter_vs_truth.py`), and DISTINCT modules — without RTK the
   per-frame GPS scatter (1-3 m) exceeds the 1.13 m module pitch, so every count here is
   module-FRAME observations. "We inspected N of M modules" remains unachievable as
   literally worded; what exists is an absolute smell test that a uniformly
   under-masking run can no longer pass silently.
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

### ❌ CORRECTION 2026-07-16 — the "#1 lead" above was WRONG, and the real cause is worse

**What I claimed:** that `HOTSPOT_DELTA_T_MIN_C = 2.0` gating against an *intra-module
ring* was the likely single cause of the 58%, because the crop made the ring "the rest of
the same module" instead of "neighbouring modules".

**Tested it.** Added an injectable baseline to `predict`, computed each module's ΔT
against **the median module in its own row** (a real IEC-style neighbour population), and
re-ran the same 61 frames:

| | ring baseline | row-median baseline |
|---|---|---|
| flagged | 58.0% | **59.2%** |
| ΔT p50 | 7.08 °C | **7.21 °C** |
| ΔT max | 230.92 °C | **230.68 °C** |

**Refuted.** The change is now reverted. Two things were wrong with the claim:

1. **The ring was RIGHT.** IEC TS 62446-3 measures a *cell-level hotspot* against the
   module's **own** operating temperature — which is what the ring approximates. The row
   median is the correct reference for *module-level* anomalies (bypass diode, PID, string
   outage), which this head does not detect. My "fix" compared a module's **max pixel** to
   the row's **median module** — apples to oranges, and not a defined IEC quantity.
2. **~7 °C is just the within-module spread.** Measured over all crops: median 36.23 °C,
   max 43.22 °C. **Every module on the site has a ~7 °C gap between its hottest pixel and
   its typical temperature**, healthy or not — because `peak_temp` is a MAX over thousands
   of pixels and any baseline is a *typical* value. Both baselines give ~7 °C for exactly
   this reason. A 2.0 °C gate cannot see past it.

Also refuted along the way: **ground contamination at crop edges** (the rim is *colder*
than the core, p50 −1.48 °C — it is the inter-module shadow, not desert) and **"the model
never saw negatives"** (IRSAD training is **91.4% all-zero masks**).

### ❌❌ RETRACTION 2026-07-16 — my "actual root cause" was ALSO wrong (my harness bug)

**I claimed:** HotspotUNet "fires on everything", per-module precision = the base rate,
zero module-level information, reproducible on IRSAD's own val. **That was an artifact of
my own test harness.** I called `model.forward()` with the **raw npz array**, skipping the
normalisation `predict()` applies. Fed raw input the model saturates — logit *minimum*
`+1.83`, every pixel "hotspot" — which is not a property of the model, it is a property of
feeding it an input it never sees in production. The tell was there and I ran past it: the
result was *identical* at threshold 0.9999 and a 1024-px minimum blob, and it contradicted
the card's own 4.07%. **A number that confirms the prior is the one to distrust.**

Two wrong root causes in a row, both of them mine. What follows is measured with the
preprocessing the model actually receives.

### ✅ THE SWEEP, DONE CORRECTLY — 999 IRSAD held-out val chips, scored per MODULE

Base rate 31.3% (313 defective / 686 healthy). **A detector that fires on everything scores
precision 31.3%, recall 100%, F1 47.7%** — that is the number to beat.

**as-served** — `(x - median) / (1.4826*MAD)`, what `predict()` does:

| thresh | min_px | fires on healthy | recall | precision | F1 |
|---|---|---|---|---|---|
| 0.5 | 4 | 18.4% | 53.7% | **57.1%** | **55.4%** |
| 0.9 | 4 | 18.2% | 53.4% | 57.2% | 55.2% |
| 0.999 | 256 | 16.2% | 47.0% | 57.0% | 51.5% |

**Findings:**
1. **The model has real but weak skill** — F1 55.4% against a fire-on-everything baseline
   of 47.7%. It is *not* information-free. My retracted claim was wrong.
2. **The threshold is NOT the lever.** From 0.5 → 0.999 F1 moves 55.4% → 54.6%; precision
   is pinned near 57% across four orders of magnitude of threshold and 2.5 of blob size.
   **There is no operating point that buys usable precision.** The sweep answers its
   question: tuning cannot save this checkpoint. Retraining is the only route.
3. **~57% precision / ~54% recall is not a product.** Every other flagged module is healthy,
   and it misses half the real ones.

### 🔴 A REAL BUG, found while fixing my own — TRAIN/SERVE PREPROCESSING MISMATCH

`hotspot_train.py:98` feeds `image - image.mean()`, under a comment saying it mean-subtracts
*"so the input distribution matches the `HotspotUNet.predict` adapter's pre-normalisation
step."* **It does not match.** `predict()` computes `(x - median) / (1.4826*MAD)` — a
different centre **and** a per-chip rescale the trainer never applies.

The same val chips, fed **as-trained** (mean-sub):

| | as-served (median+MAD) | as-trained (mean-sub) |
|---|---|---|
| pixel fp_rate on healthy @0.5 | 0.68% | **3.65%** |
| fires on healthy (module) | 18.4% | 70.7% |
| recall | 53.7% | 98.4% |
| precision | **57.1%** | 38.8% |

**The card's reported 4.07% reproduces on the as-trained arm (3.65%) and not on the served
arm (0.68%) — so the published evaluation measured the training path, not the production
path.** Every number in that model card describes a preprocessing pipeline production does
not run.

Note the twist: **serving is the better of the two** (57.1% vs 38.8% precision) — the
mismatch is not why the model is weak, and "fix the mismatch" is not a free win. But a card
whose metrics were computed through a different input transform than the served one is not
evidence about the served model, whichever direction it errs.

### What this leaves standing

- **The card's headline `f1 = 0.734` is `positive_classes_only`** — computed only over chips
  that already contain a defect, so **it cannot see a false positive on a healthy module by
  construction**. Still true, still a real gap: the honest as-served number is **F1 55.4% at
  57.1% precision**.
- **The card's fp_rate is a PIXEL rate; the product consumes a MODULE verdict** (`any blob
  >= HOTSPOT_MIN_PIXELS`, and `HOTSPOT_MIN_PIXELS = 4`). Still true, still a real gap.
- **`-prod` needs a module-level metric, measured through `predict()`.** A number computed
  in a unit the product does not consume, through a transform the product does not run, is
  not a safety property.
- **The 58% Permian flag rate is still UNEXPLAINED.** As-served fires on 18.4% of *healthy
  IRSAD* modules; Permian flags 58%. Permian is out-of-distribution (different site, camera,
  climate, sun angle) and **we have no labels there** — so its true precision is unknown.
  **The gold set is the blocker again.** I was wrong to say it wasn't.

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
- **Soiling is now SUPPRESSED on the rjpeg path** (#438, 2026-07-25) — kept full-
  strength on the validated-ortho path. See the dated entry below; open question 3's
  soiling half is resolved.
- **Coverage is still not a reported number** (open question 4). A module the
  segmenter misses is un-inspected and cannot appear in any count.

### Behaviour change

An rjpeg frame with **no usable segmenter now SKIPS hotspot** rather than falling
back to full-frame. That fallback is not a degraded mode, it is a measured wrong
answer. Emitting nothing is honest; emitting 24k confident falsehoods looks like a
working detector.

## ✅ 2026-07-25 — soiling suppressed on the rjpeg path (#438); FP cleanup lands

The detector-quality false-positive sweep on the real permian-r1-full flight
(1,973 R-JPEG frames) is now complete for the rjpeg path:

| stage | total | soiling | hotspot |
|---|---|---|---|
| pre-cleanup (full-frame) | ~52,126 | — | — |
| crop-to-module + gates (#432–#436) | 6,342 | 6,019 | 323 |
| empty-mask fix + segmenter thr 0.6 (#437) | 5,368 | 5,076 | 292 |
| **soiling path-split (#438)** | **292** | **0** | **292** |

**Decision (owner, 2026-07-25):** suppress the soiling head on the per-frame rjpeg
path rather than tune its `SOILING_*` thresholds. Rationale (field-technician +
cv-ml): on a single 640×512 frame soiling's broad low-magnitude residual is thermally
indistinguishable from row-edge convection, irradiance-across-tilt, and view-angle
emissivity gradients — the classes overlap in the 1-D residual space, so **no
threshold separates dust from the confounders**. The #437 empty-mask fix removed only
the bare-desert soiling (~943); the surviving 5,076 came from the panel-present path,
confirming a threshold could not have carved them out. With no soiling ground truth on
this flight, threshold-tuning would drop the count cosmetically but could not be shown
to keep *real* soiling. Real soiling is an ortho / soiling-ratio product (IEA PVPS
T13-10), not a per-frame thermal quantity.

**Mechanism:** a hard modality gate at the `detect()` call site keyed on `source_type`
(`_SOILING_ENABLED_ON_RJPEG = False`), mirroring the hotspot head's rjpeg skip. The
`SOILING_*` thresholds and `soiling_detector.py` are **unchanged** — the validated-
ortho path is provably identical (its regression guard `tests/test_soiling_panel_mask.py`
is untouched). `detect_summary.json` records
`heads_suppressed={"soiling":"rjpeg_frame_unsupported"}` so `by_head_key.soiling==0`
reads as policy, not a regression.

**Result:** the 292-hotspot review queue is adjudicatable without soiling drowning it.
This closes the soiling half of open question 3. The hotspot 58%-flag-rate problem is
unchanged and remains gold-set-blocked (see the Phase 3b outcome above) — this arc
removed soiling noise, it did **not** make HotspotUNet trustworthy.

## ✅ 2026-08-02 — the segmenter retrain harness (#497); the ablation that saved it

The segmenter's first ground-truth score was pinned in #496 (33 operator-marked July
frames): **IoU 0.559 / recall 0.623**, with recall **inside** marked faults at
**0.386** against **0.671** elsewhere. High precision, poor recall, worst exactly
where a fault is — which is what training on a corpus that is 83% January and
contains no module above 6.1σ predicts.

#497 is the harness for fixing that. **No model is promoted in it.**

- `train()` now takes a **list** of corpus roots with `val_root` separate, so
  training can draw on both corpora while the bar stays block-072-only.
- Epoch selection defaults to **last**, not best-val: the val split here is also the
  reported bar, and keeping the epoch that scores best on it is selecting on the
  test set.
- The driver no longer writes over the **served** checkpoint (`--out-name` defaults
  to a gitignored `*.new.pt`).
- `scripts/eval_module_segmenter_vs_truth.py` scores a checkpoint **through
  `segment()` at its served 0.6 threshold**, defaulting to `--frames val`. The
  trainer's in-loop metric thresholds raw logits at 0.5 on pre-normalised tiles — a
  different number for the same weights. It reproduces the pinned baseline to three
  decimals.

**The ablation is the finding.** Both arms 60 epochs, last epoch, through `segment()`
on the 9 held-out frames:

| | shipped 0.1.0 | block072-only | both corpora |
|---|---|---|---|
| IoU | 0.548 | **0.819** | 0.806 |
| recall | 0.613 | 0.927 | **0.959** |
| precision | 0.839 | **0.876** | 0.835 |
| recall inside faults | 0.302 | 0.949 | 0.954 |
| recall elsewhere | 0.675 | 0.922 | 0.960 |
| January val IoU | 0.882 | **0.387** | 0.870 |
| bare-ground frames painted | 0/4 | **4/4** | 1/4 |

🔴 **`block072_rows_v1` has ZERO bare-ground frames.** Trained on it alone the model
beats the July bar *and* paints panels onto **every** held-out bare-ground frame, up
to **55% of a frame** — the original desert-firing failure, resurrected, and
**invisible to a val split with no negatives in it**. Training on one corpus because
it is the newest and most relevant is the intuitive move and it is wrong here.

🟢 **The fault blindness closes:** at a fault the both-corpora model finds **99%** as
much panel as elsewhere, against the shipped model's **45%**.

**Three checks that could have made this fake, all run:**
1. **Ink leakage** — truth is drawn on the same JPEGs the °C is extracted from, so a
   model could learn to trace the pen. The °C arrays are **bit-identical** marked vs
   unmarked (max |ΔT| **0.0000 K** across 24k ink pixels), and re-scoring on the
   unmarked originals reproduces the numbers exactly.
2. **Train/val overlap** — zero; the eval reads the held-out list from the MANIFEST.
3. **Harness drift** — the new scorer reproduces the pinned baseline to 0.548 /
   0.613 / 0.839.

**The one honest regression, and its downstream size.** The both-corpora model paints
**1,334 px** (0.4% of a frame) on one of 4 held-out bare-ground frames where the
shipped model paints none. Measured through the consumer rather than judged on pixel
count: those become **2 blobs** past `MIN_ROW_AREA_PX`, **0** survive
`plausible_rows`, and therefore **0 module crops**. The GSD-anchored depth bound
absorbs it — which is what it was added for.

⚠️ **Untested: JULY bare ground.** The block-072 flights start and end on-array, so no
off-array frames exist on disk; the negatives above are January. Worth a deliberate
transit capture on the next flight.

### The block-072 detect A/B — what the platform does differently (2026-08-02)

Both arms: the same 1,455 R-JPEG frames, the same code, **only the segmenter
checkpoint differs**. Run in parallel from two git worktrees.

| | shipped 0.1.0 | retrained 0.2.0 |
|---|---|---|
| module observations | 29,834 | **75,290** (×2.5) |
| modules per frame | 20.5 | **51.7** |
| hotspot detections | 197 | 1,004 (×5.1) |
| **hotspot flag rate** | 0.66% | **1.33%** |
| uniform findings reported | 5 | 6 |
| largest uniform cluster | 26 modules | 48 modules |
| operator-marked regions covered | 3 / 4 | 3 / 4 |
| detections inside marked regions | 18 | 64 |

🟢 **Coverage is the story.** A frame at this altitude holds **~110 modules** (measured
2026-08-01). The shipped segmenter was examining **20.5**; the retrain examines
**51.7** — still conservative, but 2.5× closer to the truth. Everything downstream was
being computed over roughly a fifth of the array.

🟢 **The flag rate moves INTO the expected band.** 0.66% → **1.33%**, against the
**1–3%** a real site runs. The shipped model was *under*-flagging largely because it
was barely looking.

🔴 **But detections grew ×5.1 while coverage grew ×2.5** — the per-module flag rate
doubled, so this is not simply "more modules examined". Two readings remain open:
crops now cover whole modules rather than their centres (more area, more chance of a
hot region), or the recovered edges bring in ground-coupled pixels. **Not resolved.**

**RESOLVED 2026-08-02 — the flag-rate doubling is COMPOSITION, not degradation.**
40 frames, both segmenters, every crop routed through the production
`_gated_module_verdict`:

| crop set | n | flag rate |
|---|---|---|
| shared (both arms) | 509 | 1.18% -> **1.18%** (exactly flat) |
| **new-only (0.2.0 recovered it)** | 1,773 | **2.59%** |
| lost (0.1.0 only) | 176 | 1.70% |

**The increase is ENTIRELY composition.** New-only crops are **78% of all crops** and
flag at **2.2x the shared rate**, while the shared set does not move at all. The mask
change does NOT make previously-found modules flag more.

⚠️⚠️ **CORRECTION of my own first answer.** I initially reported shared 1.38% ->
1.77% and attributed the rise to crops being 1.75x larger. That was an artifact of MY
HARNESS: I passed `vis_crop=None` to `_gated_module_verdict`, which **fails open on
the reflection AND ground gates** -- i.e. I measured a candidate false-positive
mechanism with the test for it switched off. Worse, my second attempt passed the wrong
argument to `warp_visible_to_crop` and a bare `except Exception` swallowed the error
and silently restored fail-open, so two consecutive runs reproduced the wrong number
byte-for-byte and looked like confirmation. The tell was that `ground` never once
appeared in the drop-reason histogram. With the gates genuinely running (`ground` = 4
and 12) the crop-size effect vanishes completely.

Two expectations DROPPED on measurement: (a) "new crops are frame-edge junk" -- edge
crops fall **53.9% -> 31.1%** and new-only are only 26.3% edge, so the new mask is MORE
interior; (b) "the extra flags are weak" -- dT distributions are near-identical
(p10 10.2 -> 10.5, p50 13.3 -> 14.2) and new-only crops supply ~86% of the new arm's
detections, so they are the same strength.

⚠️ **STILL OPEN: why the newly-found modules flag 1.8x more.** Either they are
**enriched in real faults** -- the designed effect, since 0.1.0's recall inside marked
faults was 0.302 vs 0.675 elsewhere, so what it missed is disproportionately faulty --
or they are **intrinsically harder modules** yielding more false positives. Reading 1
has the stronger prior but is NOT proven here, and the 4 marked regions are not
exhaustive ground truth so they cannot arbitrate. **Resolution is operator
adjudication of a sample of new-only detections.**


🔴 **The growth is NOT concentrated where the confirmed faults are** — in-region
detections rose ×3.6 against ×5.1 overall. **This A/B therefore supports no precision
claim in either direction**: the 4 marked regions are not exhaustive ground truth for
the block (it also carries hotspots and diodes elsewhere), so "spread out" is not the
same as "false".

⚠️ **Region 4 (34 × 8 m) is missed by BOTH arms** — a pre-existing gap, not a
regression introduced by the promotion.

⚠️ **Counts feed the loss model.** A ×5.1 detection count and a ×1.85 largest-cluster
size move reported annual loss materially. Nothing publishes (`-candidate` ⇒
unpublishable), but any figure quoted from a pre-0.2.0 run is not comparable to one
taken after it.

⚠️ **Harness note, recorded because it nearly became a finding:** the first run of the
comparison reported **0 detections in every fault region, for both arms**. That is
impossible — the shipped arm is known to cover those regions — and the contradiction
is what exposed it: the extractor guessed at nested geometry keys while the records
carry bare top-level `lat`/`lon`. "Both arms score zero" reads like a discovery and
was a bug.

### ⛔ RETRACTED 2026-08-02 — the ground gate is NOT blind at this site

I looked at the RGB panels on the v5 adjudication cards, saw green vegetation between
the rows, and reasoned that `is_ground_crop` must fail open on it: the rule needs
OpenCV hue in **[5,35]** (tan/brown) and green sits at 40-80, so it cannot fire on
vegetation *by construction*. That is true as a statement about the rule, and it was
the wrong conclusion about this site. Measured over 24 frames:

| | |
|---|---|
| ground pixels reading as GREEN | **0.0%** |
| ground pixels reading as DIRT | 67.3% |
| neither (dark / inter-row shadow) | 32.6% |
| **pure-ground crops rejected by `is_ground_crop`** | **287 / 316 = 90.8%** |
| median dirt-rule coverage on those crops | 86.2% (Mode 1 needs 55%) |

Test 2 is the one that counts: real module boxes slid perpendicular into the row gap
and kept only when the panel mask says they hold **no panel at all**, then handed to
the real gate. It rejects **90.8%** of them.

**What I mistook for green is olive/khaki dry growth over tan soil, and hue 35 is
already yellow-green — so it lands INSIDE the gate's window.** The RGB panel looked
green to me; the pixels are not.

⚠️ **This does NOT clear the risk for [[multi-site-generalisation]], it relocates
it.** The 0.0% green figure means the vegetation case is **untested here, not safe**:
the hue cliff at 40-80 is real and a genuinely green site (Galloway OH) would still
walk straight through the gate. What changed is that block 072 is not an instance of
it, so this cannot be a contributor to the flag-rate increase.

🔎 **Residual worth keeping:** 9.2% of pure-ground crops (29 of 316) survive the gate,
and 32.6% of ground pixels are "neither" — the inter-row SHADOW, which is too dark to
clear `V >= 100`. A crop dominated by shadow rather than sunlit dirt does not reach
the 55% threshold and is not rejected. That is a shadow blind spot, not a vegetation
one.

### ✅ FIXED 2026-08-02 — the shadow blind spot

A second, dimmer dirt band with the **same hue window**, relaxing only saturation and
brightness and stopping short of black (`_GROUND_SHADOW_SAT_MIN=30`,
`_GROUND_SHADOW_VAL_MIN=25`).

⚠️ **Not a blanket lowering of the V floor.** That floor exists because hue is
meaningless in a near-black pixel and module GLASS is dark too. Measured at V<100 the
populations overlap badly — dark glass median hue 114 vs dark ground 50, but their
10–90 ranges nearly coincide, and the best available rule recovers only **28.8%** of
dark ground while catching **7.6%** of dark glass. That is a weak separator, so the
band is deliberately narrow and the decision was made on CROP-level controls, not on
the pixel rule:

| control | today | + shadow band |
|---|---|---|
| crops verified 100% GROUND → rejected | 90.8% | **97.2%** |
| crops verified ~100% PANEL → rejected | 0.5% | **0.5%** (unchanged) |

The second row is the one with teeth and the reason this shipped: **a wrongly
rejected module is an UN-INSPECTED module** — it emits no detection and cannot appear
in any count of what went wrong. The band is licensed only because that number did
not move. If a later change lifts it, revert rather than retune.

🔬 Also re-confirmed the standing ban on a temperature-based ground test, from the
opposite direction: operator-CONFIRMED faults sit **further below** their frame's
module median (−11.2 K) than ordinary detections do (−2.9 K). "This crop reads cold"
is as much a signature of a real defect as of shadow, so it cannot be used to reject.

Tests are mutation-checked: removing the black floor, or dropping the hue window (a
blanket V relaxation), both fail the suite.

⏭️ `module_segmenter` had **no model card** at all; the promotion writes it.

## Related

- [`panel-segmentation-gap-2026-07-15.md`](panel-segmentation-gap-2026-07-15.md) — the finding that forced this; option 5 chosen
- [`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md) — blocked until Phase 3; its design already assumes per-module
- [`r1-permian-validation-runbook-2026-07-14.md`](r1-permian-validation-runbook-2026-07-14.md) §5 — the run that exposed it
- `ml/cards/solar/thermal/hotspot_unet.md` — documents the single-module-crop input distribution
- `docs/templates/candidate-promotion-checklist.md` — binding for any new `-candidate.pt`
