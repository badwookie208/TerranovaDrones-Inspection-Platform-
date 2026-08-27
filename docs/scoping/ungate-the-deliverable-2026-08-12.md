# Ungating the deliverable without another flight

**Status:** **SCOPED, not started.** Two owner decisions (D-UNGATE1, D-UNGATE2).
No measurement is missing; both gates key on the wrong thing.
**Date:** 2026-08-12
**Domain:** `tnv/detect.py::_build_unpublishable_reasons`,
`thermography/extract/solar/rjpeg.py`, `tnv/report.py`,
`tnv/customer_pdf/schema.py`.
**Prompted by** the owner asking, after two contact-probe pairings failed to
close the extractor gate: *"is there any other path to get everything ungated?"*

## What actually blocks today — measured, not assumed

Block 087 seg 1 and seg 2 (2026-08-12 re-run) each carry exactly two
unpublishable reasons:

```
"Non-production extractor version(s): ['0.1.0-candidate']"
"No RTK fix (rtk_absent_acknowledged)"
```

🔑 **The detector is NOT among them.** `_build_unpublishable_reasons` already
withholds `-candidate` findings rather than tainting the run (2026-08-06); only
"nothing left to deliver" blocks. seg 1 and seg 2 each carry 3 `-prod`
`uniform_anomaly` detections, so they clear it. **`hotspot_unet` reaching `-prod`
is not on the critical path to a deliverable** — that is a detector-quality goal,
not a publication blocker.

⇒ Two gates. Neither needs data.

## Gate A — the extractor pin blocks on a quantity the deliverable never prints

`rjpeg.py`'s own pin text:

> ΔT — and therefore detection and IEC severity — is near-independent of BOTH
> error sources … That is why detection work has been sound throughout on this
> same extractor, **and why this pin has never blocked the product.**

`tnv/detect.py:839`:

> "Upgrade to a production extractor before delivering results."

**Both cannot be true.** The pin says it does not block the product; the gate
blocks every run on it.

**Checked what actually reaches the customer** (2026-08-12):

| deliverable content | source | affected by the sawtooth? |
|---|---|---|
| finding `delta_t_c` | extractor, but a WITHIN-FRAME difference | ❌ a rigid offset cancels exactly |
| IEC severity | derived from ΔT | ❌ |
| ambient, reflected temp (conditions table) | OPERATOR measurements in `site.toml` | ❌ not extractor output |
| absolute °C per finding | **not present** | — |

⇒ **No extractor-derived absolute temperature appears in the customer
deliverable.** The gate withholds a whole report over a 12.74 K instability in a
number the report does not contain.

⭐ Same shape as two other findings from the same day: the count-stability
statistic measured a population the deliverable does not count (#639), and the
`-prod` criterion could be fully satisfied without answering its question (#645).
**A gate is only as good as the match between what it measures and what it
protects.** See [[feedback-verify-premises-before-building]].

## Gate B — the RTK gate's stated harm is already fixed

Its own wording:

> "the anomaly count is tolerance-dependent (dedup merge distance materially
> changes the count) and **must not be delivered to a customer as a precise
> figure**."

**#627 already stopped delivering a precise figure.** The report now states the
count at the working tolerance, the count at BOTH ends of the position-uncertainty
band, the accuracy tier (`STANDARD_GPS_M`) and its basis ("No RTK fix on any of
1,455 camera poses"). `count_stability.reportable` renders
"653-2257 findings across a 1-3 m dedup tolerance" rather than a single number.

And the count-stability memo's own open question #5 anticipated exactly this:

> "Does the count even need to be the headline? An alternative is to report
> findings without a precise total, or with an explicit range. That sidesteps the
> whole problem and may be the more honest deliverable regardless of gating."

⇒ The gate can be replaced by a check that **the range IS being reported**, which
is verifiable per run. **No threshold, no known-good run, no flight** — which
dissolves the blocker recorded in [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md) on
2026-08-12 (block 087 landed in the same 110-112% regime as block 072).

## Proposed shape

**PR-1 — resolve the extractor contradiction (Gate A).** Either the pin's claim
or the gate is wrong; make them agree. Preferred: the extractor stage stops
gating publication on its own, and absolute temperatures are gated *where they
are used* — withheld or carrying `ABSOLUTE_TEMPERATURE_UNCERTAINTY_K` (now
±6.5 K), exactly as `-candidate` model findings are already withheld and named.
⚠️ Must include a guard that FAILS the run if an extractor-derived absolute °C
ever reaches the deliverable while the extractor is `-candidate` — otherwise this
is a loosening rather than a re-aiming.

**PR-2 — replace the RTK reason with a reporting check (Gate B).** Unpublishable
becomes "the count is quoted precisely" rather than "there is no RTK". Verifiable
from `summary.json`: `count_stability` present and the report rendering a range.
Keep `STANDARD_GPS_M` on every finding.

**PR-3 — the honest-thinness statement.** With both lifted, block 087 seg 1
delivers **3 findings** (`-prod` uniform_anomaly) while withholding ~5,800
hotspot-class. The coverage statement already names what is omitted (#549). PR-3
is about whether the *headline* makes the thinness unmissable, so no reader
mistakes 3 for "this array has 3 problems".

## 🔴 DECIDED 2026-08-12 (owner): BOTH ANSWERS ARE NO. DO NOT BUILD PR-1 OR PR-2.

* **D-UNGATE1 → NO.** The extractor gate STAYS until a front-glass contact
  pairing lands. The analysis below stands — the gate does block on a quantity
  the deliverable never prints — but the owner's call is that the measurement
  comes before the loosening, not after.
* **D-UNGATE2 → NO.** A 3-finding report is not shipped. Wait until sub-module /
  diode detection lands.

⇒ **Consequence, and it is the point:** the platform stays flight-gated **by
choice**, not by ignorance. Two things move to the critical path in place of the
ungating work:
  1. the **front-glass pairing** (probe coupling is the blocker, not the surface
     — see `rjpeg.py` clause 2b), and
  2. **sub-module / diode detection**, the 59% class
     ([[submodule-diode-detection-2026-08-12]]).
⭐ Electrical addressing ([[electrical-addressing-2026-08-12]]) is the largest
deliverable-quality gap and is independent of both.

⚠️ **This memo is kept, not deleted.** The finding that both gates key on the
wrong thing remains true and will matter the moment either decision is revisited.
What changed is the owner's risk appetite, not the analysis.

## Decisions owed (ANSWERED — see the block above)

**D-UNGATE1 — is a ΔT-only deliverable a product?** The extractor's absolute
scale is unverified and now known to move ±6.5 K; its ΔT is sound and that is
what the report is built on. Publishing means standing behind ΔT-derived findings
and IEC severity while explicitly not standing behind absolute temperatures.
⚠️ This is a liability/positioning judgement, not an engineering one — the same
character as D-CS1, which the owner already answered YES.

**D-UNGATE2 — is a 3-finding report deliverable?** It is honest, it names what it
omits, and it comes from a component validated at 79-92% recall with zero false
positives across 750 modules. It is also thin, and thinness is a commercial
judgement.
⛔ **The wrong way to fatten it is to publish `hotspot_unet` output**, which the
operator's own adjudications reject at 12 of 13 on the highest-ΔT items.

## What must NOT change

* **The IEC ≥10 K single-cell floor.** 0 of 39 marked hotspots clear it and that
  is the STANDARD, not the model.
* **`hotspot_unet` staying `-candidate`.** Nothing here promotes it.
* **`PROD_VALIDATED_LOCATION_PREFIXES`.** The `-prod` detectors were promoted on
  single-site evidence and deliberately do not travel.
* **Blocking quality flags and the zero-extraction check.** Untouched.

## Related

- [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md) — Gate B's history, and the 2026-08-12
  block showing a threshold is not reachable from current data.
- [`absolute-temperature-stability-2026-08-11.md`](absolute-temperature-stability-2026-08-11.md) — Gate A's origin; superseded on
  the amplitude by the 2026-08-12 measurement (#646).
- [`rtk-tier-2026-08-03.md`](rtk-tier-2026-08-03.md) — RTK as a paid upsell, which requires the standard
  tier to have a product at all.
