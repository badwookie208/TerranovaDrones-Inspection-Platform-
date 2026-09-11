# Detecting a dead LBD — measured, and the ortho is not the blocker

- **Date**: 2026-09-10
- **Status**: scoped, **not built**. The cheap half works on data already on disk.
- **Prompted by**: the owner's profit ranking, which puts *dead LBD* first — a
  fault the taxonomy has no class for.
- **Related**: [`finding-identity-2026-09-09.md`](finding-identity-2026-09-09.md),
  [`multiple-faults-per-module-2026-09-10.md`](multiple-faults-per-module-2026-09-10.md), ADR-0033.

---

## The question

Can a thermal orthomosaic determine that an LBD is dead?

**Yes in principle — and it turns out not to be the blocker.** The ranking
signal is already recoverable from data on disk. What is missing is a
*decision*, a *count*, and a *ground truth*.

---

## 1. Why per-frame detection structurally cannot do it

`uniform_anomaly.py` documents its own limit:

> "A candidate covering every segmented module in each of its frames gets no
> opinion and passes on the rolling baseline alone — because that shape is ALSO
> what a real outage larger than the 21x17 m frame footprint looks like. The
> frame-filling '70-module outage' on block 072 is NOT rejected by this gate;
> the baseline discontinuity split is what removed it, **taking that location
> from 55 distinct modules to 2**."

A frame is 21 x 17 m. An LBD is **588 modules**. When the whole frame is dead
there is no live module left in view to reference against, so the detector
cannot separate *"everything here is dead"* from *"I have nothing to compare
to"* — and the pipeline then **shrinks** the event.

⇒ Measured consequence on block 072: the two dead LBDs are reported as **20
separate `module_outage` findings** of 11–70 modules each, every one
`(unaddressed)`. A class that says *one module* carrying a count of *seventy*.

---

## 2. ⭐ Zone aggregation already works, with no ortho

`sites/permian-block072-2026-07-31/lbd_zones.json` holds 15 as-built zones with
module counts and lat/lon bounds. Placing every delivered outage finding across
the three 072 segments into its zone:

| zone | findings | modules | capacity | % of zone |
|---|---|---|---|---|
| **12A072_LBD08** | 2 | 111 | 588 | **18.9%** |
| **12A072_LBD06** | 2 | 109 | 588 | **18.5%** |
| 12A072_LBD01 | 2 | 49 | 588 | 8.3% |
| 12A072_LBD07 | 1 | 50 | 672 | 7.4% |
| 12A072_LBD11 | 2 | 31 | 588 | 5.3% |
| LBD15 / LBD13 / LBD12 / LBD10 / LBD04 | 1 each | 18–21 | 532–672 | 2.7–3.4% |
| *(outside all zones)* | 11 | 265 | — | — |

**Two zones separate cleanly from the other eight — 18.5–18.9% against a
ceiling of 8.3% elsewhere, a 2.2x gap.** `site.toml` records that block 072
carries exactly **two dead LBDs**, recon-confirmed from the air on 2026-07-30.

✅ **CONFIRMED BY THE OWNER, 2026-09-10: the dead zones are `12A072_LBD06`
and `12A072_LBD08`** — exactly the top two. Now recorded structurally in
`site.toml`'s `[ground_truth]` block and pinned by
`tests/test_dead_lbd_zone_signal.py`.

| rank | zone | % of zone flagged | |
|---|---|---|---|
| 1 | 12A072_LBD08 | 18.9% | **confirmed dead** |
| 2 | 12A072_LBD06 | 18.5% | **confirmed dead** |
| 3 | 12A072_LBD01 | 8.3% | |
| 4-10 | ... | 2.7-7.4% | |

A **10.2-point gap** between the last confirmed zone and the first healthy one
— a 2.2x drop. Under a random-ranking null, P(both in the top 2 of 10 ranked
zones) = 1/C(10,2) = **0.022**.

⚠️ **WHAT n = 2 CANNOT SUPPORT.** Two positives on one site. It cannot estimate
recall — a third dead zone might have been missed and nothing here would show
it — cannot estimate precision at any threshold, and **must not be used to set
one**. It establishes that the signal is real. It does not say where to cut.

---

## 3. 🔴 The magnitude is the real defect, and the as-built already fixes it

A dead LBD is **100%** dead. The detector finds **18.5%** of one.

| | modules | annual loss |
|---|---|---|
| LBD06 as detected | 109 | $2,812 |
| LBD06 if fully dead | **588** | **$15,170** |
| LBD08 as detected | 111 | $2,864 |
| LBD08 if fully dead | **588** | **$15,170** |

**Under-reported: $24,663** — against the **$18,369** the three segments
currently report in total. The number would more than double.

⭐ **AND NO ORTHO IS NEEDED FOR THE COUNT.** Once a zone is judged dead, its
size is not a detection question: the customer's own DC schedule says 588. The
platform already parses that file. The count problem is solved by *deciding*,
not by *seeing more*.

---

## 4. ⛔ The blocker is that nobody wrote down WHICH two

`site.toml` says, in prose:

> "block 072 also contains a DEAD STRING, in addition to the 2 dead LBDs …
> RECON-TARGETED: 2 dead LBDs seen from the air 2026-07-30"

**Which two zones is recorded nowhere on disk** — not in `lbd_zones.json`, not
in a ground-truth file, nowhere structured.

⇒ **No LBD detector can be scored.** Precision and recall against "2 dead
LBDs" are uncomputable when the two are unnamed. This is the same shape as the
holdout: the evidence exists in a person's memory and the platform cannot use
it.

**This is step 0 and it costs a minute of the owner's time.** Everything below
is unmeasurable without it.

---

## 5. Where an ortho would actually help — and its state

An ortho would improve the **decision** in §2, not the count in §3: one
georeferenced mosaic gives contiguity and live modules *outside* the zone as a
reference, which is exactly what the per-frame gate lacks.

⛔ **Neither extractor exists.** Both are stubs, and they point at each other:

* `thermography/extract/substation/thermal.py::extract_thermal_ortho` →
  `raise NotImplementedError("… see solar.ortho.extract_tiles for the
  reference pattern")`
* `thermography/extract/solar/ortho.py::extract_tiles` — the pattern it names —
  is **also** a stub (`TODO: implement`, `raise NotImplementedError`).

The only thermal ortho on disk is a **100 x 100 px fixture covering 2 m x 2 m**
(`acme-energy-bighorn-2`), i.e. about one module. There is no real ortho for
any Permian block.

---

## Recommendation

**Do not start with the ortho.** In order:

1. **Record which two zones are dead** (owner, minutes). A `ground_truth`
   block naming the zones, in `lbd_zones.json` or `site.toml`. Nothing is
   measurable before this.
2. **Zone aggregation over existing detections** — §2 works today. Emit a
   zone-level record: `{zone, capacity, modules_flagged, fraction}`. No new
   model, no ortho, no new class. Score it against step 1.
3. **A zone-level decision + the as-built count.** If a zone is judged dead,
   price it at its as-built capacity, not at what the detector happened to see.
   ⛔ **This is a ~5x increase in reported loss and must be gated on the
   decision, not inferred from a threshold.** It also interacts with the
   per-module derate cap that [`multiple-faults-per-module-2026-09-10.md`](multiple-faults-per-module-2026-09-10.md)
   requires — a module inside a dead zone must not also be billed for its own
   hotspot.
4. **The ortho, only if step 2's separation fails on a second site.** Both
   extractors would need writing, and no real ortho exists to write them
   against.

### Open, and needing the owner

* **Which two zones.** Candidates from §2: `12A072_LBD06`, `12A072_LBD08`.
* **A `lbd_outage` class?** The taxonomy has `string_outage` and
  `module_outage` and nothing at circuit scale. Its `danger_rank` would also be
  needed — a dead LBD carries no current, so presumably 5 alongside
  `module_outage`, but that is the owner's call, not an inference.
* **Block 087 has no `lbd_zones.json`**, which is why all 20 of its outage
  findings print `(unaddressed)`. Zone aggregation only works where the
  as-built exists.
* **11 findings / 265 modules fall outside every zone box.** The bounds are
  axis-aligned lat/lon rectangles and the positions are metre-grade non-RTK, so
  either the boxes under-cover the array or the placements drift. Worth a look
  before trusting the fractions above to more than one significant figure.
