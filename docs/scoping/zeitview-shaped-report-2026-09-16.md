# The Permian report, reshaped to what the customer asked for

**Status:** ACTIVE, building. Three owner decisions taken 2026-09-16 (below).
**Date:** 2026-09-16
**Origin:** Permian replied to the 2026-09-07 screening bundle for block 087
and asked for "something like Zeitview's reports". The three Zeitview "Module
Basic" files for this site (Report 14 pp, Module Anomaly List 26 pp, Schematic
12 pp; inspection 2026-06-17) sit on the owner's desktop and were read for
STRUCTURE only — see [competitor-deliverable-benchmark-2026-08-12](competitor-deliverable-benchmark-2026-08-12.md)
for the handling rule: no content from those files enters this repo.
**Reads with:** [screening-product-2026-08-22](screening-product-2026-08-22.md)
(what the screening product may claim — this memo CHANGES that),
[electrical-addressing-2026-08-12](electrical-addressing-2026-08-12.md),
[frame-offset-refuted-2026-09-01](frame-offset-refuted-2026-09-01.md).

## What Zeitview's bundle is, structurally

| element | their shape |
|---|---|
| Report, portrait | cover (logo, site aerial, client, inspection date) · Terms & Conditions page · table of contents · **Summary** (partial-coverage statement, "N of M modules, x%", three-tier overall-counts table, warranty upsell) · **Definitions** (three tiers; scan results; failure modes with a typical loss per anomaly) · **Anomaly Counts** (class × {IR only, tracker} × tier) · **Relative Anomaly Occurrence** (same table as % of modules) · landscape **class cards** (a thermal crop with peak/base/delta, Priority, Description, Suggested Remediation, Estimated Losses per Module %) · **Module Location Labels** (how to read the position code) |
| Module Anomaly List, landscape table | Inverter ID · Combiner ID · Electrical ID · Client ID · Stack ID · Position ID · IR anomaly code · RGB anomaly code · names · parent · priority level · priority description · Peak / Base / Delta °C — one row per MODULE, no coordinates anywhere |
| Schematic, one page per inverter | every tracker drawn, every module a cell, anomalies coloured by class, legend, inset locator, "every 5th row has an orange border" |

Our 2026-09-07 bundle by comparison: a 76-page list of 150 confirmed findings
with crop pairs, GPS coordinates, ΔT, a suggested action, and a standing
"not a census, no total" disclosure. No counts, no tiers, no class
definitions, no address, no map, no table.

## The three decisions (owner, 2026-09-16)

1. **Counts: full census, including unconfirmed detector output.** Chosen
   over my recommendation (confirmed counts as a floor). Consequence: the
   report prints Zeitview-style "N of M" tables from detector output whose
   recall is unmeasured and whose count is dedup-tolerance dependent
   (block 087: 663 / 1,327 / 2,620 across the 1–3 m band). The numbers are
   printed at the owner's decision; the qualifiers are not optional and are
   authored beside the gate, not in the template. What exactly may print, and
   with which sentences beside it, is the measurement review in
   `terranova-workbench/…/census_count_review.md` (2026-09-16).
2. **First report: re-issue block 087 now; block 072 follows** once its
   1,500-item review queue is adjudicated (0 done at the time of writing).
3. **Location: point markers on a site map with a stated ±15 m disc**, plus
   inverter/combiner address where an as-built exists. Chosen over
   circuit-level shading. The disc is not decoration: non-RTK GPS is 1–3 m
   and the drone frame sits ~12 m east of the as-built frame (measured n=2 on
   block 072), so a marker read as a module is the wrong tracker.

## What is reachable, and what is not

| Zeitview element | reachable | how |
|---|---|---|
| cover / terms / TOC / definitions / class cards | yes | new Jinja template on the existing headless-Edge path (`tnv/report.py::build_report_env`, `html_to_pdf`); class text from `config/iec_thresholds.toml` |
| counts by class × tier, % of modules | yes, qualified | new `tnv/census.py`; the denominator needs the block's as-built module count |
| Peak / Base / Delta °C per row | yes | `solar_detections.json` carries `peak_temp_c`, `baseline_temp_c`, `delta_t_c`; printed with the ±6.5 K band |
| Inverter ID / Combiner ID | block 072 yes (`lbd_zones.json`, 15/15 validated); **block 087 blocked** | 087 zones need the as-built DC schedule sheet (block + 31 = PDF p.118) and the georeferenced 2021 Heliolytics page — **neither PDF is on any mounted drive as of 2026-09-16** (D:\ now holds only a DJI card; searched D:, G:, Downloads, Documents, OneDrive) |
| Position ID (row / set / module) | **no** | positioning is 1–3 m against a 2.60 m lattice; three fits refuted 2026-09-01 |
| per-module schematic | **no** (same reason) | replaced by the marker map (decision 3) |
| sub-module / diode class (59% of their findings) | **no** | the detector does not surface it; the report keeps saying so |

## The measurement review changed the census (2026-09-16, same day)

Before the count module was written, the measurement reviewer took the
owner's decision as given and asked WHICH numbers could be printed
truthfully. Block 087 sortie 1, all recomputed and reproduced against
`summary.count_stability` (2,620 / 1,327 / 663 exactly):

| estimator | reportable, non-monitor | what it counts |
|---|---|---|
| raw records | 4,890 | module-FRAME observations |
| frame tracks, 0.5 m / 2 s | 3,337 | over-counts: 73 % singletons, GPS scatter (1–3 m) exceeds the link distance |
| clusters @ 2.0 m (the shipped tolerance) | 1,230 | under-counts: single linkage percolates along the 1.13 m pitch; the largest cluster spans 119 m |

They disagree 2.7×, so "N modules" would be a choice dressed as a
measurement. Precision: the pooled 1,532 verdicts are FIVE differently drawn
queues (top-500 by |ΔT| 76.7 %, ground orphans 34.4 %, the old uniform-400
29.6 %, the holdout 12.3 %) and the pooled 33.7 % describes no population and
is partly the rejector's own training corpus. The only unselected sample of
the CURRENT detector is the fully-adjudicated prefix of the holdout draw
(300/300): **12.3 % [9.0, 16.5], n = 293**; per class only single-cell is
statable (11.8 %, n = 272; multi-cell n = 21). The 29.6 % vs 12.3 % gap
between two "unselected" samples is unresolved (Fisher p = 0.31 refutes
"the re-detect added junk"; population shift only partly explains it).
Denominator: none on disk is defensible (nameplate 3.11 MW is a placeholder
byte-identical across 14 blocks; geometry gives ~3,700 for the sortie-1
footprint; the owner's visual count 9,877–11,111 for the block). Sortie 1
covers ~43 % of the area the three 087 sorties cover.

⇒ **What `tnv/census.py` prints, per MODEL class:** exact flagged
observations · distinct locations as a RANGE (2.0 m clusters → 0.5 m tracks,
tolerance named) · estimated real = that range × the holdout precision
interval (class rate at n ≥ 50, else the overall rate, marked †) ·
inspector-confirmed distinct tracks (a floor). The monitor class is its own
line outside every total; classes that exist only as inspector re-labels
(`bypass_diode`: the model has never emitted it) print as "found by review
only — 0 detected by the model"; reject-severity records are counted
nowhere; no percentage of the array; the version stamp prints beside the
counts because promoting the artifact suppressor would move every number by
up to 68 % for instrument reasons. Every :class:`Census` carries its
qualifier sentences and the template cannot print a table without them.
Rendered 087 result: 4,890 observations · 1,234–3,125 locations · 111–517
estimated real · 157 confirmed.

**Cheapest test that would change the numbers** (reviewer): re-adjudicate
100 of the 2026-08-19 uniform-random crops BLINDED on the current crop grid.
If it returns ~30 %, the estimated-real column roughly triples.

## What was built (PRs 1 + 2, one branch)

- `tnv/screening_tiers.py` — the three customer tiers DERIVED from
  `severity` + `danger_rank` (High OR danger ≤ 2 → Remediation Recommended;
  Medium-High/Medium → Monitor and Remediate; Low → Long-term Monitoring;
  unranked fails closed). Loss per module = `production_derate × 100`, computed.
- `config/anomaly_class_cards.toml` — customer copy per class (display name,
  description, remediation), drafted from the thresholds config with line
  citations. A card renders only for a class present in the counts or the
  list.
- `tnv/census.py` — the bracketed census above.
- `tnv/screening_document.py` + `templates/screening_report.html.j2` — cover
  (brand mark, mid-flight aerial), terms (legal draft, counsel review owed),
  contents (two-pass page numbers: Edge renders `target-counter()` empty),
  summary, definitions, counts, landscape class cards with a median-ΔT
  confirmed example and peak/base/ΔT, locating a finding, the 150 confirmed
  findings, provenance. Letter size. Named landscape pages verified in Edge.
- `tnv/screening.py` — the export renders through the document; the
  markdown stays as the freshness reference; README + manifest claim say
  what the counts are. `FORBIDDEN_FIELDS` unchanged (a count is still
  forbidden ON A ROW).

## What four reviewers changed (same day, before the PR)

Code reviewer, silent-failure hunter, test analyzer and an outsider-questions
pass, run in parallel on the branch; 16 guard mutants then killed 16/16.

- 🔴 **Confirmed reflections were counted as confirmed defects.** 17 verdicts
  on 087 are `confirmed` with class `reflection_artifact`; `tnv.holdout.
  training_label` calls that an artifact whatever the verdict field says.
  The census now uses that ONE rule (`census.confirmed_as`).
- 🔴 **The confirmed column contradicted the findings list.** It was keyed by
  the model's class; the list is keyed by the inspector's. Multi-cell printed
  25 confirmed while the corpus holds 216 confirmed multi-cell tracks (169
  emitted as single-cell, 108 as warm-cell), and 139 confirmed reportable
  defects sat on the "no work order" monitor line. Now: observations and
  locations by MODEL class, confirmed by INSPECTOR class, said so in the
  glossary and the intro.
- 🔴 **The list is a top-150 slice** (`DEFAULT_TOP_N`) of 289 confirmed
  locations and nothing said so. The findings intro now states the cap and
  the total; the machine-readable list is PR 3.
- **Estimated real is floored at the confirmed count** (a confirmed location
  is real whatever the sample rate says); the total is the sum of the rows,
  so the column adds.
- **No frame tracks → no upper bound**, stated, instead of the raw record
  count wearing "at 0.5 m" (block 085 has no `frame_tracks.json`).
- **Holdout prefix via `tnv.holdout.adjudicated_prefix`**, not a second
  implementation (an ambiguous member extends the prefix; a reviewed member
  after the first gap does not count).
- **Renderer failure policy**: only a missing/failing browser returns None;
  a template error, a missing card, a refused render or a placeholder
  customer name RAISE. `StrictUndefined` on the template. A render whose PDF
  lacks a section is refused. Markers are blanked on the final pass. The
  running-header string is CSS-escaped as `Markup` (autoescape would have
  printed `&#34;`).
- **`refuse_placeholder_customer`**: "Permian Validation (Test Tenant)" can
  no longer reach a cover; the 087 CLI run refuses until `customer.name` is
  real.
- Wording: glossary (sortie, flagged observation, distinct location,
  de-duplication, estimated real, inspector-confirmed, precision, holdout,
  ΔT/K/°C, RTK, detector class, artifact suppressor); "what to do next";
  the not-looked-for consequence sentence; provenance retitled "Version
  record" with glosses and the honest verdict-provenance line (300 of 1,532
  from the random holdout); optional `[report] issue` / `supersedes` and
  `customer.support_contact`; the location page is folded into Definitions
  until there is a map or an address to locate by.

Not done at that point: the 43 % sortie-area figure (a one-off measurement
— now a pipeline output, see PR 4) and the per-detection → per-location
precision unit question (needs a human).

## PR 4 — the flown area, from the frames' own GPS (same day)

`tnv/flown_area.py`: every thermal frame's GPS + `RelativeAltitude` +
`GimbalYawDegree` from EXIF/XMP; the 21 × 17 m footprint (at 22.9 m,
`tnv/detect.py`) scaled by altitude, rotated by yaw, rasterised on a 1 m
grid; the flown area is the union. Sibling sorties = same `location_id` AND
same `[flight] date`, one per distinct frames directory — the id alone
matched a 2026-07-29 recon flight and a pairing EXPERIMENT pointing at
sortie 1's own frames, which would have counted it twice. Block 087:
3.1 / 4.0 / 1.5 ha, union 7.3 ha, sortie 1 = **43 %** — the figure the
measurement reviewer got from detection centroids, now produced by the
pipeline and printed in the summary and the version record. Withheld (with
the reason) when this sortie's frames are unreadable; the block share
withheld when any sibling's are. ~30 s per sortie on 1,372 frames.

## The two precision samples never disagreed (2026-09-16, evening)

The field-technician agent built the blinded 100-crop re-adjudication queue
the measurement review asked for — and found the test's premise false before
it was run. Restrict the 2026-08-19 uniform-random-400 (29.5 % [25.2–34.2])
to the holdout's OWN population definition and it reads **12.2 %
[8.5–17.2]** against the holdout prefix's 12.3 %. Same reviewer, same
verdicts; the entire gap is the population filter. The filter is one-sided:
`holdout_v2` excludes `class_source == "inspector"` rows as "rows an
operator created", but all 320 such rows on 087 are MODEL detections whose
class an inspector changed, and **314 are confirmed, 0 rejected** — the
exclusion removes real defects and no artifacts. Blinding and the crop-grid
change moved precision by ~1 pp (fresh-blinded 11.3 % vs old-unblinded
12.2 % on the matched population), so a 100-item paired re-look (±9 pp)
cannot see anything. Scripts: `terranova-workbench/readj-100-2026-09-16/`
(`reconcile.py` is the decisive one).

⇒ **Census fix, arithmetic, no adjudication**: the holdout rate is a rate
over the UNREVIEWED remainder, so `estimated real = confirmed + rate ×
(locations − confirmed)`. The "confirmed floor" override is gone; the
confirmed count is inside the estimate by construction. Block 087:
342–843 (was 288–757) against 258 confirmed — ~×1.2, not the ×3 the
re-adjudication was expected to show.

The queue exists and is verified (`review_queue/queue.readj100-blinded-
20260916.json`; blinding needed synthetic ids AND a null `module_id`,
because the GUI re-attaches an old verdict by either key; there is no queue
picker, so `swap_queue.py in/out` swaps `queue.json`; verdicts are moved out
of `adjudications.json` by `extract_verdicts.py --apply` so they can never
enter the holdout prefix). **Recommendation: do not spend 100 adjudication
slots on it.** Spend them on a blinded re-look at previously CONFIRMED
findings (the unmeasured floor under the customer's numbers; 150 were
delivered on it) or on block 072's 1,622-item queue, still at 0.

⏭️ Owner decision: redraw or re-scope the holdout population so
`class_source == "inspector"` is not excluded one-sidedly (trainer arc).
## PR 3 — the list and the map (same day, stacked on PR 2)

- `tnv/screening_list.py` — one row per inspector-confirmed location, in
  confidence order: rank, inspector's class, tier, circuit, coordinate, ΔT,
  peak, base, below-floor flag, action. EVERY eligible confirmed location
  (`rank_confirmed` with `top_n = len(adjudications)`), not the top-N. Two
  outputs: landscape appendix pages in the PDF ("Confirmed locations,
  listed", with the count and how many are shown with crops) and
  `screening-list.xlsx` beside the bundle as a build artefact for hand-over
  on request — `--package` still stages the PDF only (ADR-0035 D1).
- `tnv/screening_map.py` — inline SVG: the listed findings as numbered dots
  with a ±15 m disc in the tier colour, over the as-built LBD zones when the
  site has them, else a plain metre grid with a scale bar and north arrow.
  No basemap: no orthomosaic extractor exists and a vendor tile would put a
  third party's imagery in the document. The "Locating a finding" page is
  active again when the map exists. On 087 the 150 discs overlap heavily —
  that is the honest picture of 150 findings on ~350 × 250 m at ±15 m.

## Still owed before the 087 re-issue goes out

- **`customer.name` in `sites/permian-block087-2026-08-11/site.toml` is
  "Permian Validation (Test Tenant)"** — the cover prints it. The real
  customer name (and, if wanted, `customer.agreement_ref` /
  `customer.support_contact` for the terms page) must be set first.
- The terms page is a legal ROUGH DRAFT (counsel review): reliance clause vs
  ADR-0028 authorised recipients; no liability cap (points at an agreement
  that does not exist on file).
- Config conflicts the cards expose: single-cell floor 20 K in the TOML vs
  10 K in the shipping gate; vegetation-shading comment says cooler while its
  band is +5..+15 K.
- PR 3 (list + marker map) and the 087 as-built zones (source PDFs missing).

## Plan (small bites)

- **PR 1 — `tnv/census.py`.** Count distinct modules by class and tier from
  the analysis, carrying the qualifier text as data. `FORBIDDEN_FIELDS` keeps
  the per-row money fields; the aggregate count is allowed ONLY through this
  module, which also emits the sentences that must print beside it.
- **PR 2 — the document.** `templates/screening_report.html.j2` +
  `tnv/screening_document.py`: cover, terms, TOC, summary, definitions with
  class cards, counts and relative-occurrence tables, location-labels page,
  the confirmed findings with crop pairs, provenance. Replaces the
  markdown→HTML PDF; the markdown stays as a build artefact.
- **PR 3 — the list and the map.** Landscape anomaly-list PDF + XLSX with
  address, peak/base/delta; SVG marker map per block with the ±15 m disc, base
  layer = as-built zones where present, else frame footprints.
- **Data, not a PR — block 087 `lbd_zones.json`**, once the two source PDFs
  are back on a drive. Validation rule as for 072: reconstructed module count
  per LBD must match the DC schedule exactly.

## Decisions still owed

- Where the as-built + Heliolytics PDFs now live (owner).
- Whether the 087 re-issue waits for its zones or ships with coordinates and
  the map only (recommend: ship, and re-issue the list when the zones exist).
