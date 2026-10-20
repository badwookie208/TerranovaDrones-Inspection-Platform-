"""Canonical defaults + intake-form question text for the customer-
onboarding wizard (PR α of the operator-wizard customer-arc).

Q2 of the arc memo (resolved 2026-06-08 via AskUserQuestion) locks
**operator-facing UX with inline `CUSTOMER-INTAKE.md` framing as
prompt context**. The :data:`PROMPT_CONTEXT` map below carries the
intake-form question text for each TOML field; the wizard surfaces
the form's framing above each prompt so the operator transcribing
post-call can match the form's section text to the platform's
field.

The defaults below mirror :file:`customers/_template/customer.toml`
exactly. The wizard surfaces them as the bracketed prompt defaults
("press Enter to accept"); operators override per-customer.
"""
from __future__ import annotations

from typing import Final


#: Slug validation regex (matches PS1's `^[a-z0-9-]+$` check).
SLUG_PATTERN: Final[str] = r"^[a-z0-9-]+$"


# Enum-valued fields. Mirror the controlled-vocabulary values in
# customers/_template/customer.toml so the wizard's prompts surface
# the same options operators read in the paper form.

INSPECTION_CADENCES: Final[tuple[str, ...]] = (
    "annual", "semi-annual", "quarterly", "ad-hoc",
)
MODULE_TECHNOLOGIES: Final[tuple[str, ...]] = (
    "monocrystalline", "polycrystalline", "thinfilm", "mixed",
)
MOUNTING_TYPES: Final[tuple[str, ...]] = (
    "fixed-tilt", "single-axis", "dual-axis", "mixed",
)
DC_ARCHITECTURES: Final[tuple[str, ...]] = (
    "string-inverter", "central", "micro", "string-with-mlpe",
)
DELIVERY_METHODS: Final[tuple[str, ...]] = (
    "secure-link", "customer-s3", "email", "usb",
)
AIRSPACE_COORDINATION: Final[tuple[str, ...]] = (
    "self", "customer", "customer-flightdesk",
)
NERC_CIP_CLASSIFICATIONS: Final[tuple[str, ...]] = (
    "BCSI", "CEII", "public", "unknown",
)

#: Allowed NETA inspection-class values for the customer-level
#: `[substation_defaults].neta_inspection_class` field. Added in G4
#: (#189). Mirrors NETA's two inspection-procedure families (MTS for
#: in-service, ATS for newly-installed) plus the catch-alls.
NETA_INSPECTION_CLASSES: Final[tuple[str, ...]] = (
    "MTS", "ATS", "both", "none",
)


#: Default values mirroring customers/_template/customer.toml. The
#: wizard surfaces these as the bracketed prompt defaults.
DEFAULTS: Final[dict] = {
    # [identity]
    "naics": "221114",
    "nda_on_file": False,
    # [contacts.billing]
    "po_required": False,
    "payment_terms": "Net 30",
    # [portfolio]
    "total_sites": 0,
    "total_capacity_mw": 0,
    "recurring_inspections": False,
    "inspection_cadence": "annual",
    "storm_response_oncall": False,
    # [technical_defaults]
    "module_technology": "monocrystalline",
    # NO module_w_dc: the nameplate is REQUIRED and asked without a default.
    # Every MW figure and every $ figure multiplies by it; a default of 550
    # sat silently behind Permian's 405 W modules (owner's call 2026-10-20).
    "mounting": "fixed-tilt",
    "dc_architecture": "string-inverter",
    "module_level_monitoring": False,
    "string_addressing_convention": "INV-{inv:02d}/STR-{str:02d}/MOD-{mod:02d}",
    # [economics_defaults]
    "tariff_usd_per_kwh": 0.052,
    "specific_yield_kwh_per_kw": 1800,
    "performance_ratio": 0.83,
    "currency": "USD",
    # [branding]
    "co_brand_on_cover": True,
    # [report_preferences]
    "report_formats": "pdf, kml, geojson, xlsx",
    "include_executive_summary": True,
    "include_compliance_section": True,
    "include_methodology_section": True,
    "include_per_inverter_heatmap": True,
    "anonymize_for_marketing": False,
    "naming_convention": "{site_slug}_{flight_date}_{deliverable_type}",
    # [severity_thresholds]
    "override_iec_defaults": False,
    # [delivery]
    "delivery_method": "secure-link",
    "secure_link_ttl_days": 30,
    "delivery_sla_hours": 48,
    "weekend_delivery_ok": False,
    # [operations]
    "notification_lead_time_h": 24,
    "airspace_coordination": "self",
    "loto_required": False,
    "insurance_certificate_required": True,
    # [compliance]
    "require_iec_62446_3": True,
    "require_iea_pvps_t13_10": True,
    "jurisdiction": "USA",
    "retention_period_years": 7,
    # [substation_defaults] (optional)
    "nerc_cip_default": "",
}


#: Inline intake-form question text per field. The wizard surfaces
#: these as context above each prompt so the operator transcribing
#: post-call can match the form's framing to the platform field.
#: Matches the question text from customers/_template/CUSTOMER-INTAKE.md
#: section by section.
PROMPT_CONTEXT: Final[dict[str, str]] = {
    # Section 1 — Customer identity
    "legal_name": "Form §1: Legal company name",
    "trade_name": "Form §1: Trade name (if different from legal name)",
    "naics": "Form §1: NAICS code (221114 = Solar Electric Power Generation)",
    "master_agreement": "Form §1: MSA reference number or 'none on file'",
    "nda_on_file": "Form §1: NDA on file?",
    # Section 2.primary — Primary contact
    "primary_name": "Form §2 Primary: Name (decision-maker / champion)",
    "primary_title": "Form §2 Primary: Title",
    "primary_email": "Form §2 Primary: Email",
    "primary_phone": "Form §2 Primary: Phone",
    # Section 2.technical — Technical contact
    "technical_name": "Form §2 Technical: Name (acts on findings)",
    "technical_title": "Form §2 Technical: Title",
    "technical_email": "Form §2 Technical: Email",
    "technical_phone": "Form §2 Technical: Phone",
    # Section 2.billing — Billing contact
    "billing_name": "Form §2 Billing: Name",
    "billing_email": "Form §2 Billing: Email",
    "billing_phone": "Form §2 Billing: Phone",
    "billing_address": "Form §2 Billing: Billing address",
    "ap_email": "Form §2 Billing: AP email (blank if same as billing)",
    "po_required": "Form §2 Billing: PO required before work begins?",
    "payment_terms": "Form §2 Billing: Payment terms",
    # Section 3 — Portfolio
    "total_sites": "Form §3: Total sites in customer's inspectable portfolio",
    "total_capacity_mw": "Form §3: Total nameplate capacity (MW DC)",
    "recurring_inspections": "Form §3: Recurring inspections (annual / semi-annual / quarterly)?",
    "inspection_cadence": "Form §3: Expected inspection cadence",
    "storm_response_oncall": "Form §3: On-call for storm-response inspections?",
    # Section 4 — Technical context
    "module_technology": "Form §4: Module technology",
    "module_w_dc": "Form §4: Typical module nameplate (W DC)",
    "mounting": "Form §4: Mounting type",
    "dc_architecture": "Form §4: DC architecture",
    "module_level_monitoring": "Form §4: Module-level monitoring (MLPE) present?",
    "mlpe_vendor": "Form §4: MLPE vendor (Tigo / SolarEdge / Enphase / etc.)",
    "scada_platform": "Form §4: SCADA / monitoring platform (Locus / Powerfactors / etc.)",
    "string_addressing_convention": "Form §4: Customer's string addressing convention",
    # Section 5 — Site-level economics
    "tariff_usd_per_kwh": "Form §5: Default tariff / PPA rate ($/kWh)",
    "specific_yield_kwh_per_kw": "Form §5: Typical specific yield (kWh/kW/yr)",
    "performance_ratio": "Form §5: Typical performance ratio",
    "currency": "Form §5: Currency",
    # Section 6 — Branding & report preferences
    "logo_path": "Form §6: Logo path (relative to customer folder; drop logo.png in same dir)",
    "co_brand_on_cover": "Form §6: Show customer logo on report cover?",
    "report_color_accent": "Form §6: Optional hex color tint for report accents (blank = Terranova default)",
    "custom_footer_text": "Form §6: Optional disclaimer / footer line",
    "report_formats": "Form §6: Deliverable formats (comma-separated; default pdf, kml, geojson, xlsx)",
    "include_executive_summary": "Form §6: Include executive summary?",
    "include_compliance_section": "Form §6: Include IEC TS 62446-3 compliance section?",
    "include_methodology_section": "Form §6: Include methodology section?",
    "include_per_inverter_heatmap": "Form §6: Include per-inverter heatmap?",
    "anonymize_for_marketing": "Form §6: Anonymize for our internal marketing decks?",
    "custom_sections": "Form §6: Extra section names the customer wants (comma-separated; blank = none)",
    "naming_convention": "Form §6: Deliverable file naming convention",
    "override_iec_defaults": "Form §6: Override IEC severity defaults?",
    # Section 7 — Delivery
    "delivery_method": "Form §7: Delivery method",
    "secure_link_ttl_days": "Form §7: Secure-link TTL (days)",
    "customer_s3_bucket": "Form §7: Customer S3 bucket name (blank if not S3)",
    "customer_s3_path": "Form §7: Customer S3 path prefix",
    "delivery_sla_hours": "Form §7: Delivery SLA (hours)",
    "weekend_delivery_ok": "Form §7: Weekend delivery OK?",
    # Section 8 — Operations
    "site_access_notes": "Form §8: Site access notes (badge / gate / escort)",
    "preflight_notification_to": "Form §8: Pre-flight notification contact",
    "notification_lead_time_h": "Form §8: Notification lead time (hours)",
    "airspace_coordination": "Form §8: Airspace coordination",
    "loto_required": "Form §8: LOTO procedures required?",
    "insurance_certificate_required": "Form §8: Insurance certificate required?",
    "additional_insured": "Form §8: Entity name to list as additional insured on COI",
    # Section 9 — Compliance & data
    "require_iec_62446_3": "Form §9: Require IEC TS 62446-3 alignment?",
    "require_iea_pvps_t13_10": "Form §9: Require IEA PVPS T13-10 alignment?",
    "additional_standards": "Form §9: Additional standards (comma-separated; e.g. UL 1703, NEC 690)",
    "jurisdiction": "Form §9: Jurisdiction (USA / EU / etc.)",
    "data_residency_required": "Form §9: Data residency restriction (blank = none)",
    "retention_period_years": "Form §9: Retention period (years)",
    # Section 10 — Context & relationship notes
    "onboarding_summary": "Form §10: Onboarding summary (key takeaways from the call)",
    "known_pain_points": "Form §10: Customer's pain points with prior inspection vendor",
    "buying_decision_driver": "Form §10: Why did they pick us? (speed / price / data ownership / service)",
    # Optional [substation_defaults] block (G4, #189: paper form §4b)
    "nerc_cip_default": (
        "Form §4b (substation only): NERC CIP default for the customer's fleet "
        "(BCSI / CEII / public / unknown; blank to skip the [substation_defaults] block)"
    ),
    "bay_id_convention": (
        "Form §4b (substation only): Bay-ID naming convention "
        "(e.g. 'Bay {bay:02d} / {voltage}kV / Breaker {bkr}')"
    ),
    "voltage_levels_kv": (
        "Form §4b (substation only): Voltage levels typically inspected "
        "(comma-separated ints; e.g. '69, 138, 230, 345')"
    ),
    "neta_inspection_class": (
        "Form §4b (substation only): NETA inspection-class preference "
        "(MTS / ATS / both / none; blank to skip)"
    ),
}


#: Intake-form section grouping for the transcript-record write
#: path (Q2 of PR α: one section per intake-form section, Q/A
#: table). The wizard projects answers through this map to produce
#: the transcript markdown.
#:
#: Format: ``{form_section_title: (field_keys_in_order)}``. Paper-
#: only fields (intake meta, sign-off, HQ address, site list) are
#: NOT in this map — the transcript surfaces them as
#: "Skipped — paper-only" rows.
TRANSCRIPT_SECTIONS: Final[list[tuple[str, tuple[str, ...]]]] = [
    ("1. Customer identity", (
        "legal_name", "trade_name", "naics", "master_agreement",
        "nda_on_file",
    )),
    ("2. Contacts (primary / technical / billing)", (
        "primary_name", "primary_title", "primary_email", "primary_phone",
        "technical_name", "technical_title", "technical_email", "technical_phone",
        "billing_name", "billing_email", "billing_phone", "billing_address",
        "ap_email", "po_required", "payment_terms",
    )),
    ("3. Portfolio", (
        "total_sites", "total_capacity_mw", "recurring_inspections",
        "inspection_cadence", "storm_response_oncall",
    )),
    ("4. Technical context", (
        "module_technology", "module_w_dc", "mounting", "dc_architecture",
        "module_level_monitoring", "mlpe_vendor", "scada_platform",
        "string_addressing_convention",
    )),
    ("5. Site-level economics", (
        "tariff_usd_per_kwh", "specific_yield_kwh_per_kw",
        "performance_ratio", "currency",
    )),
    ("6. Branding & report preferences", (
        "logo_path", "co_brand_on_cover", "report_color_accent",
        "custom_footer_text", "report_formats", "include_executive_summary",
        "include_compliance_section", "include_methodology_section",
        "include_per_inverter_heatmap", "anonymize_for_marketing",
        "custom_sections", "naming_convention", "override_iec_defaults",
    )),
    ("7. Delivery", (
        "delivery_method", "secure_link_ttl_days", "customer_s3_bucket",
        "customer_s3_path", "delivery_sla_hours", "weekend_delivery_ok",
    )),
    ("8. Operations", (
        "site_access_notes", "preflight_notification_to",
        "notification_lead_time_h", "airspace_coordination",
        "loto_required", "insurance_certificate_required",
        "additional_insured",
    )),
    ("9. Compliance & data", (
        "require_iec_62446_3", "require_iea_pvps_t13_10",
        "additional_standards", "jurisdiction", "data_residency_required",
        "retention_period_years", "nerc_cip_default",
        "bay_id_convention", "voltage_levels_kv", "neta_inspection_class",
    )),
    ("10. Context & relationship notes", (
        "onboarding_summary", "known_pain_points", "buying_decision_driver",
    )),
]


#: Paper-only fields the transcript records as 'Skipped — paper-only'.
#: Lets reviewers see at a glance what wasn't captured in the
#: structured TOML.
PAPER_ONLY_FIELDS: Final[dict[str, str]] = {
    "1. Customer identity": "Website + HQ address",
    "0. Intake meta": "Date / lead / participants / stage",
    "3. Portfolio": "Site-list table (high-level)",
    "11. Sign-off": "Signatures (separate countersign)",
}
