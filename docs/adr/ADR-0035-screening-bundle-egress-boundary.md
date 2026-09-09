# ADR-0035 - Where the screening-bundle egress boundary sits

- **Status**: Proposed (2026-09-07)
- **Decision-makers**: Platform owner.
- **Amends**: `docs/scoping/screening-product-2026-08-22.md` D-SP2 (extends it; does not reverse it).
- **Does NOT amend**: ADR-0033. The cloud findings-ingest gate is untouched by this decision, deliberately.
- **Related**: `compliance/frameworks/data_leakage_prevention.md` (Sections 2, 3, 4.1), ADR-0027.

---

## Context

The screening deliverable (`tnv/screening.py`, D-SP1/D-SP2) is the one artefact
the platform can honestly sell today. It is currently sent to customers by
right-clicking a folder in Windows Explorer, because it has no delivery code
path. Measured facts as of 2026-09-07:

1. **The artefact.** `sites/permian-block087-2026-08-11/deliverable_unpublishable/screening/`
   holds `screening-report.md` (65 KB), `screening-report.pdf` (30.3 MB,
   76 pages), `README.txt` (817 B) and `images/` (296 PNGs).

2. **`ship()` refuses it, and the refusal is not a gate.**
   `tnv/delivery/ship.py::_resolve_artifacts` (line ~448) looks only in
   `site_dir/"deliverable"` and requires a `*-customer-portal.html`
   (`_HTML_GLOB`, line 94). That directory does not exist for this site, so
   `ship()` raises `ValueError` before touching S3 or SMTP.

   **This module already documents that the refusal is incidental.** The
   `cmms_webhook` branch of `ship()` carries this comment:

   > "This channel reads `analysis/` directly and POSTs, so it is the one
   > delivery path that never touches `deliverable/` and therefore never
   > inherited the directory routing that protects the others: after the portal
   > fix an unpublishable run leaves `deliverable/` empty and the email and
   > signed_link channels fail at `_HTML_GLOB`. This one sailed past."

   So the `signed_link` and `email` channels have **no explicit publishability
   check at all**. Their entire protection is that the directory they read is
   empty on an unpublishable run. `_resolve_artifacts` is directory routing that
   behaves like a gate; it is not one.

3. **A customer-facing folder is nested inside a quarantine folder.**
   `deliverable_unpublishable/README.txt` opens "NOT FOR CUSTOMER DELIVERY" and
   sits as a sibling of `screening/`, alongside three barred punch-list exports
   (`*-anomalies.xlsx` / `.kml` / `.geojson`). One wrong right-click on the
   parent sends all of it. That parent README is regenerated on every run by
   `tnv/analyze.py::_write_unpublishable_readme` (line 753), so no hand-edit to
   it survives.

4. **The egress leaves no record.** A hand-send produces no
   `deliverable.egressed` audit event and no DLP sensitivity class, for a bundle
   of confidential thermal imagery carrying per-finding GPS coordinates.
   `tnv/delivery/` emits both on the normal path.

5. **There is no zip step anywhere in the repo.** A search for `make_archive`
   or `ZipFile` returns only KMZ *reading* in `tnv/preflight.py`.

6. **The PDF is self-contained - and this was not previously stated anywhere.**
   `tnv/screening_pdf.py::write_screening_pdf` writes an intermediate HTML with
   `images/`-relative `src` attributes, renders it through headless Edge
   (`tnv.report.html_to_pdf`), and unlinks the HTML. The 296 crops are
   rasterised into the 30.3 MB output. `screening-report.md` and `images/` are
   the **source** for the PDF, not co-deliverables.

---

## Decision

Neither of the two candidate shapes as proposed. Three changes, in this order.

### D1 - The unit of egress is the PDF. There is no zip.

`tnv screening --package` copies `screening-report.pdf` to
`sites/<site>/outbox/<site-slug>-thermal-screening-<flight-date>.pdf`, records
its SHA-256, and writes a one-file manifest beside it. `README.txt`,
`screening-report.md` and `images/` stay where they are as build inputs and are
**not** sent.

This is the change that removes the near-miss at its root: the unit of transfer
becomes a single named file in a directory that contains nothing barred, so
there is no parent folder to right-click.

### D2 - Packaging and the egress record are separate concerns, and the egress record is shared.

Extract the audit/DLP concern out of `ship()` into `tnv/delivery/egress.py`:

```
record_egress(
    site_dir, *, deliverable_path, channel, sensitivity_class,
    recipient_id, customer_slug, site_id, mission_id, vertical,
    actor, pre_flight_checklist_completed, extra_details=None,
) -> str            # returns the egress_timestamp_utc it recorded
```

`ship()` is refactored to call it (no behaviour change; see the golden-record
test in Consequences). `tnv screening --package` calls it with
`channel="physical_media"` - one of the eight channels the DLP framework
Section 2 already enumerates.

`record_egress` resolves the site's structural sensitivity class via
`tnv.delivery.sensitivity.resolve_sensitivity_class_for_site` and treats it as a
**floor**, raising when the caller-supplied class is weaker.

> **Live defect this closes, independent of the screening question.**
> `tnv/delivery/cli.py`'s `--sensitivity` defaults to `farmer_confidential` and
> `ship()`'s kwarg defaults the same. `resolve_sensitivity_class_for_site`
> exists and is used by three operator-app services, but **`ship()` never calls
> it.** Shipping a substation site from the CLI with default flags writes
> `sensitivity_class: "farmer_confidential"` into a `deliverable.egressed`
> record for BCSI data. The GUI Deliver panel defaults correctly by vertical
> (`_DEFAULT_SENSITIVITY_BY_VERTICAL`), but it is a combo box the operator can
> change, and the CLI has no such default at all. Same shape as #610.

This is not "inventing a second egress path with no audit trail". The DLP
framework already says the platform does not auto-emit `deliverable.egressed`
and that "the operator triggers the emit via tooling"
(`tnv/audit_log.py` line 142ff). Hand-carried egress is an inventoried channel
with no tooling. D2 is that tooling.

### D3 - `outbox/` is a new top-level sibling. The build directory does not move.

`sites/<site>/outbox/` is created. `deliverable_unpublishable/screening/` stays
exactly where it is.

`outbox/` is a different axis from `deliverable/` and
`deliverable_unpublishable/`: those two name **claim strength** ("cleared by
model stage" / "not cleared"), and the screening bundle's whole premise is a
third claim strength that neither name describes. `outbox/` names **state** -
staged for egress - which composes with either.

`tnv/analyze.py::_write_unpublishable_readme` gains a paragraph, emitted **only**
when `screening/` or `substation_screening/` exists under the export dir, that
names the subdirectory as an exception and points at `outbox/`. Conditional,
because unconditional text naming a directory that may not exist is its own
confusion.

---

## Data flow - the affected slice

```mermaid
flowchart TD
    subgraph capture["Capture + processing (unchanged)"]
        DRONE["M300 / M30T<br/>R-JPEG + RGB"] --> ING["tnv ingest<br/>SD card to raw/"]
        ING --> S3RAW[("Object storage<br/>raw frames")]
        ING --> EXTR["tnv.rjpeg extractor<br/>radiometric 0.1.0-candidate"]
        EXTR --> DET["tnv detect<br/>hotspot_unet-0.4.0-candidate"]
        DET --> SUM["analysis/detect_summary.json<br/>unpublishable + reasons"]
        DET --> ANOM["analysis/anomalies.json<br/>+ solar_detections.json"]
    end

    ANOM --> RQ["review_queue/<br/>human adjudication"]
    SUM --> GATE{"publishability gate<br/>tnv.analyze routing"}

    GATE -->|"publishable"| DELIV["deliverable/<br/>portal HTML + inspection PDF"]
    GATE -->|"unpublishable"| QUAR["deliverable_unpublishable/<br/>xlsx + kml + geojson + README<br/>NOT FOR CUSTOMER DELIVERY"]

    RQ --> SCR["tnv screening<br/>assert_no_money_or_count<br/>assert_deliverable_stage"]
    SCR --> BUILD["deliverable_unpublishable/screening/<br/>md + images/ + README = BUILD OUTPUT"]
    BUILD --> PDF["tnv.screening_pdf<br/>headless Edge, crops rasterised in"]
    PDF --> BUILD

    BUILD -.->|"NEW D1: tnv screening --package<br/>re-asserts gates, copies PDF only"| OUT["sites/site/outbox/<br/>thermal-screening.pdf<br/>+ manifest.json sha256"]

    DELIV --> SHIP["tnv.delivery.ship<br/>_resolve_artifacts UNCHANGED"]
    SHIP --> S3["S3 upload + presigned URL"]
    SHIP --> SMTP["SMTP"]
    SHIP --> CMMS["Customer CMMS webhook<br/>explicit unpublishable check"]
    SHIP --> CLOUD["Terranova cloud<br/>ADR-0033 double hard gate<br/>UNTOUCHED"]

    SHIP --> REC["NEW D2: tnv.delivery.egress.record_egress<br/>sensitivity floor from site vertical"]
    OUT -.->|"channel = physical_media"| REC
    REC --> AUDIT[("analysis/audit_log.jsonl<br/>deliverable.egressed")]

    QUAR -.->|"BARRED: no packaging path,<br/>no resolver, no egress record"| X(("X"))

    style OUT fill:#d7f5dd,stroke:#2b7a3f
    style REC fill:#d7f5dd,stroke:#2b7a3f
    style QUAR fill:#fde2e2,stroke:#b32020
    style X fill:#fde2e2,stroke:#b32020
    style GATE fill:#fff3cd,stroke:#a9791c
```

---

## Consequences

### What gets safer

- The unit of transfer is a single file in a directory holding nothing barred.
- Every customer-facing egress emits `deliverable.egressed`, including the
  hand-carried one. `deliverable.egressed` is already in
  `tnv/audit_log.py::KNOWN_EVENT_TYPES` - no new event type, no registry edit.
- `ship()`'s existing CLI sensitivity-class hole closes as a side effect,
  because the floor check lives in the shared function.
- `_resolve_artifacts` and `_HTML_GLOB` are not touched, so the `signed_link` /
  `email` channels keep the empty-directory protection they currently rely on.

### What gets riskier, and the mitigation

- **`outbox/` becomes a directory nobody clears.** Same bug class as the
  596-PNGs-for-a-296-finding-report stale-crop bug that `write_screening_export`
  already guards against, one level up. `--package` must sweep `outbox/` of
  files it did not just write - scoped to that directory, non-recursive, logged
  by count, mirroring the existing sweep. `docs/operator/START-HERE.md`'s
  "what is cleared between runs" list needs `outbox/` added.
- **30.3 MB exceeds the common 25 MB mail-attachment ceiling.** If `outbox/`
  ever routes through `ship()`'s `email` channel it must be link mode.
  `tnv/delivery/email.py`'s attachment mode should refuse over a size threshold
  rather than let SMTP bounce with an opaque error.
- **The `ship()` refactor can silently reshape an audit record.** A
  regulator-replayable record that changes shape is worse than one that is
  missing. The refactor lands with a test asserting the emitted `details` dict
  for a `signed_link` ship is byte-identical to a checked-in golden.

### What this deliberately does not do

- Does not make the screening findings appear in the customer portal or the
  cloud. D-SP2's exit condition (a second adjudicated site) still governs that.
- Does not touch ADR-0033's double hard gate.
- Does not make substation packaging available. See below.

---

## The substation parallel - and why it must refuse

`tnv/substation_screening.py::assert_cip_public` raises unless **every** entry
is exactly `"public"`, and it runs inside `write_substation_screening_export`,
at the write boundary. This ADR does not move it, weaken it, or route around it.

But two rules follow, and one blocking finding.

**Rule 1 - packaging re-asserts, it does not trust.** `--package` must never be
"seal whatever is in this directory". A directory can be hand-built or left over
from a superseded run. The packaging step reads `entries.json` back and re-runs
the gates on what it is about to seal: `assert_no_money_or_count` +
`assert_deliverable_stage` for solar, and `assert_cip_public` additionally for
substation. This is `write_substation_screening_export`'s own stated rule -
"a filter applied at only one of several entry points is not a gate" - applied
one layer up.

> **STATUS 2026-09-09 - IMPLEMENTED, and the rule as first written could not
> be.** `--package` shipped (#826) doing exactly what the paragraph above
> forbids by name: it verified a PDF existed and was newer than its markdown,
> and sealed it. Neither check looks at content.
>
> The reason it was written that way is that **Rule 1 rests on a premise that
> was false for solar.** `entries.json` was written only by
> `write_substation_screening_export`; the solar export wrote a markdown, a
> PDF, a README and crops, and nothing structured. There was no file to read
> back, so the rule could not be followed as literally stated - and that was
> not noticed when the rule was written, because the substation path was the
> one being examined.
>
> `write_screening_export` now writes `entries.json` from **the same `rows`
> the gates already ran on**, so the record cannot describe a different set of
> findings than the one that passed, and
> `_assert_bundle_still_passes_its_gates` re-runs both gates on it. A bundle
> exported before this date has no such file and is **refused**, loudly, with
> a message saying to re-export: "cannot check" must not read as "checked and
> fine".
>
> One thing the implementation had to add that the rule does not mention: an
> **empty** entries list satisfies every `for row in rows` gate, so zero rows
> would pass both assertions and package a PDF whose claims were checked
> against nothing. An empty list is refused separately.

**Rule 2 - substation `--package` REFUSES today, with a message naming the
gaps.** Four verified differences from solar mean a substation bundle is not
packageable:

1. **No PDF, and no crops.** `write_substation_screening_export` writes only
   `substation-screening-report.md` and `entries.json`. `tnv/screening_pdf.py`
   is hardcoded to `screening-report.md` (line ~191) with `_IMAGE_RE` anchored
   at `images/`. D1's "the PDF is the unit of egress" argument does not hold for
   substation because there is no PDF.
2. **No README.** Solar's bundle carries the "SCREENING DELIVERABLE - this IS
   for the customer" statement that makes its claim boundary legible. Substation
   has none.
3. **BLOCKING: `entries.json` carries unrounded coordinates and bay names.**
   `SubstationScreeningEntry.to_row` builds a dict comprehension over
   `self.__dict__` excluding `asset_key` - it strips and pseudonymises
   `asset_key`, and it does nothing else. It copies `lat`, `lon` and `bay_name`
   verbatim. The docstring above it says `coordinate_precision_m` rounds
   `lat`/`lon`, but that rounding lives in
   `tnv/masking.py::MaskingPolicy.apply_to` (line ~545), and
   `substation_screening.py` imports only `pseudonymise` from that module -
   never `apply_to`, never a policy. So the write boundary that was hardened
   specifically because a composite string leaked BES topology emits
   ~0.11 m coordinates and a "Bay 4 / 138kV / Breaker 4-3" string as plain
   top-level fields.

   This is the same failure the module's own comment describes ("masking would
   have reported success while the same information shipped intact two lines
   down"), reappearing one field over. **It needs its own verification and fix
   before any substation packaging exists** - it is not created by this ADR, and
   this ADR must not hand it a delivery button.

4. **The salt is not recorded.** `--delivery-salt` is a CLI arg with no
   persistence. A sealed bundle must carry a salt *identifier* in its manifest
   (never the salt) or the operator cannot honour "rotate per recipient".

A working `--package` for solar plus a silently-weaker one for substation is
the failure path producing the value that means fine. A typed refusal naming
these four items is the correct output for a channel that is not ready.

---

## Alternatives considered

### (A) `tnv screening --package` emits a zip, no audit trail - REJECTED as scoped, ADOPTED in part

Correct instinct on the packaging half, wrong on two counts.

- **The zip is unnecessary.** Measured: the PDF already embeds the crops. A zip
  would ship the markdown source and 296 loose PNGs alongside a PDF that
  contains them, tripling the payload and re-creating the "which file do I open"
  problem `write_screening_pdf` was written to solve.
- **No audit trail is a real compliance hole,** and an avoidable one. A bundle
  of geolocated confidential thermal imagery leaving without a
  `deliverable.egressed` record is exactly the artefact a tenant auditor asks
  for under CAIQ IVS-09 / SIG Section D. D2 keeps A's packaging shape and
  removes the hole.

### (B) Teach `ship()` a screening artefact resolver - REJECTED

The trade in the question was "does (B) weaken a load-bearing gate?" The answer
is sharper than yes: **`_resolve_artifacts` is not a gate at all, and that is
what makes (B) dangerous.**

`ship()`'s own `cmms_webhook` comment records that the file channels never had a
publishability check - they inherited protection from directory routing.
Teaching `_resolve_artifacts` a second directory does not weaken a gate; it
deletes the only thing standing in for one on the two channels that move files.
The fix would then be the same one `cmms_webhook` needed: an explicit
`_load_detect_summary` check bolted into `ship()` - which must then carve out
screening, which is precisely the "unpublishable run vs unpublishable run
containing a deliverable sub-artefact" distinction. (B) forces that distinction
into the one function that currently does not need it, and it forces it for
solar, substation, methane and agriculture at once, in a resolver with no
vertical awareness whatsoever.

Note for the record: this is **not** the same as the (b) that D-SP2 rejected.
D-SP2's (b) was letting a human verdict substitute for `-prod` in the cloud
findings gate. The question's (B) is a file-channel artefact resolver. They are
different doors. The rejection reasoning generalises, but it is worth not
conflating them, because doing so over-weights the precedent.

### (C) Move `deliverable_unpublishable/screening/` out entirely - REJECTED

Directly addresses the nesting near-miss, and it breaks more than it fixes.

Breaks: `tests/test_screening.py:756,789`; `tests/test_screening_cli.py:144`;
`tests/test_substation_screening.py:220-226` (asserts the literal prefix
`deliverable_unpublishable/substation_screening/`);
`docs/operator/daily-workflow.md:463,510`; `SCREENING_SUBDIR`'s docstring; and
the real cost - **D-SP2's recorded reasoning**, which is that this location
"is not a workaround, it is the DESIGNED path". Moving the build output re-opens
a closed decision to solve a problem that D1 solves without re-opening it. The
directory is a build output; what needed fixing is that it was also the thing
you send.

### (D) A third `deliverable_screening/` top-level directory - REJECTED

The two-name vocabulary `deliverable/` / `deliverable_unpublishable/` is
enumerated in `compliance/frameworks/data_leakage_prevention.md` (4.1 item 1,
cited as a *controlling artefact*), `raci_matrix.md:290,723`,
`nerc_cip_customer_playbook.md:285`, `monitoring_activities.md:184`,
`docs/operator/START-HERE.md:243,273`, and the banners of the three
`bin/tnv-*.ps1` domain scripts. A third `deliverable_*` member forces an edit to
all of them and creates a name whose claim strength is ambiguous by
construction. `outbox/` sits on a different axis and leaves the vocabulary
intact.

### (E) Put the bundle in `deliverable/` - REJECTED outright

DLP framework 4.1 checklist item 1 reads, verbatim: "the deliverable is in
`<site_dir>/deliverable/`, not `<site_dir>/deliverable_unpublishable/`". Putting
non-`-prod` output there makes an auditable control statement false. It would
also enable the GUI Deliver panel's `has_files` gate on a site whose
`deliverable/` has no portal HTML, so Ship would light up and then raise at
`_HTML_GLOB`.

---

## Does this need an ADR? Yes, and not under ADR-0033.

ADR-0033 governs the **edge to cloud findings ingest contract**; its D1 is about
what may enter the cloud API. Nothing in this decision goes near it. `ship()`'s
file channels and the `deliverable.egressed` record are governed by
`compliance/frameworks/data_leakage_prevention.md` - a framework, not an ADR -
and by D-SP2, which lives in a scoping memo and decided only where the export is
**written**, explicitly not how it **leaves**. That gap is why this is
ADR-level rather than an implementation detail: it establishes a directory in
the site layout, a new audit call site for a regulator-replayable event, and a
rule about which artefacts may be packaged. All three are things a later
engineer must not quietly re-decide.

---

## Follow-up tasks

### `backend`

- **B1** - Extract `tnv/delivery/egress.py::record_egress` from
  `tnv/delivery/ship.py` (the `audit_emit` block, lines ~380-427). Refactor
  `ship()` to call it. Lands with a golden-dict test proving the `details`
  payload for a `signed_link` ship is unchanged. ~150 LOC + tests.
- **B2** - Add the sensitivity-class **floor** check inside `record_egress`
  using `tnv.delivery.sensitivity.resolve_sensitivity_class_for_site`. Raises
  when the caller's class is weaker than the site's structural class. Closes the
  `tnv/delivery/cli.py --sensitivity` default hole. ~80 LOC + tests. **Ship this
  even if the rest of the ADR is deferred** - it is a live defect on the
  existing path.
- **B3** - `tnv screening --package`: re-assert `assert_no_money_or_count` +
  `assert_deliverable_stage` against the on-disk bundle, copy
  `screening-report.pdf` to `sites/<site>/outbox/`, write `manifest.json`
  (sha256, source bundle path, generator version, salt identifier when
  applicable), sweep `outbox/` of files this run did not write, then call
  `record_egress(channel="physical_media")`. Refuses when no PDF exists.
  ~250 LOC + tests.
- **B4** - Size guard in `tnv/delivery/email.py` attachment mode: refuse over a
  configurable threshold (default 20 MB) with a message naming link mode.

### `compliance`

- **C1** - Add `outbox/` to `compliance/frameworks/data_leakage_prevention.md`
  Section 2 (channel inventory) and 4.1 item 1, so checklist item 1 reads "in
  `deliverable/` or `outbox/`, never `deliverable_unpublishable/`".
- **C2** - Record in the DLP framework that `physical_media` egress now has
  tooling, moving ISO A.8.12 from "documented procedure" toward the "Advanced"
  definition Section 7.2 currently disclaims.
- **C3** - **Verify and fix**
  `tnv/substation_screening.py::SubstationScreeningEntry.to_row`: it emits
  `lat`/`lon` at full precision and `bay_name` verbatim, and never calls
  `tnv.masking.MaskingPolicy.apply_to` where `coordinate_precision_m` lives.
  Confirm against a real substation export before assuming the read is right;
  if confirmed, this is a BES-topology exposure at a write boundary that was
  hardened for exactly this failure. **Blocks any substation packaging work.**
- **C4** - Decide whether a hand-carried `physical_media` egress of
  `farmer_confidential` imagery requires the eight-item checklist witness in the
  same way `ship()` does. `--package` should carry
  `--pre-flight-checklist-completed` with the same semantics.

### `frontend` (operator GUI)

- **F1** - `terranova_operator/screens/pipeline_panels/deliver.py` lists only
  `deliverable/` and gates Ship on `has_files` there, so the panel is inert for
  every screening site and the operator is pushed to Explorer by design. Add an
  `outbox/` section with an Open-folder button and a "Record egress" action
  wired to `record_egress`. Do **not** wire `outbox/` into the Ship button -
  `ship()`'s resolver stays unchanged per D2.
- **F2** - `tnv screening` has no GUI caller at all (verified: it appears only
  in `tnv/_top_launcher.py`). Add it to the pipeline panels so the bundle can be
  produced without a terminal.

### `cv-ml`

- **M1** - Generalise `tnv/screening_pdf.py` off the hardcoded
  `screening-report.md` filename and the `images/`-anchored `_IMAGE_RE`, so a
  substation bundle can render. Prerequisite for substation packaging, blocked
  behind compliance C3.

### `geospatial`

- **G1** - Confirm what coordinate precision the solar screening PDF actually
  prints per finding, and whether `outbox/` egress of a
  `farmer_confidential`-classed PDF at that precision is within the masking
  policy the site declares. The solar bundle was reviewed as an honesty
  artefact, never as an egress artefact.

### `flight-ops`

- **N1** - None. This decision does not touch capture, mission planning or the
  flight record.
