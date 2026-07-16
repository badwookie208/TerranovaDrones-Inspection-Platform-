# ADR-0032: Self-labelled Permian flights as the training source for `ModuleSegmenter`

- **Status**: Accepted
- **Date**: 2026-07-15
- **Domain**: Solar PV thermal — `ml/inference/solar/thermal/`, crop-to-module arc
- **Decision-makers**: Platform owner.

## Context

The crop-to-module architecture (`docs/scoping/crop-to-module-arc-2026-07-15.md`)
makes module segmentation a **hard prerequisite**: nothing detects until we know
where the modules are. Phase 0(b) decided the segmenter is a peer component, not a
detection head. This ADR records the corpus it trains on.

**This ADR deliberately departs from the ADR-0001 pattern**, and the departure is
the point. ADR-0001 adopted a *public third-party dataset* (IRSAD, MIT) and its
central question was **licence verification**. This corpus is the opposite: imagery
we captured ourselves, of **a customer's asset**, labelled by us. There is no
upstream licence to verify. The question is **provenance and what may be retained**,
so that is what this ADR records.

The model card's `-shadow` promotion criteria require "an ADR under `docs/adr/`
documenting dataset choice + license". For a self-captured corpus, **provenance
substitutes for licence** — the criterion is satisfied by recording where the data
came from, who owns the underlying asset, and what leaves the machine.

## Decision

Train `ModuleSegmenter` on **self-labelled panel-row masks derived from the two
2W Permian flights already in hand.**

### Source flights

| Flight | Date / local time | Thermal `_T` | Visible `_V` | Aircraft | AGL | Location |
|---|---|---|---|---|---|---|
| `DJI_202607141238_005_Create-Area-Route8` | **2026-07-14 12:47–13:10** (near solar noon, summer) | 1,973 | 1,973 | M3T, 640×512 | 30.566 m | 32.0996, −102.5968 |
| `permian 063` | **2026-01-20 14:23–~15:00** (low afternoon sun, winter) | 4,635 | **0 — THERMAL ONLY** | M3T, 640×512 | 32.071 m | 32.1116, −102.5648 |

⚠️ **The January flight carries no visible frames at all.** Verified 2026-07-15.
Three consequences, recorded so they don't surprise anyone:

* **Module segmentation is unaffected** — rows are labelled on the thermal render;
  the RGB pair was never part of this task.
* **The January flight cannot contribute to the gold set** (`gold-set-arc-2026-07-15.md`),
  which relies on the `_V` pair to distinguish a real hotspot from a bird, a rock, or
  debris. The gold set stays a July-only corpus.
* **`tnv ingest`'s pre-flight gate checks `_V`/`_T` parity** and would fail this flight
  outright (4,635 / 0). That is the gate working correctly for an O&M deliverable; it
  simply means this flight is training data, not an inspection.

Both are the **2W Permian Solar Project** (Ørsted; Andrews County, TX), different
blocks, ~1.3 km apart. Neither flight carried an RTK module.

**Using both is the load-bearing choice.** They differ in season, time of day, sun
elevation, tracker tilt, flight heading, and absolute temperature range:

* July: rows near-**horizontal**; scene **22.5 – 53.6 °C**, mean 40.3.
* January: rows **diagonal**; scene **−2.9 – 40.5 °C**, mean 22.4.

**A January panel is colder than July ground.** A segmenter trained on one flight
would be validated at exactly one sun angle and one thermal regime — the caveat the
crop-to-module memo flags as open Q6. Two flights do not make it site-general, but
they make it *season*- and *tilt*-general, which is the failure mode most likely to
bite first.

### Labels

* **Unit: semantic PANEL ROWS**, ~6 polygons per frame — not per-module instances.
  A frame holds ~180–250 modules at 4.4 cm/px; per-module labelling is ~10,000
  polygons and infeasible for a first pass. Module instances are recovered by
  **geometric subdivision** of each row along its long axis using the module pitch
  from Ørsted's site plan.
  * *Accepted risk*: subdivision assumes uniform pitch and needs care at row ends,
    gaps, and the interior O&G pads the site plan enumerates. Recorded as a known
    limitation, not a solved problem.
* **Tool**: **labelme** (`pip install labelme`, v7.0.4). Export → npz via an adapter
  written **against a real labelme export**, never against an imagined format — see
  "Anti-pattern" below.

  **Changed from CVAT on 2026-07-15, before any labelling happened.** CVAT was the
  owner's first call; then the machine turned out to have **no Docker and no WSL**, so
  self-hosting CVAT meant an install + reboot + `docker compose` before drawing a single
  polygon. The obvious shortcut — **cvat.ai's cloud — was rejected**: it would upload
  Ørsted's array imagery to a third-party SaaS while the very question this ADR leaves
  open is whether we may derive data from it at all. labelme is local, `pip`-installable,
  and is exactly the size of the job (61 frames × ~6 polygons).

  **Why the export shape matters here:** labelme writes **one JSON per frame, geometry
  only** — image data is embedded only with the opt-in `--with-image-data`, which we do
  **not** pass. That keeps the labels free of customer imagery, which is precisely what
  makes them the committable half of this corpus while the frames never are.

  Launcher: `Desktop/permian data/module-seg-labelling/LABEL-ME.bat` — pins
  `--labels labels.txt` (one class, `panel_row`), `--validate-label exact` (so a typo
  cannot invent a new class over a 61-frame session), and `--output labels/` (JSONs land
  beside the imagery, never inside it).
* **Labeller**: platform owner. Single labeller ⇒ **no inter-rater agreement**, so
  the ground truth's own quality is unbounded. Cheap mitigation available later:
  re-label a ~10-frame subset and measure agreement.

### Tile encoding — per-frame normalised, NOT absolute °C

Each tile is normalised to its own p1–p99 range before training.

**This is not a detail; it is the whole reason the corpus can span two seasons.**
Absolute-°C tiles hand the model the shortcut *"warm = panel"*, which holds in July
and **inverts in January**. That is the same temperature-shortcut the
panel-segmentation memo already rejects for masking — it would simply arrive via the
data format instead of a threshold. The mask must come from **structure**.

This **deviates from `adapt_irsad_to_npz.py`**, which emits °C-ish tiles. The
deviation is deliberate and is recorded here so nobody "fixes" the inconsistency.

### Data handling and provenance

* **The imagery is confidential customer data** — Ørsted's asset, captured under
  the engagement. The site plan is already kept out of the repo on the same basis.
* **Crops and renders are NEVER committed.** `scripts/export_gold_set_frames.py`
  enforces this with a hard refusal to write inside the working tree.
* **npz tiles are never committed** — consistent with the existing convention
  (`.gitignore:10-11` excludes `ml/training/**/data/**/*.npz`), and re-creatable
  from the SD card + adapter + seed.
* **What IS committed**: the mask polygons / MANIFEST.json, the adapter script, the
  trained checkpoint (~30 MB, per existing convention), the model card, and this ADR.
* **Corpus root**: `ml/training/solar/thermal/data/permian_modules_v1/{train,val}/`.

### Permission — what is established, and what is not

**Established (owner, 2026-07-15): the site manager gave permission to take the
photos.** That covers **capture** — site access and flying the asset. Both flights
were taken under it.

⚠️ **Capture permission is not the same question as derived-data rights**, and this
ADR must not blur them:

| Question | Status |
|---|---|
| May we fly the site and photograph it? | ✅ Site manager's permission |
| May we **derive a training corpus** from that imagery? | ⚠️ Not established |
| May we **retain and use a trained model** built from it, including at other sites? | ⚠️ Not established |

The distinction is not pedantry. A site manager can authorise a flight; **data-rights
and IP terms usually sit in the engagement contract**, and the person who authorises
site access is often not the person who can grant them. A model trained on Ørsted's
array is a **durable commercial asset derived from a customer's data**, and it
outlives the flight that produced it.

**This is the owner's business call, not a blocker this ADR imposes.** What the ADR
does is state the exposure plainly so it is a decision rather than an oversight:

* **Reversible today, expensive later.** The corpus is tiles + masks; the model is
  one ~30 MB checkpoint. Both are deletable now. Once a model trained on this data is
  in the production path and shaping customer deliverables, unwinding it means
  retraining and re-validating the whole detection chain.
* **The narrow ask that would close it**: written confirmation that imagery captured
  under the engagement may be used to develop and retain inspection models. One
  email, and this section becomes a citation.
* **If it cannot be obtained**, the corpus is re-sourceable — public PV segmentation
  datasets exist (none were evaluated here; in-hand real data from the target site is
  strictly better for a first pass), or a future flight over a site we control.

**This ADR records intent and handling. It is not a review of the engagement terms
and no part of it should be read as one.**

## Anti-pattern this ADR explicitly forbids

**Do not write the labelme adapter before a real labelme export exists.**

On 2026-07-15 this platform discovered that its entire DJI Terra ingest path —
parser, operator port, and shadow-comparison harness — had been built against a
fixture the repo itself labelled *"Synthetic Terra output fixture… a plausible DJI
Terra defect export"*. DJI Terra has no PV defect export and never did. Every test
passed. See `docs/scoping/terra-premise-correction-2026-07-15.md`.

The adapter is therefore sequenced **after** labelling, against a real export.
Green tests over an imagined format prove only that the code parses our imagination.

This applies to labelme exactly as it would have to CVAT: the tool changed, the rule
did not. "I know what labelme's JSON looks like" is the same sentence that produced
`terra_sample/`.

## Consequences

* Phase 1 is **gated on the owner's labelling time** (~2–3 h), not on code.
* The corpus is **two flights, one site, one aircraft, one operator**. A good
  validation number licenses "works on 2W Permian across seasons" — **not**
  "works on solar farms". That caveat belongs in the model card verbatim.
* If the engagement terms bar retention, this ADR is superseded and the corpus
  must be re-sourced (public PV segmentation datasets exist; none were evaluated
  here because in-hand real data from the target site is strictly better for a
  first pass).

## Related

- `docs/scoping/crop-to-module-arc-2026-07-15.md` — the architecture + Phase 0 decisions
- `docs/scoping/panel-segmentation-gap-2026-07-15.md` — why segmentation exists at all
- `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` — the public-dataset pattern this departs from
- `docs/templates/candidate-promotion-checklist.md` — binding for the eventual `-candidate.pt`
