from __future__ import annotations

"""Customer-creation / customer-update write path.

The Customers screen's New + Edit buttons read into a typed payload
(:class:`CustomerPayload`) and call :func:`save_customer` to write it
to disk as ``customers/<slug>/customer.toml``. The edit path reads
the existing file first so any TOML keys outside the form's scope —
``[technical_defaults]``, ``[economics_defaults]``, ``[branding]``,
``[report_preferences]``, ``[severity_thresholds]``, ``[operations]``,
``[compliance]``, ``[notes]`` — are preserved verbatim. The form only
mutates the sections it surfaces.

No Qt dependency. Slug validation rules mirror the documented
constraint in ``customers/_template/customer.toml`` (``slug must be
URL/path-safe and match folder name``).
"""

import copy
import logging
import os
import re
import subprocess
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import tomli_w

from tnv.audit_log import emit_customer_event
from terranova_operator.services.customers import load_sites, sites_for_customer

logger = logging.getLogger(__name__)


CUSTOMERS_DIRNAME = "customers"
TEMPLATE_CUSTOMER_SLUG = "_template"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")


#: Controlled vocabularies — duplicated from
#: :mod:`tnv.wizard.customer_defaults` so the GUI doesn't import
#: into the wizard package (no Qt dependency at the wizard layer).
#: A drift-guard in
#: ``tests/operator/test_customer_form.py::test_customer_form_field_parity``
#: pins these to the wizard's tuples.
CADENCE_CHOICES: tuple[str, ...] = (
    "annual", "semi-annual", "quarterly", "ad-hoc",
)
DELIVERY_METHOD_CHOICES: tuple[str, ...] = (
    "secure-link", "customer-s3", "email", "usb",
)
MODULE_TECHNOLOGY_CHOICES: tuple[str, ...] = (
    "monocrystalline", "polycrystalline", "thinfilm", "mixed",
)
MOUNTING_CHOICES: tuple[str, ...] = (
    "fixed-tilt", "single-axis", "dual-axis", "mixed",
)
DC_ARCHITECTURE_CHOICES: tuple[str, ...] = (
    "string-inverter", "central", "micro", "string-with-mlpe",
)
AIRSPACE_COORDINATION_CHOICES: tuple[str, ...] = (
    "self", "customer", "customer-flightdesk",
)
NERC_CIP_CHOICES: tuple[str, ...] = (
    "", "BCSI", "CEII", "public", "unknown",
)
#: NETA inspection-class choices for the substation tab (G4, #189).
#: First entry is the blank skip-this-field option, mirroring the
#: NERC_CIP_CHOICES convention.
NETA_INSPECTION_CLASS_CHOICES: tuple[str, ...] = (
    "", "MTS", "ATS", "both", "none",
)


@dataclass
class CustomerPayload:
    """Form-level shape mirroring the full 10-section customer.toml
    schema + the optional ``[substation_defaults]`` block.

    Section 1 (identity), 2 (contacts), 3 (portfolio), 7 (delivery)
    shipped with the original form. PR β (2026-06-14) added sections
    4 (technical_defaults), 5 (economics_defaults), 6 (branding +
    report_preferences), 8 (operations), 9 (compliance), 10 (notes),
    and the optional ``[substation_defaults]`` block. Field names
    match :data:`tnv.wizard.customer_defaults.PROMPT_CONTEXT` 1:1
    so the parity drift-guard catches a wizard schema change the
    GUI hasn't tracked yet.
    """

    # Section 1 — Identity
    slug: str
    legal_name: str
    trade_name: str = ""
    naics: str = "221114"
    master_agreement: str = ""
    nda_on_file: bool = False
    date_onboarded: str = ""

    # Section 2 — Contacts
    primary_name: str = ""
    primary_title: str = ""
    primary_email: str = ""
    primary_phone: str = ""

    technical_name: str = ""
    technical_title: str = ""
    technical_email: str = ""
    technical_phone: str = ""

    billing_name: str = ""
    billing_email: str = ""
    billing_phone: str = ""
    billing_address: str = ""
    ap_email: str = ""
    po_required: bool = False
    payment_terms: str = "Net 30"

    # Section 3 — Portfolio
    total_sites: int = 0
    total_capacity_mw: float = 0.0
    recurring_inspections: bool = False
    inspection_cadence: str = "annual"
    storm_response_oncall: bool = False

    # Section 4 — Technical defaults
    module_technology: str = "monocrystalline"
    module_w_dc: float = 550.0
    mounting: str = "fixed-tilt"
    dc_architecture: str = "string-inverter"
    module_level_monitoring: bool = False
    mlpe_vendor: str = ""
    scada_platform: str = ""
    string_addressing_convention: str = (
        "INV-{inv:02d}/STR-{str:02d}/MOD-{mod:02d}"
    )

    # Section 5 — Economics defaults
    tariff_usd_per_kwh: float = 0.052
    specific_yield_kwh_per_kw: float = 1800.0
    performance_ratio: float = 0.83
    currency: str = "USD"

    # Section 6 — Branding + report preferences
    logo_path: str = ""
    co_brand_on_cover: bool = True
    report_color_accent: str = ""
    custom_footer_text: str = ""
    report_formats: str = "pdf, kml, geojson, xlsx"
    include_executive_summary: bool = True
    include_compliance_section: bool = True
    include_methodology_section: bool = True
    include_per_inverter_heatmap: bool = True
    anonymize_for_marketing: bool = False
    custom_sections: str = ""
    naming_convention: str = "{site_slug}_{flight_date}_{deliverable_type}"
    override_iec_defaults: bool = False

    # Section 7 — Delivery
    delivery_method: str = "secure-link"
    secure_link_ttl_days: int = 30
    customer_s3_bucket: str = ""
    customer_s3_path: str = ""
    delivery_sla_hours: int = 48
    weekend_delivery_ok: bool = False

    # Section 8 — Operations
    site_access_notes: str = ""
    preflight_notification_to: str = ""
    notification_lead_time_h: int = 24
    airspace_coordination: str = "self"
    loto_required: bool = False
    insurance_certificate_required: bool = True
    additional_insured: str = ""

    # Section 9 — Compliance & data
    require_iec_62446_3: bool = True
    require_iea_pvps_t13_10: bool = True
    additional_standards: str = ""
    jurisdiction: str = "USA"
    data_residency_required: str = ""
    retention_period_years: int = 7

    # Section 10 — Notes (structured fields; free-form stays on paper)
    onboarding_summary: str = ""
    known_pain_points: str = ""
    buying_decision_driver: str = ""

    # Optional [substation_defaults] block — blank nerc_cip_default
    # skips the entire block at write time (mirrors CLI wizard's
    # "skip if blank" behavior). G4 (#189) extends with bay_id_
    # convention, voltage_levels_kv, neta_inspection_class — each
    # optional within the block.
    nerc_cip_default: str = ""
    bay_id_convention: str = ""
    voltage_levels_kv: str = ""  # CSV of ints; parsed at write time
    neta_inspection_class: str = ""


def _split_csv(raw: str) -> list[str]:
    """Split a CSV string into a stripped, non-empty list.

    Mirrors :func:`tnv.wizard.customer._split_csv` so the GUI's
    TOML projection produces the same array shape the wizard writes.
    """
    return [item.strip() for item in raw.split(",") if item.strip()]


def _join_csv(items: object) -> str:
    """Join a TOML array back into a comma-separated string.

    Tolerant of legacy strings (older customer.toml files may store
    the field as a single string) — returns the string as-is in that
    case so a hand-edited file still loads.
    """
    if isinstance(items, list):
        return ", ".join(str(item) for item in items)
    if isinstance(items, str):
        return items
    return ""


def slugify(text: str) -> str:
    """Derive a slug from a legal name. Lowercase, ASCII letters /
    digits / hyphens; collapses runs of separators, trims leading and
    trailing separators."""
    lower = text.lower()
    out = re.sub(r"[^a-z0-9]+", "-", lower).strip("-")
    return out[:64]


def is_valid_slug(slug: str) -> bool:
    return bool(_SLUG_RE.match(slug)) and slug != TEMPLATE_CUSTOMER_SLUG


def slug_exists(repo_root: Path, slug: str) -> bool:
    return (repo_root / CUSTOMERS_DIRNAME / slug / "customer.toml").is_file()


def customer_toml_path(repo_root: Path, slug: str) -> Path:
    return repo_root / CUSTOMERS_DIRNAME / slug / "customer.toml"


def _existing_data(repo_root: Path, slug: str) -> dict:
    path = customer_toml_path(repo_root, slug)
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning("customer_write: could not read %s: %s", path, exc)
        return {}


def _apply_payload(existing: dict, payload: CustomerPayload) -> dict:
    """Merge ``payload`` onto ``existing``; unknown sections survive.

    All 10 wizard sections are projected here as of PR β. The optional
    ``[substation_defaults]`` block is written only when
    ``nerc_cip_default`` is non-blank (mirrors the CLI wizard's
    skip-if-blank behavior); when the operator clears a previously-set
    NERC CIP default, the block is removed so the GUI's edit-in-place
    matches the wizard's create-time intent.
    """
    out = dict(existing)
    out.setdefault("identity", {})
    out.setdefault("contacts", {})
    out["contacts"].setdefault("primary", {})
    out["contacts"].setdefault("technical", {})
    out["contacts"].setdefault("billing", {})
    out.setdefault("portfolio", {})
    out.setdefault("technical_defaults", {})
    out.setdefault("economics_defaults", {})
    out.setdefault("branding", {})
    out.setdefault("report_preferences", {})
    out.setdefault("severity_thresholds", {})
    out.setdefault("delivery", {})
    out.setdefault("operations", {})
    out.setdefault("compliance", {})
    out.setdefault("notes", {})

    out["identity"].update(
        {
            "legal_name": payload.legal_name,
            "trade_name": payload.trade_name,
            "slug": payload.slug,
            "naics": payload.naics,
            "master_agreement": payload.master_agreement,
            "nda_on_file": payload.nda_on_file,
            "date_onboarded": payload.date_onboarded,
        }
    )
    out["contacts"]["primary"].update(
        {
            "name": payload.primary_name,
            "title": payload.primary_title,
            "email": payload.primary_email,
            "phone": payload.primary_phone,
        }
    )
    out["contacts"]["technical"].update(
        {
            "name": payload.technical_name,
            "title": payload.technical_title,
            "email": payload.technical_email,
            "phone": payload.technical_phone,
        }
    )
    out["contacts"]["billing"].update(
        {
            "name": payload.billing_name,
            "email": payload.billing_email,
            "phone": payload.billing_phone,
            "billing_address": payload.billing_address,
            "ap_email": payload.ap_email,
            "po_required": payload.po_required,
            "payment_terms": payload.payment_terms,
        }
    )
    out["portfolio"].update(
        {
            "total_sites": int(payload.total_sites),
            "total_capacity_mw": float(payload.total_capacity_mw),
            "recurring_inspections": payload.recurring_inspections,
            "inspection_cadence": payload.inspection_cadence,
            "storm_response_oncall": payload.storm_response_oncall,
        }
    )
    out["technical_defaults"].update(
        {
            "module_technology": payload.module_technology,
            "module_w_dc": float(payload.module_w_dc),
            "mounting": payload.mounting,
            "dc_architecture": payload.dc_architecture,
            "module_level_monitoring": payload.module_level_monitoring,
            "mlpe_vendor": payload.mlpe_vendor,
            "scada_platform": payload.scada_platform,
            "string_addressing_convention": payload.string_addressing_convention,
        }
    )
    out["economics_defaults"].update(
        {
            "tariff_usd_per_kwh": float(payload.tariff_usd_per_kwh),
            "specific_yield_kwh_per_kw": float(payload.specific_yield_kwh_per_kw),
            "performance_ratio": float(payload.performance_ratio),
            "currency": payload.currency,
        }
    )
    out["branding"].update(
        {
            "logo_path": payload.logo_path,
            "co_brand_on_cover": payload.co_brand_on_cover,
            "report_color_accent": payload.report_color_accent,
            "custom_footer_text": payload.custom_footer_text,
        }
    )
    out["report_preferences"].update(
        {
            "formats": _split_csv(payload.report_formats),
            "include_executive_summary": payload.include_executive_summary,
            "include_compliance_section": payload.include_compliance_section,
            "include_methodology_section": payload.include_methodology_section,
            "include_per_inverter_heatmap": payload.include_per_inverter_heatmap,
            "anonymize_for_marketing": payload.anonymize_for_marketing,
            "custom_sections": _split_csv(payload.custom_sections),
            "naming_convention": payload.naming_convention,
        }
    )
    # severity_thresholds is its own TOML block per the wizard's
    # projection (see tnv/wizard/customer.py::_project_to_toml).
    out["severity_thresholds"]["override_iec_defaults"] = (
        payload.override_iec_defaults
    )
    out["delivery"].update(
        {
            "method": payload.delivery_method,
            "secure_link_ttl_days": int(payload.secure_link_ttl_days),
            "customer_s3_bucket": payload.customer_s3_bucket,
            "customer_s3_path": payload.customer_s3_path,
            "delivery_sla_hours": int(payload.delivery_sla_hours),
            "weekend_delivery_ok": payload.weekend_delivery_ok,
        }
    )
    out["operations"].update(
        {
            "site_access_notes": payload.site_access_notes,
            "preflight_notification_to": payload.preflight_notification_to,
            "notification_lead_time_h": int(payload.notification_lead_time_h),
            "airspace_coordination": payload.airspace_coordination,
            "loto_required": payload.loto_required,
            "insurance_certificate_required": (
                payload.insurance_certificate_required
            ),
            "additional_insured": payload.additional_insured,
        }
    )
    out["compliance"].update(
        {
            "require_iec_62446_3": payload.require_iec_62446_3,
            "require_iea_pvps_t13_10": payload.require_iea_pvps_t13_10,
            "additional_standards": _split_csv(payload.additional_standards),
            "jurisdiction": payload.jurisdiction,
            "data_residency_required": payload.data_residency_required,
            "retention_period_years": int(payload.retention_period_years),
        }
    )
    out["notes"].update(
        {
            "onboarding_summary": payload.onboarding_summary,
            "known_pain_points": payload.known_pain_points,
            "buying_decision_driver": payload.buying_decision_driver,
        }
    )

    # Optional [substation_defaults] block — write iff
    # `nerc_cip_default` is non-blank (gates the whole block, matching
    # the CLI wizard). G4 (#189) extended the block with three optional
    # sub-fields; each is written only when its own value is non-blank,
    # and removed from the block when cleared so the GUI's edit-in-place
    # converges to the same TOML shape as a fresh CLI wizard run.
    nerc = payload.nerc_cip_default.strip()
    if nerc:
        out.setdefault("substation_defaults", {})
        block = out["substation_defaults"]
        block["nerc_cip_default"] = nerc

        bay = payload.bay_id_convention.strip()
        if bay:
            block["bay_id_convention"] = bay
        else:
            block.pop("bay_id_convention", None)

        voltages_raw = payload.voltage_levels_kv.strip()
        if voltages_raw:
            voltages: list[int] = []
            for raw in voltages_raw.split(","):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    voltages.append(int(raw))
                except ValueError:
                    pass
            if voltages:
                block["voltage_levels_kv"] = voltages
            else:
                block.pop("voltage_levels_kv", None)
        else:
            block.pop("voltage_levels_kv", None)

        neta = payload.neta_inspection_class.strip()
        if neta:
            block["neta_inspection_class"] = neta
        else:
            block.pop("neta_inspection_class", None)
    elif "substation_defaults" in out:
        # Cleared NERC CIP → drop the whole block (mirrors fresh-write
        # behavior). Drops any per-field substation values too.
        out.pop("substation_defaults", None)

    return out


def save_customer(repo_root: Path, payload: CustomerPayload) -> Path:
    """Write ``customers/<slug>/customer.toml``.

    For a slug that already exists, the prior file is read first so
    unknown sections (``[technical_defaults]``, ``[branding]``,
    ``[notes]``, etc.) are preserved verbatim. For a fresh slug, a
    minimal file is written from the payload.

    Emits a ``customer.created`` or ``customer.edited`` event to
    ``<customer_dir>/audit_log.jsonl`` via
    :func:`tnv.audit_log.emit_customer_event` — the emit is best-effort
    (never raises) and runs after the TOML write completes.

    Returns the path of the written file.

    Raises:
        ValueError if the slug fails :func:`is_valid_slug`.
    """
    if not is_valid_slug(payload.slug):
        raise ValueError(
            f"Invalid slug {payload.slug!r}: must be lowercase ASCII letters / "
            "digits / hyphens, 3–64 chars, not '_template'."
        )

    existing = _existing_data(repo_root, payload.slug)
    is_create = not existing
    # _apply_payload mutates the nested dicts in ``existing`` in place
    # (shallow copy), so snapshot before merging to compute the diff.
    before_snapshot = copy.deepcopy(existing)
    merged = _apply_payload(existing, payload)

    path = customer_toml_path(repo_root, payload.slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(merged, f)

    customer_dir = path.parent
    actor = _operator_actor(repo_root)
    if is_create:
        emit_customer_event(
            customer_dir,
            event_type="customer.created",
            severity="notice",
            customer_slug=payload.slug,
            actor=actor,
            details={
                "slug": payload.slug,
                "legal_name": payload.legal_name,
                "trade_name": payload.trade_name,
            },
        )
    else:
        fields_changed = _diff_customer_fields(before_snapshot, merged)
        emit_customer_event(
            customer_dir,
            event_type="customer.edited",
            severity="notice",
            customer_slug=payload.slug,
            actor=actor,
            details={
                "slug": payload.slug,
                "legal_name": payload.legal_name,
                "trade_name": payload.trade_name,
                "fields_changed": fields_changed,
            },
        )
    return path


def load_payload(repo_root: Path, slug: str) -> CustomerPayload | None:
    """Read an existing customer back into a :class:`CustomerPayload`.

    Reads all 10 wizard sections + the optional ``[substation_defaults]``
    block. Missing sections default to the wizard's documented
    defaults so an older customer.toml (written before PR β extended
    the GUI) loads cleanly.
    """
    if not slug_exists(repo_root, slug):
        return None
    data = _existing_data(repo_root, slug)
    identity = data.get("identity", {})
    contacts = data.get("contacts", {})
    primary = contacts.get("primary", {}) if isinstance(contacts, dict) else {}
    technical = contacts.get("technical", {}) if isinstance(contacts, dict) else {}
    billing = contacts.get("billing", {}) if isinstance(contacts, dict) else {}
    portfolio = data.get("portfolio", {})
    technical_defaults = data.get("technical_defaults", {})
    economics_defaults = data.get("economics_defaults", {})
    branding = data.get("branding", {})
    report_preferences = data.get("report_preferences", {})
    severity_thresholds = data.get("severity_thresholds", {})
    delivery = data.get("delivery", {})
    operations = data.get("operations", {})
    compliance = data.get("compliance", {})
    notes = data.get("notes", {})
    substation_defaults = data.get("substation_defaults", {})

    def _str(d: dict, key: str, default: str = "") -> str:
        v = d.get(key, default)
        return v if isinstance(v, str) else default

    def _bool(d: dict, key: str, default: bool = False) -> bool:
        v = d.get(key, default)
        return v if isinstance(v, bool) else default

    def _int(d: dict, key: str, default: int = 0) -> int:
        v = d.get(key, default)
        return int(v) if isinstance(v, (int, float)) else default

    def _float(d: dict, key: str, default: float = 0.0) -> float:
        v = d.get(key, default)
        return float(v) if isinstance(v, (int, float)) else default

    return CustomerPayload(
        slug=_str(identity, "slug", slug),
        legal_name=_str(identity, "legal_name"),
        trade_name=_str(identity, "trade_name"),
        naics=_str(identity, "naics", "221114"),
        master_agreement=_str(identity, "master_agreement"),
        nda_on_file=_bool(identity, "nda_on_file"),
        date_onboarded=_str(identity, "date_onboarded"),
        primary_name=_str(primary, "name"),
        primary_title=_str(primary, "title"),
        primary_email=_str(primary, "email"),
        primary_phone=_str(primary, "phone"),
        technical_name=_str(technical, "name"),
        technical_title=_str(technical, "title"),
        technical_email=_str(technical, "email"),
        technical_phone=_str(technical, "phone"),
        billing_name=_str(billing, "name"),
        billing_email=_str(billing, "email"),
        billing_phone=_str(billing, "phone"),
        billing_address=_str(billing, "billing_address"),
        ap_email=_str(billing, "ap_email"),
        po_required=_bool(billing, "po_required"),
        payment_terms=_str(billing, "payment_terms", "Net 30"),
        total_sites=_int(portfolio, "total_sites"),
        total_capacity_mw=_float(portfolio, "total_capacity_mw"),
        recurring_inspections=_bool(portfolio, "recurring_inspections"),
        inspection_cadence=_str(portfolio, "inspection_cadence", "annual"),
        storm_response_oncall=_bool(portfolio, "storm_response_oncall"),
        module_technology=_str(
            technical_defaults, "module_technology", "monocrystalline",
        ),
        module_w_dc=_float(technical_defaults, "module_w_dc", 550.0),
        mounting=_str(technical_defaults, "mounting", "fixed-tilt"),
        dc_architecture=_str(
            technical_defaults, "dc_architecture", "string-inverter",
        ),
        module_level_monitoring=_bool(
            technical_defaults, "module_level_monitoring",
        ),
        mlpe_vendor=_str(technical_defaults, "mlpe_vendor"),
        scada_platform=_str(technical_defaults, "scada_platform"),
        string_addressing_convention=_str(
            technical_defaults,
            "string_addressing_convention",
            "INV-{inv:02d}/STR-{str:02d}/MOD-{mod:02d}",
        ),
        tariff_usd_per_kwh=_float(
            economics_defaults, "tariff_usd_per_kwh", 0.052,
        ),
        specific_yield_kwh_per_kw=_float(
            economics_defaults, "specific_yield_kwh_per_kw", 1800.0,
        ),
        performance_ratio=_float(
            economics_defaults, "performance_ratio", 0.83,
        ),
        currency=_str(economics_defaults, "currency", "USD"),
        logo_path=_str(branding, "logo_path"),
        co_brand_on_cover=_bool(branding, "co_brand_on_cover", True),
        report_color_accent=_str(branding, "report_color_accent"),
        custom_footer_text=_str(branding, "custom_footer_text"),
        report_formats=(
            _join_csv(report_preferences.get("formats"))
            or "pdf, kml, geojson, xlsx"
        ),
        include_executive_summary=_bool(
            report_preferences, "include_executive_summary", True,
        ),
        include_compliance_section=_bool(
            report_preferences, "include_compliance_section", True,
        ),
        include_methodology_section=_bool(
            report_preferences, "include_methodology_section", True,
        ),
        include_per_inverter_heatmap=_bool(
            report_preferences, "include_per_inverter_heatmap", True,
        ),
        anonymize_for_marketing=_bool(
            report_preferences, "anonymize_for_marketing",
        ),
        custom_sections=_join_csv(report_preferences.get("custom_sections")),
        naming_convention=_str(
            report_preferences,
            "naming_convention",
            "{site_slug}_{flight_date}_{deliverable_type}",
        ),
        override_iec_defaults=_bool(
            severity_thresholds, "override_iec_defaults",
        ),
        delivery_method=_str(delivery, "method", "secure-link"),
        secure_link_ttl_days=_int(delivery, "secure_link_ttl_days", 30),
        customer_s3_bucket=_str(delivery, "customer_s3_bucket"),
        customer_s3_path=_str(delivery, "customer_s3_path"),
        delivery_sla_hours=_int(delivery, "delivery_sla_hours", 48),
        weekend_delivery_ok=_bool(delivery, "weekend_delivery_ok"),
        site_access_notes=_str(operations, "site_access_notes"),
        preflight_notification_to=_str(
            operations, "preflight_notification_to",
        ),
        notification_lead_time_h=_int(
            operations, "notification_lead_time_h", 24,
        ),
        airspace_coordination=_str(
            operations, "airspace_coordination", "self",
        ),
        loto_required=_bool(operations, "loto_required"),
        insurance_certificate_required=_bool(
            operations, "insurance_certificate_required", True,
        ),
        additional_insured=_str(operations, "additional_insured"),
        require_iec_62446_3=_bool(compliance, "require_iec_62446_3", True),
        require_iea_pvps_t13_10=_bool(
            compliance, "require_iea_pvps_t13_10", True,
        ),
        additional_standards=_join_csv(
            compliance.get("additional_standards")
        ),
        jurisdiction=_str(compliance, "jurisdiction", "USA"),
        data_residency_required=_str(compliance, "data_residency_required"),
        retention_period_years=_int(
            compliance, "retention_period_years", 7,
        ),
        onboarding_summary=_str(notes, "onboarding_summary"),
        known_pain_points=_str(notes, "known_pain_points"),
        buying_decision_driver=_str(notes, "buying_decision_driver"),
        nerc_cip_default=_str(substation_defaults, "nerc_cip_default"),
        bay_id_convention=_str(substation_defaults, "bay_id_convention"),
        # voltage_levels_kv: TOML list[int] → CSV string for the form
        voltage_levels_kv=_voltages_to_csv(
            substation_defaults.get("voltage_levels_kv")
        ),
        neta_inspection_class=_str(
            substation_defaults, "neta_inspection_class"
        ),
    )


def _voltages_to_csv(raw) -> str:
    """Project a TOML list[int] of voltages back to a CSV string the
    GUI form's single-line edit can roundtrip."""
    if not isinstance(raw, list):
        return ""
    return ", ".join(str(v) for v in raw if isinstance(v, int))


# ---------------------------------------------------------------------------
# Actor + diff helpers for the audit-log emits
# ---------------------------------------------------------------------------


def _operator_actor(repo_root: Path) -> str:
    """Return ``operator:<git-user.email-or-USERNAME>``.

    Mirrors :func:`tnv.post_commit_hook._git_actor` so customer events
    name the same actor a git commit would, when available. Falls back
    to ``$env:USERNAME`` (or the POSIX ``USER``) and finally ``unknown``.
    """
    try:
        result = subprocess.run(
            ["git", "config", "user.email"],
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"operator:{result.stdout.strip()}"
    except (OSError, subprocess.SubprocessError):
        pass
    username = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    return f"operator:{username}"


_CUSTOMER_AUDIT_PATHS: tuple[tuple[str, ...], ...] = (
    ("identity", "legal_name"),
    ("identity", "trade_name"),
    ("identity", "naics"),
    ("identity", "master_agreement"),
    ("identity", "nda_on_file"),
    ("identity", "date_onboarded"),
    ("contacts", "primary", "name"),
    ("contacts", "primary", "title"),
    ("contacts", "primary", "email"),
    ("contacts", "primary", "phone"),
    ("contacts", "technical", "name"),
    ("contacts", "technical", "title"),
    ("contacts", "technical", "email"),
    ("contacts", "technical", "phone"),
    ("contacts", "billing", "name"),
    ("contacts", "billing", "email"),
    ("contacts", "billing", "phone"),
    ("contacts", "billing", "billing_address"),
    ("contacts", "billing", "ap_email"),
    ("contacts", "billing", "po_required"),
    ("contacts", "billing", "payment_terms"),
    ("portfolio", "total_sites"),
    ("portfolio", "total_capacity_mw"),
    ("portfolio", "recurring_inspections"),
    ("portfolio", "inspection_cadence"),
    ("portfolio", "storm_response_oncall"),
    ("technical_defaults", "module_technology"),
    ("technical_defaults", "module_w_dc"),
    ("technical_defaults", "mounting"),
    ("technical_defaults", "dc_architecture"),
    ("technical_defaults", "module_level_monitoring"),
    ("technical_defaults", "mlpe_vendor"),
    ("technical_defaults", "scada_platform"),
    ("technical_defaults", "string_addressing_convention"),
    ("economics_defaults", "tariff_usd_per_kwh"),
    ("economics_defaults", "specific_yield_kwh_per_kw"),
    ("economics_defaults", "performance_ratio"),
    ("economics_defaults", "currency"),
    ("branding", "logo_path"),
    ("branding", "co_brand_on_cover"),
    ("branding", "report_color_accent"),
    ("branding", "custom_footer_text"),
    ("report_preferences", "formats"),
    ("report_preferences", "include_executive_summary"),
    ("report_preferences", "include_compliance_section"),
    ("report_preferences", "include_methodology_section"),
    ("report_preferences", "include_per_inverter_heatmap"),
    ("report_preferences", "anonymize_for_marketing"),
    ("report_preferences", "custom_sections"),
    ("report_preferences", "naming_convention"),
    ("severity_thresholds", "override_iec_defaults"),
    ("delivery", "method"),
    ("delivery", "secure_link_ttl_days"),
    ("delivery", "customer_s3_bucket"),
    ("delivery", "customer_s3_path"),
    ("delivery", "delivery_sla_hours"),
    ("delivery", "weekend_delivery_ok"),
    ("operations", "site_access_notes"),
    ("operations", "preflight_notification_to"),
    ("operations", "notification_lead_time_h"),
    ("operations", "airspace_coordination"),
    ("operations", "loto_required"),
    ("operations", "insurance_certificate_required"),
    ("operations", "additional_insured"),
    ("compliance", "require_iec_62446_3"),
    ("compliance", "require_iea_pvps_t13_10"),
    ("compliance", "additional_standards"),
    ("compliance", "jurisdiction"),
    ("compliance", "data_residency_required"),
    ("compliance", "retention_period_years"),
    ("notes", "onboarding_summary"),
    ("notes", "known_pain_points"),
    ("notes", "buying_decision_driver"),
    ("substation_defaults", "nerc_cip_default"),
)


def _get_nested(data: dict, path: tuple[str, ...]):
    cursor = data
    for key in path:
        if not isinstance(cursor, dict):
            return None
        cursor = cursor.get(key)
    return cursor


def _diff_customer_fields(before: dict, after: dict) -> list[str]:
    """Return dotted field paths whose value changed between ``before``
    and ``after``. Walks every form-managed path (all 10 wizard
    sections + optional substation_defaults as of PR β)."""
    changed: list[str] = []
    for path in _CUSTOMER_AUDIT_PATHS:
        if _get_nested(before, path) != _get_nested(after, path):
            changed.append(".".join(path))
    return changed


# ---------------------------------------------------------------------------
# Delete / archive
# ---------------------------------------------------------------------------


def can_delete_customer(repo_root: Path, slug: str) -> tuple[bool, str]:
    """Return ``(allowed, reason)``.

    Soft-cascade gate: the operator can archive a customer iff no site
    folders have ``[customer].slug == <slug>``. The block message
    enumerates the blocking sites so the operator sees what's tied
    to the customer without having to dig.
    """
    if not slug_exists(repo_root, slug):
        return False, f"No customer with slug {slug!r} on disk."
    bound = sites_for_customer(load_sites(repo_root), slug)
    if bound:
        names = ", ".join(s.short_id for s in bound[:5])
        more = "" if len(bound) <= 5 else f" (+{len(bound) - 5} more)"
        return (
            False,
            (
                f"{len(bound)} site folder(s) still point at this customer: "
                f"{names}{more}. Archive those sites first."
            ),
        )
    return True, ""


def archive_customer(repo_root: Path, slug: str) -> Path:
    """Rename ``customers/<slug>/`` to
    ``customers/.archived-<slug>-<YYYYMMDD-HHMMSS>/``.

    Hidden-prefix (``.``) means :func:`load_customers` skips it, so
    archived customers don't surface in the GUI. Operators recover by
    renaming the directory back from a file manager.

    Raises:
        FileNotFoundError if the customer directory doesn't exist.
        RuntimeError if :func:`can_delete_customer` returns False —
        callers must check first; this function is the write half of
        the gated action.
    """
    source = repo_root / CUSTOMERS_DIRNAME / slug
    if not source.is_dir():
        raise FileNotFoundError(f"Customer directory not found: {source}")

    allowed, reason = can_delete_customer(repo_root, slug)
    if not allowed:
        raise RuntimeError(reason)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = repo_root / CUSTOMERS_DIRNAME / f".archived-{slug}-{stamp}"
    # Collision is exceptionally unlikely (same-second double archive),
    # but be deterministic just in case.
    suffix = 0
    while target.exists():
        suffix += 1
        target = repo_root / CUSTOMERS_DIRNAME / f".archived-{slug}-{stamp}-{suffix}"

    # Snapshot the legal/trade name for the event before the dir moves.
    existing = _existing_data(repo_root, slug)
    identity = existing.get("identity", {}) if isinstance(existing.get("identity"), dict) else {}
    legal_name = identity.get("legal_name", "") if isinstance(identity.get("legal_name"), str) else ""
    trade_name = identity.get("trade_name", "") if isinstance(identity.get("trade_name"), str) else ""

    source.rename(target)
    logger.info("customer_write: archived %s -> %s", slug, target)

    # Emit AFTER the rename so the audit log lands inside the archived
    # directory (which is the permanent home of the record). Best-effort.
    emit_customer_event(
        target,
        event_type="customer.archived",
        severity="notice",
        customer_slug=slug,
        actor=_operator_actor(repo_root),
        details={
            "slug": slug,
            "legal_name": legal_name,
            "trade_name": trade_name,
            "archived_to": target.name,
        },
    )
    return target
