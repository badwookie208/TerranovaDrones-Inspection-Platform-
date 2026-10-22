# Daily inspection workflow

End-to-end walkthrough of a single inspection from sales-handoff
to customer delivery. Stitches together the wizard family, the
detection pipelines, the deliverable surface, and the audit-log
dashboard into one ordered sequence.

If you're new to the platform start here. If you're picking up an
inspection mid-flow, jump to the phase you need. The per-page
walkthroughs (`customer-onboarding.md`, `site-bootstrap.md`,
`audit-dashboard.md`, etc.) remain the source of truth for any one
tool; this page is the map across all of them.

> **GUI-first walkthrough**: every phase below opens with the
> operator GUI workflow. The CLI form lives in a collapsed
> "Power-user CLI" sidebar for scripted / headless runs. If you've
> never opened a terminal, you never need to — the GUI does
> everything below.
>
> **Open the GUI**: Start Menu → **Terranova Operator** (the
> Start Menu shortcut is created automatically by the installer;
> see `install.ps1` Step 8).

> **Stewardship-mode notice**: methane + agriculture inspection
> workflows are in stewardship mode per
> [ADR-0025](../adr/ADR-0025-platform-focus-solar-substation.md).
> Pipelines run unchanged for existing operators; new investment
> in those domains is paused. See
> [`stewardship-mode.md`](stewardship-mode.md).

---

## The five phases

| Phase | GUI panel | Power-user CLI | Walkthrough |
|---|---|---|---|
| 1. Onboard customer | Customers → New customer | `tnv wizard customer` | [customer-onboarding.md](customer-onboarding.md) |
| 2. Scaffold site | New Inspection → Customer & Site | `tnv wizard site` *(solar)* / `tnv wizard substation` *(substation)* | [site-bootstrap.md](site-bootstrap.md), [substation-bootstrap.md](substation-bootstrap.md) |
| 3. Pre-flight gate | New Inspection → Acquisition conditions | `tnv wizard preflight <site_dir>` | [`how-to-run.md` § transcribe](how-to-run.md#transcribe-the-pre-flight-checklist) |
| 3b. Substation telemetry check *(before travel, not after)* | — CLI only | `tnv substation-telemetry-check <site_dir>` — the CSV is hard-required, nothing on the aircraft emits it, and a file the reader rejects blocks every frame | [substation-first-flight-checklist.md](substation-first-flight-checklist.md) |
| 3c. Spectral field report *(agriculture — ADR-0025 stewardship)* | — CLI only | `tnv agriculture-spectral <site_dir>` — ranked within-field vegetation-index variation. Measured band arithmetic only: **no plant count, no yield, no dollar figure, no prescription** | [stewardship-mode.md](stewardship-mode.md) |
| 4. Run pipeline | New Inspection → Process (gated until Submit) | `tnv detect <site_dir>` *(solar)* / `tnv substation <site_dir>`; or `tnv run <site_dir>` *(one-command: ingest audit → detect → analyze → report)* | [how-to-run.md](how-to-run.md) |
| 5. Deliver + audit | New Inspection → Deliver; Audit log tab for queries | `tnv customer-pdf <site_dir>` then `tnv delivery <site_dir>`; query via `tnv audit-dashboard` or `tnv dashboard` | [audit-dashboard.md](audit-dashboard.md) |
| 5b. Screening export *(when the run is not publishable)* | — CLI only | `tnv screening <site_dir>` | [screening-product-2026-08-22.md](../scoping/screening-product-2026-08-22.md) |
| 5c. Substation screening export *(when the run is not publishable)* | — CLI only | `tnv substation-screening <site_dir> --not-looked-for '<class>'` | [substation-path-to-deliverable-2026-09-06.md](../scoping/substation-path-to-deliverable-2026-09-06.md) |
| 5d. Substation adjudication *(before 5c can produce anything)* | — CLI only | `tnv substation-adjudicate <site_dir> --list`, then `--key '<asset_key>' --verdict confirmed` | [substation-path-to-deliverable-2026-09-06.md](../scoping/substation-path-to-deliverable-2026-09-06.md) |

> **GUI panel column** names each phase's sub-panel in the operator
> GUI's left-rail navigation. The GUI bundles intake panels behind
> a Submit gate before the Process / Punchlist / Deliver pipeline
> panels light up. The CLI form is the shim (`tnv X`); the
> per-module form, the top-level launcher form, and the legacy PS1
> wrappers all map to the same primitives — see
> [`migration.md`](migration.md) for the full four-surface map and
> the per-module form mapping.

Each phase below carries: the GUI walkthrough, what it produces,
when it runs in the customer relationship, and the deeper
walkthrough. The Power-user CLI sidebar at the end of each phase
shows the scripted-run form for CI / headless / bulk operations.

---

## Phase 1 — Onboard the customer

Runs **once per customer**, immediately after the sales-handoff
call. Produces `customers/<slug>/customer.toml` + an auto-generated
transcript record + the inheritance source the site wizards
cascade from.

**In the operator GUI**: click **Customers → New customer…** in
the left rail. The form walks ~50 fields across 14 tabs in
`CUSTOMER-INTAKE.md` section order. The paper form stays canonical
(section 10 free-form context + sign-off + the site-list table
don't fit `customer.toml`); the GUI writes the structured-field
subset and the transcript record together on save.

**Refuses to overwrite** an existing customer. To archive: select
the customer row in the **Customers** table, click **Delete…** —
the dialog explains that the directory is renamed to a hidden
`.archived-<slug>-<timestamp>` folder under `customers/` and stays
recoverable from a file manager.

**NAICS callout**: if you type a methane or agriculture NAICS code
(prefix `211`/`213`/`111`/`112`) on the customer form, the GUI
shows an inline stewardship-mode notice citing ADR-0025 (same
text as the CLI wizard's callout, via the shared
`ValidationHintWidget`). Doesn't block; doesn't change
`customer.toml`.

**Deeper walkthrough**: [`customer-onboarding.md`](customer-onboarding.md).

<details>
<summary>Power-user CLI</summary>

```powershell
tnv wizard customer --customer-name "Acme Energy Holdings"
```

The wizard walks the same ~50 fields the GUI form exposes,
prompting at the terminal. Refuses to overwrite an existing
customer (no equivalent of the GUI's safe-archive Delete button
in the CLI — drop into a file manager to rename the directory if
you need to bulk-archive).

</details>

---

## Phase 2 — Scaffold the site

Runs **once per inspection** (or per re-flight of an existing
site). Two variants depending on modality.

**In the operator GUI**: click **New Inspection → Customer & Site**
in the left rail. Pick the customer from the dropdown, type the
site name + flight date + capacity, choose **Solar** or
**Substation** as the vertical. The form cascades
`[technical_defaults]` and `[economics_defaults]` out of
`customer.toml` automatically. Click **Save draft** to persist
under `sites/<customer>-<site>-<date>/.intake-draft.toml`.

For substation work, the **NERC CIP classification** field has
**no Enter-to-accept default** — you type the four-letter
classification verbatim per the platform's "never silently
classify" intent.

**Cascade direction**: `customer` (Phase 1) → cascades to ↓ →
`site` / `substation` (Phase 2) → consumed by ↓ → `preflight`
(Phase 3) and the per-modality pipelines (Phase 4).

**Deeper walkthroughs**: [`site-bootstrap.md`](site-bootstrap.md),
[`substation-bootstrap.md`](substation-bootstrap.md).

<details>
<summary>Power-user CLI</summary>

Solar PV:

```powershell
tnv wizard site `
    --customer-slug acme-energy `
    --site-name "Permian Block 3" `
    --capacity-mw 75 `
    --flight-date 2026-06-15
```

Substation:

```powershell
tnv wizard substation `
    --customer-slug acme-energy `
    --site-name "Acme Substation Bay 4"
```

Both create `sites/<customer>-<site>-<date>/` + the subdirs the
rest of the pipeline expects + write `site.toml` with the
canonical `[detect]` (solar) or substation-specific blocks (10
vs solar's 7).

</details>

**Mission template KML** (optional but useful before the flight):
once the site directory exists, generate a starter KML that DJI
Pilot 2 can import. The KML embeds the recommended altitude /
overlap / payload from `site.toml`'s `[flight]` block + the site
boundary if you drop a `boundary.geojson` next to `site.toml`.

In the operator GUI: not yet wrapped — for now run the CLI form
below; the GUI panel will land in a follow-on PR after this
runbook update.

<details>
<summary>Power-user CLI</summary>

```powershell
tnv docs mission-template sites\<id>
# OR with an explicit boundary file:
tnv docs mission-template sites\<id> --boundary path\to\boundary.geojson
```

Writes `mission-template.kml` next to `site.toml`. Import in
DJI Pilot 2 → Edit Mission to fine-tune waypoints, overlap, and
payload toggles per the [field-reference.md §2 table](field-reference.md#-2-aircraft--payload).

The platform doesn't ship full WPML waypoint commands because
those are airframe-specific (M3T vs M400 + H30T have different
schema extensions) and a wrong WPML can cause flight errors.

</details>

---

## Phase 3 — Pre-flight gate

Runs **on the morning of flight**, in the field, with the paper
`PRE-FLIGHT-INTAKE.md` form filled in. Fills `[pre_flight_gate]`
+ `[acquisition]` (+ `[flight]` if a DJI Pilot 2 KMZ is supplied)
on an existing `site.toml`.

**In the operator GUI**: click **New Inspection → Acquisition
conditions** in the left rail. Transcribe the IEC §6.2
acquisition-condition checklist from the paper form into the
fields shown. The Submit button refuses to activate when any IEC
threshold fails — the Process pipeline pane stays locked behind
this gate. The GUI shows the specific failing condition inline so
you can mark the inspection non-PV-grade or adjust the conditions.

To override (winter capacity check; non-PV-grade inspection):
toggle the **Allow non-compliant** checkbox and type the bypass
reason in the **Bypass reason** field. The override is recorded
in the audit log (queryable later via Phase 5).

**Deeper walkthrough**:
[`how-to-run.md` § transcribe](how-to-run.md#transcribe-the-pre-flight-checklist).

<details>
<summary>Power-user CLI</summary>

```powershell
tnv wizard preflight sites\<site-id>
```

Override variant:

```powershell
tnv wizard preflight sites\<site-id> `
    --allow-noncompliant `
    --bypass-reason "winter capacity check; non-PV-grade"
```

Same gate enforcement; override is recorded in the audit log.

</details>

---

## Phase 4 — Run the pipeline

Runs **post-flight, back at the office**, against the site
directory with the raw R-JPEGs (solar) or thermal/UV/visual frames
(substation) staged under `<site_dir>/raw/`.

### Ingest the SD card first

Before Phase 4 runs against `<site_dir>/raw/`, stage the frames
from the SD card so the visible/thermal parity + EXIF check
catches missing-payload failures here, not after a wasted detect
run.

**In the operator GUI**: drag the SD card folder onto the
**New Inspection → Ingest** drop zone. The audit walks the
folder and surfaces any parity / EXIF issues before staging.

See [`field-reference.md`](field-reference.md) for the M3T/H30T
payload-tab gotchas this check covers.

### One command: Run inspection

**In the operator GUI**: with the inspection submitted, click
**New Inspection → Run inspection** in the left rail. One
**Run inspection** button drives the whole lifecycle end-to-end —
ingest audit → detect → analyze → report — off the UI thread, with a
live stage checklist (`[ ] / […] / [✓] / [✗]`) and log. This is the
fast path when you just want a finished bundle from the staged frames;
the separate **Process** and **Deliver** panels below remain for
running the steps one at a time.

If a check fails (e.g. the ingest audit finds a visible/thermal
mismatch), the run stops on that stage and the status line shows a
plain-language reason — no traceback, no terminal.

Tick **Deliver to the customer on completion** to also run the
delivery step. While the detector is not yet production-grade, a run
routes its output to review instead of shipping — see the
publishability gate note under Phase 5. Power users: `tnv run
<site_dir>` (add `--deliver`) does the same from a terminal.

### Solar PV

**In the operator GUI**: with the inspection submitted, click
**New Inspection → Process** in the left rail. The Process panel
runs the IEC TS 62446-3 Annex B detection pipeline — vendor
dispatch, atmospheric transmittance, NUC EXIF validation, anomaly
classification, production-loss salvage — and writes
`<site_dir>/analysis/anomalies.json` + `summary.json` +
per-anomaly thumbnails. A live progress bar shows the per-stage
status; cancel returns the pipeline to its pre-run state.

### Internal: shadow comparison (optional, not customer-facing)

After a solar run you can optionally shadow-compare the in-house
detector against DJI Terra on the same flight to see how close the
(non-`prod`) detector is getting — purely an internal validation
instrument that surfaces nothing to the customer:

```
tnv shadow <site_dir> --terra <terra_output_folder>
```

It reads `analysis/raw_anomalies.json` (from `tnv detect`) + the
Terra folder, writes `analysis/shadow_comparison.json`, and emits a
`shadow.comparison_written` audit event. See
[shadow-comparison.md](shadow-comparison.md). Opt-in — a normal run
never triggers it.

### Substation

**In the operator GUI**: same **New Inspection → Process** panel.
With a substation site (set during Phase 2), the panel runs the
per-modality substation pipeline (thermal radiometric / UV corona
/ visual RGB per the `[substation]` block) and writes the
substation-flavored `anomalies.json`.

### Stewardship-mode pipelines

Methane and agriculture pipelines run in stewardship mode per
ADR-0025: pipelines work unchanged, but no new investment goes
there. The Process panel shows the stewardship-mode hint inline
(via the shared `ValidationHintWidget`) when the inspection's
vertical is methane or agriculture, citing the audit event
`pipeline.stewardship_mode_run` (#39) that fires on every run for
fleet visibility into the supersession decision.

**Deeper walkthrough**: [`how-to-run.md`](how-to-run.md).

<details>
<summary>Power-user CLI</summary>

Ingest:

```powershell
tnv ingest <sd-card-dir>
```

Validate a DJI Terra ortho before the pipeline reads it. Terra can
produce a non-radiometric ortho without warning — it looks fine to the
eye, but the pixels are uint8 RGB rather than the radiometric float32
the anomaly classifier needs. Exits 0 when it passes, 1 when it does
not, so it is safe to put in a script:

```powershell
tnv validate sites\<site-id>\terra-project\map\result.tif
esult.tif
```

Solar detection:

```powershell
tnv detect sites\<site-id>
```

Substation pipeline:

```powershell
tnv substation sites\<site-id>
```

Stewardship-mode pipelines (per ADR-0025; run cleanly but no new
investment):

```powershell
tnv methane sites\<site-id>
tnv agriculture sites\<site-id>
```

Both emit the `pipeline.stewardship_mode_run` audit event (#39)
so fleet usage is visible to a future supersession decision. See
[`stewardship-mode.md`](stewardship-mode.md) for the reactivation
path.

</details>

---

## Phase 5 — Deliver + audit

Two parallel things happen post-pipeline.

### Adjudicate the review queue (active learning)

While the in-house detector is not yet production-grade, an
inspection is **unpublishable** and its detections are captured for
review instead of being delivered (see the publishability gate). The
one-command **Run inspection** panel (and any Process run) writes them
to `<site_dir>/review_queue/queue.json`, ranked by ΔT.

**In the operator GUI**: click **New Inspection → Review queue** in
the left rail. The panel lists the flagged detections, best candidate
first; each shows its thermal + RGB crops and the pipeline's guess.
Keep your hands on the keyboard: **C** confirms, **R** rejects, **U**
marks unsure, and each key moves you to the next item. To reject *and
say why* in one key, press the reason instead of R: **G** ground, **F**
reflection, **S** shadow, **E** edge, **O** other. The reason is the
hard-negative label the detector's gates learn from, so prefer a reason
key to a bare R; the stats line counts rejections made without one.
**Backspace** clears the current verdict without moving. For a confirmed
defect pick the **IEC class**. **Ctrl+S** (or **Save adjudications**)
writes the file; leaving the panel saves too.

The instant you press each key is recorded with that verdict (pressing
the key an item already has changes nothing and records nothing), and so
are the instant the item first came on screen since you opened this site's
queue and whose seat the key was pressed from (your git e-mail, or your
Windows login name — a label for the labour, not a signature). Every key is also appended, as it happens, to
`review_queue/keypresses.jsonl` — a re-key and a Backspace clear
included — so a changed mind keeps both instants and the report sums all
of an item's keys into that item. The report also prints a 95 % band on
the mean, resampled over sittings (runs between breaks of 15 minutes or
more) when there are five or more, else over items and marked OPTIMISTIC;
below fifteen sittings even the sittings band is marked ROUGH, and a second
band (a t interval over the sittings) prints beside it from three sittings,
which covers better there — quote the wider of the two; with three or four
sittings the first band is over items and the t band is the one to quote,
however wide. A pause
shorter than 15 minutes does not end a sitting, so take a real break between
the ranks you time if you want them counted apart. Quote a range from a
sittings band only. A sample's mean is not the queue's mean: the report
also prints a queue-weighted mean, the queue split into five rank bands
and each band weighted by its share of the queue — the figure to cost this
queue from once every band holds ten timed verdicts, printed PARTIAL until
then. To time a queue, take a SYSTEMATIC sample: key every fifth item
(about 100 of 500; key one, press Down four times, key the next; the
self-check line then shows how much of each interval the keyed row was
current, with the four skipped rows inside it). Three
clusters of 35 at ranks 0, 250 and 450 look spread out but re-weight to
exactly the sample mean, and a cluster at the very top reads high. After
a session, `tnv adjudication-throughput sites\<site-id>` prints the
MEAN seconds per verdict, hours per 1,000 verdicts, and a table of how
those move with the break threshold, because a four-minute look at the
as-built and a four-minute phone call look the same to the file. It also
prints how long each item was on screen before its key (all visits, so
the Up-and-digit class pick counts, and a click on another section in
between does not reset it) as a per-item floor — rows you browsed but
never keyed are in no item's total, and its average is not comparable with
the costing figure, so never cost from it — and the verdict count per seat.
A self-check line says what share of the interval time had the keyed
row current (each key also records that); the rest had another row current
— and since each key also records every row's seconds in its window, the
line splits that rest into the row you keyed next (the next item before you
press Up: labour on verdicts), the row you had just keyed, and browsing or
scrolling. Under 70 % on the keyed row is flagged only when the browsing
share earns it.
Time away with the row unchanged reads as on the row, so the line says
where the row was, not where your eyes were.
Verdicts
recorded before 2026-10-19 carry no keypress time and are left out, not
counted as zero. Fewer than 10 timed intervals prints no rate at all;
fewer than 30 is marked indicative. Time items spread across the queue
(the top of the queue is the confirm-and-classify work, the tail is
mostly one-key rejections) before quoting labour from it.

Your verdicts are written to a separate
`<site_dir>/review_queue/adjudications.json` — deliberately *not* back
into `queue.json`, so re-running the pipeline can't overwrite your
labels. These adjudications are the field-defect labels that grow the
training corpus and, over time, let the detector clear the gate.

### Deliver the customer bundle

**In the operator GUI**: with Process complete, click
**New Inspection → Deliver** in the left rail. The Deliver panel
renders the inspection-report PDF + the offline customer portal
HTML under `<site_dir>/deliverable/`, then dispatches to the
configured delivery channel (email / SFTP / CMMS webhook). The
panel opens the deliverable folder in Explorer on click so you
can verify before the dispatch fires.

The customer portal HTML is offline-safe (thumbnails inlined as
base64). The PDF is the same content via Edge headless.

### First time: set up delivery

**Ship to customer** stays greyed out until the channel you picked
has credentials. The line beside it tells you what's missing — for
example *"Email delivery needs: Password, From address"*.

Click **Delivery settings…** on the Deliver panel to fill them in:

- **Email (SMTP)** — server, port, username, password, From address.
- **Secure link (Amazon S3)** — access key, secret key, region. The
  bucket itself comes from the customer's profile, not from here.
- **Terranova dashboard publishing** — the shared secret that lets a
  finished inspection appear in the customer's web dashboard.

Each section has a **Verify** button. Use it. Verify actually
connects — it signs in to the mail server (**without sending
anything**) and checks the customer's S3 bucket is reachable
(**without uploading anything**). Saving a credential is not the same
as it being correct, and finding out mid-delivery is the failure this
screen exists to prevent.

Settings are stored on this workstation only, in
`C:\Users\<you>\.tnv\delivery.toml` — never in the project files, so
they are never committed or shared. Each operator machine is
configured once. A password box left blank keeps whatever is already
saved, so you can change a port without re-typing secrets.

### Status + audit query

**In the operator GUI**: click **Dashboard** for the portfolio
rollup across every site, or click **Audit log** in the left rail
for the per-site audit-event browser. The Audit log tab supports
saved queries, cross-tenant rollups, and nested
`--details.<path>` filters — see
[`audit-dashboard.md`](audit-dashboard.md).

**Deeper walkthrough**:
[`audit-dashboard.md`](audit-dashboard.md) (operator JSONL) +
[`../scoping/audit-logging-arc-2026-06-23.md`](../scoping/audit-logging-arc-2026-06-23.md)
(SaaS API).

<details>
<summary>Power-user CLI</summary>

Render + dispatch:

```powershell
tnv run sites\<site-id>
tnv delivery ship --site sites\<site-id> --customer customers\<slug>
```

### When the run is not publishable

A run blocked by the publishability gate has no customer report — but its
adjudicated findings are still worth delivering, as a **triage list** rather
than a census:

```powershell
tnv screening sites\<site-id>
```

Writes `deliverable_unpublishable/screening/`. Every entry was confirmed by an
inspector; the document states **no count and no dollar figure**, and lists the
fault classes that were not screened for. It is deliberately kept out of
`deliverable/` and out of the customer portal.

### Adjudicating a substation queue

`tnv substation-screening` ships only findings a human confirmed, so on a
substation the review step comes first. The queue is captured by running the
export once — it will exit 1 and write nothing, which is expected:

```powershell
tnv substation-screening sites\<site-id> --not-looked-for "Partial discharge / corona"
tnv substation-adjudicate sites\<site-id> --list
```

`--list` prints each finding with its `asset_key`, its current verdict, and the
counts of any detections that were excluded from the queue. Record a decision
with:

```powershell
tnv substation-adjudicate sites\<site-id> --key "<asset_key>" --verdict confirmed --reviewer "<name>"
```

Verdicts are `confirmed`, `rejected` or `unsure`; only `confirmed` reaches the
deliverable. A key that is not in the current queue is refused — a verdict
filed against one would never reach a document and would look exactly like a
verdict nobody made.

**What the reviewer sees.** Each entry lists the component class, temperature
rise, tier, coordinates, and the **source frame** — the thermal image the
detection came from. Open that file alongside the queue and adjudicate against
the picture, not the row.

⚠️ An entry whose frame reads `NOT RECORDED` cannot be reviewed against an
image at all. Treat a `confirmed` verdict on one of those as a review of the
*numbers* only, and prefer `unsure`.

### The substation form

Substation runs have their own review queue and export, because a substation
finding is keyed to a physical component rather than a module grid:

```powershell
tnv substation-screening sites\<site-id> --not-looked-for "Partial discharge / corona"
```

Writes `deliverable_unpublishable/substation_screening/`. It captures the
review queue, joins your verdicts, and renders the report in one step.

Pass `--delivery-salt` with a value **rotated per recipient**. Findings are
identified in the export by an opaque `finding_ref` (e.g. `px-68472638cd93`),
not by their internal key — that key concatenates the bay designation with a
~0.11 m coordinate, so exporting it would put BES topology in the customer file
regardless of any redaction setting. The queue keeps the real key, so a
customer can quote a reference back and you can resolve it.

⚠️ Without `--delivery-salt` no reference is emitted at all. That is
deliberate: an unsalted hash of a bay name plus coordinates is guessable in a
few thousand tries, which would look like protection while providing none.

Three things it will refuse to do, each on purpose:

* **`--not-looked-for` is required** (exit 2). Without the disclosure a reader
  reasonably infers the list is everything.
* **Nothing is written when no finding has been confirmed** (exit 1). That
  states how much review has happened — it does **not** say the equipment is
  healthy, and no file is produced that could be mistaken for a clean bill.
* **Anything not classified exactly `public` is refused outright.** Substation
  imagery is BCSI / CEII-sensitive under NERC CIP-011-3; `BCSI`, `CEII` and
  `unknown` all block, and the export raises rather than quietly dropping the
  restricted rows — a short document that looks complete is worse than one that
  will not build. Set `nerc_cip_classification` deliberately in `site.toml`.

Status + audit (operator JSONL — per-site files under
`<site_dir>/analysis/audit_log.jsonl`):

```powershell
tnv dashboard
tnv dashboard acme-energy
tnv audit-dashboard query `
    --tenant acme `
    --event-type pipeline.preflight_gate_fired `
    --details.blocked true
```

**SaaS-backend audit log** (customer-app API mutations — distinct
from the per-site JSONL log above; scripted use only). Requires
the `TERRANOVA_API_TOKEN` env var (dev: `dev-<email>`; prod:
Clerk JWT). Operator-side daily flow does NOT need this — the
GUI's Audit log tab reads the per-site JSONL files directly:

```powershell
tnv saas-audit tail --n 20
tnv saas-audit query --since 2026-06-01T00:00:00Z --action delete
```

</details>

---

## Where to look when something goes wrong

| Symptom | Where to look |
|---|---|
| "Which wizard do I run?" | [`wizard-family.md`](wizard-family.md) — decision table + cascade diagram |
| Pre-flight gate refuses to close | [`how-to-run.md` § transcribe](how-to-run.md#transcribe-the-pre-flight-checklist) — IEC §6.2 threshold reference |
| Process pipeline errored mid-run | [`audit-dashboard.md`](audit-dashboard.md) — query the failing pipeline events |
| "Is methane work allowed?" | [`stewardship-mode.md`](stewardship-mode.md) — ADR-0025 posture + reactivation template |
| Migrating from `bin/tnv-new-*.ps1` | [`migration.md`](migration.md) — 1:1 wizard mapping |

---

## Related work

- [`wizard-family.md`](wizard-family.md) — the wizard family
  rollup with the decision table + cross-wizard cascade diagram.
- [`audit-dashboard.md`](audit-dashboard.md) — every CLI flag for
  the audit-log query surface (Phase 5).
- [`stewardship-mode.md`](stewardship-mode.md) — the ADR-0025
  posture + reactivation template (cited from Phase 1 + Phase 4).
- [`how-to-run.md`](how-to-run.md) — the original Windows-laptop
  setup guide; pre-dates this rollup but covers GUI surfaces this
  walkthrough doesn't.
- [`migration.md`](migration.md) — `bin/tnv-new-*.ps1` ↔ wizard
  mapping for operators migrating from the legacy scripts.

The launcher itself is documented inline in `tnv/_top_launcher.py`
(scoped in
`docs/scoping/three-perspective-evaluation-2026-06-13.md`).

## After a probe pairing — `tnv pair-check`

Ran a contact-probe pairing during the flight? This answers whether the camera's
ABSOLUTE output agrees with the probe (clause 2 of the extractor `-prod`
criterion) the same evening, instead of hand-aligning frames later:

```
tnv pair-check <site_dir> --frames <hover_dir> --probe-csv probe.csv     --probe-utc-offset-s 0
```

Frames carry their own UTC (`drone-dji:UTCAtExposure`), so the aircraft clock
does not have to be set correctly — on 2026-08-11 it was an hour out.

🔴 `--probe-utc-offset-s` has no default: nothing on disk records your probe
logger's timezone, and guessing compares the wrong frames. With no `--probe-csv`
the coupling cannot be tested, so the verdict may be INCONCLUSIVE but never
PASS. See [how-to-run.md](how-to-run.md) for the full form.
