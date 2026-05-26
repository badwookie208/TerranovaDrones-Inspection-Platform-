"""
Customer-facing review UI utilities.

Per ADR-0031 + ADR-0025 (platform-focus strategic pivot; Priority 6), this
module provides PURE UTILITY functions for filtering detection records to
the subset a customer is permitted to see + producing customer-safe summary
output. It does NOT couple to Streamlit; the future customer-facing
Streamlit page (forward work) consumes these utilities.

Distinction from frontend/app.py (the operator-facing Streamlit app):
- Operator view: shows everything in `sites/*/analysis/` including scaffold-
  tagged + diagnostic artifacts + unpublishable runs (per the existing
  app.py README — "single-tenant local-laptop tool").
- Customer view: refuses to show scaffold-tagged + diagnostic-artifact +
  non-public NERC CIP detections + cross-tenant data. Tenant isolation
  is the FIRST gate.

The CustomerViewPolicy dataclass encodes the rules so they're cite-able +
overridable per-deployment (e.g., a NERC-CIP-applicable tenant may want
even stricter rules; a non-NERC-CIP solar tenant may want looser).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Optional


@dataclass(frozen=True)
class CustomerViewPolicy:
    """Encodes the rules for what a customer is permitted to see.

    Defaults to the strictest sensible policy. Per-tenant overrides are
    documented in the per-tenant DPA addendum (see NERC CIP customer
    playbook §5 + solar onboarding playbook §5).
    """

    exclude_scaffold: bool = True
    """Exclude detections produced by ``-scaffold`` model versions."""

    exclude_diagnostic_artifacts: bool = True
    """Exclude detections produced by diagnostic-only model versions
    (e.g. ``hotspot_unet-0.3.0a-diagnostic`` per ADR-0021 5th honesty pattern)."""

    nerc_cip_only_public: bool = True
    """For detections carrying ``nerc_cip_classification``, refuse anything
    that isn't exactly ``"public"`` — i.e. BCSI / CEII / unknown all blocked
    per the NERC CIP customer playbook §6.4."""

    tenant_isolation_required: bool = True
    """Refuse to display detections whose ``tenant_id`` doesn't match the
    requesting customer's session. Working agreement #2."""


def filter_detections_for_customer(
    detections: Iterable[dict[str, Any]],
    *,
    tenant_id: str,
    policy: Optional[CustomerViewPolicy] = None,
) -> list[dict[str, Any]]:
    """Filter a list of detection dicts to customer-displayable items.

    Parameters
    ----------
    detections
        Iterable of detection dicts (JSON-serialized records from
        ``analysis/<domain>_detections.json``).
    tenant_id
        The requesting customer's tenant identifier. Validated non-empty.
    policy
        Filtering policy. Defaults to the strictest sensible policy.

    Returns
    -------
    List of detection dicts that pass the policy.

    Raises
    ------
    ValueError
        If tenant_id is empty/whitespace.
    """
    if not tenant_id or not tenant_id.strip():
        raise ValueError(
            "tenant_id is required for customer-view filtering (working "
            "agreement #2)"
        )
    if policy is None:
        policy = CustomerViewPolicy()
    return [
        d for d in detections
        if is_detection_publishable_for_customer(d, tenant_id=tenant_id, policy=policy)
    ]


def is_detection_publishable_for_customer(
    detection: dict[str, Any],
    *,
    tenant_id: str,
    policy: Optional[CustomerViewPolicy] = None,
) -> bool:
    """Check whether a single detection passes the customer-view policy.

    Returns True iff the detection should be visible to the requesting
    customer.
    """
    if policy is None:
        policy = CustomerViewPolicy()

    # Tenant isolation — FIRST gate (working agreement #2 precedence).
    # Per reviewer-agent 2026-06-30 m4: strip both sides to defend against
    # malformed detection records (e.g. JSON with trailing whitespace).
    # The upstream construction-time gate on dataclasses (Mission /
    # SubstationDetection / etc.) catches whitespace at instantiation,
    # but customer_view operates on JSON dicts AFTER serialization where
    # that gate doesn't re-fire.
    if policy.tenant_isolation_required:
        det_tenant = detection.get("tenant_id")
        if not isinstance(det_tenant, str):
            return False
        if det_tenant.strip() != tenant_id.strip():
            return False

    # Scaffold model version gate.
    model_version = detection.get("model_version", "")
    if not isinstance(model_version, str):
        model_version = str(model_version)

    if policy.exclude_scaffold:
        # Split on "+" for refiner-combined versions per the M1 solar reviewer fix.
        components = [c.strip().removeprefix("refine:") for c in model_version.split("+")]
        for comp in components:
            if comp.endswith("-scaffold"):
                return False

    # Diagnostic artifact gate (per ADR-0021 5th honesty pattern).
    if policy.exclude_diagnostic_artifacts:
        if "diagnostic" in model_version.lower():
            return False

    # NERC CIP classification gate.
    if policy.nerc_cip_only_public:
        nerc_cip = detection.get("nerc_cip_classification")
        if nerc_cip is not None and nerc_cip != "public":
            return False

    return True


def customer_view_summary(
    detections: list[dict[str, Any]],
    *,
    tenant_id: str,
) -> dict[str, Any]:
    """Produce a customer-safe summary of a filtered detection list.

    Customer-safe means: no internal model-version details exposed; no
    cross-tenant counts; no field surfaced that the customer-view policy
    didn't already let through.

    Parameters
    ----------
    detections
        List of detection dicts ALREADY filtered through
        ``filter_detections_for_customer``. (Defensive: this function
        does not re-filter; caller is responsible for upstream filtering.)
    tenant_id
        The requesting customer's tenant identifier; recorded in summary.

    Returns
    -------
    Dict with: detection_count, severity_counts, by_domain, by_class,
    tenant_id. Specifically does NOT expose: model_version, internal
    threshold values, scaffold flags, or non-public detection details.
    """
    if not tenant_id or not tenant_id.strip():
        raise ValueError("tenant_id is required for customer summary")

    severity_counts: dict[str, int] = {}
    domain_counts: dict[str, int] = {}
    class_counts: dict[str, int] = {}

    for d in detections:
        severity = d.get("severity_tier") or d.get("severity")
        if severity:
            severity_counts[severity] = severity_counts.get(severity, 0) + 1
        domain = d.get("domain") or _infer_domain_from_keys(d)
        if domain:
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
        cls = d.get("component_class") or d.get("defect_class") or d.get("class")
        if cls:
            class_counts[cls] = class_counts.get(cls, 0) + 1

    return {
        "detection_count": len(detections),
        "tenant_id": tenant_id,
        "severity_counts": severity_counts,
        "by_domain": domain_counts,
        "by_class": class_counts,
    }


def _infer_domain_from_keys(detection: dict[str, Any]) -> Optional[str]:
    """Best-effort domain inference from detection dict shape."""
    if "ppm_m" in detection or "sensor_type" in detection or "back_traced_source_candidates" in detection:
        return "methane"
    if "delta_t_phase_c" in detection or "voltage_level_kv" in detection or "bay_id" in detection:
        return "substation"
    if "peak_temp_c" in detection and "panel_id" in detection:
        return "solar"
    if "plant_count" in detection or "ndvi" in detection or "crop_class" in detection:
        return "agriculture"
    return None


__all__ = [
    "CustomerViewPolicy",
    "filter_detections_for_customer",
    "is_detection_publishable_for_customer",
    "customer_view_summary",
]
