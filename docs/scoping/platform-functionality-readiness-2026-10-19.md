# What the TerranovaDrones platform can do, and how ready it is — 2026-10-19

**For:** the owner. **Repo:** `main` at `6f01eb43`. **Method:** seven read-only
reviews run in parallel on the same commit, each with a different lens —
architecture, detection models, security and operations, solar O&M
technician, pilot, a new hire walking the docs cold, and an outsider asking
the obvious questions — then a business-strategy pass over their verified
findings. Every claim below cites a file, a command, or says *assumed*.
This supersedes [`platform-state-review-2026-09-15.md`](platform-state-review-2026-09-15.md) where they disagree;
the corrections are listed in §7.

---

## 1. The bottom line

1. **The platform can take an SD card from one thermal flight, find warm modules, let a human confirm each one, and produce a PDF the customer asked for.** It has done this for one site (Ørsted Permian block 087): 150 human-confirmed findings in Issue 1 (sent 2026-09-07), 291 in Issue 2 (packaged 2026-10-04). That is the only proven, end-to-end, customer-facing capability.
2. **Everything downstream of that PDF has never touched an outside party.** No price exists for it, no agreement, no invoice, no customer e-mail address on file, no record that Issue 2 was sent, no SMTP in production, no customer has signed in to the portal, the field app has never been on a device, and the cloud holds no findings because every real run is flagged unpublishable.
3. **The detection models are pre-production and the written bar for promoting them was never committed.** Holdout precision of the hotspot head is 12.3 % [9.0, 16.5] on n = 293, which caps F1 at 0.22 regardless of recall; the two `-prod` heads got there by owner override and carry no model card. Labelling cannot fix the hotspot head; only a redesign or a different decision can.
4. **The one `-prod` class that carries money, module outage, has never had its precision measured outside the gold set.** Fifteen such findings exist (12 on block 072, 3 on 087 sortie 2 that sit in no review queue). Adjudicating them is about fifteen minutes of owner time and would be the first real number for that class.
5. **Two security facts need a dashboard click this week.** The Clerk webhook resolves organisations by slug, so any Clerk account that can create an organisation named `permian` becomes an admin of Ørsted's tenant and can cascade-delete it; and branch protection on `main` requires CI but no review, with force-pushes allowed.
6. **The business recommendation is to sell screening, on one condition: find out first whether Ørsted wants a second report at all.** They already have an incumbent (Zeitview inspected the same site on 2026-06-17), and the 1,500 verdicts that block 072 needs are the owner's only scarce resource.

---

## 2. What the platform can do today (proven on real data)

"Proven" means: produced for a real site, from a real flight, checked by a human, and the artefact exists in the repo. Everything else is in §4 or §5.

**Desktop pipeline (`tnv/`, operator Qt app).**
- Ingest DJI M3T R-JPEG frames from an SD card; read camera, lens, altitude and GSD from EXIF and the DJI KMZ (`tnv/ingest.py`, `tnv/preflight.py`); detect KMZ/`site.toml` mismatches.
- Refuse to process a flight whose pre-flight record is missing: IEC TS 62446-3 gates on irradiance (≥ 600 W/m²), wind (≤ 4 m/s mean, ≤ 8 m/s gust), a reflected-temperature value that is no longer allowed to default to 0 (#562/#563), and a completed checklist (`tnv/wizard/preflight.py:65-67`, `tnv/preflight.py`). Unrecorded values fail, not pass.
- Run the detector stack (`hotspot_unet-0.4.0-candidate`, `uniform_anomaly-0.1.0-prod`, `module_segmenter-0.2.0-prod`, `artifact_rejector-0.3.0-candidate`; registry `ml/inference/solar/thermal/_version.py`) and write per-frame detections with ΔT, peak, base, class and a GPS position.
- Produce a ΔT-ranked, rejector-scored review queue with paired thermal and visible crops (`review_queue/queue.json`; 072 sortie 1: 500 items from 3,843 flagged).
- Adjudicate in the GUI by keyboard: C/R/U verdict and advance, 1–9 class, Ctrl+S (`terranova_operator/screens/pipeline_panels/review_adjudication.py`). 1,532 verdicts exist for 087.
- Render the screening bundle: PDF with one entry per confirmed finding (rank, class, lat/lon, ΔT with its ±6.5 K absolute band, a "below class floor" basis note, suggested action, both crops), a marker map with a stated ±15 m position disc (`tnv/screening_document.py:85`), an XLSX of 291 rows, a flown-area statement from the frames' own GPS (#868), and an explicit list of what was *not* screened. Package it to `outbox/` with a manifest and an append-only `deliverable.egressed` record (ADR-0035, #871).
- Name a finding's circuit from the customer's DC schedule where an as-built exists: block 072 has `lbd_zones.json` (15/15 validated); 087 does not, so its Circuit column is empty on all 291 rows.
- Stop fabricated numbers: no dollar figure or module count reaches a document unless its inputs were measured (the derived-number and fabrication audits, #849–#860).

**Hosted platform (Render, since 2026-06-26; `render.yaml`).**
- FastAPI backend at `api.terranovadronesplatform.com` and Next.js customer app at `app.terranovadronesplatform.com`, both live (HTTP 200 on 2026-10-19), TLS 1.2/1.3 only at the edge (external Qualys SSL Labs scan, grade A, both ingress IPs).
- Clerk sign-in; invitation-only provisioning by an org admin; four roles plus a staff flag; sub-organisation visibility; soft deactivation with a last-admin guard (`app/api/v1/users.py`, `app/middleware/auth.py`, `app/services/org_access.py`).
- Every write audited with a request id (`AuditMiddleware`); migrations run fail-loud at deploy (`scripts/migrate.py`); `/version` on both services says what commit is live.
- Weekly off-site Postgres dump to S3, visible when it breaks: size history in the log, a shrink guard, an issue opened on failure and closed on recovery (#872/#873). First scheduled run under it was green on 2026-10-18.
- Eight CI shards green on `main`; a migration-drift guard; Dependabot for the desktop tool's dependencies.

**Documents.** Operator runbooks for deploy, rotation, restore and incident response now describe the production they operate on (#875/#876). The ISO 27001 control map describes the hosted platform in every row, with an internal gaps annex (#877/#878).

---

## 3. Readiness by line of business

| Line | Verdict | The blocking fact |
|---|---|---|
| **Solar screening** (human-confirmed warm-module list) | **Sellable now, to Ørsted only** | No price line in `app/services/pricing.py`; no master agreement; no contact e-mail in `customers/permian/customer.toml`. A non-Permian site needs a flight; the `-prod` heads refuse any `location_id` outside `2w-permian-` (`tnv/detect.py:181`). |
| **Solar census** (counts, loss estimates) | **Not sellable** | Hotspot holdout precision 12.3 % caps F1 at 0.22; recall unmeasured; three module-count methods disagree 2.7×; the no-RTK flag is on all 9 real runs (`tnv/detect.py:1157-1181`). |
| **Substation** | **Not sellable.** After one de-energised flight: sellable as "data capture + baseline" only | Zero substation images ever processed (the only site image is 0 bytes). Nothing on the aircraft emits the telemetry CSV `tnv/substation.py` hard-requires; one bad row yields zero detections. |
| **Managed flights / pilot marketplace** | **Not sellable** | A status ledger (`pilot_portal.py`: accept/decline/complete). No mission, boundary or site brief on a request; no card upload; the "log in to accept" e-mail depends on SMTP that is not configured. |
| **Customer portal** | **Not sellable** | The backend refuses any batch flagged unpublishable or carrying a non-`-prod` model (`defect_service.py:416`); every real run is flagged. It can hold no real finding. |
| **Field app** | **Not sellable** | APK built 2026-09-11, never on a device; the receiver refuses all 150 delivered findings for the same reason; the verdict enum has no "confirmed on the row". |

---

## 4. Built, and never exercised with an outside party

These exist in code, pass their tests, and have never carried real customer traffic. A missing configuration looks exactly like a working one in each case.

- **E-mail.** A mailer with three senders (lead notification, managed-flight notice, weekly admin digest) that falls back to log-only when `SMTP_HOST` is blank (`app/services/mailer.py:103-105`). No SMTP was set as of the last dashboard check (2026-09-08). Clerk sends invitations itself.
- **Edge→cloud publish** (ADR-0033). HMAC-signed, idempotent, constant-time verified — and skipped on every real run because all 11 local runs are `unpublishable: True` (`tnv/delivery/ship.py:982-987`).
- **Portal, quotes, invoices, documents hub, notifications hub.** No evidence any Ørsted user has signed in; `customers/permian/contracts/` is empty; invoices have no payment mechanism.
- **Field-verdict loop** (#863–#865). Phone proposes, office confirms, offline outbox, photo upload — jest and pytest only. Field verdicts are referenced nowhere in `tnv/`, `ml/` or `scripts/`, so they never become labels.
- **Mission planning.** A serpentine planner and geofence/LAANC gates exist (`flight_ops/`), but the vendor adapters raise `NotImplementedError` (ADR-0026). The pilot builds waypoints by hand in DJI Pilot 2 and gets a KML boundary from the platform.
- **Managed-flight dispatch.** Request → named pilot → status. No geo-matching, no equipment check, no link from "completed" to an intake.

---

## 5. What it cannot do, and why

- **Tell a technician which module.** Position is a ±15 m disc (1–3 m GPS without RTK plus a ~12 m east bias measured at n = 2). On a tracker block that is about five rows either side, and a single-module crop on a uniform array cannot distinguish neighbours. The practical workflow is a handheld re-shoot inside the disc. 087 has no circuit address; `module_id` is frame-local (`r4m7`-style) and means nothing on the ground.
- **Surface bypass-diode faults.** The model has never emitted the class: zero `substring` pattern hints across 9,858 (087) and 7,374 (072) detections; all 34 confirmed diode verdicts were set by the inspector. This is 59 % of what the incumbent reported on the same site. The blocker is crop registration, not labels.
- **Count.** Tracks say 3,337 modules, clusters 1,230; the census in Issue 2 is bracketed for that reason, and its counts sit on a 12.3 %-precision population.
- **Join two inspections of the same site.** No stable finding identity: the cloud dedup key is a fresh `uuid4` per run (`record.py:481`); re-running and re-shipping would duplicate defects (inferred, untested).
- **Screen** string/combiner outage, junction boxes, PID, soiling, cracks or vegetation shading — the report says so; `inverter_id` and `string_id` are empty on every detection.
- **Measure its own labour.** None of the 1,532 adjudications carries a timestamp; verdicts per hour is unknown. Calendar time for 087 was 27 days from flight to Issue 1.
- **Prove recall.** Recall of any head is unmeasured. On the fault-selected gold stratum the hotspot head found 0 of 34 hotspots at threshold 0.5.

---

## 6. Security and operations: act this week

Verified against code and the GitHub API on 2026-10-19. Full table in the security review; operational detail in `compliance/audit/iso_control_map_gaps_2026-10-16.md`.

1. **Clerk organisation slug.** `clerk_webhook_service.py` resolves an `Organization` by `slug` only (:257, :297, :337), creates it on the fly if missing, re-homes an existing user into it as the mapped role (:365-375), and `organization.deleted` cascade-deletes by slug (:291). Whether ordinary Clerk users may create organisations is a Clerk dashboard setting (default on) not recorded anywhere. **Today:** turn that setting off. **Then:** store `clerk_org_id`, match on it, and remove organisation create/delete from the webhook (~40 lines + a migration).
2. **Branch protection on `main`:** five CI checks required, no required review, `enforce_admins` off, force-push and deletion allowed; `autoDeploy: true` on all three services. One compromised GitHub session is an unreviewed production deploy. One click each. Dependabot alerts and secret scanning are also disabled on the repository.
3. **One IAM key with delete rights on both buckets,** shared by backend, worker and the GitHub backup runner. A leak erases live objects and every off-site dump. Separate put-only backup user, versioning on the backup bucket, rotate.
4. **Two one-line fixes:** `html.escape` the lead-form fields before they enter the notification e-mail (`lead_service.py:56-65`); the rate limiter keys on the leftmost `X-Forwarded-For`, which a client controls (`rate_limit.py:54-59`) — verify Render's header behaviour with a curl loop first.
5. **Known and accepted for now:** Postgres on `0.0.0.0/0` with password + TLS (the price of running the backup from GitHub); no production restore drill ever; no hosted RTO/RPO; no staging; the desktop machine is the production pipeline.

---

## 7. What this review corrected

Statements in the previous review or in the working notes that the code and data contradict:

- *"F1 0.08–0.24 vs a 0.50 bar."* The 0.50 bar was never committed anywhere; the model card says "likely … as a defensible first cut" (`ml/cards/hotspot_unet.md:506-509`). The 0.08 comes from a stratum the report itself labels recall-only, where F1 is not a valid statistic.
- *"087's `-prod` head emitted zero."* True of sortie 1. Sortie 2 has three `-prod` module-outage rows (ΔT 4.5 / 4.5 / 5.9) that are in **no** review queue — its queue predates the re-detect.
- *"Block 072 has 25 `-prod` outages."* Twelve, and two of them (#4, #9) are 11.2 m apart with near-identical ΔT — probably one outage seen from two sorties.
- *"Precision 12.3 %."* Correct as measured, and biased low: the draw one-sidedly excluded 294 inspector-reclassified rows, almost all confirmed; counting them gives roughly 18 % (arithmetic, not measured).
- *"The `-prod` heads run at ~7 % precision."* The source document says that 6.8 % figure "must not be quoted" as a false-positive rate.
- *"Promotion is a decision, not a flight."* Incomplete: the no-RTK flag alone keeps every real run unpublishable, so promoting the extractor publishes nothing until that policy changes.
- *"The platform has no network services"* and nineteen other single-laptop statements across `compliance/` — corrected in the control map (#877/#878); twenty sibling compliance files still carry them.
- *Earlier today, in this session:* a local `openssl` probe was reported as a measurement of the TLS floor. It had terminated at the operator machine's antivirus proxy. The figure above comes from the external scan that replaced it.
- The 072 review queue is **1,500 items** (three sortie directories × 500), not 500.
- A **possible defect in the delivered list, not yet verified:** the median base temperature of the 291 confirmed rows is 55.3 °C and 165 are ≥ 55 °C, which matches this site's ground-retention signature (55–66 °C) rather than a module's (44–51 °C). Absolute temperatures carry ±6.5 K, so this needs a crop look before anyone calls it ground. If true it matters most for what has already been sent.

---

## 8. The decision this month, and the recommendation

**Is screening the product?** (D-SP1, open since 2026-08-22.)

| Option | What it takes | Consequence |
|---|---|---|
| **(a) Screening is the product** | Price it. Adjudicate 072 (1,500 verdicts; 4–12 h *if* a verdict takes 10–30 s — **assumed**, throughput is unmeasured). 072 already carries circuit addresses. | Revenue possible this quarter; labour-heavy (~10 verdicts per delivered finding, measured on 087). |
| **(b) Chase census** | Labelling cannot fix the hotspot head: a redesign or a decision to promote head + rejector; a second-site flight; a no-RTK policy; per-tenant ingest secrets before anything publishes. The diode class stays out either way. | Months and at least one flight; no revenue meanwhile. |
| **(c) Pause solar, fly substation** | De-energised Ohio yard, `public` classification in writing, a booking, and a telemetry CSV nothing yet generates. | Flight #1 yields a baseline dataset, not a deliverable. No named substation buyer in the repo. |

**Recommendation: (a), conditional.** Confirm Ørsted wants a second report *before* the 1,500-verdict job starts. Screening is the only line that has shipped, claims only what a human checked, and needs no flight. It must never claim completeness, a count, a dollar figure, a module position, or "Replace module" on a below-floor finding — Issue 2 already breaks the last two.

**Strongest case against:** Ørsted asked for a Zeitview-shaped report — addressed, per-module, a census, diodes included. A ±15 m triage list with no positions may be worth nothing to a buyer who already has the incumbent. If so, the verdicts are wasted and (c) is the better use of owner-hours. The phone call settles which.

**Measure first:** time the first 100 verdicts on 072 sortie 1. At 10 s per verdict option (a) costs a working day per site; at 60 s it is a week, and that is a different business.

### Next 30 days, cheapest first

1. **[owner, 5 min] Security clicks.** Clerk: turn off "users can create organizations". GitHub: block force-push and deletion on `main`, enable `enforce_admins`, enable Dependabot alerts and secret scanning.
2. **[outside party] Call the Permian contact.** Did Issue 2 arrive; do they want 072 and in what shape; e-mail addresses; PO requirements.
3. **[decision] Decide D-SP1,** then hand screening to pricing for a price line, payment terms and remittance — the three things that make an invoice possible.
4. **[owner, ~15 min] Adjudicate the 15 `-prod` outages** (12 on 072, 3 on 087 sortie 2). Needs the D:/G: drives: the outage items have no crops. First independent precision for the only class that carries money.
5. **[engineering, small + owner] Remove the overclaims before anything else ships.** ✅ 2026-10-21: on a below-floor finding the action now reads "Verify on site; if confirmed: <the class's action>" in the text, the PDF and the XLSX (`tnv.screening.suggested_action`; would have changed 74 of 150 on Issue 1, 145 of 291 on Issue 2). Still the owner's: look at the crops for ground; issue an erratum if needed.
6. **[engineering, small] Per-verdict timestamps (✅ keypress-stamped 2026-10-19; ✅ `on_screen_s` + `shown_at_utc` + `actor` per keypress 2026-10-20 — on-screen time (a per-item floor, not for costing) and whose seat, the latter a label not an attestation; ✅ every keypress appended as it happens to `review_queue/keypresses.jsonl` 2026-10-20, re-keys their own labour line and the costing mean per ITEM; `python -m tnv adjudication-throughput`; time a RANK-SPREAD sample, not the first 100 — see the price memo) and ✅ keyboard-bound rejection reasons 2026-10-20 (G/F/S/E/O reject WITH the reason in one key; R stays reason-less and is counted)** (541 of 988 rejects on 087 carry none; the reason is the hard-negative label). Then time 100 verdicts.
7. **[owner] Adjudicate 072** — only if step 2 says yes.
8. **[engineering, ~half day] Remaining security work:** put-only backup IAM user + bucket versioning; `html.escape`; rate-limit key; `clerk_org_id` matching.

### Do not build now

Portal, map, cloud publish, per-tenant ingest secrets or stable finding IDs (nothing can publish yet; D-SP2 already defers them past a second site). Dispatch or WPML mission files (no second pilot, no demand; the M3T flies from hand-built missions). The field-app loop (no data it is allowed to receive). Hotspot-head relabelling (cannot reach any bar). Multi-site generalisation and agriculture (ADR-0025; no second site). Substation code beyond rehearsing `python -m tnv substation-telemetry-check`.

### The three facts not in the repo that would change this

1. **What Ørsted pays Zeitview, and whether they would pay us at all.** The price ceiling and the go/no-go for 072. Zeitview publishes no pricing.
2. **Whether Issue 2 was received, and what they said.** Fifteen days, no send record.
3. **Adjudication throughput.** The difference between a day and a week per site.

---

## 9. Smaller findings worth a line each

- **For a technician:** the report's "use the coordinate to reach the row" contradicts its own map docstring; the header says "these are not model predictions" while 23 diode rows are inspector-classed with nothing saying so; `daily-workflow.md` still describes click-only adjudication and says screening "states no count" while Issue 2 carries census counts. The GUI shows a missing ΔT as "+0.0 °C" and never shows the baseline temperature or `unpublishable_reasons`.
- **For a pilot:** the substation checklist has no airspace/NOTAM step; a flight is not traceable to an airframe; the one practical pre-departure check (`substation-telemetry-check`) is not in the pilot's hands.
- **For a new hire:** the root `README.md` still describes a "Python + DJI Terra + Pix4D + Windows" tool with "no SaaS option" and never mentions the hosted platform; `terranova/README.md` says the hosting is AWS Fargate + Vercel and has been frozen since 2026-05-27; three documents give three different ways to launch the operator GUI; the documented ship command is wrong in three places; the DJI Thermal SDK binary that every real run needs has no install step. Twenty-eight documents carry go-live-invalidated statements. Best document: `docs/operator/START-HERE.md`. Worst: `terranova/README.md`.
- **Operational hygiene:** the one Postgres password rotation on record is 2026-06-27, 114 days against a 90-day cadence (deferred by the owner on 2026-10-19); the field app's SQLite copy is unencrypted; the edge-ingest secret is plaintext on the operator machine; the backend's Render build has no constraints file, so `>=` pins float on every deploy.

---

## Appendix — the seven lenses

| Lens | What it checked | Where its full text lives |
|---|---|---|
| Outsider | Customer, price, send record, hours, "operational" | this session's working notes (`review_outsider.md`); condensed above |
| Architecture | Topology, critical path, debt by blast radius | `review_architecture.md` |
| Detection models | Stages, criteria, every number's population | `review_ml.md` |
| Security / ops | Ranked scenarios, verified vs refuted | `review_security.md`; internal annex `compliance/audit/iso_control_map_gaps_2026-10-16.md` |
| Solar technician | Per-finding usefulness, workload, field loop, classes | `review_technician.md` |
| Pilot | Pre-flight demands, planning, RTK, substation, dispatch | `review_pilot.md` |
| New hire | Docs vs code, day-one reach, stale corpus | `review_newhire.md` |
| Business strategy | Readiness, decision, 30 days, don't-build, unknowns | §3, §8 |

The working notes are session-scoped; the substance is in this memo. Nothing in the repository was changed by the reviews.
