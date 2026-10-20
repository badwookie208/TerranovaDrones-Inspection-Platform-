"""Customer-onboarding wizard (PR α of the operator-wizard
customer-arc).

Third + final wizard family member: sibling of
:mod:`tnv.wizard.site` and :mod:`tnv.wizard.substation`. Scaffolds
``customers/<slug>/`` + writes the canonical ``customer.toml`` AND
an auto-generated transcript record at
``customers/<slug>/onboarding-transcript-<date>.md``.

Q3 of the arc memo (resolved 2026-06-08 via AskUserQuestion) locks
**both** companion paper form + wizard-generated transcript:
:file:`customers/_template/CUSTOMER-INTAKE.md` stays canonical
(section 10 free-form context + sign-off signatures + the
site-list table don't fit customer.toml's schema); the wizard's
transcript captures the structured answers in a one-section-
per-intake-form-section Q/A table shape so reviewers can pair
paper + transcript side-by-side.

Three PR-α-specific decisions resolved 2026-06-08 before code:

* **Slug override syntax** = two-step prompt at confirm
  (`Accept derived slug? [Y/n/c]` + override prompt on `n`).
* **Transcript markdown format** = one section per intake-form
  section, Q/A table.
* **Force-overwrite behavior** = refuse; operator must manually
  archive an existing customer dir first.
"""
from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from tnv._stewardship import STEWARDSHIP_CALLOUT_TEXT, is_stewardship_naics
from tnv.errors import OperatorFacingError
from tnv.wizard._common import (
    REQUIRED_ANSWER_ATTEMPTS,
    ask_choice,
    ask_float,
    ask_string,
    slugify,
)
from tnv.wizard.customer_defaults import (
    AIRSPACE_COORDINATION,
    DC_ARCHITECTURES,
    DEFAULTS,
    DELIVERY_METHODS,
    INSPECTION_CADENCES,
    MODULE_TECHNOLOGIES,
    MOUNTING_TYPES,
    NERC_CIP_CLASSIFICATIONS,
    NETA_INSPECTION_CLASSES,
    PAPER_ONLY_FIELDS,
    PROMPT_CONTEXT,
    SLUG_PATTERN,
    TRANSCRIPT_SECTIONS,
)

logger = logging.getLogger(__name__)


_SLUG_RE = re.compile(SLUG_PATTERN)


@dataclass(frozen=True)
class CustomerAnswers:
    """Captured operator responses, before TOML projection.

    Field names match the keys in
    :data:`tnv.wizard.customer_defaults.PROMPT_CONTEXT` 1:1 so the
    prompt-context map drives the question loop directly.
    """

    # Identity
    legal_name: str = ""
    trade_name: str = ""
    slug: str = ""
    naics: str = "221114"
    master_agreement: str = ""
    nda_on_file: bool = False
    date_onboarded: str = ""
    # Contacts.primary
    primary_name: str = ""
    primary_title: str = ""
    primary_email: str = ""
    primary_phone: str = ""
    # Contacts.technical
    technical_name: str = ""
    technical_title: str = ""
    technical_email: str = ""
    technical_phone: str = ""
    # Contacts.billing
    billing_name: str = ""
    billing_email: str = ""
    billing_phone: str = ""
    billing_address: str = ""
    ap_email: str = ""
    po_required: bool = False
    payment_terms: str = "Net 30"
    # Portfolio
    total_sites: int = 0
    total_capacity_mw: float = 0.0
    recurring_inspections: bool = False
    inspection_cadence: str = "annual"
    storm_response_oncall: bool = False
    # Technical defaults
    module_technology: str = "monocrystalline"
    module_w_dc: float | None = None     # REQUIRED; asked without a default
    mounting: str = "fixed-tilt"
    dc_architecture: str = "string-inverter"
    module_level_monitoring: bool = False
    mlpe_vendor: str = ""
    scada_platform: str = ""
    string_addressing_convention: str = (
        "INV-{inv:02d}/STR-{str:02d}/MOD-{mod:02d}"
    )
    # Economics defaults
    tariff_usd_per_kwh: float = 0.052
    specific_yield_kwh_per_kw: float = 1800.0
    performance_ratio: float = 0.83
    currency: str = "USD"
    # Branding
    logo_path: str = ""
    co_brand_on_cover: bool = True
    report_color_accent: str = ""
    custom_footer_text: str = ""
    # Report preferences
    report_formats: str = "pdf, kml, geojson, xlsx"
    include_executive_summary: bool = True
    include_compliance_section: bool = True
    include_methodology_section: bool = True
    include_per_inverter_heatmap: bool = True
    anonymize_for_marketing: bool = False
    custom_sections: str = ""
    naming_convention: str = (
        "{site_slug}_{flight_date}_{deliverable_type}"
    )
    override_iec_defaults: bool = False
    # Delivery
    delivery_method: str = "secure-link"
    secure_link_ttl_days: int = 30
    customer_s3_bucket: str = ""
    customer_s3_path: str = ""
    delivery_sla_hours: int = 48
    weekend_delivery_ok: bool = False
    # Operations
    site_access_notes: str = ""
    preflight_notification_to: str = ""
    notification_lead_time_h: int = 24
    airspace_coordination: str = "self"
    loto_required: bool = False
    insurance_certificate_required: bool = True
    additional_insured: str = ""
    # Compliance
    require_iec_62446_3: bool = True
    require_iea_pvps_t13_10: bool = True
    additional_standards: str = ""
    jurisdiction: str = "USA"
    data_residency_required: str = ""
    retention_period_years: int = 7
    # Notes (section 10 — structured fields only; free-form stays on paper)
    onboarding_summary: str = ""
    known_pain_points: str = ""
    buying_decision_driver: str = ""
    # Optional [substation_defaults] — all skipped together when
    # nerc_cip_default is blank. Extended in G4 (#189): bay_id_convention,
    # voltage_levels_kv, neta_inspection_class added to support the
    # substation customer-frontend (#188) + sales-conversation quality
    # on substation customer intake.
    nerc_cip_default: str = ""
    bay_id_convention: str = ""
    voltage_levels_kv: str = ""  # CSV of ints; parsed to list at write time
    neta_inspection_class: str = ""  # one of MTS / ATS / both / none / ""


@dataclass(frozen=True)
class CustomerWizardResult:
    """Outcome of one customer-wizard run."""

    customer_dir: Path
    customer_toml_path: Path
    transcript_path: Path
    written: bool
    slug: str
    subdirs_created: tuple[str, ...] = ()
    answers: CustomerAnswers = field(default_factory=CustomerAnswers)
    aborted_reason: str = ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_wizard(
    *,
    repo_root: Path,
    customer_name: str,
    slug_override: str = "",
    force: bool = False,
    prompt: Callable[[str], str] | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> CustomerWizardResult:
    """Run the customer-onboarding wizard.

    Parameters
    ----------
    repo_root
        Repo root (containing ``customers/`` + ``customers/_template/``).
    customer_name
        Customer organization name; mandatory. Used as the legal_name
        default + as the source of the auto-derived slug.
    slug_override
        Optional explicit slug; bypasses the auto-derive + the
        two-step confirm. Must match ``^[a-z0-9-]+$``.
    force
        Q3 resolution: the wizard rejects ``force=True`` per
        "refuse to delete; require manual archive". The parameter
        is accepted for CLI parity but the wizard surfaces an error
        when it's set against an existing customer dir.
    prompt
        Injection seam for tests. ``None`` uses :func:`input`.
    audit_emit
        Injection seam for the audit emit. ``None`` runs silently;
        production callers pass :func:`tnv.audit_log.emit`.
    """
    if prompt is None:
        prompt = input
    repo_root = Path(repo_root)
    customers_dir = repo_root / "customers"
    template_dir = customers_dir / "_template"

    if not template_dir.is_dir():
        raise FileNotFoundError(
            f"customer template not found at {template_dir}. The "
            "wizard scaffolds new customer dirs by copying the "
            "template; ensure customers/_template/ is present in "
            "the repo."
        )

    derived_slug = slugify(customer_name)
    if not derived_slug:
        raise ValueError(
            "could not derive a valid slug from customer_name="
            f"{customer_name!r}; provide --slug-override explicitly."
        )

    # Q1 of PR α: two-step prompt. slug_override bypasses the
    # confirm + accepts the operator's typed value directly.
    if slug_override:
        slug = slug_override.strip().lower()
        if not _SLUG_RE.match(slug):
            raise ValueError(
                f"--slug-override {slug!r} must match {SLUG_PATTERN}."
            )
    else:
        slug = _confirm_or_override_slug(prompt, derived_slug)
        if slug == "":  # operator cancelled
            return CustomerWizardResult(
                customer_dir=customers_dir / derived_slug,
                customer_toml_path=customers_dir / derived_slug / "customer.toml",
                transcript_path=customers_dir / derived_slug
                / _transcript_filename(),
                written=False,
                slug=derived_slug,
                aborted_reason="slug_confirm_cancelled",
            )

    customer_dir = customers_dir / slug
    customer_toml_path = customer_dir / "customer.toml"
    transcript_path = customer_dir / _transcript_filename()

    # Q3 of PR α: refuse to overwrite existing customer dirs. The
    # --force flag is rejected with the same error so the operator
    # has to archive the existing dir manually first.
    if customer_dir.exists():
        msg = (
            f"customers/{slug}/ already exists. The wizard refuses "
            f"to overwrite an existing customer profile to protect "
            f"notes / contracts / sign-off PDFs. Archive the "
            f"existing dir manually first (e.g. "
            f"`git mv customers/{slug} customers/{slug}-archived-"
            f"{_today_str()}`)" + (
                ". The --force flag is intentionally ineffective "
                "for the same reason." if force else ""
            )
        )
        return CustomerWizardResult(
            customer_dir=customer_dir,
            customer_toml_path=customer_toml_path,
            transcript_path=transcript_path,
            written=False,
            slug=slug,
            aborted_reason=f"customer_dir_exists: {msg}",
        )

    answers = _collect_answers(
        prompt=prompt,
        customer_name=customer_name,
        slug=slug,
    )

    if not _confirm_write(prompt, answers, slug):
        return CustomerWizardResult(
            customer_dir=customer_dir,
            customer_toml_path=customer_toml_path,
            transcript_path=transcript_path,
            written=False,
            slug=slug,
            answers=answers,
            aborted_reason="confirm_declined",
        )

    doc = _project_to_toml(answers)
    transcript = _project_to_transcript(answers, slug)

    created = _create_customer_directory(
        customer_dir=customer_dir,
        template_dir=template_dir,
        doc=doc,
        transcript=transcript,
    )

    result = CustomerWizardResult(
        customer_dir=customer_dir,
        customer_toml_path=customer_toml_path,
        transcript_path=transcript_path,
        written=True,
        slug=slug,
        subdirs_created=tuple(created),
        answers=answers,
    )
    _emit_wizard_event(customer_dir, result, audit_emit)
    return result


# ---------------------------------------------------------------------------
# Slug confirm-or-override (Q1 — two-step)
# ---------------------------------------------------------------------------


def _confirm_or_override_slug(
    prompt: Callable[[str], str], derived_slug: str,
) -> str:
    """Two-step prompt per Q1 resolution.

    Returns the chosen slug (derived or override) on accept; empty
    string on cancel.
    """
    while True:
        raw = prompt(
            f"\nDerived slug: {derived_slug!r}\n"
            "Accept? [Y/n/c]: "
        ).strip().lower()
        if raw in ("", "y", "yes"):
            return derived_slug
        if raw in ("c", "cancel"):
            return ""
        if raw in ("n", "no"):
            override = prompt(
                "Type override slug (lowercase alphanumeric + dashes only): "
            ).strip().lower()
            if not _SLUG_RE.match(override):
                print(
                    f"  invalid slug {override!r}; "
                    f"must match {SLUG_PATTERN}; try again"
                )
                continue
            return override
        print("  expected Y / n / c; try again")


# ---------------------------------------------------------------------------
# Question flow
# ---------------------------------------------------------------------------


_PROMPT_INTRO = (
    "Customer-onboarding wizard — transcribes the paper\n"
    "CUSTOMER-INTAKE.md form into customers/<slug>/customer.toml +\n"
    "an auto-generated transcript record. The intake form stays the\n"
    "canonical record (section 10 free-form context + sign-off\n"
    "signatures + the site-list table don't fit customer.toml's\n"
    "schema).\n"
    "\n"
    "Press Enter to accept the [default in brackets]. Ctrl-C aborts;\n"
    "nothing is written until the final confirm prompt.\n"
)


def _collect_answers(
    *,
    prompt: Callable[[str], str],
    customer_name: str,
    slug: str,
) -> CustomerAnswers:
    print(_PROMPT_INTRO)

    today = _today_str()

    def _string(field_key: str, *, default: str = "") -> str:
        ctx = PROMPT_CONTEXT.get(field_key, field_key)
        print(f"\n  {ctx}")
        return ask_string(prompt, field_key, default=default)

    def _bool(field_key: str, *, default: bool) -> bool:
        ctx = PROMPT_CONTEXT.get(field_key, field_key)
        print(f"\n  {ctx}")
        default_str = "y" if default else "n"
        return ask_choice(
            prompt, field_key,
            choices=("y", "n"), default=default_str,
        ) == "y"

    def _enum(field_key: str, *, choices: tuple[str, ...], default: str) -> str:
        ctx = PROMPT_CONTEXT.get(field_key, field_key)
        print(f"\n  {ctx}")
        return ask_choice(prompt, field_key, choices=choices, default=default)

    def _float(field_key: str, *, default: float, min_value: float = 0.0,
               max_value: float = float("inf")) -> float:
        ctx = PROMPT_CONTEXT.get(field_key, field_key)
        print(f"\n  {ctx}")
        value = ask_float(
            prompt, field_key,
            default=default, min_value=min_value, max_value=max_value,
        )
        return value if value is not None else default

    def _float_required(field_key: str, *, min_value: float = 0.0,
                        max_value: float = float("inf")) -> float:
        """No bracketed default and no way past an empty answer: a value the
        money multiplies by is typed from the datasheet, not inherited from
        a template (the 550 W default sat behind Permian's 405 W modules)."""
        ctx = PROMPT_CONTEXT.get(field_key, field_key)
        print(f"\n  {ctx}")
        for _attempt in range(REQUIRED_ANSWER_ATTEMPTS):
            value = ask_float(
                prompt, field_key,
                default=None, min_value=min_value, max_value=max_value,
            )
            if value is not None:
                return value
            print("    required: no default — read it off the module datasheet")
        # A prompt that keeps answering nothing (a script, a closed stdin)
        # must not spin forever and must not get a number invented for it.
        raise OperatorFacingError(
            f"{field_key} is required and was not given after "
            f"{REQUIRED_ANSWER_ATTEMPTS} prompts: there is no default — every "
            "MW and $ figure multiplies by it. Run the wizard again with the "
            "nameplate from the module datasheet."
        )

    def _int(field_key: str, *, default: int, min_value: int = 0) -> int:
        value = _float(
            field_key, default=float(default),
            min_value=float(min_value),
        )
        return int(value)

    print("\n=== §1. Customer identity ===")
    legal_name = _string("legal_name", default=customer_name)
    trade_name = _string("trade_name")
    naics = _string("naics", default=DEFAULTS["naics"])
    if is_stewardship_naics(naics):
        # Indented to match the wizard's prompt-block formatting; the
        # text itself lives in tnv._stewardship.STEWARDSHIP_CALLOUT_TEXT
        # so the GUI's ValidationHintWidget can render the same string.
        print("\n  " + STEWARDSHIP_CALLOUT_TEXT)
    master_agreement = _string("master_agreement")
    nda_on_file = _bool("nda_on_file", default=DEFAULTS["nda_on_file"])

    print("\n=== §2. Contacts ===")
    print("\n--- Primary contact ---")
    primary_name = _string("primary_name")
    primary_title = _string("primary_title")
    primary_email = _string("primary_email")
    primary_phone = _string("primary_phone")

    print("\n--- Technical contact ---")
    technical_name = _string("technical_name")
    technical_title = _string("technical_title")
    technical_email = _string("technical_email")
    technical_phone = _string("technical_phone")

    print("\n--- Billing contact ---")
    billing_name = _string("billing_name")
    billing_email = _string("billing_email")
    billing_phone = _string("billing_phone")
    billing_address = _string("billing_address")
    ap_email = _string("ap_email")
    po_required = _bool("po_required", default=DEFAULTS["po_required"])
    payment_terms = _string(
        "payment_terms", default=DEFAULTS["payment_terms"],
    )

    print("\n=== §3. Portfolio ===")
    total_sites = _int("total_sites", default=DEFAULTS["total_sites"])
    total_capacity_mw = _float(
        "total_capacity_mw", default=float(DEFAULTS["total_capacity_mw"]),
    )
    recurring_inspections = _bool(
        "recurring_inspections",
        default=DEFAULTS["recurring_inspections"],
    )
    inspection_cadence = _enum(
        "inspection_cadence",
        choices=INSPECTION_CADENCES,
        default=DEFAULTS["inspection_cadence"],
    )
    storm_response_oncall = _bool(
        "storm_response_oncall",
        default=DEFAULTS["storm_response_oncall"],
    )

    print("\n=== §4. Technical context ===")
    module_technology = _enum(
        "module_technology",
        choices=MODULE_TECHNOLOGIES,
        default=DEFAULTS["module_technology"],
    )
    module_w_dc = _float_required(
        "module_w_dc", min_value=50.0, max_value=2000.0,
    )
    mounting = _enum(
        "mounting", choices=MOUNTING_TYPES,
        default=DEFAULTS["mounting"],
    )
    dc_architecture = _enum(
        "dc_architecture", choices=DC_ARCHITECTURES,
        default=DEFAULTS["dc_architecture"],
    )
    module_level_monitoring = _bool(
        "module_level_monitoring",
        default=DEFAULTS["module_level_monitoring"],
    )
    mlpe_vendor = _string("mlpe_vendor")
    scada_platform = _string("scada_platform")
    string_addressing_convention = _string(
        "string_addressing_convention",
        default=DEFAULTS["string_addressing_convention"],
    )

    print("\n=== §5. Site-level economics ===")
    tariff_usd_per_kwh = _float(
        "tariff_usd_per_kwh",
        default=DEFAULTS["tariff_usd_per_kwh"],
        min_value=0.001, max_value=1.0,
    )
    specific_yield_kwh_per_kw = _float(
        "specific_yield_kwh_per_kw",
        default=float(DEFAULTS["specific_yield_kwh_per_kw"]),
        min_value=500.0, max_value=4000.0,
    )
    performance_ratio = _float(
        "performance_ratio",
        default=DEFAULTS["performance_ratio"],
        min_value=0.1, max_value=1.0,
    )
    currency = _string("currency", default=DEFAULTS["currency"])

    print("\n=== §6. Branding & report preferences ===")
    logo_path = _string("logo_path")
    co_brand_on_cover = _bool(
        "co_brand_on_cover", default=DEFAULTS["co_brand_on_cover"],
    )
    report_color_accent = _string("report_color_accent")
    custom_footer_text = _string("custom_footer_text")
    report_formats = _string(
        "report_formats", default=DEFAULTS["report_formats"],
    )
    include_executive_summary = _bool(
        "include_executive_summary",
        default=DEFAULTS["include_executive_summary"],
    )
    include_compliance_section = _bool(
        "include_compliance_section",
        default=DEFAULTS["include_compliance_section"],
    )
    include_methodology_section = _bool(
        "include_methodology_section",
        default=DEFAULTS["include_methodology_section"],
    )
    include_per_inverter_heatmap = _bool(
        "include_per_inverter_heatmap",
        default=DEFAULTS["include_per_inverter_heatmap"],
    )
    anonymize_for_marketing = _bool(
        "anonymize_for_marketing",
        default=DEFAULTS["anonymize_for_marketing"],
    )
    custom_sections = _string("custom_sections")
    naming_convention = _string(
        "naming_convention", default=DEFAULTS["naming_convention"],
    )
    override_iec_defaults = _bool(
        "override_iec_defaults",
        default=DEFAULTS["override_iec_defaults"],
    )

    print("\n=== §7. Delivery ===")
    delivery_method = _enum(
        "delivery_method", choices=DELIVERY_METHODS,
        default=DEFAULTS["delivery_method"],
    )
    secure_link_ttl_days = _int(
        "secure_link_ttl_days",
        default=DEFAULTS["secure_link_ttl_days"],
    )
    customer_s3_bucket = _string("customer_s3_bucket")
    customer_s3_path = _string("customer_s3_path")
    delivery_sla_hours = _int(
        "delivery_sla_hours", default=DEFAULTS["delivery_sla_hours"],
    )
    weekend_delivery_ok = _bool(
        "weekend_delivery_ok",
        default=DEFAULTS["weekend_delivery_ok"],
    )

    print("\n=== §8. Operations ===")
    site_access_notes = _string("site_access_notes")
    preflight_notification_to = _string("preflight_notification_to")
    notification_lead_time_h = _int(
        "notification_lead_time_h",
        default=DEFAULTS["notification_lead_time_h"],
    )
    airspace_coordination = _enum(
        "airspace_coordination", choices=AIRSPACE_COORDINATION,
        default=DEFAULTS["airspace_coordination"],
    )
    loto_required = _bool("loto_required", default=DEFAULTS["loto_required"])
    insurance_certificate_required = _bool(
        "insurance_certificate_required",
        default=DEFAULTS["insurance_certificate_required"],
    )
    additional_insured = _string("additional_insured")

    print("\n=== §9. Compliance & data ===")
    require_iec_62446_3 = _bool(
        "require_iec_62446_3", default=DEFAULTS["require_iec_62446_3"],
    )
    require_iea_pvps_t13_10 = _bool(
        "require_iea_pvps_t13_10",
        default=DEFAULTS["require_iea_pvps_t13_10"],
    )
    additional_standards = _string("additional_standards")
    jurisdiction = _string("jurisdiction", default=DEFAULTS["jurisdiction"])
    data_residency_required = _string("data_residency_required")
    retention_period_years = _int(
        "retention_period_years",
        default=DEFAULTS["retention_period_years"],
    )
    # Optional [substation_defaults] — blank nerc_cip_default skips
    # the entire block; any non-blank value must be one of
    # NERC_CIP_CLASSIFICATIONS verbatim. Pre-polish (CLI Tier 3 cycle
    # 2026-06-15), a typo or wrong code silently warned + fell back to
    # blank, inconsistent with the rest of the wizard's re-prompt-on-
    # invalid behavior. Now we re-prompt until the operator types
    # either blank (skip) or a valid value. Extended in G4 (#189) with
    # bay_id_convention, voltage_levels_kv, neta_inspection_class —
    # all optional within the block.
    bay_id_convention = ""
    voltage_levels_kv = ""
    neta_inspection_class = ""
    while True:
        nerc_cip_default_raw = _string("nerc_cip_default")
        if not nerc_cip_default_raw:
            break  # blank → skip the substation_defaults block
        if nerc_cip_default_raw in NERC_CIP_CLASSIFICATIONS:
            break  # valid value
        print(
            f"  invalid: {nerc_cip_default_raw!r} not in "
            f"{NERC_CIP_CLASSIFICATIONS}. Type one of those four "
            "verbatim, or leave blank to skip the [substation_defaults] "
            "block."
        )

    if nerc_cip_default_raw:
        # The nerc_cip_default field is set, so prompt the rest of the
        # substation_defaults block. Each field is optional within the
        # block — blank means "skip writing that key" but the block
        # itself still lands at write-time.
        bay_id_convention = _string("bay_id_convention")
        voltage_levels_kv = _string("voltage_levels_kv")
        while True:
            neta_inspection_class = _string("neta_inspection_class")
            if not neta_inspection_class:
                break
            if neta_inspection_class in NETA_INSPECTION_CLASSES:
                break
            print(
                f"  invalid: {neta_inspection_class!r} not in "
                f"{NETA_INSPECTION_CLASSES}. Type one verbatim, or "
                "leave blank to skip the neta_inspection_class key."
            )

    print("\n=== §10. Context & relationship notes (structured fields only) ===")
    onboarding_summary = _string("onboarding_summary")
    known_pain_points = _string("known_pain_points")
    buying_decision_driver = _string("buying_decision_driver")

    return CustomerAnswers(
        legal_name=legal_name,
        trade_name=trade_name,
        slug=slug,
        naics=naics,
        master_agreement=master_agreement,
        nda_on_file=nda_on_file,
        date_onboarded=today,
        primary_name=primary_name,
        primary_title=primary_title,
        primary_email=primary_email,
        primary_phone=primary_phone,
        technical_name=technical_name,
        technical_title=technical_title,
        technical_email=technical_email,
        technical_phone=technical_phone,
        billing_name=billing_name,
        billing_email=billing_email,
        billing_phone=billing_phone,
        billing_address=billing_address,
        ap_email=ap_email,
        po_required=po_required,
        payment_terms=payment_terms,
        total_sites=total_sites,
        total_capacity_mw=total_capacity_mw,
        recurring_inspections=recurring_inspections,
        inspection_cadence=inspection_cadence,
        storm_response_oncall=storm_response_oncall,
        module_technology=module_technology,
        module_w_dc=module_w_dc,
        mounting=mounting,
        dc_architecture=dc_architecture,
        module_level_monitoring=module_level_monitoring,
        mlpe_vendor=mlpe_vendor,
        scada_platform=scada_platform,
        string_addressing_convention=string_addressing_convention,
        tariff_usd_per_kwh=tariff_usd_per_kwh,
        specific_yield_kwh_per_kw=specific_yield_kwh_per_kw,
        performance_ratio=performance_ratio,
        currency=currency,
        logo_path=logo_path,
        co_brand_on_cover=co_brand_on_cover,
        report_color_accent=report_color_accent,
        custom_footer_text=custom_footer_text,
        report_formats=report_formats,
        include_executive_summary=include_executive_summary,
        include_compliance_section=include_compliance_section,
        include_methodology_section=include_methodology_section,
        include_per_inverter_heatmap=include_per_inverter_heatmap,
        anonymize_for_marketing=anonymize_for_marketing,
        custom_sections=custom_sections,
        naming_convention=naming_convention,
        override_iec_defaults=override_iec_defaults,
        delivery_method=delivery_method,
        secure_link_ttl_days=secure_link_ttl_days,
        customer_s3_bucket=customer_s3_bucket,
        customer_s3_path=customer_s3_path,
        delivery_sla_hours=delivery_sla_hours,
        weekend_delivery_ok=weekend_delivery_ok,
        site_access_notes=site_access_notes,
        preflight_notification_to=preflight_notification_to,
        notification_lead_time_h=notification_lead_time_h,
        airspace_coordination=airspace_coordination,
        loto_required=loto_required,
        insurance_certificate_required=insurance_certificate_required,
        additional_insured=additional_insured,
        require_iec_62446_3=require_iec_62446_3,
        require_iea_pvps_t13_10=require_iea_pvps_t13_10,
        additional_standards=additional_standards,
        jurisdiction=jurisdiction,
        data_residency_required=data_residency_required,
        retention_period_years=retention_period_years,
        onboarding_summary=onboarding_summary,
        known_pain_points=known_pain_points,
        buying_decision_driver=buying_decision_driver,
        nerc_cip_default=nerc_cip_default_raw,
        bay_id_convention=bay_id_convention,
        voltage_levels_kv=voltage_levels_kv,
        neta_inspection_class=neta_inspection_class,
    )


def _confirm_write(
    prompt: Callable[[str], str], answers: CustomerAnswers, slug: str,
) -> bool:
    print()
    print("About to write:")
    print(f"  customers/{slug}/customer.toml")
    print(f"  customers/{slug}/{_transcript_filename()}")
    print(f"  legal_name = {answers.legal_name!r}")
    print(f"  slug       = {slug!r}")
    print(
        f"  portfolio  = {answers.total_sites} sites; "
        f"{answers.total_capacity_mw:.0f} MW DC"
    )
    print(f"  cadence    = {answers.inspection_cadence}")
    print(f"  delivery   = {answers.delivery_method}")
    raw = prompt("Write to disk? [Y/n] ").strip().lower()
    return raw in ("", "y", "yes")


# ---------------------------------------------------------------------------
# TOML projection
# ---------------------------------------------------------------------------


def _project_to_toml(answers: CustomerAnswers) -> dict:
    """Project the answers into the canonical customer.toml dict.

    Mirrors :file:`customers/_template/customer.toml`'s block
    ordering exactly so the wizard's output diffs cleanly against
    the template (modulo per-customer values).
    """
    doc: dict[str, Any] = {}

    doc["identity"] = {
        "legal_name": answers.legal_name,
        "trade_name": answers.trade_name,
        "slug": answers.slug,
        "naics": answers.naics,
        "master_agreement": answers.master_agreement,
        "nda_on_file": answers.nda_on_file,
        "date_onboarded": answers.date_onboarded,
    }
    doc["contacts"] = {
        "primary": {
            "name": answers.primary_name,
            "title": answers.primary_title,
            "email": answers.primary_email,
            "phone": answers.primary_phone,
        },
        "technical": {
            "name": answers.technical_name,
            "title": answers.technical_title,
            "email": answers.technical_email,
            "phone": answers.technical_phone,
        },
        "billing": {
            "name": answers.billing_name,
            "email": answers.billing_email,
            "phone": answers.billing_phone,
            "billing_address": answers.billing_address,
            "ap_email": answers.ap_email,
            "po_required": answers.po_required,
            "payment_terms": answers.payment_terms,
        },
    }
    doc["portfolio"] = {
        "total_sites": int(answers.total_sites),
        "total_capacity_mw": float(answers.total_capacity_mw),
        "recurring_inspections": answers.recurring_inspections,
        "inspection_cadence": answers.inspection_cadence,
        "storm_response_oncall": answers.storm_response_oncall,
    }
    doc["technical_defaults"] = {
        "module_technology": answers.module_technology,
        # Written only when there is one — never a default, never 0: a
        # file without the key reads as "required" in every consumer.
        **({"module_w_dc": float(answers.module_w_dc)}
           if answers.module_w_dc and answers.module_w_dc > 0 else {}),
        "mounting": answers.mounting,
        "dc_architecture": answers.dc_architecture,
        "module_level_monitoring": answers.module_level_monitoring,
        "mlpe_vendor": answers.mlpe_vendor,
        "scada_platform": answers.scada_platform,
        "string_addressing_convention": answers.string_addressing_convention,
    }
    doc["economics_defaults"] = {
        "tariff_usd_per_kwh": float(answers.tariff_usd_per_kwh),
        "specific_yield_kwh_per_kw": float(answers.specific_yield_kwh_per_kw),
        "performance_ratio": float(answers.performance_ratio),
        "currency": answers.currency,
    }
    doc["branding"] = {
        "logo_path": answers.logo_path,
        "co_brand_on_cover": answers.co_brand_on_cover,
        "report_color_accent": answers.report_color_accent,
        "custom_footer_text": answers.custom_footer_text,
    }
    doc["report_preferences"] = {
        "formats": _split_csv(answers.report_formats),
        "include_executive_summary": answers.include_executive_summary,
        "include_compliance_section": answers.include_compliance_section,
        "include_methodology_section": answers.include_methodology_section,
        "include_per_inverter_heatmap": answers.include_per_inverter_heatmap,
        "anonymize_for_marketing": answers.anonymize_for_marketing,
        "custom_sections": _split_csv(answers.custom_sections),
        "naming_convention": answers.naming_convention,
    }
    doc["severity_thresholds"] = {
        "override_iec_defaults": answers.override_iec_defaults,
    }
    doc["delivery"] = {
        "method": answers.delivery_method,
        "secure_link_ttl_days": int(answers.secure_link_ttl_days),
        "customer_s3_bucket": answers.customer_s3_bucket,
        "customer_s3_path": answers.customer_s3_path,
        "delivery_sla_hours": int(answers.delivery_sla_hours),
        "weekend_delivery_ok": answers.weekend_delivery_ok,
    }
    doc["operations"] = {
        "site_access_notes": answers.site_access_notes,
        "preflight_notification_to": answers.preflight_notification_to,
        "notification_lead_time_h": int(answers.notification_lead_time_h),
        "airspace_coordination": answers.airspace_coordination,
        "loto_required": answers.loto_required,
        "insurance_certificate_required": answers.insurance_certificate_required,
        "additional_insured": answers.additional_insured,
    }
    doc["compliance"] = {
        "require_iec_62446_3": answers.require_iec_62446_3,
        "require_iea_pvps_t13_10": answers.require_iea_pvps_t13_10,
        "additional_standards": _split_csv(answers.additional_standards),
        "jurisdiction": answers.jurisdiction,
        "data_residency_required": answers.data_residency_required,
        "retention_period_years": int(answers.retention_period_years),
    }
    doc["notes"] = {
        "onboarding_summary": answers.onboarding_summary,
        "known_pain_points": answers.known_pain_points,
        "buying_decision_driver": answers.buying_decision_driver,
    }

    if answers.nerc_cip_default:
        substation_block: dict = {"nerc_cip_default": answers.nerc_cip_default}
        if answers.bay_id_convention:
            substation_block["bay_id_convention"] = answers.bay_id_convention
        if answers.voltage_levels_kv:
            # CSV of ints → list of ints; silently drop unparseable
            # entries (operator can re-run if they typo'd).
            voltages: list[int] = []
            for raw in answers.voltage_levels_kv.split(","):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    voltages.append(int(raw))
                except ValueError:
                    pass
            if voltages:
                substation_block["voltage_levels_kv"] = voltages
        if answers.neta_inspection_class:
            substation_block["neta_inspection_class"] = (
                answers.neta_inspection_class
            )
        doc["substation_defaults"] = substation_block

    return doc


def _split_csv(raw: str) -> list[str]:
    """Split a comma-separated string into a list, stripping
    whitespace + dropping empties. Used for the array-typed
    customer.toml fields (formats, custom_sections, additional_
    standards)."""
    return [part.strip() for part in raw.split(",") if part.strip()]


# ---------------------------------------------------------------------------
# Transcript projection (Q2 — one section per intake-form section, Q/A table)
# ---------------------------------------------------------------------------


def _project_to_transcript(answers: CustomerAnswers, slug: str) -> str:
    """Return the markdown body for the auto-generated transcript
    record (Q3 resolution).

    Shape per Q2 resolution: one section per intake-form section,
    with a `| Question | Operator answer |` table. Paper-only
    fields get a "Skipped — paper-only" row so reviewers see what
    wasn't captured.
    """
    today = _today_str()
    answer_map = answers.__dict__

    lines: list[str] = [
        f"# Customer onboarding transcript — {answers.legal_name}",
        "",
        f"- **Customer slug**: `{slug}`",
        f"- **Date written by wizard**: {today}",
        f"- **Counterpart paper form**: `CUSTOMER-INTAKE.md` "
        "(same folder)",
        "",
        "This transcript is auto-generated by "
        "`python -m tnv.wizard customer`. The paper form remains "
        "canonical (it carries section 10 free-form context, "
        "sign-off signatures, and the high-level site-list table "
        "that don't fit customer.toml's schema). The transcript "
        "captures the structured answers the wizard wrote to "
        "customer.toml so future schema migrations have a "
        "forensic record.",
        "",
    ]

    for section_title, field_keys in TRANSCRIPT_SECTIONS:
        lines.append(f"## §{section_title}")
        lines.append("")
        lines.append("| Question | Operator answer |")
        lines.append("|---|---|")
        for key in field_keys:
            context = PROMPT_CONTEXT.get(key, key)
            value = answer_map.get(key, "")
            lines.append(
                f"| {context} | {_format_for_transcript(value)} |"
            )
        # Paper-only callout for this section, if any.
        section_number = section_title.split(".")[0]
        paper_key = next(
            (k for k in PAPER_ONLY_FIELDS if k.startswith(f"{section_number}.")),
            None,
        )
        if paper_key:
            lines.append(
                f"| **Skipped — paper-only** | {PAPER_ONLY_FIELDS[paper_key]} |"
            )
        lines.append("")

    # Section 11 sign-off — always paper-only.
    lines.append("## §11. Sign-off")
    lines.append("")
    lines.append("Paper-only. Operator countersigns the paper form separately.")
    lines.append("")

    return "\n".join(lines)


def _format_for_transcript(value: Any) -> str:
    """Markdown-table-safe rendering of an answer."""
    if value is True:
        return "yes"
    if value is False:
        return "no"
    if value == "":
        return "_(blank)_"
    if isinstance(value, (int, float)):
        return str(value)
    # Escape pipes so they don't break the table.
    return str(value).replace("|", "\\|")


# ---------------------------------------------------------------------------
# Directory scaffold
# ---------------------------------------------------------------------------


def _create_customer_directory(
    *,
    customer_dir: Path,
    template_dir: Path,
    doc: dict,
    transcript: str,
) -> list[str]:
    """Copy template + write customer.toml + transcript + create
    subdirs.

    Mirrors :file:`bin/tnv-new-customer.ps1`'s behavior:
    - Recursively copy customers/_template/ to customers/<slug>/
    - Create notes/ + contracts/ subdirs (latter with .gitignore)
    - Write the wizard-generated customer.toml (overwrites the
      template-copy)
    - Write the auto-generated transcript next to customer.toml

    Returns the list of subdirs actually created.
    """
    import tomli_w

    shutil.copytree(template_dir, customer_dir)

    # Create subdirs not already in the template.
    created: list[str] = []
    for sub in ("notes", "contracts"):
        (customer_dir / sub).mkdir(parents=True, exist_ok=True)
        created.append(sub)
    # contracts/ .gitignore blocks accidental commit of NDAs/MSAs.
    gitignore = customer_dir / "contracts" / ".gitignore"
    gitignore.write_text("*\n!.gitignore\n", encoding="utf-8")

    # Overwrite the template's customer.toml with the wizard's
    # projected document.
    customer_toml_path = customer_dir / "customer.toml"
    with open(customer_toml_path, "wb") as f:
        tomli_w.dump(doc, f)

    # Write the transcript record next to customer.toml.
    transcript_path = customer_dir / _transcript_filename()
    transcript_path.write_text(transcript, encoding="utf-8")

    return created


def _transcript_filename() -> str:
    return f"onboarding-transcript-{_today_str()}.md"


def _today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Audit emit
# ---------------------------------------------------------------------------


def _emit_wizard_event(
    customer_dir: Path,
    result: CustomerWizardResult,
    audit_emit: Callable[..., None] | None,
) -> None:
    """Best-effort ``operator.wizard_completed`` emit with
    ``wizard_kind="customer"`` + ``domain="platform"``.

    The customer wizard emits at the platform level (no per-site
    context). Mirrors the substation arc's emit shape; reuses the
    existing event #37 from the preflight arc.
    """
    if audit_emit is None:
        return
    try:
        audit_emit(
            site_dir=customer_dir,
            tenant_id=result.slug,
            site_id="",
            mission_id="",
            domain="platform",
            actor="tnv.wizard.customer",
            event_type="operator.wizard_completed",
            severity="info",
            details={
                "wizard_kind": "customer",
                "slug": result.slug,
                "legal_name": result.answers.legal_name,
                "total_sites": int(result.answers.total_sites),
                "total_capacity_mw": float(result.answers.total_capacity_mw),
                "inspection_cadence": result.answers.inspection_cadence,
                "delivery_method": result.answers.delivery_method,
                "transcript_path": str(result.transcript_path),
                "subdirs_created": list(result.subdirs_created),
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.customer: audit emit failed at %s",
            customer_dir,
        )


__all__ = [
    "CustomerAnswers",
    "CustomerWizardResult",
    "run_wizard",
]
