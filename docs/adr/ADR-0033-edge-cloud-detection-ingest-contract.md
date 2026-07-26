# ADR-0033: Edge→cloud detection ingest — the analyzed-findings contract

- **Status**: Accepted
- **Date**: 2026-07-25
- **Domain**: Platform seam — `tnv/` + `ml/` (edge) → `terranova/backend/` (cloud SaaS)
- **Decision-makers**: Platform owner.
- **Supersedes/amends**: invalidates the implicit "DJI-Terra folder is the SaaS
  ingest source" assumption (see `docs/scoping/terra-premise-correction-2026-07-15.md`);
  amends the forward-work items in ADR-0031; cross-references ADR-0032 without
  contradicting it.

## Context

The edge pipeline (`tnv/` + `ml/`) is now the **only** detector — the DJI-Terra
premise was proven false on 2026-07-15 (Terra has no PV thermal inspection; there
was never an oracle). The edge produces a customer deliverable directly from
`tnv.delivery` (PDF/HTML, an S3 pre-signed link, and a customer-side CMMS webhook).

The cloud SaaS DB (`Defect` / `Inspection`), which backs the Next.js dashboard,
YoY analytics, and mobile sync, is populated by exactly two paths, **neither of
which reads any edge output**:

1. `terranova-ingest` → `terranova/backend/app/ingestion/terra_parser.py`, which
   parses a DJI-Terra export — the source that does not exist.
2. `POST /inspections/{id}/substation-defects` (`app/api/v1/inspections.py`), an
   idempotent batch receiver whose docstring says it is "called by `tnv.delivery`"
   — but **no edge code anywhere calls it.** A receiver with no sender.

Therefore **a real in-house inspection can be delivered to a customer but can
never appear in the web product.** The two halves of the platform have no wire
between them.

Crucially, **no existing ADR governs this edge→cloud DB seam.** ADR-0031 describes
a *Streamlit* customer-view scaffold that was superseded by the shipped Next.js
app, and its `tnv/customer_export.py` forward-work item is this gap under another
name. ADR-0032 is a *training-corpus provenance* ADR (its only cross-cutting rule
here: confidential customer imagery stays on the machine). The seam being un-ADR'd
is precisely why it drifted unnoticed. This ADR is that missing
architecture-of-record — **net-new, not a reconciliation edit.**

## Decision

**1. The canonical edge→cloud contract is an *analyzed-findings envelope*, not raw
`solar_detections.json`.** `solar_detections.json` is the pre-cluster,
pre-classification audit record: it carries cv-ml `pattern_hint` and signed
`delta_t_c` but not the IEC class, severity tier, `affected_module_count`, or
financials, and it is one row per raw detection rather than one per clustered
anomaly. The wire contract is the classified/clustered finding set — the content
`tnv.delivery.cmms` already serializes as `tnv.cmms.inspection_result` — enriched
per finding with `SolarDetection` provenance (`detection_id` for idempotency,
`model_version`, GeoJSON `geometry` + `crs`, `peak_temp_c`/`baseline_temp_c`,
thumbnails-by-reference), and carrying the `detect_summary.json` publishability
verdict at the envelope level. Financials and IEC severity are computed **once, on
the edge**, and ingested — never recomputed in the cloud, so the dashboard can
never silently disagree with the PDF the customer holds.

**2. The cloud gains a vertical-generic ingest endpoint** — a solar analog of the
existing substation receiver, e.g. `POST /inspections/{id}/detection-findings` (or
`/solar-findings`), idempotent on the existing `(inspection_id,
source_detection_id)` unique constraint (no migration), admin/analyst/staff only,
per-row errors collected. Designed vertical-generic from the start so the same
endpoint serves the substation path that today has a receiver but no sender.

**3. Publishability is a hard gate at the cloud boundary.** The endpoint's first
action, before any row insert, is a **typed refusal** (HTTP 422 echoing
`unpublishable_reasons`) if the envelope's `detect_summary.unpublishable` is true.
Belt-and-suspenders: the server independently re-checks
`_is_publishable_model_version` on each finding's `model_version` — it never trusts
the client's own summary flag alone. A non-`-prod` run must never populate a
customer-visible dashboard. This is the write-time enforcement of the same
discipline ADR-0031's `CustomerViewPolicy` encodes at the view layer.

**4. The edge gains the missing sender** — a `tnv.delivery` component that builds
the envelope from the analyzed outputs + `solar_detections.json` provenance +
`detect_summary.json`, and POSTs it to the Terranova cloud, reusing the `cmms.py`
HMAC-signing + idempotency-key machinery. It is the deliverable's "publish to my
own SaaS" step, forking on publishability exactly as `_deliver` already forks
review vs. customer.

**5. The Terra parser is demoted, not deleted** — renamed to a clearly-labelled
`legacy_terra_import` (a generic third-party defect-CSV importer), removed from the
canonical path and marked unvalidated, so its format-generic column-alias logic
remains reusable for a real future third-party source without masquerading as *the*
ingest path.

**6. Surface-of-record split (stated here because it currently lives in no ADR):**
the **Qt / operator app is the adjudication surface** (edit / annotate / accept /
reject detections); the **web app is a read-and-track surface** (view published
findings, status transitions, YoY, mobile sync). This is consistent with ADR-0031
(which already scoped the web/Streamlit surface as read-only) and with ADR-0032
(the edge holds confidential imagery; only publishable, policy-filtered findings
cross to the cloud). No web adjudication UI is built.

### Owner decisions recorded (accepted 2026-07-25)

| # | Decision | Accepted choice | Rationale |
|---|----------|-----------------|-----------|
| D1 | Ingest scope | **Published `-prod` findings only** (not raw detections) | Dashboard == the customer's PDF; adjudication stays on the Qt edge. Rejected findings still live in the edge audit log (`tnv.audit_log`). |
| D2 | Confidential thumbnails on the wire | **Geometry+metadata only for substation** (NERC-CIP/CEII); **imagery opt-in per-tenant for solar** via the DPA field (ADR-0028) | Rich solar dashboards where authorized; substation stays imagery-free unless the DPA permits — keeps ADR-0032/0027 intact. |
| D3 | Terra parser | **Demote + rename** to `legacy_terra_import`, off the canonical path | No code lost; no phantom "the ingest path" for the next reader to build on. |
| D4 | Transport | **Push** — edge POSTs, reusing `cmms.py` HMAC/idempotency. **Auth (amended PR-4a, 2026-07-26): the receiver verifies the `X-Terranova-Signature: sha256=<hex>` HMAC `cmms.py`'s `post_to_webhook` already computes on every POST**, against a single platform-wide `settings.edge_ingest_shared_secret` (constant-time compare), in ADDITION to the pre-existing role-gated human Bearer-token path (`require_role("admin","analyst")`). A service-authenticated call carries no user row; the target org is resolved from the URL's own `inspection_id` → `Site.organization_id` join (`defect_service.resolve_org_for_inspection`), never asserted by the caller — tenant isolation holds because the write always lands under the org the *inspection* actually belongs to. | Same action that ships the PDF publishes to the SaaS; no inbound surface on the field laptop. The shared secret lives like the CMMS secret (`customer.toml [delivery.cloud_publish].secret` on the edge / `EDGE_INGEST_SHARED_SECRET` env on the cloud). **Correction to the original text below**: PR-3 (as shipped) did NOT wire HMAC verification — the receiver was Bearer-only until PR-4a closed that gap; see "PR-4a addendum" below for the full reconciliation. |
| D5 | Asset linkage | **Spatial for solar** (finding centroid via `asset_matcher`), **text-id for substation** (`bay_id_text`) | Module external-ids are rarely populated at utility scale; geometry always is. Reuses both existing matchers; no new matching code. |
| D6 | Financials | **Ingest edge-computed** (`kw_affected`/`annual_loss_usd` from the envelope) | Dashboard can't silently disagree with the delivered report. Cloud `financials.py`/`compute_loss` becomes Terra-legacy-only. |

## Field-level contract (gap analysis)

What a `Defect`/`Inspection` row needs vs. what `SolarDetection.to_dict()` emits vs.
the real source:

| Cloud need (DB column) | In `solar_detections.json`? | Real source | Action |
|---|---|---|---|
| `source_detection_id` (idempotency) | ✅ `detection_id` | edge | rename in envelope; DB column exists |
| `defect_type_id` (IEC class) | ❌ only `pattern_hint` | `classify.py` `class_slug` | envelope carries `class_slug`; cloud maps → `defect_types.code` |
| `severity` (1–5) | ❌ | `classify.py` IEC tier | envelope carries it |
| `location` (POINT 4326) | ✅ `geometry` + `crs` | edge | centroid; CRS fixed 4326 |
| `delta_temp_c` | ✅ `delta_t_c` (signed) | edge | 1:1 |
| `affected_module_count` | ❌ (per-detection) | `cluster.py` `cluster_size` | envelope carries it |
| `estimated_power_loss_kw` / `..._annual_loss_usd` | ❌ | `production_loss.py` (cmms `kw_affected`/`annual_loss_usd`) | ingest edge-computed (D6) |
| `confidence` | ✅ | edge | 1:1 |
| `asset_id` (Module link) | ⚠️ partial text ids | edge | spatial (solar) / text-id (substation) per D5 |
| `thermal_image_url` / `rgb_image_url` | ⚠️ thumbnails by ref | edge | per D2 (substation none; solar opt-in) |
| envelope: `unpublishable` + reasons + `model_versions` + `heads_suppressed` | ✅ in `detect_summary.json` | edge | the hard gate (decision 3) |

## Consequences

- **Positive:** the web product can finally show a real inspection; one contract
  serves dashboard/YoY/mobile; idempotent re-delivery is safe; publishability is
  enforced end-to-end at write time; the substation receiver gets the sender
  pattern it always lacked; a single vertical-generic seam serves both verticals.
- **Negative:** financials + IEC severity are single-sourced on the edge, so cloud
  `financials.py` becomes legacy-only; a cloud service token must live on the field
  machine (stored like the CMMS secret); thumbnails carry a confidential-imagery
  obligation (handled by D2 + ADR-0032/0027).
- **Neutral:** `raw_anomalies.json` and `solar_detections.json` remain the edge's
  internal/audit artifacts, unchanged.

## Alternatives considered

- **A. Ingest raw `solar_detections.json` directly** (the original gap-review
  prescription). *Rejected*: pre-cluster/pre-classification; forces the cloud to
  re-implement IEC classification, clustering, and financials → two sources of
  truth and certain drift from the delivered report.
- **B. Point the cloud at the S3 deliverable bundle and parse the PDF/HTML.**
  *Rejected*: parsing a rendered deliverable is brittle; the structured data exists
  upstream of the render.
- **C. Reuse `tnv.cmms.inspection_result` verbatim as the cloud contract.**
  *Partially adopted*: reuse the shape + HMAC/idempotency transport, but extend with
  the provenance fields (detection_id, model_version, geometry, publishability) the
  CMMS envelope intentionally omits.
- **D. Cloud pulls from edge object storage on a schedule.** *Rejected* in favor of
  push (D4).
- **Delete the Terra parser now.** *Rejected*: the column-alias logic is
  format-generic and cheap to keep; demote + rename instead (D3).
- **Build a web adjudication UI.** *Rejected*: the fix is the architecture-of-record
  + the surface split (decision 6), not a second adjudication surface.

## Relationship to ADR-0031 and ADR-0032

- **ADR-0031** (`customer-facing-review-ui-scaffold`): its `CustomerViewPolicy`
  read-side filter is retained and re-homed to the backend API (applied at read
  time, and its publishability intent enforced at *write* time by decision 3). Its
  Streamlit-page and `tnv/customer_export.py` forward-work items are **superseded by
  this ADR** — this seam is that export pipeline, in structured form. (Two one-line
  status amendments land in the same PR as this ADR.)
- **ADR-0032** (`module-segmentation-permian-corpus`): untouched. Cited as the
  governing rule for D2 — confidential imagery stays edge-local unless a tenant's
  DPA authorizes it crossing the wire.

## Execution — bite-sized PR sequence (execute after this ADR lands)

1. **PR-1** — this ADR + the two ADR-0031 status amendments (docs only). *[this PR]*
2. **PR-2** — envelope schema `tnv.cloud.inspection_findings` (extends
   `tnv.cmms.inspection_result` with provenance + publishability) + a Pydantic model
   + a committed fixture derived from a **real** analyzed run (not synthetic — the
   Terra lesson). `[backend] [cv-ml]`
3. **PR-3** — cloud receiver `POST /inspections/{id}/detection-findings`: mirror
   `batch_ingest_substation_defects`; `source_detection_id` idempotency;
   publishability hard-gate (typed 422); spatial asset match. No migration. `[backend]`
4. **PR-4** — edge sender in `tnv.delivery`: build envelope, POST via the `cmms.py`
   machinery, fork on publishability in `_deliver`. Closes the latent substation
   sender gap too. `[flight-ops] [backend]`
5. **PR-5** — demote/rename the Terra parser to `legacy_terra_import`, decoupled +
   labelled unvalidated. `[backend]`
6. **PR-6** — web read-side: apply `CustomerViewPolicy` gates at the API + surface
   published solar findings on the dashboard (no adjudication controls). `[frontend] [backend]`
7. **PR-7** — geolocation/tiles + YoY hookup once findings land. `[geospatial] [frontend]`

## Addendum (2026-07-26): PR-4a auth reconciliation + PR-4b status

**What PR-3/PR-4 actually shipped vs. this ADR's original D4 text.** The
shipped PR-3 receiver (`ingest_detection_findings` /
`ingest_substation_defects`) was gated **only** on the platform's existing
`require_role("admin", "analyst")` → `get_current_user` dependency — a human
Clerk JWT, or a `dev-<email>` bypass token in dev. It never checked the
`X-Terranova-Signature` header, even though the shipped PR-4 sender
(`tnv.delivery.saas` + `cmms.py`'s `post_to_webhook`) always computes and
sends it. `tnv/delivery/saas.py`'s module docstring flagged this gap
explicitly at the time and documented the field-laptop workaround: the
operator populated `[delivery.cloud_publish].secret` with a **Bearer token
for a role-appropriate platform user** (or a `dev-<email>` token), which
`ship.py` threaded into the `Authorization` header via `extra_headers` — a
real gap from this ADR's "service token" framing, not a design choice.

**PR-4a (2026-07-26) closes that gap** by making the receiver honor the
signature it was already being sent:

- `app.middleware.auth.require_role_or_service(*roles)` — a new dependency
  factory used by both ingest routes. It tries the HMAC path first
  (`X-Terranova-Signature: sha256=<hex>` over the raw request body, verified
  against `settings.edge_ingest_shared_secret` with `hmac.compare_digest`);
  on a match it returns `None` (a "service caller, no user row" sentinel).
  On no match (including a blank/unset secret — the feature is off by
  default) it falls through unchanged to the existing human
  `get_current_user` + role check.
- **Org scoping without a per-org token**: the accepted design is a single
  **platform-wide** shared secret, not a per-tenant credential. A
  service-authenticated call has no user/org context of its own, so the org
  it writes into is resolved from the *target* `inspection_id`'s own
  `Site.organization_id` (`defect_service.resolve_org_for_inspection`) — the
  same Inspection→Site join both ingest services already used internally to
  re-verify org membership. Tenant isolation holds because the write always
  lands under the org the URL's inspection actually belongs to; the caller
  cannot assert a different org. The traded-off residual risk: the secret's
  compromise blast radius is now "any org's inspection ids the attacker can
  guess" rather than "one tenant's webhook secret" (as `cmms.py`'s per-
  customer secret is) — UUIDs make guessing impractical, and the credential
  is scoped to exactly these two ingest routes (nothing else honors it), but
  this is a real trade named here, not hidden. A future **per-org ingest
  token** (new table + migration) was considered and explicitly deferred —
  not needed while there is exactly one edge deployment model (one laptop,
  one shared secret, publishing to whichever org's inspection it was told
  to).
- The edge side (`tnv/delivery/saas.py` / `ship.py`) needed **no code
  change** — it already always sends `X-Terranova-Signature`; only its
  docstrings were updated to describe the now-real verification.
- `settings.edge_ingest_shared_secret` (new). Unlike
  `clerk_webhook_signing_secret` / `auth_dev_bypass`, a **blank** value is
  not a fail-open hole — it just disables the service-token branch and every
  caller must use the human Bearer path (today's actual prod behavior), so
  it was deliberately **not** added to `Settings._require_prod_auth_controls`.

**PR-4b (2026-07-26) implemented — option 1 (a real migration + DB-enforced
idempotency), the owner's decision on the option set flagged above.** The
edge no longer needs `site.toml [cloud].inspection_id` hand-pasted:

- Migration `0028_inspection_external_ref` adds a nullable
  `inspections.external_ref` column plus
  `uq_inspections_site_external_ref` — a unique constraint on
  `(site_id, external_ref)`. Postgres unique constraints treat every NULL
  as distinct, so every pre-existing row (and every inspection created via
  the ordinary human `POST /inspections` flow, which has no edge-mission
  concept) is unaffected; only two rows sharing the *same*
  `(site_id, external_ref)` collide.
- `POST /inspections/resolve` (`app/api/v1/inspections.py::resolve_inspection`
  + `app/services/inspection_service.py::resolve_or_create`) is the
  create-or-get: `external_ref` is the edge's stable mission id
  (`site.toml [detect].mission_id`). Race-safe by construction — it always
  attempts the INSERT first; a concurrent loser's `IntegrityError` resolves
  to a plain SELECT of the winner's row, never a TOCTOU check-then-insert.
- Same `require_role_or_service("admin", "analyst")` auth as PR-4a's ingest
  routes, but org resolution is necessarily different: there is no
  `inspection_id` yet (creating it is the point), so a service-token
  caller's org comes from the **target site**
  (`inspection_service.resolve_org_for_site`) rather than
  `resolve_org_for_inspection`. Tenant isolation holds the same way — the
  write always lands under the site's real org, never a caller-asserted one.
- The edge (`tnv/delivery/ship.py::_resolve_and_cache_inspection_id`, built
  on `_build_resolve_payload` + `_cache_cloud_inspection_id`) calls this
  endpoint whenever neither `site.toml [cloud].inspection_id` nor
  `$TNV_CLOUD_INSPECTION_ID` is set, reusing the exact same
  `cmms.post_to_webhook` transport + `[delivery.cloud_publish]`
  secret/URL config as the findings POST. On success it caches the
  resolved id back into `site.toml`'s `[cloud]` block (atomic write, same
  `tomli_w` + temp-file-replace convention as `tnv.wizard`) — so a given
  mission calls the handshake once in the common case. On any failure
  (missing `[detect]` fields, network error, bad response) it degrades to
  the pre-existing `no_inspection_id` skip; it never raises and never
  blocks the primary deliverable.

## Target-state diagram

```mermaid
flowchart TD
    subgraph EDGE["Edge (field laptop) — Qt = adjudication surface"]
        SD["SD card R-JPEG _T/_V"] --> DET["tnv/detect.py\nHotspotUNet + ModuleSegmenter"]
        DET --> SDJSON["solar_detections.json\n(provenance, per-detection)"]
        DET --> SUM["detect_summary.json\n(unpublishable + reasons + versions)"]
        DET --> RAW["raw_anomalies.json"]
        RAW --> AN["analyze -> cluster -> classify\n-> production_loss (IEC class, severity, $)"]
        AN --> ADJ{"Qt operator\nadjudication"}
        ADJ --> DEL["tnv.delivery._deliver\n(fork on publishability)"]
    end

    DEL -->|"unpublishable"| RQ["review_queue/ (active learning)"]
    DEL -->|"publishable: PDF/HTML"| S3ART["S3 artifacts + signed URL"]
    DEL -->|"publishable: webhook"| CMMS["Customer CMMS (external)"]
    DEL -->|"NEW: publishable findings envelope"| API

    subgraph CLOUD["Cloud SaaS"]
        API["POST /inspections/{id}/detection-findings\nHARD publishability gate + idempotent"]
        API --> MATCH["asset match\n(spatial: solar / text-id: substation)"]
        MATCH --> DB[("Postgres/PostGIS\nDefect / Inspection")]
        DB --> POL["CustomerViewPolicy gates\n(ADR-0031: scaffold/diagnostic/NERC-CIP/tenant)"]
        POL --> WEB["Next.js dashboard (read+track)"]
        POL --> YOY["YoY analytics"]
        POL --> MOB["Mobile sync"]
    end

    LEG["legacy_terra_import\n(demoted, off critical path)"] -.->|"future 3rd-party CSV only"| API
```
