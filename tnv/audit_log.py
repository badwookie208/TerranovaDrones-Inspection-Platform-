from __future__ import annotations

"""
Structured audit logger for the TerranovaDrones Inspection Platform.

This module is the single audit-log surface for the whole platform. It writes
one JSON object per line (JSONL) to ``<site_dir>/analysis/audit_log.jsonl`` in
append-only mode.

Design choices and hard constraints
------------------------------------
- **Append-only**: opened in ``"a"`` mode. Never seeks, never overwrites.
- **Atomic per-line**: the full event is JSON-serialised to a single string
  FIRST; then the entire ``(serialised + "\\n")`` is written in ONE ``.write()``
  call.  Writing field-by-field is prohibited.
- **Flush after each write**: ``f.flush()`` is called immediately after every
  write so a process crash preserves all prior events.
- **Best-effort emit**: a write failure is logged at ``logger.error`` but is
  NEVER re-raised.  The audit log MUST NOT be able to take down a flight
  workflow.  This is an intentional design decision: we prefer a missing audit
  entry over a crashed pipeline.  ``test_audit_log_emit_does_not_raise`` locks
  this contract.
- **No network, no external dependencies**: stdlib only (``json``, ``datetime``,
  ``pathlib``, ``os``, ``logging``).
- **No PII / no large blobs in details**: detection IDs, model_versions,
  classification strings, file paths, and counts are allowed.  Geometry bytes,
  image bytes, and full detection records are NOT.
- **Tenant-scoped isolation**: the log lives under ``<site_dir>/analysis/``,
  which is already tenant-scoped per working agreement #2.  No cross-tenant
  audit log, ever.

Event schema (every event)
--------------------------
::

    {
        "schema_version": 1,
        "timestamp_utc": "<ISO 8601 with timezone>",
        "event_type": "<dotted.name>",
        "severity": "<info|notice|warning|error|critical>",
        "tenant_id": "<str>",
        "site_id": "<str>",
        "mission_id": "<str>",
        "domain": "<methane|solar|substation|agriculture|frontend|platform>",
        "actor": "<who-or-what triggered the event>",
        "details": { ... event-specific payload ... }
    }

Retention
---------
Audit-log entries are retained for **10 years** (immutable, tamper-evident)
per ``compliance/audit_log_retention.md``.  The ``<site_dir>/analysis/`` path
inherits the tenant-scoped lifecycle policies applied to all artifacts in that
directory.  Rotation (e.g. compaction, archival) MUST be done via a separate
function that itself emits an audit-log entry recording the rotation — never by
modifying this module's append-only path.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema version sentinel
# ---------------------------------------------------------------------------

_SCHEMA_VERSION: int = 1

# ---------------------------------------------------------------------------
# Known / registered event types
# ---------------------------------------------------------------------------

#: Registry of the 21 compliance-approved event types.
#: emit() logs a warning (but still writes the event) when an event_type is
#: not in this set — forward-compatible for future event types added by new
#: code paths.
#: ``data.masked`` (added 2026-05-22) is retained at the same class as
#: ``deliverable.written`` (deliverable artefacts) per
#: ``compliance/audit_log_retention.md``.
#: ``ingest.exif_scrubbed`` (added 2026-05-22) is retained at the same class
#: as ``data.masked`` per ``compliance/audit_log_retention.md`` — it describes
#: a preventive control applied at ingest time and the audit witness for that
#: control.
#: ``audit_log.exported_masked`` (added 2026-05-22) is emitted once per
#: ``mask_audit_log_file()`` call (``tnv/masking.py``). Severity = notice.
#: Records that the audit log was exported as a masked copy for a
#: customer-deliverable bundle; the source ``audit_log.jsonl`` was never
#: modified. Retained at the same class as ``data.masked`` (10 years).
#: ``data.destroyed`` (added 2026-05-22) is emitted once per artefact
#: destroyed by the operator-side scheduled-deletion procedure
#: (``compliance/runbooks/operator_scheduled_deletion_procedure.md``).
#: Severity = notice. Details carry ``artefact_path``, ``sha256_before_destruction``,
#: ``medium``, ``method`` (Clear / Purge / Destroy per NIST SP 800-88 Rev 1
#: Section 2), and ``verification_method``. Retention class: ≥3 years per
#: NERC CIP-011-3 R2 evidence floor (longer per regulator-audit-trail).
#: ``data.destruction_certificate_issued`` (added 2026-05-22) is emitted
#: once per signed + corroborated Destruction Certificate
#: (``compliance/agreements/destruction_certificate_template.md``).
#: Severity = notice. Details carry ``certificate_id``, ``recipient``,
#: ``scope_summary``, and ``audit_event_count`` (the number of
#: ``data.destroyed`` events the certificate covers). Retention class:
#: life-of-platform per regulator-audit-trail floor.
#: ``cloud_service.enabled`` (added 2026-05-22) is emitted once per
#: per-tenant cloud sub-service enablement under
#: ``compliance/frameworks/cloud_service_governance.md`` Section 4.1.
#: Severity = notice. Details carry ``cfg_flag_name`` (one of
#: ``use_wandb`` / ``use_mlflow`` / ``wandb_project`` / ``mlflow_uri``),
#: ``vendor``, ``tenant_id``, ``opt_in_form_reference``,
#: ``vendor_attestation_summary`` (witness statement; never full attestation
#: text), and ``effective_date``. Retention class: life-of-platform per
#: regulator-audit-trail floor (matching ``data.destruction_certificate_issued``).
#: ``cloud_service.disabled`` (added 2026-05-22) is emitted once per
#: per-tenant cloud sub-service disablement under the same framework
#: Section 4.2. Severity = notice. Details carry ``cfg_flag_name``,
#: ``vendor``, ``tenant_id``, ``disablement_trigger`` (one of
#: ``contract_terminated`` / ``attestation_expired`` / ``vendor_breach`` /
#: ``tenant_request``), ``vendor_deletion_attestation_reference``, and
#: ``effective_disable_date``. Retention class: life-of-platform per
#: regulator-audit-trail floor (the enable/disable pair together bounds the
#: window during which data flowed to the vendor — both must be replayable
#: by a regulator inquiry).
#: ``external_review.finding_remediated`` (added 2026-05-22) is emitted
#: once per remediated external-review finding under
#: ``compliance/frameworks/independent_security_review_roadmap.md`` Section 5
#: (findings management procedure). Severity = notice. Details carry
#: ``finding_id`` (vendor-assigned, e.g. ``PEN-2026-Q3-014``),
#: ``cvss_v4_score`` (numeric CVSS v4 score), ``severity_tier`` (one of
#: ``P1`` / ``P2`` / ``P3`` per the roadmap Section 5 step 2 triage),
#: ``remediation_commit_sha`` (the git commit SHA(s) that landed the fix),
#: ``retest_letter_reference`` (the vendor's retest-letter file reference
#: filed to ``compliance/audit/external_reviews/<year>/``), and
#: ``effective_date`` (the date the retest letter confirmed clean status).
#: Retention class: life-of-platform per regulator-audit-trail floor
#: (matching ``data.destruction_certificate_issued`` and
#: ``cloud_service.enabled`` / ``cloud_service.disabled``) — external-review
#: findings and their remediation are the kind of artefact a regulator may
#: ask to replay for the life of the platform.
#: ``deliverable.egressed`` (added 2026-05-23) is emitted once per
#: operator-executed egress of a prepared deliverable under
#: ``compliance/frameworks/data_leakage_prevention.md`` (the operator's
#: pre-flight egress checklist). The platform does NOT auto-emit this event
#: — the operator triggers the emit via tooling per the per-tenant onboarding
#: checklist after running the eight-item pre-flight checklist documented in
#: the DLP framework Section 4. Severity = ``notice``. Details carry
#: ``deliverable_path``, ``channel`` (one of: ``email`` / ``sftp`` /
#: ``customer_portal`` / ``cloud_storage_link`` / ``physical_media`` /
#: ``cloud_subservice`` / ``api_webhook`` / ``regulator_portal`` per the
#: eight channels enumerated in the DLP framework Section 2),
#: ``sensitivity_class`` (one of: ``public`` / ``farmer_confidential`` /
#: ``BCSI`` / ``CEII`` / ``pseudonymised`` per the four sensitivity classes
#: enumerated in the DLP framework Section 3 — ``BCSI`` and ``CEII`` are
#: listed separately even though they share a matrix row),
#: ``recipient_id`` (per-tenant authorised-recipient list reference per
#: access-control policy §2 Tenant row), ``masking_policy_summary``
#: (witness; same shape as existing ``data.masked`` events — never the
#: clear-text salt), ``egress_timestamp_utc``, and
#: ``pre_flight_checklist_completed`` (bool — corroborated by the operator's
#: completed paper / digital checklist per DLP framework Section 4.3).
#: Retention class: life-of-platform per regulator-audit-trail floor
#: (matching ``cloud_service.enabled`` / ``cloud_service.disabled`` and
#: ``external_review.finding_remediated``) — every egress event must be
#: replayable by a regulator inquiry for the life of the platform.
#: ``dependency.cve_found`` (added 2026-05-23) is emitted by
#: ``bin/tnv-sca-scan.ps1`` once per CVE finding when the ``-EmitAuditEvent``
#: flag is passed. The platform does NOT auto-emit this event on every scan
#: run regardless of findings — it fires only when a real scan finds a real
#: CVE. Severity = ``warning`` (the runner always uses ``warning`` for open
#: findings; the operator sets ``notice`` for ``status=remediated`` events
#: emitted manually after an upgrade). Details carry:
#:   ``cve_id`` — CVE ID (e.g. ``CVE-2025-12345``); or OSV ID if no CVE assigned.
#:   ``package_name`` — pip package name (e.g. ``Pillow``).
#:   ``vulnerable_version`` — the version pinned in ``requirements.txt`` at scan time.
#:   ``fix_version`` — the fix version(s) reported by pip-audit (comma-separated string).
#:   ``cvss_v4_score`` — numeric CVSS v4.0 score (float); or ``None`` if not yet published;
#:     use ``cvss_v3_score`` as fallback field if only CVSS v3.1 is available.
#:   ``severity_tier`` — one of: ``critical`` / ``high`` / ``medium`` / ``low`` / ``na`` /
#:     ``unknown`` (``unknown`` is the runner default when CVSS score is not available in
#:     the pip-audit JSON output; the operator resolves the tier from the OSV link).
#:   ``osv_id`` — OSV.dev ID (e.g. ``GHSA-xxxx-xxxx-xxxx``); same as ``cve_id`` when
#:     pip-audit only returns an OSV identifier.
#:   ``status`` — one of: ``open`` / ``suppressed`` / ``remediated``.
#:   ``scan_id`` — the date-stamped scan JSON filename (e.g.
#:     ``scan-2026-05-23.json``); ties the audit event to the scan output
#:     under ``<repo_root>/.sca/``.
#: Retention class: same as ``external_review.finding_remediated`` —
#: life-of-platform per regulator-audit-trail floor. CVE findings and their
#: remediation are the kind of evidence a utility-client regulator may
#: request for the life of the platform; both the ``open`` and ``remediated``
#: events must be replayable together.
#: ``change.merged`` (added 2026-05-23) is emitted once per merged PR (or
#: equivalent merge commit when no forge PR is used) by the operator after the
#: change is merged, per the change-management procedure at
#: ``compliance/runbooks/change_management_procedure.md`` (v1.0, 2026-05-23).
#: Severity = ``notice``. **Operator-emitted, NOT auto-emitted by the
#: platform** — the platform has no post-commit hook today (a future TODO
#: build item: a Git post-commit hook OR a CI job emitting on merge). Details
#: carry:
#:   ``commit_sha`` — the merged commit's SHA (the primary audit anchor).
#:   ``pr_number`` — the forge PR number if a forge is in use; ``None`` for
#:     local-only repos.
#:   ``change_category`` — one of the twelve documented categories per the
#:     change-management procedure Section 2: ``source_code`` /
#:     ``pinned_dependency`` / ``model_version`` / ``compliance_document`` /
#:     ``audit_log_event`` / ``adr`` / ``vendor_optin`` / ``vendor_disable``
#:     / ``pentest_remediation`` / ``emergency_ir`` / ``masking_policy`` /
#:     ``per_tenant_config``.
#:   ``risk_tier`` — one of the four documented tiers per the procedure
#:     Section 3: ``routine`` / ``standard`` / ``high_risk`` /
#:     ``critical_emergency`` / ``per_tenant``.
#:   ``approval_actors`` — list of actor names (at minimum the reviewer-agent
#:     name and the operator's ``$env:USERNAME``-derived actor; additional
#:     entries for IT lead and per-tenant DPA per the §5 approval matrix).
#:   ``adr_reference`` — file path to the ADR file (e.g.
#:     ``"docs/adr/ADR-0023-tenant-isolation.md"``) if the change introduced
#:     or referenced an ADR; ``None`` otherwise.
#:   ``audit_doc_follow_up_section`` — name of the follow-up section in
#:     ``docs/compliance/regulatory-threshold-audit-2026-05-22.md`` (e.g.
#:     ``"twentieth follow-up"``) if the change adds a follow-up; ``None``
#:     otherwise.
#:   ``rollback`` — bool; ``True`` if this change is reverting a prior change.
#:   ``prior_commit_sha`` — the original commit SHA being rolled back (only
#:     when ``rollback=True``).
#: Retention class: life-of-platform per regulator-audit-trail floor (matching
#: ``external_review.finding_remediated`` / ``cloud_service.enabled`` /
#: ``cloud_service.disabled`` / ``dependency.cve_found``). Change records are
#: the kind of artefact a regulator or tenant auditor may request to replay
#: for the life of the platform; the ``change.merged`` event is the unifying
#: audit anchor across the twelve categories. The git history is the
#: companion artefact (commit messages + PR descriptions ARE the platform's
#: "ticket" under the documented no-formal-ticketing baseline).
#: ``customer.created`` / ``customer.edited`` / ``customer.archived``
#: (added 2026-06-03) close the long-standing operator-side gap (deferred since
#: the PR #41-era CustomerForm shipped) of having no audit trail for customer
#: lifecycle events. The git history of ``customers/<slug>/`` is still the
#: companion artefact, but a structured event surfaces the actor +
#: machine-readable trail per CRUD action. Emitted via
#: :func:`emit_customer_event` (NOT :func:`emit` — the file lives under
#: ``<customer_dir>/audit_log.jsonl`` rather than a site's ``analysis/``
#: directory, since customer dirs have no ``analysis/`` sub-directory and
#: tenant_id = customer slug already). Severity = notice. Details carry:
#:   ``slug`` — customer slug (key the file is keyed under; redundant with
#:     tenant_id but kept on the event for replay clarity).
#:   ``legal_name`` — customer legal name at the time of the event.
#:   ``trade_name`` — customer trade name at the time of the event (``""``
#:     when unset).
#:   ``fields_changed`` — for ``customer.edited`` only, list of dotted
#:     paths (e.g. ``"identity.legal_name"``, ``"contacts.primary.email"``)
#:     that diff between the prior file and the just-written payload.
#:   ``archived_to`` — for ``customer.archived`` only, the destination dir
#:     name (e.g. ``".archived-acme-20260603-181500"``).
#: Retention class: same as ``change.merged`` — life-of-platform per
#: regulator-audit-trail floor. Customer-lifecycle records are evidence a
#: tenant auditor may request to replay the platform's customer-onboarding
#: + offboarding posture for the life of the engagement.
#: ``analysis.yoy_panel_rendered`` (added 2026-06-06 by PR δ of the
#: YoY trend arc) emitted by :func:`tnv.yoy.panel.emit_panel_rendered`
#: once per panel render — once per PDF report generation, once per
#: customer-portal generation. Severity = info. Details carry:
#:   ``panel_kind`` — one of ``pdf_report`` / ``customer_portal``; the
#:     two emit sites are distinguished so compliance can tally panel
#:     renders per surface.
#:   ``is_first_inspection`` — bool; ``True`` when no prior run exists
#:     at the same ``location_id``.
#:   ``current_short_id`` / ``current_flight_date_iso`` — the inspection
#:     the panel was rendered for.
#:   ``prior_short_id`` / ``prior_flight_date_iso`` — the inspection
#:     the panel deltas against; ``None`` on the first-inspection path.
#:   ``anomaly_count_delta`` / ``affected_kw_delta`` /
#:     ``annual_loss_recoverable_delta`` — numeric deltas (current - prior).
#:   ``worsening_repeat_count`` / ``improving_repeat_count`` — the two
#:     load-bearing repeat-anomaly callouts.
#:   ``repeat_match_count`` / ``new_anomaly_count`` /
#:     ``resolved_anomaly_count`` — partition-complete counts (current ⊂
#:     repeats ∪ new; prior ⊂ repeats ∪ resolved).
#:   ``class_mix_shift_count`` / ``sparkline_point_count`` —
#:     cardinality of the panel's class-mix table + sparkline.
#: Retention class: same as the upstream YoY events (``site.run_indexed``,
#: ``analysis.repeat_anomalies_matched``) — info-class panel-render
#: telemetry that ties customer-deliverable panel content to a specific
#: prior-run match for compliance traceability. Best-effort emit —
#: failures are caught + logged so an audit-log write error never
#: breaks PDF / portal generation.
#: ``analysis.anomalies_clustered`` (added 2026-06-06 by the anomaly-
#: clustering item) emitted once per analyze invocation that runs the
#: cluster pass. Severity = info. Details carry ``cluster_count``
#: (number of resulting clusters), ``total_anomalies`` (input list size),
#: ``dedupped_anomaly_count`` (= cluster_count; the number of XLSX rows
#: O&M crews see after de-dup), ``max_cluster_size`` (largest cluster's
#: constituent count — the "worst" multi-frame defect), ``avg_cluster_size``
#: (float; total_anomalies / cluster_count), and ``spatial_tolerance_m``
#: (the tolerance the clusterer ran with). Compliance can spot clustering
#: coverage drift across runs by querying max_cluster_size + the dedup ratio.
#: Best-effort emit — failures are caught + logged so an audit-log write
#: error never breaks analyze.
#: Gap-review C5 (2026-07-25) added four fields carrying WHY
#: ``spatial_tolerance_m`` has the value it does —
#: ``tnv.cluster.derive_spatial_tolerance_m``'s basis:
#:   ``tolerance_basis`` — one of ``"rtk"`` (accuracy-derived formula
#:     applied), ``"rtk_no_accuracy_sample"`` (RTK-fixed but the
#:     receiver never reported a std-dev, so fell back to the no-RTK
#:     default), ``"no_rtk"`` (the non-RTK/mixed policy default —
#:     tolerance-dependent, the count is not a precise figure), or
#:     ``"unknown"`` (no detect_summary.json / no rtk block — Terra /
#:     hand-crafted raw_anomalies.json path).
#:   ``rtk_status`` — the underlying ``tnv.detect._summarize_rtk``
#:     status (``"rtk"`` / ``"no_rtk"`` / ``"mixed"`` / ``"unknown"``).
#:   ``rtk_pose_count`` — number of extraction frames with a capture
#:     pose this run's RTK aggregate was computed over.
#:   ``aggregate_horizontal_accuracy_m`` — mean 1-sigma horizontal GPS
#:     accuracy across posed frames that reported one; ``None`` when
#:     no frame did (even on an RTK-fixed run).
#: ``ai_assistance.query`` (added 2026-06-06 by PR α'' of the
#: adaptive-assistant arc) emitted from :func:`tnv.ai.emit_query_event`
#: once per AI-assistance call attempted — regardless of outcome
#: (failed / unavailable / succeeded). Severity = info. Details
#: carry:
#:   ``surface`` — surface identifier (one of
#:     ``customer_pdf_chat`` / ``operator_calibration_narrator`` /
#:     ``operator_audit_summariser`` / ``customer_assistant``; new
#:     surfaces added in later PRs append).
#:   ``role`` — ``operator`` or ``customer``; drives the prompt
#:     persona block.
#:   ``sensitivity_class`` — one of ``public`` /
#:     ``farmer_confidential`` / ``BCSI`` / ``CEII`` /
#:     ``pseudonymised`` (the five-class vocabulary from
#:     :mod:`tnv.delivery.ship`).
#:   ``backend`` — the :class:`tnv.ai.LLMClient` that handled the
#:     call: ``claude_api`` for cloud or ``unavailable`` for the
#:     placeholder (tenant not opted in / backend not yet wired /
#:     local LLM not yet shipped).
#:   ``prompt_token_count`` — caller's estimate of input tokens
#:     (the SDK's usage block when available; the surface's
#:     pre-call estimate otherwise; ``None`` when neither).
#:   ``history_turn_count`` — count of prior conversation turns
#:     attached to the call (capped to PR #67's
#:     :data:`tnv.ai.client.HISTORY_TURNS_MAX`).
#: NEVER carries the prompt text, the response text, the structured
#: context, or any per-finding payload — only metadata. Retention
#: class: same as ``cloud_service.enabled`` (life-of-platform per
#: regulator-audit-trail floor); ai_assistance.query is the
#: audit anchor for per-tenant AI cost accounting + compliance
#: review of cloud-LLM data egress.
#: ``ai_assistance.response`` (added 2026-06-06 by the same PR)
#: emitted from :func:`tnv.ai.emit_response_event` once per AI-
#: assistance call outcome. Fires for both successful and
#: unavailable outcomes; the ``unavailable_reason`` field in
#: details distinguishes them (one of ``sdk_missing`` /
#: ``api_key_missing`` / ``tenant_not_opted_in`` /
#: ``backend_not_yet_wired`` / ``empty_question`` /
#: ``api_call_failed``; ``None`` for successful calls). Severity =
#: info. Details carry ``surface`` / ``role`` /
#: ``sensitivity_class`` / ``backend`` from the query event plus:
#:   ``response_token_count`` — output tokens; ``None`` when the
#:     SDK didn't return a usage block.
#:   ``latency_ms`` — wall-clock cost of the call in milliseconds.
#:   ``model_version`` — exact model the backend used (e.g.
#:     ``claude-sonnet-4-6``); ``None`` for unavailable outcomes.
#:   ``unavailable_reason`` — see above.
#: Retention class: same as ``ai_assistance.query``.
#: ``ai_assistance.tool_call`` (added 2026-06-06 by PR δ''.2 of the
#: adaptive-assistant arc) emitted from
#: :func:`tnv.ai.tools.emit_tool_call` once per tool invocation by
#: an AI-assistance surface. Severity = info. Details carry:
#:   ``tool_name`` — registered tool identifier (e.g.
#:     ``audit_log.read_events`` / ``dashboard.compute_rollup`` /
#:     ``classify.recategorise``).
#:   ``tool_inputs_hash`` — SHA-256 hex digest of the canonical
#:     JSON serialisation of the tool's input arguments (sort_keys=True).
#:     The hash lets compliance verify what the model invoked without
#:     storing the inputs themselves — matches the audit-log
#:     metadata-only contract (no PII / no full records).
#:   ``tool_outputs_summary`` — small dict of counts + IDs only
#:     (e.g. ``{"event_count": N, "event_types": [...]}``). NEVER
#:     carries full audit records, full anomaly payloads, or any
#:     content the underlying tool returns — only cardinality +
#:     identifier metadata so compliance can correlate calls.
#:   ``latency_ms`` — wall-clock cost of the tool's Python
#:     execution (not the model's overall round-trip; that lands on
#:     ``ai_assistance.response``).
#:   ``surface`` / ``role`` / ``sensitivity_class`` — routing metadata
#:     carried from the parent ``ai_assistance.query`` call so the
#:     compliance trail across query → response → tool_call → ...
#:     chains is reconstructable per inspection session.
#:   ``side_effects`` — bool flag from the :class:`ToolDef` registry.
#:     ``True`` for tools that mutate platform state (e.g.
#:     ``classify.recategorise``); ``False`` for read-only tools.
#:   ``approved_by_operator`` — bool. For side-effect tools the
#:     panel must surface an approval modal before the tool runs;
#:     this flag records whether the operator approved or whether
#:     the run bypassed approval (the latter should never happen in
#:     normal operation but the audit captures both states for
#:     compliance review).
#: Retention class: same as ``ai_assistance.query`` /
#: ``ai_assistance.response`` — life-of-platform per regulator-
#: audit-trail floor. Tool calls (especially side-effect tool calls)
#: are the kind of artefact a regulator or per-tenant DPA will
#: replay for the life of the engagement; chain reconstructability
#: (which model invocation triggered which tool call against which
#: site) is the load-bearing audit invariant.
KNOWN_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "pipeline.run_started",
        "pipeline.run_completed",
        "pipeline.run_failed",
        "extraction.quality_gate_fired",
        "detection.emitted",
        "publishability.gate_fired",
        "review_queue.captured",
        "deliverable.written",
        "calibration.source_resolved",
        "calibration.iec_validity_warning",
        "calibration.atmospheric_transmittance_resolved",
        "extraction.radiometric_inverted",
        "rtk_gate.bypassed",
        "site.run_indexed",
        "analysis.repeat_anomalies_matched",
        "analysis.yoy_panel_rendered",
        "analysis.anomalies_clustered",
        "pipeline.preflight_gate_fired",
        "operator.wizard_completed",
        "ai_assistance.query",
        "ai_assistance.response",
        "ai_assistance.tool_call",
        "review.state_changed",
        "nerc_cip.classification_change",
        "data_classification.default_applied",
        "data.masked",
        "ingest.exif_scrubbed",
        "audit_log.exported_masked",
        "data.destroyed",
        "data.destruction_certificate_issued",
        "cloud_service.enabled",
        "cloud_service.disabled",
        "external_review.finding_remediated",
        "deliverable.egressed",
        "dependency.cve_found",
        "change.merged",
        "customer.created",
        "customer.edited",
        "customer.archived",
        "audit_dashboard.query_run",
        "pipeline.stewardship_mode_run",
        "aircraft_profile.created",
        "aircraft_profile.updated",
        "aircraft_profile.decommissioned",
        "acquisition.aircraft_profile_applied",
        "commissioning.acceptance_started",
        "commissioning.acceptance_signed_off",
    }
)

# ---------------------------------------------------------------------------
# Valid domain and severity literals (used for soft validation in emit())
# ---------------------------------------------------------------------------

_VALID_DOMAINS: frozenset[str] = frozenset(
    {"methane", "solar", "substation", "agriculture", "frontend", "platform"}
)

_VALID_SEVERITIES: frozenset[str] = frozenset(
    {"info", "notice", "warning", "error", "critical"}
)

# ---------------------------------------------------------------------------
# Core public API
# ---------------------------------------------------------------------------


def emit(
    site_dir: Path,
    *,
    event_type: str,
    severity: Literal["info", "notice", "warning", "error", "critical"],
    tenant_id: str,
    site_id: str,
    mission_id: str,
    domain: Literal[
        "methane", "solar", "substation", "agriculture", "frontend", "platform"
    ],
    actor: str,
    details: dict | None = None,
) -> None:
    """Append one structured event to ``<site_dir>/analysis/audit_log.jsonl``.

    Atomic per-line write: each event is one JSON object on one line.
    Append-only; never overwrites or rewrites prior lines. Newline-terminated.
    UTF-8.

    **Best-effort contract**: this function NEVER raises. A write failure is
    logged at ``logger.error`` but does not propagate. Callers must not rely on
    this function to surface I/O errors. This is intentional — the audit log
    MUST NOT be able to take down a flight pipeline.

    Parameters
    ----------
    site_dir:
        Site directory; the audit log is written to
        ``<site_dir>/analysis/audit_log.jsonl``.  The ``analysis/``
        sub-directory is created if it does not exist.
    event_type:
        Dotted event name (e.g. ``"pipeline.run_started"``).  A warning is
        logged if the value is not in ``KNOWN_EVENT_TYPES``, but the event is
        still written.
    severity:
        One of ``info``, ``notice``, ``warning``, ``error``, ``critical``.
    tenant_id, site_id, mission_id:
        Tenant-isolation identifiers.  Must match the values in every
        detection record for the same mission.
    domain:
        Platform domain: one of ``methane``, ``solar``, ``substation``,
        ``agriculture``, ``frontend``, ``platform``.
    actor:
        Who or what triggered the event (e.g. ``"tnv.methane.run"``,
        ``"operator:alice"``, ``"system"``).
    details:
        Optional event-specific payload dict. Must not contain PII, geometry
        bytes, image bytes, or full detection records — only IDs, counts,
        classification strings, model_versions, and file paths.
    """
    # Soft validation: log but do not raise on unexpected values.
    if event_type not in KNOWN_EVENT_TYPES:
        logger.warning(
            "audit_log.emit: unknown event_type %r — writing anyway (forward-compat). "
            "Add to KNOWN_EVENT_TYPES when the event type is stable.",
            event_type,
        )
    if severity not in _VALID_SEVERITIES:
        logger.warning(
            "audit_log.emit: unknown severity %r (expected one of %s) — writing anyway",
            severity,
            sorted(_VALID_SEVERITIES),
        )
    if domain not in _VALID_DOMAINS:
        logger.warning(
            "audit_log.emit: unknown domain %r (expected one of %s) — writing anyway",
            domain,
            sorted(_VALID_DOMAINS),
        )

    event: dict = {
        "schema_version": _SCHEMA_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "severity": severity,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "domain": domain,
        "actor": actor,
        "details": details if details is not None else {},
    }

    # Serialise the entire event to a single string BEFORE opening the file.
    # This guarantees that a partial write cannot produce a malformed line.
    try:
        line: str = json.dumps(event, default=str) + "\n"
    except Exception as exc:  # pragma: no cover
        logger.error(
            "audit_log.emit: JSON serialisation failed for event_type=%r: %s",
            event_type,
            exc,
        )
        return

    # Ensure the analysis/ directory exists.
    try:
        analysis_dir = Path(site_dir) / "analysis"
        analysis_dir.mkdir(parents=True, exist_ok=True)
        audit_log_path = analysis_dir / "audit_log.jsonl"
    except Exception as exc:
        logger.error(
            "audit_log.emit: could not create analysis/ directory under %s: %s",
            site_dir,
            exc,
        )
        return

    # Append the serialised line in one write call; flush immediately.
    try:
        with open(audit_log_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            # os.fsync is intentionally omitted — fsync adds latency and the
            # platform's single-laptop posture does not require durable-write
            # guarantees beyond what the OS write-back cache provides.
    except Exception as exc:
        logger.error(
            "audit_log.emit: write failed to %s: %s — event_type=%r was NOT recorded",
            audit_log_path,
            exc,
            event_type,
        )


def read_events(
    site_dir: Path,
    *,
    event_type: str | None = None,
    domain: str | None = None,
    severity_min: str | None = None,
    since: datetime | None = None,
) -> list[dict]:
    """Read events from ``<site_dir>/analysis/audit_log.jsonl``, applying
    optional filters. Returns an empty list if the file does not exist.
    Never raises on parse errors — skips malformed lines with a
    ``logger.warning``.

    Parameters
    ----------
    site_dir:
        Site directory containing an ``analysis/audit_log.jsonl`` file.
    event_type:
        When set, return only events whose ``event_type`` matches exactly.
    domain:
        When set, return only events whose ``domain`` matches exactly.
    severity_min:
        When set, return only events whose severity is at or above this level.
        Severity order (ascending): info < notice < warning < error < critical.
    since:
        When set, return only events whose ``timestamp_utc`` is at or after
        this datetime. Timezone-aware datetime recommended.
    """
    _SEVERITY_ORDER: dict[str, int] = {
        "info": 0,
        "notice": 1,
        "warning": 2,
        "error": 3,
        "critical": 4,
    }

    audit_log_path = Path(site_dir) / "analysis" / "audit_log.jsonl"
    if not audit_log_path.exists():
        return []

    min_severity_rank: int = _SEVERITY_ORDER.get(severity_min or "info", 0)

    results: list[dict] = []
    try:
        with open(audit_log_path, encoding="utf-8") as f:
            for lineno, raw_line in enumerate(f, start=1):
                raw_line = raw_line.rstrip("\n")
                if not raw_line:
                    continue
                try:
                    event = json.loads(raw_line)
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "audit_log.read_events: skipping malformed line %d in %s: %s",
                        lineno,
                        audit_log_path,
                        exc,
                    )
                    continue

                # Apply event_type filter.
                if event_type is not None and event.get("event_type") != event_type:
                    continue

                # Apply domain filter.
                if domain is not None and event.get("domain") != domain:
                    continue

                # Apply severity_min filter.
                if severity_min is not None:
                    ev_sev_rank = _SEVERITY_ORDER.get(event.get("severity", "info"), 0)
                    if ev_sev_rank < min_severity_rank:
                        continue

                # Apply since filter.
                if since is not None:
                    ts_raw = event.get("timestamp_utc", "")
                    try:
                        ev_ts = datetime.fromisoformat(ts_raw)
                        # Make since timezone-aware if the event timestamp is.
                        cmp_since = since
                        if ev_ts.tzinfo is not None and since.tzinfo is None:
                            cmp_since = since.replace(tzinfo=timezone.utc)
                        elif ev_ts.tzinfo is None and since.tzinfo is not None:
                            ev_ts = ev_ts.replace(tzinfo=timezone.utc)
                        if ev_ts < cmp_since:
                            continue
                    except (ValueError, AttributeError):
                        # Unparseable timestamp: include the event (best-effort).
                        pass

                results.append(event)
    except OSError as exc:
        logger.warning(
            "audit_log.read_events: could not open %s: %s", audit_log_path, exc
        )

    return results


# ---------------------------------------------------------------------------
# Customer-scoped audit log (added 2026-06-03)
# ---------------------------------------------------------------------------
#
# Customer dirs (``customers/<slug>/``) have no ``analysis/`` sub-directory,
# so the customer-event audit log lives at ``<customer_dir>/audit_log.jsonl``
# directly. The schema is unchanged (same atomic + append-only contract);
# ``site_id`` and ``mission_id`` are intentionally empty strings for
# customer-scope events, and ``domain`` is ``"platform"`` (these aren't
# flight-vertical events). ``tenant_id`` is the customer slug.


def emit_customer_event(
    customer_dir: Path,
    *,
    event_type: str,
    severity: Literal["info", "notice", "warning", "error", "critical"],
    customer_slug: str,
    actor: str,
    details: dict | None = None,
) -> None:
    """Append one customer-scope event to ``<customer_dir>/audit_log.jsonl``.

    Same atomic / append-only / best-effort contract as :func:`emit` — this
    function NEVER raises. ``site_id`` and ``mission_id`` are written as empty
    strings; ``domain`` is fixed at ``"platform"``; ``tenant_id`` is the
    customer slug.

    Parameters
    ----------
    customer_dir:
        Customer directory (e.g. ``<repo>/customers/acme``). The audit log
        path is ``<customer_dir>/audit_log.jsonl``; the directory is created
        if it does not exist.
    event_type:
        Dotted event name. Soft validation against :data:`KNOWN_EVENT_TYPES`.
    severity:
        One of ``info``, ``notice``, ``warning``, ``error``, ``critical``.
    customer_slug:
        The customer slug (written into ``tenant_id``).
    actor:
        Who or what triggered the event (e.g. ``"operator:alice@example.com"``).
    details:
        Optional event-specific payload dict.
    """
    if event_type not in KNOWN_EVENT_TYPES:
        logger.warning(
            "audit_log.emit_customer_event: unknown event_type %r — writing anyway",
            event_type,
        )
    if severity not in _VALID_SEVERITIES:
        logger.warning(
            "audit_log.emit_customer_event: unknown severity %r — writing anyway",
            severity,
        )

    event: dict = {
        "schema_version": _SCHEMA_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "severity": severity,
        "tenant_id": customer_slug,
        "site_id": "",
        "mission_id": "",
        "domain": "platform",
        "actor": actor,
        "details": details if details is not None else {},
    }

    try:
        line: str = json.dumps(event, default=str) + "\n"
    except Exception as exc:  # pragma: no cover
        logger.error(
            "audit_log.emit_customer_event: JSON serialisation failed for "
            "event_type=%r: %s",
            event_type,
            exc,
        )
        return

    try:
        customer_dir = Path(customer_dir)
        customer_dir.mkdir(parents=True, exist_ok=True)
        audit_log_path = customer_dir / "audit_log.jsonl"
    except Exception as exc:
        logger.error(
            "audit_log.emit_customer_event: could not create %s: %s",
            customer_dir,
            exc,
        )
        return

    try:
        with open(audit_log_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
    except Exception as exc:
        logger.error(
            "audit_log.emit_customer_event: write failed to %s: %s — "
            "event_type=%r was NOT recorded",
            audit_log_path,
            exc,
            event_type,
        )


def read_customer_events(
    customer_dir: Path,
    *,
    event_type: str | None = None,
    since: datetime | None = None,
) -> list[dict]:
    """Read customer-scope events from ``<customer_dir>/audit_log.jsonl``.

    Returns an empty list if the file does not exist. Never raises on parse
    errors — skips malformed lines with a ``logger.warning``. Supports the
    same filtering shape as :func:`read_events` but only the filters that
    apply to customer-scope events (``event_type`` and ``since``); ``domain``
    is always ``"platform"`` for these events so it's omitted.
    """
    audit_log_path = Path(customer_dir) / "audit_log.jsonl"
    if not audit_log_path.exists():
        return []

    results: list[dict] = []
    try:
        with open(audit_log_path, encoding="utf-8") as f:
            for lineno, raw_line in enumerate(f, start=1):
                raw_line = raw_line.rstrip("\n")
                if not raw_line:
                    continue
                try:
                    event = json.loads(raw_line)
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "audit_log.read_customer_events: skipping malformed "
                        "line %d in %s: %s",
                        lineno,
                        audit_log_path,
                        exc,
                    )
                    continue

                if event_type is not None and event.get("event_type") != event_type:
                    continue

                if since is not None:
                    ts_raw = event.get("timestamp_utc", "")
                    try:
                        ev_ts = datetime.fromisoformat(ts_raw)
                        cmp_since = since
                        if ev_ts.tzinfo is not None and since.tzinfo is None:
                            cmp_since = since.replace(tzinfo=timezone.utc)
                        elif ev_ts.tzinfo is None and since.tzinfo is not None:
                            ev_ts = ev_ts.replace(tzinfo=timezone.utc)
                        if ev_ts < cmp_since:
                            continue
                    except (ValueError, AttributeError):
                        pass

                results.append(event)
    except OSError as exc:
        logger.warning(
            "audit_log.read_customer_events: could not open %s: %s",
            audit_log_path,
            exc,
        )
    return results


# ---------------------------------------------------------------------------
# Platform-scope (fleet-wide) audit log (added 2026-06-07 by PR δ of the
# audit-log dashboard arc)
# ---------------------------------------------------------------------------
#
# The audit-log dashboard runs at fleet scope; meta-audit emits ("operator X
# queried the audit log with filters Y") don't fit either the per-site or
# per-customer landing convention. PR δ introduces a third audit-log path
# family at ``<repo_root>/.audit/audit_log.jsonl`` — same JSONL schema, no
# ``analysis/`` indirection. The ``.audit/`` dot-prefix matches the
# ``.git`` / ``.github`` Unix convention for tool-managed dirs.


def emit_platform_event(
    repo_root: Path,
    *,
    event_type: str,
    severity: Literal["info", "notice", "warning", "error", "critical"],
    actor: str,
    tenant_id: str = "",
    details: dict | None = None,
) -> None:
    """Append one platform-scope event to ``<repo_root>/.audit/audit_log.jsonl``.

    Same atomic / append-only / best-effort contract as :func:`emit` — this
    function NEVER raises. ``site_id`` and ``mission_id`` are written as
    empty strings (fleet-scope events don't bind to a single site / mission);
    ``domain`` is fixed at ``"platform"``. ``tenant_id`` is whatever the
    caller passes — for the audit-dashboard meta-audit it's either the
    queried tenant slug or ``"_all"`` for cross-tenant runs.

    Parameters
    ----------
    repo_root:
        Repository root; the audit log is written to
        ``<repo_root>/.audit/audit_log.jsonl``. The ``.audit/`` directory
        is created if it does not exist.
    event_type:
        Dotted event name. Soft validation against :data:`KNOWN_EVENT_TYPES`.
    severity:
        One of ``info``, ``notice``, ``warning``, ``error``, ``critical``.
    actor:
        Who or what triggered the event (e.g.
        ``"tnv.audit_dashboard.cli"``).
    tenant_id:
        Tenant slug or sentinel (``"_all"`` for cross-tenant audit-dashboard
        runs). Empty string is permitted for genuinely tenant-agnostic
        platform events.
    details:
        Optional event-specific payload dict.
    """
    if event_type not in KNOWN_EVENT_TYPES:
        logger.warning(
            "audit_log.emit_platform_event: unknown event_type %r — writing anyway",
            event_type,
        )
    if severity not in _VALID_SEVERITIES:
        logger.warning(
            "audit_log.emit_platform_event: unknown severity %r — writing anyway",
            severity,
        )

    event: dict = {
        "schema_version": _SCHEMA_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "severity": severity,
        "tenant_id": tenant_id,
        "site_id": "",
        "mission_id": "",
        "domain": "platform",
        "actor": actor,
        "details": details if details is not None else {},
    }

    try:
        line: str = json.dumps(event, default=str) + "\n"
    except Exception as exc:  # pragma: no cover
        logger.error(
            "audit_log.emit_platform_event: JSON serialisation failed for "
            "event_type=%r: %s",
            event_type, exc,
        )
        return

    try:
        audit_dir = Path(repo_root) / ".audit"
        audit_dir.mkdir(parents=True, exist_ok=True)
        audit_log_path = audit_dir / "audit_log.jsonl"
    except Exception as exc:
        logger.error(
            "audit_log.emit_platform_event: could not create %s: %s",
            Path(repo_root) / ".audit", exc,
        )
        return

    try:
        with open(audit_log_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
    except Exception as exc:
        logger.error(
            "audit_log.emit_platform_event: write failed to %s: %s — "
            "event_type=%r was NOT recorded",
            audit_log_path, exc, event_type,
        )


def read_platform_events(
    repo_root: Path,
    *,
    event_type: str | None = None,
    since: datetime | None = None,
) -> list[dict]:
    """Read events from ``<repo_root>/.audit/audit_log.jsonl``, applying
    optional filters.

    Same best-effort contract as :func:`read_events` / :func:`read_customer_events`
    — missing log returns ``[]``; malformed lines log + skip.
    """
    audit_log_path = Path(repo_root) / ".audit" / "audit_log.jsonl"
    if not audit_log_path.exists():
        return []

    results: list[dict] = []
    try:
        with open(audit_log_path, encoding="utf-8") as f:
            for lineno, raw_line in enumerate(f, start=1):
                raw_line = raw_line.rstrip("\n")
                if not raw_line:
                    continue
                try:
                    event = json.loads(raw_line)
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "audit_log.read_platform_events: skipping malformed "
                        "line %d in %s: %s",
                        lineno, audit_log_path, exc,
                    )
                    continue

                if event_type is not None and event.get("event_type") != event_type:
                    continue

                if since is not None:
                    ts_raw = event.get("timestamp_utc", "")
                    try:
                        ev_ts = datetime.fromisoformat(ts_raw)
                        cmp_since = since
                        if ev_ts.tzinfo is not None and since.tzinfo is None:
                            cmp_since = since.replace(tzinfo=timezone.utc)
                        elif ev_ts.tzinfo is None and since.tzinfo is not None:
                            ev_ts = ev_ts.replace(tzinfo=timezone.utc)
                        if ev_ts < cmp_since:
                            continue
                    except (ValueError, AttributeError):
                        pass

                results.append(event)
    except OSError as exc:
        logger.warning(
            "audit_log.read_platform_events: could not open %s: %s",
            audit_log_path, exc,
        )
    return results
