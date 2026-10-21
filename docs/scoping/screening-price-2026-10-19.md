# The screening price — 2026-10-19

**Status:** DECIDED by the owner 2026-10-19 after a pricing review and a
business-strategy review; built in the same PR as this memo.
**Reads with:** [screening-product-2026-08-22](screening-product-2026-08-22.md)
(what the product is and may claim), [platform-functionality-readiness-2026-10-19](platform-functionality-readiness-2026-10-19.md)
§3/§8 (why screening is the only sellable line), [competitive-pricing-transparency-2026-06-28](competitive-pricing-transparency-2026-06-28.md).

## The decision

| | |
|---|---|
| Tier | **Thermal screening** — the human-confirmed warm-module list that has shipped |
| Rate | **$60 per MW per scan**, where MW is the DC nameplate of the flown blocks (modules × module watts) — decided 2026-10-19 after the reconciliation below. **Customer-facing documents print plain "MW" with that one-sentence definition** (owner, 2026-10-19: no "MWdc" jargon on the page, the form or the PDF); this memo and the code comments keep the precise term. |
| Billing basis | **MW actually flown and delivered** (DC nameplate as defined above), scoped by block id, with the source named on the quote (the customer's DC schedule: modules × module watts). **Never site AC capacity.** |
| Floor | $2,800 per scan — the same engagement minimum as the census tier; binds below 46.67 MW |
| Platform fee | none — nothing recurs between scans and there is no portal behind the deliverable |
| Travel | the shared travel brackets, as for every job |
| Where | `terranova/backend/app/services/pricing.py` (`screening_per_inspection_rate`), `SolarQuoteInputs.service`, the public `/pricing` page, the quote form |
| First invoice | **Permian block 072 as a scoped block delivery** (data already flown, circuit addresses on file). At the block's recorded capacity the floor binds. |

## How the rate was set

The owner first proposed $90/MW for Permian, then asked for the line to be
set from the incumbent's own quotation to this customer, which the owner holds
outside the repository. Per the handling rule in
[competitor-deliverable-benchmark-2026-08-12](competitor-deliverable-benchmark-2026-08-12.md),
**none of that document's figures are recorded here.** What can be said: the
incumbent sells a per-module, addressed census with a portal; our screening
list is narrower (±15 m disc, no per-module position, no count, no loss
figure, the bypass-diode class not surfaced). A lesser deliverable priced
above a fuller one is indefensible to a buyer who already has the fuller one,
so the rate was set roughly 15 % under the incumbent's per-MW figure rather
than at or above it. Both reviews accepted $60 as the market-side number.

## Why the billing basis changed

The first framing was "the whole site, 420 MW, per scan" — $25,200. Both
reviews rejected the **base**, not the rate:

- It claims whole-site coverage for block-level work. Block 087 sortie 1
  covered 43 % of the area its three sorties covered together, 7.3 ha
  (measured, #868) — whole-block coverage has never been measured for any
  block; five blocks have been flown of a site with many more; every block's
  `capacity_mw` is a flagged placeholder (3.11 = 420/135, a site average).
  A site-wide invoice is the completeness overclaim the product exists to
  avoid, moved onto the invoice.
- It does not cover cost at the density 087 was flown and reviewed: roughly
  one to one-and-a-half MW per sortie and ~500 human verdicts per sortie
  (1,532 behind 087; ~10 verdicts per delivered finding, measured) extrapolate
  to hundreds of sorties and >100,000 verdicts for a 420 MW scan. Even at two
  or three times better coverage, no rate the incumbent's price allows clears
  it. The labour is a queue-design choice (capped per sortie, not per MW) and
  verdict throughput is unmeasured — so the honest unit today is the block.
- The site's capacity is 420 MW in this repository and larger in the
  customer's own vendor paperwork. **Reconciled 2026-10-19 from the customer's
  own DC schedule:** block 072 has 9,520 modules across 15 combiners
  (`lbd_zones.json`) at 405 W each (the module label photographed on site) =
  **3.86 MWdc per block; × 135 blocks = 520 MWdc.** 420 MW is the AC figure
  (135 × 3.11 MWac). The vendor quoted on DC nameplate, as the industry does;
  nothing was over-billed. Our rate is therefore stated per **MWdc**, so the
  intended ~15 % undercut is real (per MWac the same $60 would be ≈ $74/MWdc,
  above the incumbent for a lesser deliverable).

## The census tier moved with it

At a flat $60/MW, screening would have cost **more** per scan than our own
full census above ~318 MW (the census 250+ bracket was $30/MW). The lesser
product priced above the fuller one is the inversion #603 removed, in a new
shape. Fix chosen: **the census 250+ bracket is held at $60**, so census stays
at least $2,050 above screening at every size by construction
(`tests/test_screening_pricing.py` drives both curves). The marginal column
now steps up once, at 250 MW ($45 → $60); the all-in $/MW a customer pays
still declines across every band edge, and the public page says why.
Consequences: a 420 MW census scan is $27,250 (was $22,150); the pilot
conversion script's figures were updated and its false "we flew all ~420 MW"
line removed. The 072 screening invoice is unaffected. **Knock-on:**
commissioning is census × 1.21 on the per-MW part by design, so an acceptance
job also rose above 250 MW ($36.30 → $72.60 per MW; +$6,171 per inspection at
420 MW). Recorded here and pinned in `test_commissioning_pricing.py` rather
than decoupled; neither tier can ship until the detector earns `-prod`.

## What the page and the quote must never say

Complete · every module · a module count · per-module position or address
(except where a DC schedule is on file and the circuit is printed) · a loss or
recovered-value figure · bypass-diode detection · recall or "all defects
found" · "Replace module" on a below-floor finding · an IEC 62446-3 report
unless its gate passed. The Playwright test on the screening card pins the
worst of these.

## How scope is carried on a quote today

There is no block field yet. The rep puts the block ids and the MW source
in the quote's **Notes** ("Blocks: 072 (12A072); 3.856 MW = 9,520 modules ×
405 W per the customer's DC schedule PERM-SGO-E-SPVS-31072; areas outside
the flown footprint were not inspected"); the PDF's MW row is labelled
"MW flown (panel rated capacity; source named in notes)" and the base line reads
"Thermal screening — base" on both the quote and the invoice. The invoice
still has no due date and no remittance text — unchanged by this PR.

**Owner's suggestion, 2026-10-19: record the number of power blocks per
site — Permian has 135.** 135 × 3.11 MWac = 420 MWac, so the 3.11 in every
block's `site.toml` is the real per-block AC figure and its "placeholder"
warning is wrong; per block DC is 3.86 MWdc (measured above). The block is
the honest unit for screening scope ("block 072, one of 135"); a follow-up
PR adds `power_block_count`, per-block MWac and MWdc with their sources to
the customer record, a blocks input on screening quotes that derives the
MWdc, and the block list on the quote PDF and invoice. Also to fix there:
`customers/permian/customer.toml` carries 550 W per module against the
photographed 405 W.

## Open after this decision

- Verdict throughput: ✅ 2026-10-19 the panel stamps each verdict at the
  keypress (`keyed_at_utc`) and `python -m tnv adjudication-throughput
  <site_dir>` reports seconds per verdict from that field alone (the older
  `decided_at_utc` is a save time; on 087 it would have read as 0.8 s per
  verdict). ✅ 2026-10-20 each keypress also records `on_screen_s` (seconds
  the item was the current row before its key, all visits — a PER-ITEM
  floor printed as such, never the costing figure: browsed-but-unkeyed rows
  are in nobody's total, and its mean is not comparable with the interval
  mean), `shown_at_utc` (first look) and `actor` (the seat: git e-mail or
  login name — labour attribution, NOT an attestation; intervals are built
  per actor so two DISTINCT actors cannot halve the mean). ✅ 2026-10-20
  (later) every keypress is also appended as it happens to
  `review_queue/keypresses.jsonl` (re-keys, the C → digit pair, clears,
  each with `prior`); the report sums an item's keypresses into that
  item — the costing mean is per ITEM, so it does not fall as the
  keyboard path doubles keypresses — and prints re-keys as their own
  line. ✅ 2026-10-20 (evening) a 95 % bootstrap band on the mean,
  over SITTINGS when ≥ 5 (else over items, printed as OPTIMISTIC with
  the sitting count — the three-rank 072 sample will read so until more
  sittings exist). ✅ 2026-10-21 a t(K−1) band on the linearised ratio prints
  beside the bootstrap band from 3 sittings (review probes: ~90 % coverage at 5
  sittings, ~92 % at 10, against the bootstrap's ~80 % / ~88 %) — quote the
  wider. A sitting ends at a REAL break (2× gap, ≥ 15 min), not
  at every long look (review probe: one 400 s look per rank had turned 3
  sittings into 6); below 15 sittings the band prints ROUGH (~80 % real
  coverage at 5 in the probe, misses mostly ABOVE); per-sitting means are
  printed. ⚠️ A rank-spread sample's pooled mean weights ranks by items
  timed, NOT by queue share (top-100 = 1/5 of a sortie, 1/3 of the sample
  ⇒ ~+16 % on the point estimate in the probe) — re-weight by rank before
  quoting it as the queue mean (post-stratification: see the next sentence). ✅ 2026-10-21 the report also prints the QUEUE-weighted mean
  (`--rank-bands`, default 5 equal rank bands from queue.json's order; Σ band
  share × band mean over bands holding ≥ 10 timed verdicts; MEASURED when
  every band is held, else PARTIAL with the share covered) — the figure to
  cost a queue from; the pooled mean is the SAMPLE's. ⚠️ Its review
  (probed): three ~35-item clusters at ranks 0/250/450 fill three of five
  bands with EQUAL counts, so the "queue-weighted" figure IS the pooled mean
  and never reads measured, and a cluster at the top of a band reads 12–29 %
  high where the classify share falls across the band — band weighting
  cannot fix a cluster's position inside its band. PLAN CHANGED (owner
  2026-10-21): a SYSTEMATIC sample, every ~5th item (~100 of 500), unbiased
  within +0.5 % in every probe model; clusters at band centres are the
  fallback (−1 to −4 %). Still to do, the owner's step: time ~100 verdicts on 072
  as a SYSTEMATIC sample (every ~5th item of sortie 1 — NOT three clusters,
  see above), not the first 100 — the top of each 072
  queue is 29–58 % multi-cell confirm-and-classify work and ranks 100–499
  are 2–6 % (measured 2026-10-19 on the three 072 queues; 5/5/2 outage
  items sit in each top 100), and on 087 the top 100 were 100 %
  confirmed against 32 % at rank 400. Quote labour from the MEAN seconds
  per verdict and the elapsed-time row of the gap table, never the median.
  Decides whether whole-site screening can ever be quoted per MW.
- Queue cap per MW rather than per sortie, or rejector auto-clear of low
  scores — the only lever that changes cost-to-serve.
- The 420 vs stated-elsewhere capacity question, settled with the customer.
- Whether Issue 2 was received, and the "Replace module" overclaims on 145 of
  its rows, before any invoice refers to it.
