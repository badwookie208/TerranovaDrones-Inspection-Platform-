# The drone-to-as-built frame offset cannot be fitted, and does not need to be

**Status:** 🔴 **REFUTED, three ways, all the same cause.** Plus a correction to
the conclusion I drew from it.
**Date:** 2026-09-01
**Domain:** `tnv/lbd_zones.py`, `ml/inference/solar/thermal/uniform_anomaly.py`
**Prompted by:** wiring the as-built LBD topology into the module count, and
wanting to upgrade the two confirmed circuits from `ambiguous` to `inside`.

## The problem

The as-built gives a named circuit — `12A072_LBD06`, 21 strings, 588 modules —
and `tnv.lbd_zones` can assign a detection to one. But a **~12 m east bias**
exists between drone-GNSS positions and the as-built frame, against zones only
33–39 m wide. Both electrically-confirmed circuits therefore come back
`ambiguous` rather than `inside`. Fitting the offset would close that.

## ⛔ Three attempts, three refusals, one cause

    approach                what it needed              why it failed
    n=2 correspondence      2 points, 2 parameters      exactly determined;
                                                        no residuals, nothing
                                                        to validate against
    zone in-fraction        a peak in "% of detections  plateau: 1.69–1.87 over
                            inside a zone" vs offset    +/-26 m, no peak
    module lattice          detections to align to a    lattice pitch 2.60 m,
                            2.60 m module grid          GPS scatter 1–3 m

**Zone fit, measured.** Zones cover 40% of the detection bounding box, yet ~70%
of detections fall inside a zone at *any* offset. The 2-D scan over ±20 m moves
the objective 14.9 percentage points total, with a plateau within one point
spanning ~20 m of east shift. North–south is worse: bands are ~100 m tall, so a
±20 m shift moves the in-band fraction by 1.4 points.

**Lattice fit, measured.** 14,979 unique module positions from the georeferenced
Heliolytics page. Median nearest-module distance: **1.69 m at the best offset,
1.87 m at the worst, across ±26 m** — 0.18 m of variation on a 1.75 m baseline.
Random points in the same box score 2.31 m, so the detections *are* on the array
— they just do not lock to it at any shift.

🔑 **The cause is one fact, not three.** Non-RTK absolute positioning is 1–3 m.
Every fit above needed structure finer than that: the lattice period is 2.60 m,
the zone ambiguity is ~12 m against 33 m zones, and n=2 has no slack at all.
**A detection cannot be placed within one lattice cell, so no offset makes the
cloud line up.**

⚠️ And the platform already knew. `UniformAnomaly.n_distinct_modules`' docstring
says it, about a different problem, in the same words:

> *"Module positions are projected with ABSOLUTE per-frame GPS, which is 1-3 m
> without RTK, while the module pitch is 1.13 m — repeat views of one module
> scatter wider than the spacing between different modules, so no position
> threshold can separate them."*

That measurement killed cross-frame dedup in August. It kills lattice
registration for the same reason. I proposed the lattice fit as "the honest
version" of the offset fit without checking whether the constraint that killed
the first one also applied. It does, more strongly.

## ⚠️ CORRECTION: "RTK is the unlock" was one-sided

Having refuted all three fits I concluded that RTK is the single unlock for
module-resolution work. That is one solution. **It is not how the industry
solves it**, and [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) already
records the real answer:

> *"**No GPS coordinates at all.** Location is electrical: Inverter ID /
> Combiner ID / Electrical ID / Client ID / Stack ID / Position ID — the
> position field encodes a row/module offset with a compass sense… A crew
> navigates by **asset address**… The whole RTK-precision anxiety is aimed at a
> property the deliverable does not need to carry."*

Confirmed independently from the customer's own 2021 Heliolytics book, which
carries per-module addressing and a legend note reading *"Every 5th row has an
orange module border"* — a row-counting aid, on a deliverable with no
coordinates in it.

⇒ **Competitors do not have better absolute positions.** The address is relative
to the array — count rows from a known edge, count modules along the row — so
GPS error is irrelevant to it.

⚠️ **NARROWED 2026-09-01, same day, by research into Raptor Maps.** The quoted
"no GPS coordinates at all" is true of **Zeitview's PDF specifically**, and does
NOT generalise. Raptor Maps carries `latitude`, `longitude` and `geom` on every
anomaly *alongside* an electrical address — two addressing systems in parallel,
both published
([Field Glossary](https://docs.raptormaps.com/reference/raptor-maps-field-glossary)).
The conclusion survives (a crew navigates by address, and the address does not
inherit GPS error) but "the market leader ships no coordinates" is a claim about
one vendor's report, not about the market. Do not repeat the general form.

🔑 **AND THE REAL MECHANISM IS PRODUCT SEQUENCING, NOT POSITIONING.** Raptor
Maps' published PV-thermography data requirements contain **zero** occurrences of
"accuracy", "RTK", "GCP", "ground control" or "position" — the inspection flight
has no positional requirement at all. The module-level address comes from a
**digitised site model sold as a separate order type** (Site Digitization,
As-built Verification), onto which findings are hung afterwards.

⇒ They do not solve the positioning problem. **They sell the site model first
and never have the problem.** That is a cheaper gap to close than a hardware one
— and `sites/permian-block072-*/lbd_zones.json`, built here on 2026-09-01 from
the as-built DC schedule and validated 15/15 against it, IS a site model. It was
built without knowing that is what the market calls it.

## ⏭️ What this changes

1. **Stop trying to fit the offset.** Three approaches, one cause, and the cause
   is a property of the positioning system. A fourth fit will find the same
   plateau.
2. **The ambiguity band is the correct treatment** and stays. `tnv.lbd_zones`
   reporting `ambiguous` is true, and the circuit ceiling (#786) works anyway —
   a ceiling only needs the right circuit *or its neighbour*, and both are
   588–672 modules.
3. ⭐ **The real path is an ASSET ADDRESS, not a coordinate.** Row index and
   module offset within a row, derived in the image/array frame rather than the
   geodetic one. The platform already has the pieces: the frame-to-frame
   matching arc is complete, the as-built gives strings/modules/trackers per
   circuit, and the Heliolytics book shows exactly what the address format looks
   like to a customer.
4. **RTK is still worth having** — it would make absolute assignment trivial and
   it is required for anything survey-grade. But it is not a prerequisite for a
   sellable locatable deliverable, and treating it as one has been holding a
   product behind a hardware purchase.

## Related

- [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) — the market leader ships no coordinates at all; the source of the correction above.
- [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md) — *"locatability does not rest on coordinates"*, argued before the benchmark confirmed it.
- [`electrical-addressing-2026-08-12.md`](electrical-addressing-2026-08-12.md) — the addressing scheme this points back at.

🔑 **The reusable half.** When several different fits all fail on the same data,
check whether they are three failures or one. These three needed structure finer
than the positioning system resolves — a fact already measured, already written
down, and already fatal to a different feature. **A constraint that killed one
feature is worth re-reading before designing the next one against it.**
