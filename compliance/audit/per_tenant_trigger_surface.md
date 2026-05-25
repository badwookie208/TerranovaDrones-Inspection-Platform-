# Per-tenant trigger-surface audit — framework + worked example

| Field | Value |
|---|---|
| Document version | v1.0 — 2026-05-22 |
| Document owner | `compliance` agent |
| Authoring trigger | "Highest-leverage remaining compliance gap" surfaced at the close of `docs/compliance/regulatory-threshold-audit-2026-05-22.md` "Sixth follow-up" (state breach-notification matrix verification). |
| Review cadence | Annual minimum for the framework; per-tenant audit re-run on any change to the tenant's site footprint, any added jurisdiction, any change to the EXIF / site.toml field set the platform consumes, or any amendment to a covered state's PII definition. |
| Status | **Framework + worked example.** Not a one-time compliance certification; not data-by-data per active tenant (the platform has no live tenants as of 2026-05-22). |

---

## 0. Preamble — NOT LEGAL ADVICE

**This audit framework supports the sales-engineering pre-flight; it is
not legal advice.** Counsel review is required before a tenant's first
delivery, especially where the tenant's site footprint or data-subject
residency includes **Florida** (FIPA geolocation trigger) or
**Washington** (broad PII + private right of action). The framework
helps the sales engineer assemble a defensible posture; it does not
opine on whether a specific tenant's facts satisfy any specific
statute's safe-harbour test.

**PII class mapping for the field catalogue**: see
`compliance/frameworks/privacy_pii_protection.md` Section 2 (added
2026-05-23 twenty-third follow-up) for the 9-class PII inventory.
Each class in the framework's master table cross-references specific
rows in this file's §2.1-§2.6 surfaces — e.g., Class 1 (Operator
identity) anchors to §2.4 review sidecar + §2.5 audit log; Class 4
(GPS / geolocation) anchors to §2.1 (EXIF GPS), §2.3 (detection-record
`centroid_lat` / `centroid_lon` + `geometry`), §2.5 (audit-log
`details.deliverable_path`). The framework's Section 2.1 surface-
mapping table is the navigation key from this file's per-surface
catalogue back to the per-class regulatory anchor + platform-side
control.

The framework is referenced from:

- `compliance/agreements/data_processing_addendum_template.md` §6.1
  (per-tenant fill-in lines; the trigger-surface audit reference number
  is the gating dependency for the DPA's domicile + customer-state rows).
- `compliance/runbooks/incident_response.md` §C header (state-law
  clocks; the trigger-surface audit determines which clocks apply).
- `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  (the matrix that this audit framework operationalises per-tenant).
- `compliance/frameworks/data_leakage_prevention.md` Section 3
  (Pseudonymised sensitivity-class row references this audit's §4
  per-state pseudonymisation safe-harbour analysis for the cross-
  channel egress matrix; this is the per-tenant egress-channel-
  selection anchor — the DLP framework selects the channel per
  sensitivity class, this audit selects the safe-harbour eligibility
  per state of residency).

---

## Section 1 — The trigger calculus

Most state breach-notification statutes follow the same legal premise:
the notification regime fires when a breach exposes **a real name plus
one or more identifiers** that, taken together, can be used to harm a
specific natural person. The platform's *exposure scope* is the SET of
all (name-like, identifier-like) field pairs that co-locate in the
same artifact — a detection record, an audit-log line, a deliverable
file, a sidecar review JSON, a raw uploaded EXIF tag. If a single
artifact in the platform's exposure scope contains both a name-like
field AND a triggering identifier under a given state's PII definition,
that state's breach-notification clock will fire if the artifact is
breached.

Three state-specific deviations from the standard "name + identifier"
rule materially change the trigger calculus for the TerranovaDrones
platform:

- **Florida (FIPA, Fla. Stat. § 501.171(1)(g), as amended by
  Ch. 2023-201)** — geolocation IS a triggering identifier when
  co-located with a real-name field. This is the single most material
  divergence: the platform's mission GPS coordinates, when paired with
  ANY real-name field anywhere in the exposure scope (operator EXIF
  Author tag, farmer billing record, sole-proprietor utility-customer
  name), satisfy the trigger.
- **Washington (RCW § 19.255.005)** — broadest PII definition of the
  10 in-scope states; includes passport / military / student ID,
  electronic signature, broad biometric coverage. Operator passport
  scans, military-base-issued IDs, or biometric badge data co-located
  with platform data DO trigger. Washington also has an **explicit
  private right of action** (RCW 19.255.040) — the only such regime in
  the 10-state matrix.
- **New York (N.Y. Gen. Bus. Law § 899-aa(1)(b), as amended 2024-12-21
  effective 2025-03-21)** — biometric trigger covers fingerprint,
  voiceprint, retina/iris image, and (post-amendment) medical /
  health-insurance information. Any platform handling of facial imagery
  or voice recordings (e.g. crew audio annotations attached to a
  mission) materially raises the trigger surface.

Per the matrix's TerranovaDrones-specific risk verdict
(`compliance/jurisdictions/us_state_breach_notification_matrix.md` §6),
a stripped-down `tenant_id + GPS + EXIF` breach triggers **9 NO, 1 YES**
across the 10 in-scope states — Florida is the only YES. The realistic
case for an operator-laptop loss (Windows user profile, operator
payroll records, and tenant data co-located on the same device) hits
**all 10 YES**.

This per-tenant audit operationalises the matrix verdict against the
actual TerranovaDrones platform field set; it produces a per-tenant
verdict that is the gating dependency for any pseudonymisation
safe-harbour defense.

---

## Section 2 — Cross-platform field catalogue

This section enumerates EVERY platform field that could carry a
name-like or identifier-like value. The catalogue was assembled by
inspecting the actual code (`tnv/ingest.py`, the four
`ml/inference/*/record.py` modules, `frontend/review_data.py`,
`tnv/audit_log.py`, `tnv/masking.py`) and a representative sample of
`sites/*/site.toml` files (`example-methane`, `example-substation`,
`example-agriculture`, `permian-demo-block-a`,
`acme-energy-permian-block-7`). Fields not in the code are not in the
catalogue; speculative tags are explicitly marked.

**Categories** (used in the table):

- `name-like` — first / last / full / pilot / reviewer / operator /
  customer name; logo file paths that embed a customer name.
- `identifier-like` — SSN / DL / passport / financial / biometric /
  credential / certificate number; in the platform's case the primary
  worry is `pilot_credential` (a Part 107 certificate number),
  `sensor_calibration_id` (camera serial-coupled), and EXIF
  `SerialNumber` if it were ever read (today: not consumed).
- `pseudonym-like` — operator-chosen slugs that could be real names
  depending on operator naming convention (`tenant_id`, `site_id`,
  `mission_id`); cryptographic re-identification handles (`raw_sha256`).
- `geolocation` — WGS-84 lat / lon / alt; centroid_lat / centroid_lon;
  GeoJSON polygon vertices.
- `operationally-sensitive` — BCSI / CEII / `farmer_confidential`
  fields that are not regulated as PII per se but are sensitive under
  NERC CIP-011-3 / 18 CFR § 388.113 / CIPSEA respectively.

### 2.1 EXIF-side (raw uploaded thermal / RGB frames before extraction)

`tnv/ingest.py::audit_folder` is the platform's only EXIF reader. The
solar / methane / substation / agriculture extractors call
`exifread.process_file(...)` indirectly via the ingest audit; the
specific tags the platform *consumes* are limited. The catalogue
below distinguishes "platform reads it" vs. "tag is present in the
file the operator uploaded but the platform does not currently
consume".

| Field | Where the platform handles it | Category | Co-locates with | Current masking coverage | Exposure verdict |
|---|---|---|---|---|---|
| `Image Model` / `EXIF Model` | `tnv/ingest.py:84` — read for the known-camera check | identifier-like (camera-model serial proxy) | every other EXIF tag on the same frame | NONE — not in any `MaskingPolicy` field; not redacted at ingest | raw uploaded frames (never leaves the operator's device after ingest), but copied into `IngestReport.exif_sample` and persisted in the audit report JSON. |
| `EXIF DateTimeOriginal` / `Image DateTime` | `tnv/ingest.py:171` — read into the audit report | geolocation-adjacent (combined with GPS = a person-at-place-and-time) | GPS, camera model, every other tag on the frame | NONE | persisted in `IngestReport.exif_sample`; copied into `extraction_provenance` indirectly through extractor sub-modules. |
| `EXIF Emissivity` / `EXIF ReflectedApparentTemperature` | `tnv/ingest.py:157,162` — read into the audit report | not PII | radiometric calibration context | n/a | non-sensitive. |
| `GPS GPSLatitude` / `GPSLongitude` / `GPSAltitude` | mentioned in `thermography/extract/solar/rjpeg.py:394` as a TODO; **NOT actually consumed today** (the helper function `_pose_from_exif` raises `NotImplementedError`). The platform's GPS pathway flows through the per-extractor `telemetry_path` CSV, not EXIF. | geolocation | EXIF datetime, camera model, all other EXIF on the same frame | `coordinate_precision_m` on the export side (post-extraction); EXIF-side scrub is FUTURE BUILD (see Section 6 deny-list recommendation). | future-state concern; today, the GPS that the platform actually persists is the telemetry-CSV-derived GPS in `extraction_provenance`, not raw EXIF. |
| `Image Make` / camera make string | `tnv/ingest.py` indirectly (via `_camera_model_from_exif` which reads `Image Model` / `EXIF Model`) | identifier-like (low risk) | camera model | NONE | low risk; non-PII. |
| `Author` / `Artist` / `Copyright` / `OwnerName` | **NOT consumed by the platform anywhere** (grep confirms). DJI / FLIR firmware may or may not write these depending on camera configuration; the platform does NOT read them, but they REMAIN IN the uploaded JPEG byte stream until something strips them. | name-like (when populated by the operator's camera) | every tag on the frame | NONE — the bytes are still in the file the operator's downstream system sees. | **PRIMARY DENY-LIST CANDIDATE.** See Section 6. The platform's mission has no use for these tags; carrying them in the raw archive expands the trigger surface unnecessarily, especially for FL exposure. |
| `SerialNumber` / `LensSerialNumber` | NOT consumed by the platform. May be written by DJI / FLIR firmware. | identifier-like (camera serial; re-identifiable if the operator's serial table is breached separately) | every other tag | NONE | secondary deny-list candidate. |
| IPTC `Byline` / `Credit` / `Contact` keywords | NOT consumed by the platform. Typically NOT written by DJI / FLIR consumer firmware; could be added by photo-management workflows the operator interposes. | name-like | every tag | NONE | not a concern today; flag for ingest-scrub if the operator's workflow ever interposes such a step. |
| Custom DJI `MakerNote ...` keys (drone-dji namespace) | partially consumed (mission heading / RTK flags are referenced as TODOs in `thermography/extract/solar/rjpeg.py:395-397`); pilot certificate numbers are NOT consumed today and are not known to be embedded in stock DJI firmware. | mostly geolocation context | telemetry, GPS | NONE | low concern today; flag for re-audit if DJI ever publishes a pilot-certificate MakerNote key. |

### 2.2 Site.toml-side

A representative scan of `sites/*/site.toml` produced this catalogue.
All entries verified against actual files in the `sites/` tree.

| Field | Source location | Category | Co-locates with | Masking coverage | Exposure verdict |
|---|---|---|---|---|---|
| `[customer].name` | every example site.toml (`example-methane`, `example-substation`, `acme-energy-*`, `permian-demo-block-a`) | name-like (operator's customer name) | every other site.toml field; flows into deliverable headers | NONE in `MaskingPolicy` today | persists in the deliverable file headers, may be embedded in XLSX cover pages and PDF reports. |
| `[customer].slug` | `example-substation`, `acme-energy-permian-block-7`, `demo-review-2026-05-22` | pseudonym-like (operator-chosen short identifier) | every other site.toml field | NONE | persists in deliverable filenames and possibly path segments. |
| `[customer].logo_path` | `example-methane`, `acme-energy-permian-block-7`, `permian-demo-block-a` | name-like (file paths often embed a customer name — e.g. `customers/acme-energy/logo.png`) | every other site.toml field | NONE | the file path string is persisted in run reports and may leak into deliverables; the logo image itself ends up in the deliverable header. |
| `[flight].pilot` | `example-methane:21`, `example-substation:17` (REPLACE placeholder), `acme-energy-permian-block-7:19`, `permian-demo-block-a:16` | **name-like** (operator's pilot full name — "J. Martinez" in the real-shape examples) | every other site.toml field; flows into mission record audit trail | NONE | **HIGH PRIORITY MASKING-REQUIRED candidate.** Real pilot names persist in mission-record JSON and may appear in deliverables. Co-locates with GPS and with EXIF datetime — under Florida's FIPA the (pilot, GPS) co-presence is a name + geolocation pair and triggers § 501.171. |
| `[flight].pilot_credential` | `example-methane:22` ("Part 107 sUAS"), `acme-energy-permian-block-7:20` ("ITC Level II, Part 107 sUAS"), `permian-demo-block-a:17` (same) | **identifier-like** — Part 107 sUAS certificate / ITC thermography certificate. A Part 107 sUAS certificate number is a credential under most state PII definitions (`SSN/DL/credential`-class identifier). | `[flight].pilot` (name); EXIF datetime; GPS | NONE | **HIGH PRIORITY DENY-LIST candidate.** The actual examples store only the certificate *type* ("Part 107 sUAS"), not the certificate *number* — but the field name implies number-class content and the platform does not prevent an operator from storing the number. Recommend either (a) deny-list at ingest, or (b) document the field as "type-only, never the number" in `[flight].pilot_credential`'s site.toml comment header. |
| `[site].name` | every example site.toml | operationally-sensitive (site name often embeds a location — "Permian Block 7", "North 80 — Corn Field") | every other site.toml field; deliverables | NONE in default `MaskingPolicy`; operator could list in `redact_metadata_keys` | for substation domain, site name often identifies a BES facility — CEII-sensitive even if not PII. |
| `[site].short_id` | every example site.toml | pseudonym-like (short slug) | every other site.toml field | NONE | same exposure as `tenant_id` — persists in detection records as `site_id`. |
| `[site].location` | `example-methane:12` ("Permian Basin, Reeves County, TX, USA"), `acme-energy-permian-block-7:9`, `permian-demo-block-a:7` | geolocation (text geocode) | every other site.toml field | NONE | low PII concern (county-level text) but combined with `[flight].pilot` produces a (person, place) pair that triggers FL FIPA. |
| `[methane].tenant_id` | `example-methane:34` ("acme-energy") | pseudonym-like (operator-chosen slug; could be real names depending on operator naming convention — "acme-energy" is a brand name, "smith-family-farms" would be a real surname) | every detection record; audit log; deliverable | `pseudonymise_tenant_id` in `MaskingPolicy` | **MASKING-REQUIRED.** Default site.toml does not enable this; the policy must be opted in. |
| `[methane].site_id` | `example-methane:35` ("permian-reeves-block-3") | pseudonym-like | every detection record | NONE | similar to `tenant_id` but no current pseudonymise flag. |
| `[methane].mission_id` | `example-methane:36` ("mission-2026-05-20-001") | pseudonym-like | every detection record | NONE | low risk if naming convention is `mission-<date>-<seq>`. |
| `[methane.calibration].sensor_calibration_id` | `example-methane:65` ("GF77-2026-04") | identifier-like (camera-serial-coupled identifier) | every detection record via `extraction_provenance` | listed in `MaskingPolicy.redact_metadata_keys` recommended (per `tnv/masking.py:48` example) | non-PII; operationally sensitive. |
| `[substation].bay_id` | `example-substation:26` ("Bay 4 / 138kV / Breaker 4-3") | operationally-sensitive (BES topology identifier — BCSI when paired with substation name) | every substation detection | `redact_metadata_keys = ["bay_id"]` in `MaskingPolicy` (default example in `tnv/masking.py:49`) | non-PII; BCSI-sensitive. |
| `[substation].bay_name` | derived field referenced in `ml/inference/substation/record.py:132` | operationally-sensitive | every substation detection | `redact_metadata_keys = ["bay_name"]` (default example) | same as `bay_id`. |
| `[substation].nerc_cip_classification` | `example-substation:33` ("unknown") | not PII | every substation detection | n/a | non-PII; the classification itself is a regulatory tag. |
| `[agriculture].field_name` | `example-agriculture:30` ("North 80") and field-context | name-like / operationally-sensitive (some operators name fields after the landowning farmer — "Smith South 40") | every agriculture detection | `redact_metadata_keys = ["field_name"]` recommended (per `tnv/masking.py:49` example) | **CONDITIONAL** — depends on operator naming convention. For ag tenants where field naming includes a farmer surname, this field becomes name-like and the (`field_name`, `centroid_lat`, `centroid_lon`) triple becomes a FL FIPA trigger candidate. |
| `[agriculture].data_classification` | `example-agriculture:28` ("farmer_confidential") | not PII | every agriculture detection | n/a | CIPSEA-sensitive, not PII. |
| `[acquisition].notes` | `permian-demo-block-a:37` ("Clear sky, no curtailment, all 18 inverters online.") | **free-text — could carry anything** | every detection via mission summary | NONE | low risk in the example shape (acquisition notes) but the field is unbounded — an operator could write "Customer rep on-site: J. Smith" and create a name + GPS co-presence. Recommend free-text scrub in the onboarding checklist. |

### 2.3 Detection-record side (analysis JSON, deliverables, audit log details)

Verified against `ml/inference/oil_gas/methane/record.py`,
`ml/inference/substation/record.py`,
`ml/inference/agriculture/record.py`,
`ml/inference/solar/thermal/record.py`.

| Field | Source location | Category | Co-locates with | Masking coverage | Exposure verdict |
|---|---|---|---|---|---|
| `tenant_id` | every `*Detection.to_dict()` output | pseudonym-like | every other field in the detection record | `pseudonymise_tenant_id` | masking opt-in; default OFF. |
| `mission_id` / `site_id` | every `*Detection.to_dict()` output | pseudonym-like | every other field | NONE | no pseudonymise flag today. |
| `centroid_lat` / `centroid_lon` | `SubstationDetection.to_dict():296-297`, `AgricultureDetection.to_dict():271-272`, `SolarDetection.to_dict():349-350`; methane derives via `frontend/review_data.py::_centroid_from_geometry` | **geolocation** | every other field in the detection record | `coordinate_precision_m` in `MaskingPolicy` | rounded per masking when configured; default no rounding. |
| `geometry` (GeoJSON Polygon / Point) | every `*Detection.to_dict()` output | geolocation | every other field | `_mask_geojson_geometry` honours `coordinate_precision_m` (`tnv/masking.py:309-372`) | same as centroid. |
| `extraction_provenance.raw_paths` | `thermography/extract/methane/contract.py:191`, `substation/contract.py:351`, `agriculture/contract.py:431` | identifier-like (file paths that may embed operator-name path segments — e.g. `C:\Users\badwo\...\customers\acme-energy\...`) | every other detection field | NONE (top-level redaction does not deep-walk; see `tnv/masking.py:412-413`) | **HIGH PRIORITY MASKING-REQUIRED candidate.** Raw paths persist in the deliverable detection record. Operator-name path segments are name-like, and they co-locate with GPS in the detection. Recommend adding to `redact_metadata_keys` once the masking module gains deep-walk capability — for now, document as an operator-side scrub. |
| `extraction_provenance.raw_sha256` | same modules | identifier-like (re-identifiable only if the operator keeps the path-to-hash lookup table externally) | every other detection field | NONE | low residual risk; non-reversible alone. AUDIT-REQUIRED rather than masking-required. |
| `model_version` | every `*Detection.to_dict()` output | non-PII | every other field | n/a | non-sensitive (the model card is public). |
| `sensor_calibration_id` (via `extraction_provenance`) | every domain | identifier-like (camera-serial-coupled) | every other field | listed in `MaskingPolicy.redact_metadata_keys` examples (`tnv/masking.py:48`) | non-PII; operationally sensitive. |
| `created_at_utc` | every record | geolocation-adjacent (datetime + GPS = person-at-place-and-time) | every other field | NONE | low risk alone. |
| `detection_id` (UUID) | every record | non-PII | every other field | n/a | UUIDs are not identifiers in any state PII definition. |

### 2.4 Review sidecar (`<domain>_review.json`)

Verified against `frontend/review_data.py:268-388`.

| Field | Source location | Category | Co-locates with | Masking coverage | Exposure verdict |
|---|---|---|---|---|---|
| `states.<detection_id>.reviewer` | `frontend/review_data.py:340` | **name-like** — defaults from operator UI input; in the demo flow the field defaults from `$env:USERNAME` per the demo-script convention | per-detection sidecar + audit log `review.state_changed` events (`frontend/review_data.py:373-385`) | `pseudonymise_reviewer` in `MaskingPolicy` — applies to the sidecar copy only (see `tnv/masking.py:404-407` comment in `apply_to`) | **MASKING-REQUIRED for any cross-tenant delivery.** Default is OFF. |
| `states.<detection_id>.notes` | `frontend/review_data.py:340` | **free-text — could carry anything** | per-detection sidecar | NONE | **CONDITIONAL** — same concern as `[acquisition].notes`. Recommend the onboarding checklist disclose the free-text exposure to the tenant. |
| `states.<detection_id>.history[*].reviewer` / `notes` | `frontend/review_data.py:329-336` | same as above (history copies of `reviewer` and `notes`) | same | none for history copies — pseudonymise applies only to the active state | **MASKING GAP** noted: review history retains the original reviewer name even when active state is pseudonymised. Recommend the masking module deep-walk into history on export. |
| `tenant_id` / `site_id` / `mission_id` | `frontend/review_data.py:312-314` | pseudonym-like | sidecar header + every state entry | NONE in the sidecar copy itself; the export masker applies `pseudonymise_tenant_id` to the detection records but the sidecar JSON top-level is a separate file | masking gap: sidecar's top-level `tenant_id` is not currently pseudonymised on export. |

### 2.5 Audit log (`audit_log.jsonl`)

Verified against `tnv/audit_log.py:118-229`.

| Field | Source location | Category | Co-locates with | Masking coverage | Exposure verdict |
|---|---|---|---|---|---|
| `tenant_id` / `site_id` / `mission_id` | every emit (`tnv/audit_log.py:182-184`) | pseudonym-like | every event detail field | NONE — audit log is append-only; masking applies only at export time | the audit log is per-site (`<site_dir>/analysis/audit_log.jsonl`) and tenant-scoped, but its top-level fields are not pseudonymised. |
| `actor` | `tnv/audit_log.py:186` (e.g. `"reviewer:<name>"` per `frontend/review_data.py:377`) | **name-like** when actor follows the `reviewer:<name>` convention | every other event field | NONE in the audit log itself; `pseudonymise_reviewer` is an export-time control | masking gap: the actor field is the persistent in-place store of the reviewer name in the audit log. |
| `details.reviewer` | `frontend/review_data.py:383` | name-like | every other event detail field | NONE | same gap as `actor`. |
| `details.notes` | `frontend/review_data.py:384` | **free-text — could carry anything** | every other event detail field | NONE | propagates the review-notes free-text into the audit log. |
| `details.deliverable_path` | per the `deliverable.written` event family in `KNOWN_EVENT_TYPES` | identifier-like (file paths may embed operator-name path segments) | every other event field | NONE | same exposure concern as `extraction_provenance.raw_paths`. |
| `details.<masking-witness-hash>` | `data.masked` event (per `tnv/masking.py:54` docstring) | non-PII (hash) | every other event field | n/a | the hash is the audit confirmation that masking ran — non-sensitive. |

### 2.6 Cloud sub-service exposure (added 2026-05-22 by twelfth follow-up)

The cloud-service governance framework
(`compliance/frameworks/cloud_service_governance.md`) introduces a
sixth exposure dimension: data flowing to a third-party cloud
sub-service organisation (today: W&B experiment tracking and MLflow
lifecycle / model registry). This dimension is **off by default** —
no data flows to any cloud sub-service unless a per-tenant opt-in is
on file AND the corresponding cfg flag is flipped — but when active,
it materially changes the per-tenant trigger surface.

| Field | Source location | Category | Co-locates with | Masking coverage | Exposure verdict |
|---|---|---|---|---|---|
| Training metrics (loss, accuracy, etc.) flowing to W&B via `cfg["use_wandb"]` (boolean gate) + optional `cfg["wandb_project"]` (string) | `ml/training/<domain>/*.py` (six training scripts; unified cfg-pattern post 2026-05-23 thirty-second follow-up) — `wandb.init(...)` / `wandb.log(...)` calls behind the boolean gate | not PII (numeric metrics) | training-run config files; model checkpoint metadata | n/a — the platform's masking module does NOT cover the W&B path (vendor side is governed by the per-tenant opt-in form Section 4 data-scope checklist) | **OPT-IN ONLY.** Default OFF. When active: training metrics flow to the vendor under the per-tenant opt-in form scope; raw imagery and detection records MUST NOT flow (per-tenant opt-in form Section 4 explicitly checks NO for both rows). |
| Training config files (hyperparameters, dataset paths) flowing to W&B / MLflow | same | identifier-like (may include operator-name path segments in `dataset_paths`) | training metrics | n/a (vendor side) | **OPT-IN ONLY.** Default OFF. When active: operator's per-tenant opt-in form Section 4 documents the scope; operator-side path-segment scrub is recommended before the cfg flag is flipped if the path strings embed operator-or-tenant names. |
| Model checkpoints flowing to MLflow registry via `cfg["use_mlflow"]` (boolean gate) + optional `cfg["mlflow_uri"]` (string tracking URI) | `ml/training/<domain>/*.py` — `mlflow.log_model(...)` / artifact uploads behind the boolean gate (unified pattern post 2026-05-23) | not PII (binary model weights) | training config + metrics | n/a (vendor side) | **OPT-IN ONLY.** Default OFF. When active: weights flow to the registry; the per-tenant opt-in form Section 4 governs scope. Agriculture 2026-Q4 backward-compat bridge: legacy implicit-opt-in via `mlflow_uri` alone still works under a logged deprecation warning. |
| Vendor-side audit log of who accessed the project / registry | vendor-side (W&B Trust Center; Databricks workspace audit log) | identifier-like (vendor-side actor names) | training metrics; model checkpoints | n/a (vendor side) | **OPT-IN ONLY.** Default OFF. Operator pulls the vendor-side log on demand (W&B Trust Center; Databricks workspace audit log) as evidence; not part of the platform-side `audit_log.jsonl`. |
| Platform-side `cloud_service.enabled` / `cloud_service.disabled` audit events | `tnv/audit_log.py::KNOWN_EVENT_TYPES` (events 16 + 17, added 2026-05-22 by the twelfth follow-up) — emitted from a Python REPL by the operator per the framework's Section 4 runbook | identifier-like (`opt_in_form_reference`, `vendor_attestation_summary`) | every other audit-log event for the same tenant | NONE — these events are intentionally NOT masked at export (they are the regulator-audit-trail evidence that the sub-service was active during the window bounded by the two events' timestamps) | not PII; identifies that the vendor relationship existed but does not include the data that flowed. Retention class: life-of-platform. |

**Per-state trigger calculus for the cloud-sub-service dimension**:

- **W&B / MLflow under default-off**: no cloud sub-service is touched;
  this dimension is NOT a trigger candidate for any of the 10 in-scope
  states.
- **W&B / MLflow under per-tenant opt-in**: the (training metrics +
  training config + model checkpoints) bundle that flows to the vendor
  is **not PII per se**, but the bundle is hosted by a vendor whose
  attestations the operator has reviewed. The trigger calculus shifts
  to "**vendor-side breach**": if W&B or Databricks discloses a breach
  affecting the operator's project, the state-law clocks fire on the
  same exposure scope analysis as a platform-side breach (with the
  vendor's notification clock per the vendor agreement substituting
  for the operator's internal-discovery clock).
- **Florida (FIPA) caveat**: if the training config files include
  GPS coordinates (e.g., dataset paths that embed mission GPS in the
  filename, OR config files that explicitly list per-mission GPS
  coordinates), the Florida geolocation trigger applies to the W&B /
  MLflow exposure scope as well. The per-tenant opt-in form's
  Section 4 data-scope checklist should explicitly mark "training
  config files contain GPS" as NO unless the operator has scrubbed.
- **Per-tenant opt-in form gates the exposure**: the opt-in form's
  Section 4 (data scope) and Section 3 (vendor attestations within 12
  months) are the structural controls that prevent the cloud
  sub-service from becoming an undocumented trigger surface.

### 2.7 Catalogue totals

Across the six surfaces (EXIF, site.toml, detection record, review
sidecar, audit log, cloud sub-service exposure), the audit enumerated
**46 distinct fields** that could carry a name-like, identifier-like,
pseudonym-like, geolocation, or operationally-sensitive value:

- EXIF-side: 8 (3 read by the platform, 5 in the byte stream but not
  consumed today)
- Site.toml-side: 16 (covering customer / flight / site / per-domain
  identity blocks)
- Detection-record side: 9 (the locked dataclass fields plus
  `extraction_provenance` sub-keys)
- Review sidecar: 5
- Audit log: 5 (top-level identity fields plus details sub-keys)
- Cloud sub-service exposure (added 2026-05-22): 5 (W&B / MLflow
  metrics + config + checkpoints + vendor-side audit + platform-side
  enable/disable events) — all OPT-IN, DEFAULT OFF

---

## Section 3 — Per-state trigger matrix template

A sales engineer fills in this template per active tenant. Pre-filled
for the worked example in Section 5; blank otherwise. The 10 states
listed are the in-scope states from
`compliance/jurisdictions/us_state_breach_notification_matrix.md`.

| State | Tenant's exposure scope contains a name + identifier pair under THIS state's PII definition? | Triggers safe-harbour analysis under this state's encryption / redaction language? | Required mitigations BEFORE first delivery |
|---|---|---|---|
| Texas (Tex. Bus. & Com. Code § 521.053) | Yes / No / Conditional | Yes / No | [ ] `pseudonymise_tenant_id` [ ] `pseudonymise_reviewer` [ ] `coordinate_precision_m` ≥ ___ [ ] `redact_metadata_keys += [___]` [ ] EXIF Author / Copyright scrub at upload |
| California (Cal. Civ. Code § 1798.82, SB 446) | Yes / No / Conditional | Yes / No | [ ] same checklist |
| Colorado (Colo. Rev. Stat. § 6-1-716) | Yes / No / Conditional | Yes / No | [ ] same checklist |
| New Mexico (NMSA § 57-12C-6) | Yes / No / Conditional | Yes / No | [ ] same checklist |
| Iowa (Iowa Code § 715C.2) | Yes / No / Conditional | Yes / No | [ ] same checklist |
| Indiana (Ind. Code § 24-4.9-3-3) | Yes / No / Conditional | Yes / No | [ ] same checklist |
| New York (N.Y. Gen. Bus. Law § 899-aa) | Yes / No / Conditional **plus biometric caveat** | Yes / No | [ ] same checklist [ ] document any facial / voice biometric ingest |
| Illinois (815 ILCS 530/10) | Yes / No / Conditional **plus BIPA caveat** | Yes / No | [ ] same checklist [ ] document any biometric ingest (BIPA is separate) |
| Washington (RCW § 19.255.010) | Yes / No / Conditional **plus passport / military ID caveat** | Yes / No | [ ] same checklist [ ] explicit private-right-of-action posture review |
| Florida (Fla. Stat. § 501.171) | **THE OUTLIER — Yes if ANY real-name field exists anywhere in scope.** | Yes / No | [ ] same checklist [ ] **mandatory** `coordinate_precision_m` ≥ 100 [ ] **mandatory** EXIF Author / Copyright scrub [ ] **mandatory** counsel sign-off |

**Filling rules**:

- "Yes" — the tenant's exposure scope contains a name + identifier pair
  under this state's PII definition AS THE TENANT'S DATA IS CONFIGURED
  TODAY (without recommended mitigations).
- "No" — the tenant's exposure scope does NOT contain a name + identifier
  pair under this state's PII definition; the breach-notification
  regime does not fire on the exposure profile alone.
- "Conditional" — depends on a sub-question the sales engineer should
  document inline (e.g. "Conditional: triggers only if the operator
  configures `[flight].pilot_credential` to store the certificate
  NUMBER vs. the type"). Every "Conditional" verdict requires a
  follow-up question to the tenant before sign-off.

---

## Section 4 — Pseudonymisation safe-harbour analysis per state

This section answers, per state: does `tnv.masking.pseudonymise()`'s
SHA-256 prefix-with-salt count as "encryption" / "redaction" /
"de-identification" under that state's safe-harbour language? The
verdict is derived from the matrix's §6.1 pseudonymisation safe-harbour
caveat. Each row is platform-actionable.

### 4.1 Texas

- **Safe-harbour language** — Tex. Bus. & Com. Code § 521.053
  encryption safe-harbour applies to data "encrypted" — no explicit
  redaction prong.
- **Verdict** — **Probably eligible**, untested. SHA-256 is a one-way
  function and likely qualifies as encryption-equivalent under TX's
  broad reading; no Texas case has squarely held this.
- **What the platform must do to claim the safe harbour** — (a) salt
  rotation per delivery (already supported by `MaskingPolicy.salt`,
  `tnv/masking.py:149`); (b) audit log of the pseudonymisation event
  (already supported by the `data.masked` event, `tnv/audit_log.py:97`);
  (c) key-management posture documented — the salt is the "key" in
  this construction; if the salt is co-located with the breached data,
  the safe-harbour collapses.
- **Recommendation** — Prefer pseudonymisation in combination with
  encryption-at-rest; do not rely on pseudonymisation alone.

### 4.2 California

- **Safe-harbour language** — Cal. Civ. Code § 1798.82 safe-harbour
  applies to "encrypted" data; explicit carve-out where the encryption
  key was also compromised.
- **Verdict** — **Probably eligible**, untested. Same analysis as TX.
  The CCPA private right of action under § 1798.150 narrows where the
  safe-harbour matters (it applies only to certain PI types where
  reasonable security was not implemented).
- **What the platform must do** — same as TX; additionally ensure
  the salt is stored separately from the pseudonymised data (the
  matrix's key-compromise carve-out applies if the salt and the
  data are co-located in the breach scope).
- **Recommendation** — Prefer pseudonymisation in combination with
  encryption-at-rest. Be especially careful with salt storage.

### 4.3 Colorado

- **Safe-harbour language** — Colo. Rev. Stat. § 6-1-716 safe-harbour
  for "encrypted" data; key-compromise carve-out.
- **Verdict** — **Probably eligible**, untested. Same as TX / CA.
- **Recommendation** — Same as CA.

### 4.4 New Mexico

- **Safe-harbour language** — NMSA § 57-12C-2 defines "encrypted" as
  "rendered unusable, unreadable, or indecipherable through a security
  technology or methodology generally accepted in the field of
  information security." This is more pseudonymisation-friendly than
  TX / CA / CO.
- **Verdict** — **Eligible**. SHA-256 is generally accepted in the
  field of information security as a one-way function; the platform's
  px-hash construction qualifies.
- **Recommendation** — Prefer pseudonymisation; document the salt
  management posture in the DPA tenant annex.

### 4.5 Iowa

- **Safe-harbour language** — Iowa Code § 715C.1 safe-harbour for
  "encrypted, redacted, or otherwise altered by any method or
  technology in such a manner that the personal information is
  unreadable."
- **Verdict** — **Eligible**. The "or otherwise altered" clause is
  the broadest of the 10 states; the platform's pseudonymisation
  clearly qualifies.
- **Recommendation** — Prefer pseudonymisation. Iowa is the most
  pseudonymisation-friendly state of the 10.

### 4.6 Indiana

- **Safe-harbour language** — Ind. Code § 24-4.9-2-2 safe-harbour for
  "encrypted" data with the same key-compromise carve-out.
- **Verdict** — **Probably eligible**, untested.
- **Recommendation** — Same as TX / CA / CO.

### 4.7 New York

- **Safe-harbour language** — N.Y. Gen. Bus. Law § 899-aa safe-harbour
  for "encrypted" data, but expressly extends to "data the entity has
  rendered into a form that cannot be reverse engineered" under
  SHIELD Act 2019 amendments.
- **Verdict** — **Eligible**. NY has the most explicit
  pseudonymisation-friendly language of the 10 states. The platform's
  SHA-256 px-hash construction satisfies the "cannot be reverse
  engineered" standard.
- **Recommendation** — Prefer pseudonymisation; cite the SHIELD Act
  language in the DPA tenant annex. Note: NY's biometric trigger
  (post-2024 amendment) is a separate concern — if a mission includes
  facial / voice biometric ingest, pseudonymisation of the biometric
  template is a separate technical analysis.

### 4.8 Illinois

- **Safe-harbour language** — 815 ILCS 530/5 safe-harbour for
  "encrypted or redacted" data; key-compromise carve-out.
- **Verdict** — **Probably eligible**, untested. The "or redacted"
  clause is helpful but the platform's px-hash is not technically a
  redaction (the value is still present, just hashed).
- **Recommendation** — Prefer pseudonymisation in combination with
  encryption-at-rest. BIPA's separate biometric regime is not
  addressed by this safe-harbour analysis.

### 4.9 Washington

- **Safe-harbour language** — RCW § 19.255.010 safe-harbour for
  "data that is secured by encryption or any other method or
  technology that renders the personal information unreadable,
  unusable, or undecipherable."
- **Verdict** — **Eligible**. WA's "any other method" language is
  pseudonymisation-friendly.
- **Recommendation** — Prefer pseudonymisation **AND** document the
  posture with extra care: WA has an explicit private right of action
  (RCW 19.255.040) and the safe-harbour defense will be litigated more
  often than in AG-only states.

### 4.10 Florida

- **Safe-harbour language** — Fla. Stat. § 501.171 safe-harbour for
  "encrypted, secured, or modified by any other method or technology
  that removes elements that personally identify an individual or that
  otherwise renders the information unusable."
- **Verdict** — **Eligible for the pseudonymisation prong**, BUT the
  2023 amendment broadens the trigger surface (geolocation) enough
  that the safe-harbour analysis must run state-by-state for any FL
  exposure. The platform's `coordinate_precision_m` rounding (when
  applied at sufficient precision, e.g. ≥ 100 m) arguably "removes
  elements that personally identify" by reducing the GPS to a
  non-personally-identifying grid cell, but this has not been case-
  tested.
- **Recommendation** — For ANY Florida exposure, require:
  - `coordinate_precision_m` ≥ 100 m (per `tnv/masking.py:39` example);
  - `pseudonymise_tenant_id = true`;
  - `pseudonymise_reviewer = true`;
  - EXIF Author / Copyright / Artist scrub at ingest (future build per
    Section 6);
  - Counsel sign-off before first delivery.

---

## Section 5 — Worked example: a synthetic mid-stream methane operator in Texas + New Mexico

**SYNTHETIC WORKED EXAMPLE. Not a real customer.** This tenant is
fabricated to walk the methodology end-to-end. No real-customer data
is referenced. The synthetic shape mirrors the `example-methane`
and `acme-energy-permian-block-7` site.toml structure with realistic
field values.

### 5.1 Tenant scope

- **Tenant name (synthetic)**: Permian-Methane-Ops, Inc.
- **Tenant slug**: `permian-methane-ops`
- **Domicile state**: Texas (HQ in Midland).
- **Customer / data-subject states**: Texas (4 wellpads) + New Mexico
  (2 wellpads). 6 Permian Basin wellpads total.
- **Pilots**: 3 operators, each holding Part 107 sUAS + ITC Level II
  thermography certificates.
- **Domain**: oil & gas methane (OGI primary; TDLAS secondary).

### 5.2 Section-2-style audit of this tenant's actual field contents

EXIF-side:

- Camera model: DJI M3T (write to `Image Model` EXIF tag — consumed
  by `tnv/ingest.py`).
- `Author` / `Copyright` / `Artist`: synthetic operator configured
  these via DJI Pilot 2 to embed the operator name and "Permian-
  Methane-Ops, Inc. 2026" — both tags are PRESENT in the raw JPEG
  byte stream but NOT consumed by the platform.
- `GPS GPSLatitude` / `GPSLongitude`: present (DJI standard) but not
  consumed (per Section 2.1 audit; GPS flows through telemetry CSV).

Site.toml-side (synthetic):

```toml
[site]
name        = "Permian Pad 7"
short_id    = "permian-methane-ops-pad-7-2026-09-15"
location    = "Permian Basin, Loving County, TX, USA"

[customer]
slug = "permian-methane-ops"
name = "Permian-Methane-Ops, Inc."

[flight]
date              = "2026-09-15"
pilot             = "M. Reyes"             # NAME-LIKE
pilot_credential  = "Part 107 sUAS"        # type only (synthetic; not the number)
aircraft          = "DJI Mavic 3T"
altitude_m_agl    = 30

[methane]
sensor_type = "ogi"
tenant_id   = "permian-methane-ops"
site_id     = "pad-7"
mission_id  = "mission-2026-09-15-001"
# ... (calibration, ambient, wind blocks per example-methane)
```

Detection-record side:

- Each detection carries `tenant_id="permian-methane-ops"`,
  `mission_id`, `site_id`, `centroid_lat`, `centroid_lon`,
  `extraction_provenance.raw_paths` (which embed
  `customers/permian-methane-ops/...` segments — operator-name
  exposure).

Review sidecar side:

- `states.<detection_id>.reviewer` = "M. Reyes" (defaults from
  `$env:USERNAME` per the convention).

Audit log:

- `actor = "reviewer:M. Reyes"`, `tenant_id =
  "permian-methane-ops"`, `details.deliverable_path =
  ".../customers/permian-methane-ops/pad-7/delivery-2026-09-15.xlsx"`.

### 5.3 Per-state trigger matrix (filled in for TX + NM only — the two states this tenant's data touches)

| State | Exposure scope contains name + identifier pair? | Safe-harbour eligible? | Required mitigations BEFORE first delivery |
|---|---|---|---|
| Texas (Tex. Bus. & Com. Code § 521.053) | **No** for the as-configured exposure. The (pilot, GPS) co-presence is not a trigger under TX § 521.002 (TX requires name + SSN / DL / financial / biometric). The pilot_credential "Part 107 sUAS" without the certificate number is NOT a TX-trigger identifier. **Conditional** if the operator ever stores the certificate NUMBER (then becomes a name + credential pair, arguably triggering). | Probably eligible, untested. | [x] `pseudonymise_tenant_id = true` [x] `pseudonymise_reviewer = true` [x] `coordinate_precision_m = 100` (recommended, not strictly required) [x] EXIF Author / Copyright scrub at upload (recommended; future build) [x] Document operator-side process for not storing the Part 107 certificate NUMBER in `pilot_credential`. |
| New Mexico (NMSA § 57-12C-6) | **No**. Same analysis as TX. NMSA's definition is name + SSN / DL / financial / biometric. | Eligible (NMSA's broader "generally accepted methodology" language). | [x] same mitigations as TX. |

**Verdict**: A breach of this tenant's stripped-down `tenant_id + GPS
+ EXIF` exposure would **NOT** trigger breach-notification under
either TX § 521.053 or NM § 57-12C-6. (This matches the matrix's
TerranovaDrones risk verdict at
`compliance/jurisdictions/us_state_breach_notification_matrix.md` §6.)

A breach of the realistic exposure (this tenant's data + the
operator's Windows user profile + the operator's payroll records
co-located on the same lost laptop) would trigger both — both states
require name + SSN/financial/credential and the operator's payroll
provides those.

### 5.4 Pseudonymisation safe-harbour verdict for TX + NM

- **TX**: Probably eligible. Recommend pseudonymisation in
  combination with encryption-at-rest. Document salt rotation in DPA.
- **NM**: Eligible under the "generally accepted methodology"
  language. Recommend pseudonymisation; document in DPA tenant annex.

### 5.5 Final recommendations table (per-tenant: Permian-Methane-Ops)

| Recommendation | Action | Priority | Owner |
|---|---|---|---|
| Enable `[masking]` block in every site.toml for this tenant | `coordinate_precision_m = 100`, `pseudonymise_tenant_id = true`, `pseudonymise_reviewer = true`, `redact_metadata_keys = ["sensor_calibration_id"]`, `salt = "delivery-<YYYY-MM-DD>-permian-methane-ops"` | High | Sales engineering |
| Operator-side process: do NOT store Part 107 certificate NUMBER in `[flight].pilot_credential` | Document in tenant operations runbook; only store the certificate TYPE ("Part 107 sUAS") | High | Tenant operations |
| EXIF Author / Copyright / Artist scrub | FUTURE BUILD (`tnv/ingest_scrub.py` per Section 6 platform recommendation). Until shipped: document an operator-side pre-upload scrub using `exiftool` | Medium | Platform team + tenant operations |
| `extraction_provenance.raw_paths` operator-name exposure | Document that path segments embed `permian-methane-ops` and recommend either (a) sanitise the path segment to a slug before persisting, or (b) accept the residual exposure and rely on the pseudonymise_tenant_id mask at export | Medium | Platform team |
| DPA addendum §6.1 fill-in | Tenant domicile: Texas; Applicable statutes: Tex. Bus. & Com. Code § 521.053 and NMSA § 57-12C-6; Data-subject states: TX, NM; Contract-additional obligations: none; Trigger-surface audit reference: `compliance/audit/per_tenant_trigger_surface.md` §5 (worked example) | Required before first delivery | Sales engineering |
| Counsel sign-off | Recommended; not strictly required since neither state is FL (the geolocation outlier) or WA (the private-right-of-action state) | Optional | Tenant counsel |

---

## Section 6 — Recommendations for the platform itself

Three categories.

### 6.1 DENY-LIST fields — the platform should NEVER carry these; strip at ingest

These fields are not needed by any platform pipeline; carrying them
expands the trigger surface for no operational benefit.

| Field | Source | Why deny | Concrete action |
|---|---|---|---|
| EXIF `Author` | raw JPEG byte stream | name-like; not consumed | new `tnv/ingest_scrub.py` module to strip the tag at upload — FUTURE BUILD, not a current control. |
| EXIF `Copyright` | raw JPEG byte stream | name-like (often includes operator company name); not consumed | same module. |
| EXIF `Artist` | raw JPEG byte stream | synonym for Author; name-like | same module. |
| EXIF `OwnerName` | raw JPEG byte stream | name-like; not consumed | same module. |
| EXIF `SerialNumber` / `LensSerialNumber` | raw JPEG byte stream | identifier-like (camera serial); not consumed by the platform's audit | same module. |
| `[flight].pilot_credential` certificate NUMBER (vs. type) | site.toml | credential-class identifier under most state PII definitions | document in the site.toml comment header that only the TYPE should be stored; consider a future validator in `tnv/ingest.py` that rejects pilot_credential strings matching common certificate-number regexes. |

**Status**: **CLOSED 2026-05-22** — `tnv/ingest_scrub.py` is now the
ingest-scrub module. It strips all 6 deny-list EXIF tags plus `MakerNote`,
IPTC `Byline`/`Credit`/`Contact`, and XMP `dc:creator`/`dc:rights` at
ingest time. Source files are NEVER modified; scrubbed copies go to a
separate output directory. One `ingest.exif_scrubbed` audit event is emitted
per file to `<site_dir>/analysis/audit_log.jsonl`. Operator tool:
`bin/tnv-ingest-scrub.ps1`. Tested by 5 new pytest invariants in section J
of `tests/test_invariants.py`.

### 6.2 MASKING-REQUIRED fields — carried but always masked at export per the masking module

These fields ARE needed operationally but should be masked on every
deliverable that leaves the tenant boundary.

| Field | Current `MaskingPolicy` coverage | Recommendation |
|---|---|---|
| `tenant_id` | `pseudonymise_tenant_id` flag exists; default OFF | onboarding checklist defaults this to ON for every new tenant. |
| `reviewer` (review sidecar) | `pseudonymise_reviewer` flag exists; default OFF | same; default ON for every new tenant. |
| `bay_id` / `bay_name` (substation) | `redact_metadata_keys` example | default ON for substation tenants. |
| `field_name` (agriculture) | `redact_metadata_keys` example | default ON for agriculture tenants where the field name embeds a farmer surname. |
| `extraction_provenance.raw_paths` (operator-name path segments) | **CLOSED 2026-05-22** — `MaskingPolicy.redact_extraction_provenance_keys` deep-walks into `extraction_provenance` and redacts matching keys (including list-of-strings values). `MaskingPolicy.redact_path_segments` applies a literal find-and-replace across all string fields in the record. Both fields wired in `tnv/masking.py::apply_to`. | masking-module gap: **CLOSED** by eighth follow-up (`tnv/ingest_scrub.py` + masking deep-walk). Tested by `test_masking_deep_walk_extraction_provenance_redact` and `test_masking_deep_walk_path_segments`. |
| Review-sidecar history `[*].reviewer` and `[*].notes` | **CLOSED 2026-05-22** — `apply_to_sidecar()` pseudonymises `history[*].reviewer` (when `redact_review_history_reviewer=True`) and redacts `history[*].notes` (when `redact_review_history_notes=True`). Wired into `frontend/app.py::_do_generate_report` for deliverable sidecar copies. | masking-module gap: **CLOSED** by eighth follow-up. Tested by `test_masking_apply_to_sidecar_pseudonymises_history` and `test_masking_apply_to_sidecar_redacts_history_notes`. |
| Audit log `actor` and `details.reviewer` fields | **CLOSED 2026-05-22** — `tnv/masking.py::mask_audit_log_file()` reads the source JSONL and writes a NEW masked copy (source never modified). `MaskingPolicy.pseudonymise_audit_actor` pseudonymises `actor`; `pseudonymise_reviewer` covers `details.reviewer`; `redact_audit_notes` redacts `details.notes`; `redact_path_segments` covers `details.deliverable_path`. Wired into `frontend/app.py::_do_generate_report`. One `audit_log.exported_masked` event emitted per call (13th `KNOWN_EVENT_TYPE`). | masking-module gap: **CLOSED** by ninth follow-up. Tested by 9 new pytest invariants in section K of `tests/test_invariants.py`. |

### 6.3 AUDIT-REQUIRED fields — carried, not masked, but every access / touch generates an audit event

These fields are operationally essential and the masking would
destroy their utility (e.g. raw centroid coordinates for georeferencing
back to imagery during a tenant dispute). Audit every access.

| Field | Audit event | Notes |
|---|---|---|
| `centroid_lat` / `centroid_lon` (un-rounded) | `data.masked` event records the precision applied at export; raw values persist in `analysis/*_detections.json` | the matrix's Florida-FIPA verdict means even rounded coordinates may still need counsel review per FL counsel. |
| `extraction_provenance.raw_sha256` | `extraction.quality_gate_fired` and `detection.emitted` events reference it | re-identifiable only if the operator's path-to-hash lookup table is breached separately. |
| `pilot` name in site.toml | `pipeline.run_started` event references the mission; the pilot name itself does not appear in the audit log details payload | the audit log does not currently log the pilot name. Tracked as a documentation gap: confirm the pilot name does NOT propagate into `details` for any KNOWN_EVENT_TYPE. |
| `deliverable_path` | `deliverable.written` event | path may embed operator-name segments. |

### 6.4 Recommendation count

- DENY-LIST candidates: **6** (5 EXIF tags + 1 site.toml field
  guidance). Status: **DENY-LIST CLOSED**.
- MASKING-REQUIRED fields: **7** (4 with existing policy support; 3
  masking-module gaps — all 3 now closed). Status: **MASKING-REQUIRED 7/7 CLOSED**.
  The audit framework's largest residual exposure is now closed.
- AUDIT-REQUIRED fields: **4**

---

## Section 7 — Cross-references

- `compliance/jurisdictions/us_state_breach_notification_matrix.md` —
  the 10-state matrix this audit operationalises.
- `compliance/agreements/data_processing_addendum_template.md` §6.1 —
  the per-tenant fill-in lines that reference the trigger-surface
  audit reference number.
- `compliance/runbooks/incident_response.md` §C header — state-law
  clocks determined per the trigger-surface audit verdict.
- `compliance/audit/per_tenant_onboarding_checklist.md` — the
  short-form checklist a sales engineer ticks for every new tenant.
- `compliance/runbooks/threat_intelligence_consumption.md` — threat-intel
  feed monitoring is documented there; per-tenant feeds depend on
  tenant domain (E-ISAC for substation tenants, ONE-ISAC for methane,
  Food and Ag-ISAC for agriculture, NERC Lessons Learned + DOE CESER
  cross-energy-sector, plus the cross-domain CISA / NIST NVD / state-
  AG feeds).
- `compliance/frameworks/access_control_policy.md` §3.4 — per-tenant
  authorisation flow. Tenants have NO direct platform identity; access
  to delivered artifacts is mediated via the operator's chosen delivery
  channel (email, SFTP, customer portal) per the DPA. The platform's
  primary access control for tenant data is the tenant-isolation
  invariant (24 pytest cases), not a tenant-side platform login.
- `tnv/masking.py` — the masking module; `MaskingPolicy.pseudonymise_tenant_id`,
  `pseudonymise_reviewer`, `coordinate_precision_m`, `redact_metadata_keys`.
- `tnv/audit_log.py` — `data.masked` event records the masking applied
  per delivery.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — the
  parent audit document. The trigger-surface audit will be appended
  as a seventh follow-up.

## Section 8 — Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial framework + worked example. 41 distinct platform fields enumerated across EXIF, site.toml, detection record, review sidecar, and audit log surfaces. 6 deny-list candidates; 7 masking-required fields (4 covered, 3 gaps); 4 audit-required fields. Worked example "Permian-Methane-Ops" (synthetic): TX + NM verdict = NO trigger for stripped-down exposure; YES trigger for realistic lost-laptop case. |
| v1.1 | 2026-05-22 | `backend` agent | Eighth follow-up gap closure. DENY-LIST: `tnv/ingest_scrub.py` ships — 6 EXIF tags + MakerNote + IPTC/XMP best-effort stripped at ingest; `ingest.exif_scrubbed` audit event registered. MASKING-REQUIRED: 2 of 3 module-gaps closed: `extraction_provenance` deep-walk (`redact_extraction_provenance_keys`, `redact_path_segments`) and review-sidecar history pseudonymisation (`apply_to_sidecar`). One gap remains open: audit-log export masker for `actor`/`details.reviewer`. Pytest suite: 131 tests, all passing. |
| v1.2 | 2026-05-22 | `backend` agent | Ninth follow-up gap closure. MASKING-REQUIRED 7/7 CLOSED. Final masking-module gap closed: audit-log export masker (`tnv/masking.py::mask_audit_log_file` + `mask_audit_log_event`). Two new `MaskingPolicy` fields: `pseudonymise_audit_actor`, `redact_audit_notes`. `audit_log.exported_masked` registered as the 13th `KNOWN_EVENT_TYPE` in `tnv/audit_log.py`. Wired into `frontend/app.py::_do_generate_report` (best-effort; failure writes sentinel file). Pytest suite: 140 tests, all passing in < 2 s. |
| v1.3 | 2026-05-22 | `compliance` agent | Twelfth follow-up — cloud-service governance dimension added. Section 2.6 enumerates 5 new exposure fields under the cloud sub-service exposure dimension (training metrics / training config / model checkpoints / vendor-side audit / platform-side enable+disable events); all OPT-IN, DEFAULT OFF. Per-tenant opt-in form gates the exposure (`compliance/agreements/cloud_service_opt_in_template.md`). Catalogue total grows from 41 to 46 distinct fields. Florida FIPA caveat added for training config files that embed GPS. No code change required; this is a documentation extension to the framework. |
| v1.4 | 2026-05-23 | `cv-ml` agent | Thirty-second follow-up — Section 2.6 rows refreshed to reflect the unified cfg-flag pattern across all six training scripts (`use_wandb` / `use_mlflow` boolean gates with optional `wandb_project` / `mlflow_uri` string config). The previous "either boolean OR string" disjunction (agriculture vs solar/methane/substation) is gone. Agriculture transitional backward-compat bridge documented on the MLflow row (deprecation warning logged; bridge removed after 2026-Q4). No new exposure fields; catalogue total unchanged at 46. |
