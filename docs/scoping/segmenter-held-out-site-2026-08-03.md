# Getting `module_segmenter` its held-out site — without a second flight

**Status:** ⛔ **P1 RUN 2026-08-03 — NO-GO. This route is CLOSED.** The Mendeley corpus
cannot serve as the segmenter's held-out site. See "P1 result" below before reading the
plan, which is retained only for its reasoning.
**Date:** 2026-08-03. **Domain:**
`ml/inference/solar/thermal/models/module_segmenter.py`,
`ml/eval/solar/thermal/`, `_external/mendeley_pruthviraj_82vzccxb6y`.

## ⛔ P1 result — NO-GO, and the metrics nearly hid it

The label-free probe ran the shipped 0.2.0 segmenter at threshold 0.6 over all 277
Mendeley frames, with the 41 block-072 stratum-A renders as an in-distribution
reference. Both fed as rendered greyscale PNGs under the same 1–99 percentile stretch
the segmenter normalises with, so only geometry differs.

**Every aggregate said PASS:**

| metric | Permian (in-dist) | Mendeley (held-out) | reads as |
|---|---|---|---|
| frames with zero rows found | 0 / 41 | **0 / 277** | fine |
| frames >60% painted (the bare-ground failure) | 0 / 41 | **0 / 277** | fine |
| row components per frame (median) | 4 | **5** | fine |
| panel-fill fraction (median) | 0.325 | 0.063 | "fewer panels in frame"? |

**The imagery said BROKEN.** Overlaying the masks: the panels are large, bright,
well-defined rectangular arrays occupying a substantial share of each frame, and the
mask lands in **irregular blobs that largely miss them** — patches on bare ground beside
the arrays, blobs straddling panel edges, amorphous shapes in panel interiors. It is not
tracing panel rows at all. The low fill is not "less panel in frame"; it is ~6% of the
frame marked in the wrong places.

🔑 **The lesson, which generalises past this memo: aggregate statistics on a segmentation
model are not evidence. Zero-empty-frames, zero-over-paint and a component count within
one of in-distribution would all have been reported as a PASS.** Only looking at the
overlay revealed it. Never conclude a vision model works from summary numbers alone.

### What the NO-GO does and does not prove

It does **NOT** prove the segmenter fails site-generality. This corpus is **336×256,
oblique, and a completely different array geometry** — large tilted tables filling much
of the frame, versus Permian's thin nadir strips at 640×512. `segment()` runs at **native
resolution** (pads to a multiple of 16, no resize), so a U-Net's fixed pixel receptive
field could account for the failure entirely.

⇒ This is exactly **open question 1 below, now answered: the geometry mismatch is
disqualifying.** The corpus cannot separate "different site" from "different framing", so
it cannot serve as the held-out-site evaluation in either direction.

### Revised path

The cheap route is closed. A valid held-out site for this segmenter needs **comparable
geometry** — nadir, similar GSD, similar mounting — not merely a different plant. That
means a customer flight at a second site, or a public corpus that happens to match the
capture profile. **`module_segmenter` remains the binding constraint on `-prod`, and it
is once again gated on data that does not exist yet.**

✅ The probe still paid for itself: it cost **zero operator time** and killed a
plausible-looking plan *before* anyone labelled 40 frames.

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

* ~~**P1 — unlabelled distributional probe**~~ ✅ **RUN 2026-08-03 ⇒ NO-GO** (see the P1
  result at the top). The eyeball step in this plan is what caught it; the measured
  distributions alone would have been read as a pass. **The "eyeball a contact sheet"
  line was the load-bearing part of this phase, not an afterthought.**
* ⛔ **P2 — DO NOT RUN.** Labelling ~40 Mendeley frames would spend operator time
  producing a number that cannot be interpreted: the geometry difference means a poor
  IoU would describe framing, not site-generality. **P1 existed precisely to prevent
  this, and it did.**
* **P3 — only if P1/P2 fail.** Retrain on public + synthetic, then re-evaluate. Sequenced
  last deliberately: it is the option that risks a good model.

## Open questions — two are load-bearing

1. ~~🔴 **Resolution and geometry mismatch.**~~ ✅ **ANSWERED 2026-08-03 by P1, and it is
   what closed this route.** Mendeley is 336×256 and oblique with large tilted tables;
   the M3T is 640×512 nadir with thin strips. `segment()` runs at native resolution
   (pads to ×16, no resize), so the pixel receptive field never sees a comparable row.
   The masks land as blobs that miss the panels. **The geometry difference is
   disqualifying** — a poor score here says more about framing than site-generality,
   exactly as feared, which is why it cannot be used to block *or* clear `-shadow`.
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
- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the labelling workflow P2 reuses
- `multi-site-generalisation` memo — scoped, and this is the cheap first probe of it
- ADR-0012 / ADR-0021 — the corpus's adoption record
