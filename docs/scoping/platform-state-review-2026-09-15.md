# Where the TerranovaDrones platform stands — 2026-09-15

**Owner's question:** "run a review of the platform on all segments and report functionality, deliverables and capabilities. I need to know where this platform stands so I can quit my current job."

**How this was produced.** Five specialist reviews ran in parallel against the code and the owner's own notes (commercial, ML, solar thermography, substation, functionality inventory), then a measurement reviewer re-measured every contested number. Where two reviews disagreed, the measured answer is used and the loser is named. Every number below has a citation in the six underlying reports (`01`–`06` in this folder). Nothing here is a forecast; where the repo cannot tell, it says **unknown**.

This document does not say whether to quit. It says what is measured, what is assumed, and what is refuted.

---

## The bottom line, in six sentences

1. **There is exactly one sellable product** — the solar thermal *screening* bundle: a human-confirmed list of warm modules with GPS and thermal + RGB crops, no count, no dollar figure. It has been produced for **one site** (Permian block 087, 150 findings, sent 2026-09-07) and **has no price line anywhere in the platform**.
2. **Revenue booked to date is $0 as far as the repo can show.** Zero contracts on file, no invoice ever issued, no payment processor, no due-date field populated, no SMTP ever configured, and the one delivery left the platform by hand with no recipient recorded. Whether Permian replied is the single most valuable fact not in the repo.
3. **The solar census product — the one the price book prices — cannot ship.** The hotspot head failed its own held-out-site bar (F1 0.08–0.24 vs 0.50), the extractor is `-candidate` pending a decision, and the two `-prod` heads detect one class (string/module outage) at ~7% precision before human review. Every non-Permian site is blocked by construction (`PROD_VALIDATED_LOCATION_PREFIXES = ("2w-permian-",)`).
4. **Substation has never processed a single substation image.** Zero heads at `-prod`, the extractor has no stage suffix at all, the anomaly head has no weights, the classifier was trained on third-party ground-level RGB, and the only substation site on disk holds a 0-byte image. The "6 real M3T frames" in the notes were solar frames used to exercise the code path.
5. **Agriculture and methane are parked or unimplemented** (ADR-0025 binding; 20+ `NotImplementedError`s in methane extraction). Commissioning is advertised on `/pricing` and quotes at the standard rate because its price code is called by nothing.
6. **The engineering is real and unusually honest** — the pipeline runs end-to-end on real flights, the gates that stop fabricated counts and dollars are enforced in code, CI is eight green shards, prod is live — but honesty machinery is not a product, and the product has one data point.

---

## What the platform can honestly sell today

| Segment | Sellable today? | What the customer gets | What it must not claim |
|---|---|---|---|
| **Solar — screening/triage** | **Yes, n = 1, unpriced** | 76-page PDF: 150 human-confirmed findings, class slug, GPS to 6 dp, ΔT, thermal + RGB crop, suggested action, "what was not looked for" | A count · a dollar figure · completeness ("site is healthy") · repeat-inspection / trend (0% cross-flight module match) · IEC-reportable "hotspots" (148 of 150 sit below IEC's 20 K single-cell floor; honest wording is "inspector-flagged warm cells, confirm on site") |
| **Solar — census / IEC inspection** | **No** | Exists only as a demo fixture; never produced from a real flight | — |
| **Substation** | **No** | Markdown screening report (no PDF) or an `unpublishable/` XLSX; both empty of measurements from any real yard | Any severity (NETA bins are a self-declared fusion; a 20 K phase rise grades *second*-tier) |
| **Agriculture** | **No** | — | Plant counts (P = 0.30 vs a constant predictor) |
| **Methane / oil & gas** | **No** | Loud `NotImplementedError` | — |
| **Commissioning / acceptance** | Wizard exists | — | Its advertised 21% uplift is never billed |

**The screening product's honest strengths:** every line was confirmed by a person (1,532 verdicts → 150 findings, about 10 to 1); 150 entries are 150 distinct physical modules (after #832/#833); the artifact rejector that ranks them has a clean held-out AUC of 0.963 (n = 392, one site, pre-registration-fix crops); the code refuses to emit a count or a dollar before any file exists.

**Its honest weaknesses:** it is a coordinate list with no circuit/string address (0 of 150), no priority tier, no printed acquisition conditions, no coverage statement, and no persistent finding ID. The customer's largest loss class on this very site is sub-module/diode (Zeitview: 59% of findings there), and the detector misses 103 of 115 of those; that class is in the "not looked for" list. A buyer will read it as a free pilot unless told otherwise.

---

## Money: is there a path from work to cash?

| Question | Answer |
|---|---|
| Delivered to a real customer | Once (Permian block 087, 2026-09-07) |
| Platform record of that delivery | `egress_stage: packaged_for_handoff`, `channel: undetermined`, `recipient_id` empty |
| Could the platform have sent it | No — SMTP has never been configured; notifications have never emailed anyone; no digest cron exists |
| Contracts on file | Zero (`customers/*/contracts/` hold only `.gitignore`) |
| Invoiced | Unknown (prod DB not readable from this box); no real invoice is known |
| Payable | No — "manual paid/unpaid, no payment processor in v1"; invoices carry no default due date and no remittance block |
| Price for the one sellable product | **None.** `pricing.py` and `/pricing` price only the census |
| What $100k of solar would take, from the engine's own numbers | ~10 × 100 MW, or 23 × 25 MW, or 35 × 5 MW sites — each a flight, an onboarding and a full adjudication pass; assumes buyers accept a no-count, no-dollar document (one data point, reply unknown) |

---

## Segment detail

### Solar — measured state
- `-prod` heads: `uniform_anomaly-0.1.0-prod` + `module_segmenter-0.2.0-prod`. They emit one class, `module_outage`, only when ≥ 8 modules are involved (a single dead module is unreportable), at recall 79–92% against operator marks and **precision ~7%** before review. On block 087 they emitted **zero**; on block 072, **25 findings, 0 adjudicated**.
- Hotspot head `-candidate`: held-out-site F1 0.179 / 0.080. Block 072's 39 operator-marked hotspots measure p50 5.4–6.3 K vs IEC's 20 K floor — 0 of 39 reach it. A hotter site fixes the floor; nothing short of a new head fixes the precision.
- Extractor `-candidate`: absolute uncertainty ±6.5 K (NUC sawtooth 8.75–12.73 K on a static hover). ΔT is defensible; absolute temperatures are not. Promotion is a decision, not a flight (`rjpeg.py:175`).
- Diode/sub-module: the model has **never** emitted the class (31 of 31 inspector-assigned); emission is switched off; band widths are indistinguishable from noise. Blocked on crop registration, not labels.
- Labels: 1,532 adjudications, all on block 087; **six other flown sites have zero**. Statistical ceiling: 567 clusters at ρ ≈ 0.72 ⇒ 300 holdout members ≈ 25 independent observations. **The holdout draw is fully adjudicated (300/300)** — the "170 waiting" in the notes was stale; the real bottleneck for a second bundle is block 072's zero adjudications.
- IEC TS 62446-3 conformance of the census path: irradiance, wind, sun elevation and stabilization are gated and printed; emissivity and reflected temperature are recorded as assumed (correct per IEC). **Ambient air temperature is neither gated nor printed** (recorded, stranded). **Camera calibration is unmet and unreported.** A utility asset owner's audit would fail on those two.
- **The demo bundle a prospect sees is wrong on its own terms:** its two largest findings ($1,509 of the $1,599 headline) carry ΔT −11.2 / −8.5 K while the platform's own thresholds say outages run 3–25 K *hotter*; the fixture was never regenerated after the 2026-07-31 sign fix, and the customer portal launders the sign.

### Substation — measured state
- Stages: component `-candidate` (trained on HuggingFace ground-level RGB, 0 samples for `conductor`, `bushing`, `transformer_radiator`; no `connector`/`clamp` class at all; one class per frame because `argmax` runs before the region loop), thermal anomaly `-scaffold` (no weights), corona and vegetation `-scaffold`, extractor `0.1.0` with **no suffix** ⇒ every run is unpublishable by construction.
- Severity as coded: NETA bins are a self-declared cross-frame fusion with an unresolved TODO; NETA's ">15 K = repair immediately" is graded `major`, second to a `critical` reserved for ≥ 40 K; no I²R load normalisation, no wind correction, no spot-size gate; the saturation gate is `NotImplementedError` caught and passed; the emissivity-unreliable gate is dead code. The conductor emissivity default (0.85) is the highest-ε assumption on the lowest-ε hardware, biasing readings cool.
- Deliverable: `tnv substation-screening` writes Markdown only (**no PDF** — the notes' "#807 renders a PDF" holds for solar only), and raises unless the site is classified `public`; a BCSI/CEII yard produces nothing, and cloud publish stays prohibited.
- A de-energised first flight cannot produce a phase ΔT (no current ⇒ `severity_tier` is `None` by design). It can produce a negative-control corpus and taped-emissivity ground truth. Honest framing for that trip: a commissioning-baseline / radiometric calibration mission, not an inspection.
- Substation engineer's estimate under named assumptions: commissioning-baseline engagement ~2–3 months after a booked flight; energised screening ~5–7 months; NETA-defensible severity ~9–12 months.

### Agriculture, methane, commissioning
- Agriculture: parked (ADR-0025). `plant_counter` is not distinguishable from a constant predictor on unseen teams (P = 0.30). No ortho-tile extractor exists — `extract_tiles` raises on its first tile (the ML review's claim that it is real was checked and is wrong).
- Methane: 20+ `NotImplementedError`s; no payload owned.
- Commissioning: advertised on `/pricing` (21% uplift + $450); `commissioning_per_inspection_rate` is called only by its own tests; a commissioning quote bills the standard rate.

---

## Platform functionality — what exists, what is proven

| Surface | Exists | Proven on real data / prod | Biggest gap |
|---|---|---|---|
| Operator desktop app | 7-panel intake, 5 pipeline panels, keyboard adjudication, LAN tablet, one-click SD→report | Pipeline yes; a GUI-driven real SD run end-to-end and the tablet on a device: unverified | The Deliver panel cannot ship `deliverable_unpublishable/` — i.e. the only sellable artefact cannot leave through the GUI; `tnv` is not on PATH on a fresh machine; the DJI SDK is installed by nothing; intake creates a site directory per keystroke (`s`, `sp`, `spa`… on disk) |
| Edge pipeline (`tnv/`) | ingest → detect → analyze → classify → loss → screening/report → ship | Yes: block 087 (150 sent), block 072 (25 `-prod` outages) | Census undeliverable; email never configured; cloud publish of a real inspection has never happened |
| Cloud SaaS (Render) | Clerk auth, org hierarchy, sites/inspections/defects, reports with presigned links, quotes/invoices, pricing page, notifications, audit log, documents hub, staff + pilot portals, `/version` | Prod live; onboarding and presigned reports verified | **Zero real inspections in prod**; no payment path; notifications never email; `/version` untested |
| Mobile field app | Sign-in, assigned sites, map, resolve/undo, photo, offline tiles, outbox | Never run on a device; APK unverified; iOS blocked | No device test; no OTA; the "not a defect" proposal (PR B) not yet on the phone |
| Integrations | DJI SDK, S3, Clerk, Sentry, Mapbox, Heliolytics georef real | DJI/S3/Clerk yes | Ortho/Terra/ASOS/FLIR stubs; CMMS never posted to a real system |
| Operations | 8 CI shards, drift guard, fail-loud migrations, runbooks | Deploy verified 2026-09-11 | No secret scanner; a 7-day silent deploy failure's root cause never found |
| Documentation | 15 operator docs, 119 memos, 35 ADRs | A cold new hire failed to run an inspection at the last step (2026-09-06) | No docs for the web app or the mobile app |

The security posture worth stating: NERC CIP/BCSI is enforced at four read surfaces plus the cloud-AI egress class gate, with a test that pins every surface; `compliance/` is documentation-only controls.

---

## What this review corrected in the owner's own notes

| Note said | Measured today |
|---|---|
| ~170 holdout adjudications waiting; prefix 0 | **300 of 300 adjudicated**; prefix target met and exceeded |
| Substation ran end-to-end on 6 real M3T frames | Solar frames used as stand-ins; **zero substation imagery ever processed** |
| Substation "centre of frame" claim refuted | Refutation retracted the same day; current code is a third state (real polygon mapping, 31 tests pass) with stale docstrings |
| Rejector top-tier precision 73.3% | Stale and mis-labelled on the card; shipped operating point is **89.3% precision at 95.2% artifacts caught**, n = 392, pre-#812 |
| Substation screening renders a PDF (#807) | Solar only; substation emits Markdown |
| Screening product has a price | It has none |
| Migrations at head 0032 | 0034 (0035 lands with PR B) |

---

## The three largest risks to income (each with the fact behind it)

1. **The product's value rests on a disclosure the buyer may not accept.** 150 findings, 95% hotspot-family, no count, no dollar, while the customer's largest loss class is in the "not looked for" list. One customer; reply unknown.
2. **Transferability is unproven at n = 1.** Every model number comes from one site, one flight, one desert. Every site-specific constant is Permian-shaped and fails open. Six flown sites have no adjudications; each new site needs a full adjudication pass (~10 verdicts per delivered finding) before it can ship.
3. **There is no verified path from work to money.** No contract, no invoice, no payment mechanism, no email, no recorded recipient.

---

## What would change the picture, cheapest first

1. **Learn what Permian did with the bundle.** Not in the repo. Changes everything above.
2. **Price the screening tier** (a one-line addition to the price book) and **set payment terms + remittance** (blocks every invoice). Decisions, not engineering.
3. **Adjudicate block 072** (currently 0) and ship a second screening bundle to a second site. Engineering cost: none. This is the trigger the commercial review names: *a second, non-Permian site, invoiced and paid, resolves transferability, buyer acceptance and the money path at once.*
4. **Print a circuit address on every finding**: build `lbd_zones.json` for block 087 from the customer's DC schedule (the code already prints `Circuit:` when zones exist), and aggregate 072's 25 `-prod` outages by zone. Buildable from a desk; it turns a coordinate list into the work order competitors actually sell.
5. **Fix what a prospect would see:** regenerate the demo bundle after the sign fix; print ambient temperature and a calibration row; make the Deliver panel able to ship the screening bundle; wire the commissioning rate.
6. **Then, and only then, flights:** a hotter solar site for the ΔT floor; a substation trip framed as a calibration/baseline mission with `public` classification in writing.

**What nothing short of new data unlocks:** multi-site generalisation, the diode class as a detector output, the hotspot head reaching `-shadow`, substation anomaly weights, agriculture.

---

## Defects found today, not yet fixed (all cited in 01–06)

- Demo fixture's two largest findings sit outside their own class band (sign); portal launders the sign.
- Ambient air temperature never gated or printed; no camera-calibration row (IEC).
- Commissioning tier advertised, never billed.
- NETA >15 K phase band graded second-tier; no load/wind normalisation; no spot-size gate; two gates that cannot fire.
- Substation screening has no PDF.
- Operator Deliver panel cannot ship `deliverable_unpublishable/`.
- `tnv` not on PATH after install; no `tnv report`; DJI SDK uninstalled by the installer.
- Intake wizard creates a site directory per keystroke.
- Two stale docstrings in the substation head claim it returns None unconditionally.
- Trainer continues with an empty holdout when handed the wrong draw file (loud, not a gate).
- Screening index lines say two shipped arcs are "scoped, not built".

---

*Reports:* `01-thermography-solar-deliverable.md` · `02-substation-readiness.md` · `03-commercial-state.md` · `04-ml-detector-state.md` · `05-functionality-inventory.md` · `06-measurement-review.md` (this folder).
