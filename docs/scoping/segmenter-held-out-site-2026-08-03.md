# Getting `module_segmenter` its held-out site — without a second flight

**Status:** **SCOPED, not decided.** No code. **Date:** 2026-08-03.
**Domain:** `ml/inference/solar/thermal/models/module_segmenter.py`,
`ml/eval/solar/thermal/`, `_external/mendeley_pruthviraj_82vzccxb6y`.

## Why this is the only thing left

Measured 2026-08-03 from the platform's own output, not inferred. The publishability
gate checks **only model versions present in actual detections**
(`_build_unpublishable_reasons`, `for d in rich_records`), and every component of the
`+`-joined version string must end `-prod` — including the `segment:` upstream.

Across every real Permian run:

```
by_head_key      = {'hotspot': 197, 'pattern': 0, 'soiling': 0}
heads_suppressed = {'soiling': 'rjpeg_frame_unsupported'}
```

| component | blocks? | can Permian earn it? |
|---|---|---|
| `hotspot_unet` 0.4.0-candidate | yes | **Yes** — IRSAD-trained, so a Permian flight IS out-of-distribution |
| **`module_segmenter` 0.2.0-candidate** | **yes** | **No** — trained on `permian_modules_v1` + `block072_rows_v1`, both Permian |
| `uniform_anomaly` 0.1.0-candidate | only when it fires | has never emitted on any run to date |
| `pattern_classifier` scaffold | **no** — 0 detections | n/a |
| `soiling_detector` scaffold | **no** — structurally suppressed on the R-JPEG path | n/a |

⇒ **The segmenter is the single blocker Permian cannot resolve.** Two of five components
turn out not to participate at all, which narrows the whole `-prod` question to one model.

## 🔑 The reframe: the second site already exists, on this disk

The card says `-shadow` is *"gated on data that does not exist yet: a second site."*
**That premise is stale.** `_external/mendeley_pruthviraj_82vzccxb6y` is already in the
repo and already used for a cross-team hotspot evaluation (ADR-0021, and
`scripts/eval_solar_hotspot_mendeley_pruthviraj.py`):

* **277 greyscale thermal frames**, 336×256
* **7 capture folders across 2018–2019** — April, May, December, January, i.e. multiple
  seasons and sun angles
* A **different plant, different aircraft, different operator, different years** from
  anything in the segmenter's corpora

That is a second site by every property the card's `-shadow` criterion cares about —
*"one site, three flights, one aircraft, one operator, one labeller"* is exactly what it
is not. It was simply never considered for the segmenter because it arrived as hotspot
evaluation data.

## ⛔ Do not retrain. Evaluate.

The obvious move — retrain the segmenter on public data so Permian becomes out-of-
distribution, mirroring HotspotUNet — is the **expensive** one and it trades away
something real. The current segmenter scores **val IoU 0.90, P 0.95** and was verified
2026-07-25 (masks overlaid on frames, model run over the corpus) to be drawing tight,
correct boundaries. A retrain on a different corpus risks all of that to buy provenance.

**Evaluation buys the same eligibility and risks nothing.** A held-out-SITE *evaluation*
is what the criterion asks for — it does not ask for held-out-site *training*.

### The distribution shift that broke the hotspot head does NOT apply here

The IRSAD-trained hotspot head **overpredicts ~8× on this same Mendeley corpus**
(hotspot card, cross-team distributional result). The documented cause is
**chip-vs-ortho**: IRSAD chips are single-module crops, Mendeley frames are wide-aerial
multi-module field views.

**The segmenter has no such mismatch.** It is already a whole-frame model, and Mendeley
frames are whole frames. The single most likely failure mode for a cross-corpus transfer
here is therefore *already absent*. That does not make it work — it makes it worth
testing before assuming it won't.

## Phases

* **P1 — unlabelled distributional probe (cheap, no operator time).** Run the shipped
  0.2.0 segmenter over all 277 frames. Measure the panel-fill fraction distribution,
  row-count per frame, and the bare-ground false-positive rate the 2026-07-24 ablation
  trap exposed. Eyeball a contact sheet. **This is a go/no-go**: if the segmenter paints
  ground or finds no rows, stop here and the answer is a retrain after all.
* **P2 — label a held-out-site set (the operator step).** ~40 frames, row outlines in
  magenta, the same workflow and converter as the block-072 gold set. Yields real
  IoU/precision on a genuinely held-out site ⇒ the `-shadow` criterion, satisfied with
  data already on disk.
* **P3 — only if P1/P2 fail.** Retrain on public + synthetic, then re-evaluate. Sequenced
  last deliberately: it is the option that risks a good model.

## Open questions — two are load-bearing

1. 🔴 **Resolution and geometry mismatch.** Mendeley is 336×256; the M3T is 640×512. Row
   width in *pixels* therefore differs, and the segmenter's learned scale may not
   transfer. The folder name `Panels_left` also suggests **oblique** rather than nadir
   capture. **Measure both before labelling** — if the geometry is too different, a poor
   score would say more about framing than about site-generality, and would be the wrong
   reason to block `-shadow`.
2. 🔴 **Does one public corpus satisfy "a second site"?** It is one other plant, one
   other team. It removes "one site" but not "one dataset". Recommend recording the
   result as *held-out-site evidence from a public cross-team corpus*, and being explicit
   in the card that it is not the same as a customer's second site. **Do not quietly
   restate the criterion to fit the data available** — if the answer is that a real
   customer site is required, that is a legitimate answer and P1 still tells us whether
   the segmenter generalises at all.
3. **Licence and provenance.** ADR-0012 / ADR-0021 already cover this corpus for hotspot
   work; confirm the licence permits evaluation use for a second model before committing
   any derived metrics.
4. **No ground truth exists in the corpus.** P2's labelling is unavoidable; P1 is
   deliberately designed to be label-free so the go/no-go costs nothing.

## What this does NOT unlock

⚠️ **RTK still gates delivery, independently of every model stage.** Every Permian flight
carries `[rtk_gate] bypass = true`, and `rtk_absent_acknowledged` makes a run
unpublishable *by design* (anomaly counts are dedup-tolerance-dependent, ~15× swing on
R1). So even with every model at `-prod`, no Permian run can be delivered. **The RTK
module is a purchase, not a flight** — and it is the other structural blocker.

## Related

- `ml/cards/solar/thermal/module_segmenter.md` — the `-shadow` criterion this addresses
- `ml/cards/solar/thermal/hotspot_unet.md` — the 8× Mendeley overprediction precedent
- `gold-set-block072-2026-08-03.md` — the labelling workflow P2 reuses
- `multi-site-generalisation` memo — scoped, and this is the cheap first probe of it
- ADR-0012 / ADR-0021 — the corpus's adoption record
