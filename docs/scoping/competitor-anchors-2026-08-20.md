# Competitor price + value anchors — real, sourced, and scope-matched

**Status:** REFERENCE. Numbers below are public vendor statements, not audited.
**Date:** 2026-08-20
**Origin:** owner-supplied competitor videos, followed up with web search.
**Reads with:** `app/services/pricing.py` (the D9 comment block), which already
carries the US full-service range and the Raptor Maps correction.

## ⚠️ What this does NOT change

`pricing.py` already records the ~$300-500/MW US full-service range, ~$150/MW as
a large-repeat-contract floor, and the 2026-08-09 resolution to a two-part
tariff. Effective rates today are ~$406/MW at 5 MW, ~$178 at 25 MW, ~$109 at
100 MW, ~$55 at 500 MW.

🔴 **The `_SOLAR_MW_RATE = 6.00` constant is the PLATFORM SUBSCRIPTION
component, not the price of an inspection.** Reading it as the headline rate
makes the platform look ~25-80x below market. It is not. I made exactly that
error before checking the file, and anyone skimming the constant will make it
again.

## NEW anchor 1 — Scopito, and it is a DIFFERENT PRODUCT

| | |
|---|---|
| self-service analysis | **€20 / MW** |
| full-service analysis | **€65 / MW**, 10 MW minimum |
| model | pay-per-use, no subscription; imagery retained 1 year |
| 2020 demo video said | "from €30 per MW" — so pricing has since split into tiers |

🔑 **Scope-match before using this.** Scopito analyses imagery the CUSTOMER
flies. Terranova sells a managed service that includes the flight, the IEC
validity gate, and the deliverable. €65/MW for analysis alone is not comparable
to $109/MW for a full service — and read correctly it is *supportive*: if
software-only analysis is ~€65 (~$70), a full managed service at $109/MW on a
100 MW site is not an expensive number to defend.

Sources: [Scopito solar software](https://scopito.com/solar-pv-inspection-software/) ·
[pricing summary](https://www.g2.com/products/scopito/pricing) ·
[demo video](https://www.youtube.com/watch?v=hHmS7F_6RQw)

## NEW anchor 2 — a REAL recovered-loss figure

The Drone Life published an inspection of a **7.5 MW** New Jersey site
(30,195 panels, 2,745 strings of 11) reporting **~$21,423/yr** of identified
revenue loss at a **$0.06/kWh** tariff — 238 kW affected, 2.80% of site DC,
~2,000 modules, about 1 panel in 15.

⇒ **~$2,856 / MW / year of identified recoverable loss.**

This matters because value-based pricing needs a defensible multiple, and until
now the platform had none that survived checking — the Raptor Maps anchor was
withdrawn as fiction (#602). Against the current tariff:

| site size | our effective $/MW | identified loss $/MW/yr | ratio |
|---|---|---|---|
| 5 MW | ~$406 | ~$2,856 | **7x** |
| 25 MW | ~$178 | ~$2,856 | **16x** |
| 100 MW | ~$109 | ~$2,856 | **26x** |

⚠️ **Caveats that must travel with this number.** It is ONE site, 10 years old,
already known to have combiner/inverter problems — self-selected toward finding
a lot. It is *identified* loss, not *recovered*: nobody has shown the customer
repaired everything and got the revenue back. And it is vendor content
marketing, so directional only.

Source: [The Drone Life inspection video](https://www.youtube.com/watch?v=S7_TAve5aNw)

## Published US full-service range (already in `pricing.py`, restated)

~$150-500/MW, with $300-500/MW typical for utility-scale full service and
$0.001-0.003/W as an alternative quoting basis. One pilot covers 50-100 MW/day.
Vendor-survey content, directional only.

Sources: [Drone Launch Academy](https://dronelaunchacademy.com/resources/drone-solar-panel-inspection-2/) ·
[Averroes cost guide](https://averroes.ai/blog/how-much-does-drone-solar-panel-inspection-cost-2024) ·
[UAV Sphere](https://www.uavsphere.com/post/2025-solar-panel-drone-inspection-costs-everything-you-need-to-know)

## What to do with this

* The ROI table is the strongest sales artefact here, and it is **sourced**.
  Use it with the caveats attached, not stripped.
* Do NOT put Scopito's €/MW beside our $/MW without saying one includes the
  flight and the other does not.
* Nothing here justifies changing the tariff. The 2026-08-09 model already
  lands inside the published range.
