from __future__ import annotations

"""Customer create / edit modal dialog.

QTabWidget covering the full 10-section customer.toml schema + the
optional ``[substation_defaults]`` block. As of PR β
(2026-06-14) tabs map 1:1 onto the wizard form's §-numbers so an
operator transcribing post-call can navigate by section: Identity
(§1), Contacts (§2), Portfolio (§3), Technical (§4), Economics
(§5), Branding (§6 — branding + report preferences merged into one
tab), Delivery (§7), Operations (§8), Compliance (§9), Notes
(§10), Substation (optional), Activity (read-only audit log).

Slug field auto-derives from legal_name as the user types until the
user manually edits it (after which the slug "sticks" and is no
longer auto-rewritten). On Save, the form validates slug format and
checks for collisions when in create mode. Required fields:
legal_name + slug.

NERC CIP substation defaults (§9 question, resolved 2026-06-14):
the field is always visible on the Substation tab with a
:class:`ValidationHintWidget` explaining 'leave blank if customer
has no substation work'. Blank skips the ``[substation_defaults]``
TOML block at save time (matches CLI wizard behavior).
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from tnv._stewardship import STEWARDSHIP_CALLOUT_TEXT, is_stewardship_naics

from terranova_operator.screens._hint_widget import ValidationHintWidget
from terranova_operator.services.customer_audit_view import build_activity_rows
from terranova_operator.services.customer_write import (
    AIRSPACE_COORDINATION_CHOICES,
    CADENCE_CHOICES,
    DC_ARCHITECTURE_CHOICES,
    DELIVERY_METHOD_CHOICES,
    MODULE_TECHNOLOGY_CHOICES,
    MOUNTING_CHOICES,
    NERC_CIP_CHOICES,
    NETA_INSPECTION_CLASS_CHOICES,
    CustomerPayload,
    customer_toml_path,
    is_valid_slug,
    load_payload,
    save_customer,
    slug_exists,
    slugify,
)


class CustomerFormDialog(QDialog):
    customerSaved = Signal(str)

    def __init__(
        self,
        repo_root: Path,
        *,
        slug_to_edit: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._mode_create = slug_to_edit is None
        self._initial_slug = slug_to_edit
        self._slug_auto_derived: bool = self._mode_create

        self.setWindowTitle(
            "New customer" if self._mode_create else f"Edit customer — {slug_to_edit}"
        )
        self.setMinimumWidth(560)

        outer = QVBoxLayout(self)

        self._tabs = QTabWidget(self)
        self._tabs.setObjectName("customerFormTabs")
        self._build_identity_tab()
        self._build_contacts_tab()
        self._build_portfolio_tab()
        self._build_technical_tab()
        self._build_economics_tab()
        self._build_branding_tab()
        self._build_delivery_tab()
        self._build_operations_tab()
        self._build_compliance_tab()
        self._build_notes_tab()
        self._build_substation_tab()
        self._build_activity_tab()
        outer.addWidget(self._tabs)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("customerFormStatus")
        self._status_label.setStyleSheet("color: #c62828;")
        outer.addWidget(self._status_label)

        button_row = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        button_row.setObjectName("customerFormButtons")
        button_row.accepted.connect(self._on_save)
        button_row.rejected.connect(self.reject)
        outer.addWidget(button_row)

        if slug_to_edit is not None:
            existing = load_payload(self._repo_root, slug_to_edit)
            if existing is not None:
                self._populate(existing)

    # ------------------------------------------------------------------
    # tab builders
    # ------------------------------------------------------------------

    def _build_identity_tab(self) -> None:
        tab = QWidget(self)
        layout = QFormLayout(tab)
        self._legal_name = QLineEdit(tab)
        self._legal_name.setObjectName("legalNameEdit")
        self._legal_name.textChanged.connect(self._on_legal_name_changed)
        self._trade_name = QLineEdit(tab)
        self._trade_name.setObjectName("tradeNameEdit")
        self._slug = QLineEdit(tab)
        self._slug.setObjectName("slugEdit")
        self._slug.textEdited.connect(self._on_slug_user_edited)
        self._naics = QLineEdit(tab)
        self._naics.setObjectName("naicsEdit")
        self._naics.setText("221114")
        self._naics.textChanged.connect(self._on_naics_changed)
        self._master_agreement = QLineEdit(tab)
        self._master_agreement.setObjectName("masterAgreementEdit")
        self._nda_on_file = QCheckBox(tab)
        self._nda_on_file.setObjectName("ndaOnFileCheck")
        self._date_onboarded = QLineEdit(tab)
        self._date_onboarded.setObjectName("dateOnboardedEdit")
        self._date_onboarded.setPlaceholderText("YYYY-MM-DD")

        layout.addRow("Legal name *", self._legal_name)
        layout.addRow("Trade name", self._trade_name)
        layout.addRow("Slug *", self._slug)
        layout.addRow("NAICS", self._naics)
        # Stewardship NAICS callout — hidden by default; surfaces when
        # the typed code matches a STEWARDSHIP_NAICS_PREFIXES entry.
        # Reuses PR β's ValidationHintWidget; text comes from
        # tnv._stewardship.STEWARDSHIP_CALLOUT_TEXT so CLI + GUI can't
        # drift (pinned by test_gui_naics_hint_uses_canonical_text).
        self._naics_stewardship_hint = ValidationHintWidget(
            parent=tab, object_name="naicsStewardshipHint",
        )
        layout.addRow(self._naics_stewardship_hint)
        # Fire once at construction so the default 221114 (solar) starts
        # with the hint hidden + an edit-mode populate routes through
        # the same handler when the loaded NAICS matches a prefix.
        self._sync_naics_stewardship_hint()
        layout.addRow("Master agreement", self._master_agreement)
        layout.addRow("NDA on file", self._nda_on_file)
        layout.addRow("Date onboarded", self._date_onboarded)

        if not self._mode_create:
            self._slug.setReadOnly(True)
            self._slug.setToolTip("Slug is immutable after creation (the folder name).")

        self._tabs.addTab(tab, "Identity")

    def _build_contacts_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)

        for prefix, label in (
            ("primary", "Primary contact"),
            ("technical", "Technical contact"),
            ("billing", "Billing contact"),
        ):
            layout.addWidget(QLabel(f"<b>{label}</b>", tab))
            section_form = QFormLayout()
            name = QLineEdit(tab)
            name.setObjectName(f"{prefix}NameEdit")
            email = QLineEdit(tab)
            email.setObjectName(f"{prefix}EmailEdit")
            phone = QLineEdit(tab)
            phone.setObjectName(f"{prefix}PhoneEdit")
            setattr(self, f"_{prefix}_name", name)
            setattr(self, f"_{prefix}_email", email)
            setattr(self, f"_{prefix}_phone", phone)
            section_form.addRow("Name", name)
            section_form.addRow("Email", email)
            section_form.addRow("Phone", phone)

            if prefix in ("primary", "technical"):
                title = QLineEdit(tab)
                title.setObjectName(f"{prefix}TitleEdit")
                setattr(self, f"_{prefix}_title", title)
                section_form.addRow("Title", title)

            if prefix == "billing":
                self._billing_address = QLineEdit(tab)
                self._billing_address.setObjectName("billingAddressEdit")
                self._ap_email = QLineEdit(tab)
                self._ap_email.setObjectName("apEmailEdit")
                self._po_required = QCheckBox(tab)
                self._po_required.setObjectName("poRequiredCheck")
                self._payment_terms = QLineEdit(tab)
                self._payment_terms.setObjectName("paymentTermsEdit")
                self._payment_terms.setText("Net 30")
                section_form.addRow("Billing address", self._billing_address)
                section_form.addRow("AP email", self._ap_email)
                section_form.addRow("PO required", self._po_required)
                section_form.addRow("Payment terms", self._payment_terms)

            layout.addLayout(section_form)
        layout.addStretch(1)

        self._tabs.addTab(tab, "Contacts")

    def _build_portfolio_tab(self) -> None:
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._total_sites = QSpinBox(tab)
        self._total_sites.setObjectName("totalSitesSpin")
        self._total_sites.setRange(0, 100000)
        self._total_capacity_mw = QDoubleSpinBox(tab)
        self._total_capacity_mw.setObjectName("totalCapacityMwSpin")
        self._total_capacity_mw.setRange(0.0, 100000.0)
        self._total_capacity_mw.setDecimals(2)
        self._recurring_inspections = QCheckBox(tab)
        self._recurring_inspections.setObjectName("recurringInspectionsCheck")
        self._inspection_cadence = QComboBox(tab)
        self._inspection_cadence.setObjectName("inspectionCadenceCombo")
        for c in CADENCE_CHOICES:
            self._inspection_cadence.addItem(c, c)
        self._storm_response_oncall = QCheckBox(tab)
        self._storm_response_oncall.setObjectName("stormResponseOncallCheck")

        layout.addRow("Total sites (contracted)", self._total_sites)
        layout.addRow("Total capacity (MW DC)", self._total_capacity_mw)
        layout.addRow("Recurring inspections", self._recurring_inspections)
        layout.addRow("Inspection cadence", self._inspection_cadence)
        layout.addRow("Storm response on-call", self._storm_response_oncall)

        self._tabs.addTab(tab, "Portfolio")

    def _build_technical_tab(self) -> None:
        """Form §4 — Technical defaults.

        Module technology / mounting / DC architecture controlled
        vocabularies + free-text MLPE vendor + SCADA platform + string
        addressing convention. Mirrors :data:`CustomerAnswers` section
        4 fields 1:1.
        """
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._module_technology = QComboBox(tab)
        self._module_technology.setObjectName("moduleTechnologyCombo")
        for c in MODULE_TECHNOLOGY_CHOICES:
            self._module_technology.addItem(c, c)
        self._module_w_dc = QDoubleSpinBox(tab)
        self._module_w_dc.setObjectName("moduleWDcSpin")
        self._module_w_dc.setRange(0.0, 5000.0)
        self._module_w_dc.setDecimals(1)
        # No default: 0 shows as "required" and the form refuses to save it.
        # Every MW and $ figure multiplies by this number (2026-10-20).
        self._module_w_dc.setValue(0.0)
        self._module_w_dc.setSpecialValueText("required")
        self._module_w_dc.setToolTip(
            "Nameplate W DC per module, from the datasheet. Required: every MW "
            "and $ figure multiplies by it, so there is no default."
        )
        self._mounting = QComboBox(tab)
        self._mounting.setObjectName("mountingCombo")
        for c in MOUNTING_CHOICES:
            self._mounting.addItem(c, c)
        self._dc_architecture = QComboBox(tab)
        self._dc_architecture.setObjectName("dcArchitectureCombo")
        for c in DC_ARCHITECTURE_CHOICES:
            self._dc_architecture.addItem(c, c)
        self._module_level_monitoring = QCheckBox(tab)
        self._module_level_monitoring.setObjectName("moduleLevelMonitoringCheck")
        self._mlpe_vendor = QLineEdit(tab)
        self._mlpe_vendor.setObjectName("mlpeVendorEdit")
        self._scada_platform = QLineEdit(tab)
        self._scada_platform.setObjectName("scadaPlatformEdit")
        self._string_addressing_convention = QLineEdit(tab)
        self._string_addressing_convention.setObjectName(
            "stringAddressingConventionEdit"
        )
        self._string_addressing_convention.setText(
            "INV-{inv:02d}/STR-{str:02d}/MOD-{mod:02d}"
        )

        layout.addRow("Module technology", self._module_technology)
        layout.addRow("Module nameplate (W DC)", self._module_w_dc)
        layout.addRow("Mounting", self._mounting)
        layout.addRow("DC architecture", self._dc_architecture)
        layout.addRow("Module-level monitoring (MLPE)", self._module_level_monitoring)
        layout.addRow("MLPE vendor", self._mlpe_vendor)
        layout.addRow("SCADA platform", self._scada_platform)
        layout.addRow("String addressing convention", self._string_addressing_convention)

        self._tabs.addTab(tab, "Technical")

    def _build_economics_tab(self) -> None:
        """Form §5 — Site-level economics defaults.

        Tariff / specific yield / performance ratio / currency. Float
        spinboxes for the three numeric fields; combo for currency
        (USD default).
        """
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._tariff_usd_per_kwh = QDoubleSpinBox(tab)
        self._tariff_usd_per_kwh.setObjectName("tariffUsdPerKwhSpin")
        self._tariff_usd_per_kwh.setRange(0.0, 100.0)
        self._tariff_usd_per_kwh.setDecimals(4)
        self._tariff_usd_per_kwh.setValue(0.052)
        self._specific_yield_kwh_per_kw = QDoubleSpinBox(tab)
        self._specific_yield_kwh_per_kw.setObjectName(
            "specificYieldKwhPerKwSpin"
        )
        self._specific_yield_kwh_per_kw.setRange(0.0, 10000.0)
        self._specific_yield_kwh_per_kw.setDecimals(1)
        self._specific_yield_kwh_per_kw.setValue(1800.0)
        self._performance_ratio = QDoubleSpinBox(tab)
        self._performance_ratio.setObjectName("performanceRatioSpin")
        self._performance_ratio.setRange(0.0, 2.0)
        self._performance_ratio.setDecimals(3)
        self._performance_ratio.setValue(0.83)
        self._currency = QLineEdit(tab)
        self._currency.setObjectName("currencyEdit")
        self._currency.setText("USD")
        self._currency.setMaxLength(3)

        layout.addRow("Tariff / PPA rate ($/kWh)", self._tariff_usd_per_kwh)
        layout.addRow(
            "Specific yield (kWh/kW/yr)", self._specific_yield_kwh_per_kw,
        )
        layout.addRow("Performance ratio", self._performance_ratio)
        layout.addRow("Currency", self._currency)

        self._tabs.addTab(tab, "Economics")

    def _build_branding_tab(self) -> None:
        """Form §6 — Branding + report preferences (combined tab).

        The wizard treats these as two TOML blocks (``[branding]`` +
        ``[report_preferences]`` + ``[severity_thresholds]``) but
        operators encounter them on one paper-form section; merging
        into a single GUI tab matches that experience. Override IEC
        defaults (severity_thresholds.override_iec_defaults) lives
        here too — it's a §6 question per the intake form.
        """
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._logo_path = QLineEdit(tab)
        self._logo_path.setObjectName("logoPathEdit")
        self._logo_path.setPlaceholderText(
            "relative to customer folder; drop logo.png in same dir"
        )
        self._co_brand_on_cover = QCheckBox(tab)
        self._co_brand_on_cover.setObjectName("coBrandOnCoverCheck")
        self._co_brand_on_cover.setChecked(True)
        self._report_color_accent = QLineEdit(tab)
        self._report_color_accent.setObjectName("reportColorAccentEdit")
        self._report_color_accent.setPlaceholderText(
            "hex (blank = Terranova default)"
        )
        self._custom_footer_text = QLineEdit(tab)
        self._custom_footer_text.setObjectName("customFooterTextEdit")
        self._report_formats = QLineEdit(tab)
        self._report_formats.setObjectName("reportFormatsEdit")
        self._report_formats.setText("pdf, kml, geojson, xlsx")
        self._include_executive_summary = QCheckBox(tab)
        self._include_executive_summary.setObjectName(
            "includeExecutiveSummaryCheck"
        )
        self._include_executive_summary.setChecked(True)
        self._include_compliance_section = QCheckBox(tab)
        self._include_compliance_section.setObjectName(
            "includeComplianceSectionCheck"
        )
        self._include_compliance_section.setChecked(True)
        self._include_methodology_section = QCheckBox(tab)
        self._include_methodology_section.setObjectName(
            "includeMethodologySectionCheck"
        )
        self._include_methodology_section.setChecked(True)
        self._include_per_inverter_heatmap = QCheckBox(tab)
        self._include_per_inverter_heatmap.setObjectName(
            "includePerInverterHeatmapCheck"
        )
        self._include_per_inverter_heatmap.setChecked(True)
        self._anonymize_for_marketing = QCheckBox(tab)
        self._anonymize_for_marketing.setObjectName(
            "anonymizeForMarketingCheck"
        )
        self._custom_sections = QLineEdit(tab)
        self._custom_sections.setObjectName("customSectionsEdit")
        self._custom_sections.setPlaceholderText(
            "comma-separated extra section names; blank = none"
        )
        self._naming_convention = QLineEdit(tab)
        self._naming_convention.setObjectName("namingConventionEdit")
        self._naming_convention.setText(
            "{site_slug}_{flight_date}_{deliverable_type}"
        )
        self._override_iec_defaults = QCheckBox(tab)
        self._override_iec_defaults.setObjectName("overrideIecDefaultsCheck")

        layout.addRow("Logo path", self._logo_path)
        layout.addRow("Co-brand on cover", self._co_brand_on_cover)
        layout.addRow("Report color accent", self._report_color_accent)
        layout.addRow("Custom footer text", self._custom_footer_text)
        layout.addRow("Report formats", self._report_formats)
        layout.addRow("Include executive summary", self._include_executive_summary)
        layout.addRow("Include compliance section", self._include_compliance_section)
        layout.addRow("Include methodology section", self._include_methodology_section)
        layout.addRow(
            "Include per-inverter heatmap", self._include_per_inverter_heatmap,
        )
        layout.addRow("Anonymize for marketing", self._anonymize_for_marketing)
        layout.addRow("Custom sections", self._custom_sections)
        layout.addRow("Naming convention", self._naming_convention)
        layout.addRow("Override IEC severity defaults", self._override_iec_defaults)

        self._tabs.addTab(tab, "Branding & reports")

    def _build_delivery_tab(self) -> None:
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._delivery_method = QComboBox(tab)
        self._delivery_method.setObjectName("deliveryMethodCombo")
        for m in DELIVERY_METHOD_CHOICES:
            self._delivery_method.addItem(m, m)
        self._secure_link_ttl_days = QSpinBox(tab)
        self._secure_link_ttl_days.setObjectName("secureLinkTtlSpin")
        self._secure_link_ttl_days.setRange(0, 365)
        self._secure_link_ttl_days.setValue(30)
        self._customer_s3_bucket = QLineEdit(tab)
        self._customer_s3_bucket.setObjectName("customerS3BucketEdit")
        self._customer_s3_path = QLineEdit(tab)
        self._customer_s3_path.setObjectName("customerS3PathEdit")
        self._delivery_sla_hours = QSpinBox(tab)
        self._delivery_sla_hours.setObjectName("deliverySlaSpin")
        self._delivery_sla_hours.setRange(0, 720)
        self._delivery_sla_hours.setValue(48)
        self._weekend_delivery_ok = QCheckBox(tab)
        self._weekend_delivery_ok.setObjectName("weekendDeliveryOkCheck")

        layout.addRow("Delivery method", self._delivery_method)
        layout.addRow("Secure link TTL (days)", self._secure_link_ttl_days)
        layout.addRow("Customer S3 bucket", self._customer_s3_bucket)
        layout.addRow("Customer S3 path", self._customer_s3_path)
        layout.addRow("Delivery SLA (hours)", self._delivery_sla_hours)
        layout.addRow("Weekend delivery OK", self._weekend_delivery_ok)

        self._tabs.addTab(tab, "Delivery")

    def _build_operations_tab(self) -> None:
        """Form §8 — Operations (site access / notifications / insurance)."""
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._site_access_notes = QLineEdit(tab)
        self._site_access_notes.setObjectName("siteAccessNotesEdit")
        self._site_access_notes.setPlaceholderText(
            "badge / gate / escort instructions"
        )
        self._preflight_notification_to = QLineEdit(tab)
        self._preflight_notification_to.setObjectName(
            "preflightNotificationToEdit"
        )
        self._preflight_notification_to.setPlaceholderText(
            "email or name of pre-flight contact"
        )
        self._notification_lead_time_h = QSpinBox(tab)
        self._notification_lead_time_h.setObjectName(
            "notificationLeadTimeHSpin"
        )
        self._notification_lead_time_h.setRange(0, 168)
        self._notification_lead_time_h.setValue(24)
        self._airspace_coordination = QComboBox(tab)
        self._airspace_coordination.setObjectName("airspaceCoordinationCombo")
        for c in AIRSPACE_COORDINATION_CHOICES:
            self._airspace_coordination.addItem(c, c)
        self._loto_required = QCheckBox(tab)
        self._loto_required.setObjectName("lotoRequiredCheck")
        self._insurance_certificate_required = QCheckBox(tab)
        self._insurance_certificate_required.setObjectName(
            "insuranceCertificateRequiredCheck"
        )
        self._insurance_certificate_required.setChecked(True)
        self._additional_insured = QLineEdit(tab)
        self._additional_insured.setObjectName("additionalInsuredEdit")

        layout.addRow("Site access notes", self._site_access_notes)
        layout.addRow("Pre-flight notification to", self._preflight_notification_to)
        layout.addRow("Notification lead time (hours)", self._notification_lead_time_h)
        layout.addRow("Airspace coordination", self._airspace_coordination)
        layout.addRow("LOTO procedures required", self._loto_required)
        layout.addRow(
            "Insurance certificate required", self._insurance_certificate_required,
        )
        layout.addRow("Additional insured", self._additional_insured)

        self._tabs.addTab(tab, "Operations")

    def _build_compliance_tab(self) -> None:
        """Form §9 — Compliance & data residency.

        IEC 62446-3 + IEA PVPS T13-10 toggles default to True (the
        wizard's documented defaults for solar inspections); operator
        clears for verticals where they don't apply.
        """
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._require_iec_62446_3 = QCheckBox(tab)
        self._require_iec_62446_3.setObjectName("requireIec624463Check")
        self._require_iec_62446_3.setChecked(True)
        self._require_iea_pvps_t13_10 = QCheckBox(tab)
        self._require_iea_pvps_t13_10.setObjectName("requireIeaPvpsT1310Check")
        self._require_iea_pvps_t13_10.setChecked(True)
        self._additional_standards = QLineEdit(tab)
        self._additional_standards.setObjectName("additionalStandardsEdit")
        self._additional_standards.setPlaceholderText(
            "comma-separated (e.g. UL 1703, NEC 690)"
        )
        self._jurisdiction = QLineEdit(tab)
        self._jurisdiction.setObjectName("jurisdictionEdit")
        self._jurisdiction.setText("USA")
        self._data_residency_required = QLineEdit(tab)
        self._data_residency_required.setObjectName(
            "dataResidencyRequiredEdit"
        )
        self._data_residency_required.setPlaceholderText("blank = none")
        self._retention_period_years = QSpinBox(tab)
        self._retention_period_years.setObjectName("retentionPeriodYearsSpin")
        self._retention_period_years.setRange(1, 100)
        self._retention_period_years.setValue(7)

        layout.addRow("Require IEC TS 62446-3", self._require_iec_62446_3)
        layout.addRow("Require IEA PVPS T13-10", self._require_iea_pvps_t13_10)
        layout.addRow("Additional standards", self._additional_standards)
        layout.addRow("Jurisdiction", self._jurisdiction)
        layout.addRow("Data residency required", self._data_residency_required)
        layout.addRow("Retention period (years)", self._retention_period_years)

        self._tabs.addTab(tab, "Compliance")

    def _build_notes_tab(self) -> None:
        """Form §10 — Context & relationship notes (free-form prose).

        Three free-form text fields. Multi-line :class:`QTextEdit`
        (resolved 2026-06-14): operators paste call-notes paragraphs
        here; single-line truncation loses context. The paper form's
        §10 sign-off + free-form context stays paper-only (the
        wizard's transcript notes the same).
        """
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._onboarding_summary = QTextEdit(tab)
        self._onboarding_summary.setObjectName("onboardingSummaryEdit")
        self._onboarding_summary.setAcceptRichText(False)
        self._onboarding_summary.setFixedHeight(72)
        self._onboarding_summary.setPlaceholderText(
            "Key takeaways from the onboarding call"
        )
        self._known_pain_points = QTextEdit(tab)
        self._known_pain_points.setObjectName("knownPainPointsEdit")
        self._known_pain_points.setAcceptRichText(False)
        self._known_pain_points.setFixedHeight(72)
        self._known_pain_points.setPlaceholderText(
            "Customer's pain points with prior inspection vendor"
        )
        self._buying_decision_driver = QTextEdit(tab)
        self._buying_decision_driver.setObjectName("buyingDecisionDriverEdit")
        self._buying_decision_driver.setAcceptRichText(False)
        self._buying_decision_driver.setFixedHeight(72)
        self._buying_decision_driver.setPlaceholderText(
            "Why did they pick us? (speed / price / data ownership / service)"
        )

        layout.addRow("Onboarding summary", self._onboarding_summary)
        layout.addRow("Known pain points", self._known_pain_points)
        layout.addRow("Buying decision driver", self._buying_decision_driver)

        self._tabs.addTab(tab, "Notes")

    def _build_substation_tab(self) -> None:
        """Optional [substation_defaults] block.

        Q-resolved 2026-06-14: always visible with a
        :class:`ValidationHintWidget` explaining 'leave blank if not
        applicable'. Blank skips the TOML block at save time
        (mirrors CLI wizard behavior).

        G4 (#189): extended with bay_id_convention + voltage_levels_kv
        + neta_inspection_class. Each is optional within the block;
        blank values skip that key. The nerc_cip_default field gates
        the whole block — clear it to remove the block entirely.
        """
        tab = QWidget(self)
        layout = QFormLayout(tab)

        self._nerc_cip_default = QComboBox(tab)
        self._nerc_cip_default.setObjectName("nercCipDefaultCombo")
        for c in NERC_CIP_CHOICES:
            label = c if c else "(blank — skip block)"
            self._nerc_cip_default.addItem(label, c)
        layout.addRow("NERC CIP default", self._nerc_cip_default)

        self._nerc_cip_hint = ValidationHintWidget(
            "Leave blank if the customer has no substation work. When set, "
            "writes a [substation_defaults] TOML block; when cleared, the "
            "block is removed so the file converges to the wizard's "
            "create-time shape. Required classification options are BCSI / "
            "CEII / public / unknown per NERC CIP-011.",
            parent=tab,
            object_name="nercCipHint",
        )
        layout.addRow(self._nerc_cip_hint)

        # G4 (#189) — three optional sub-fields. Each is written only
        # when its own value is non-blank AND nerc_cip_default is set.

        self._bay_id_convention = QLineEdit(tab)
        self._bay_id_convention.setObjectName("bayIdConventionEdit")
        self._bay_id_convention.setPlaceholderText(
            "e.g. Bay {bay:02d} / {voltage}kV / Breaker {bkr}"
        )
        layout.addRow("Bay-ID convention", self._bay_id_convention)

        self._voltage_levels_kv = QLineEdit(tab)
        self._voltage_levels_kv.setObjectName("voltageLevelsKvEdit")
        self._voltage_levels_kv.setPlaceholderText(
            "Comma-separated kV ints, e.g. 69, 138, 230, 345"
        )
        layout.addRow("Voltage levels (kV)", self._voltage_levels_kv)

        self._neta_inspection_class = QComboBox(tab)
        self._neta_inspection_class.setObjectName(
            "netaInspectionClassCombo"
        )
        for c in NETA_INSPECTION_CLASS_CHOICES:
            label = c if c else "(blank — skip key)"
            self._neta_inspection_class.addItem(label, c)
        layout.addRow("NETA inspection class", self._neta_inspection_class)

        self._tabs.addTab(tab, "Substation")

    def _build_activity_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self._activity_intro = QLabel("", tab)
        self._activity_intro.setObjectName("activityIntroLabel")
        self._activity_intro.setWordWrap(True)
        layout.addWidget(self._activity_intro)

        self._activity_table = QTableWidget(tab)
        self._activity_table.setObjectName("customerActivityTable")
        self._activity_table.setColumnCount(4)
        self._activity_table.setHorizontalHeaderLabels(
            ["When", "Event", "Actor", "Details"]
        )
        self._activity_table.verticalHeader().setVisible(False)
        self._activity_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self._activity_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self._activity_table.setAlternatingRowColors(True)
        header = self._activity_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._activity_table, stretch=1)

        self._activity_path_label = QLabel("", tab)
        self._activity_path_label.setObjectName("activityPathLabel")
        self._activity_path_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._activity_path_label.setStyleSheet("color: #5C6577; font-size: 9pt;")
        layout.addWidget(self._activity_path_label)

        self._tabs.addTab(tab, "Activity")

        if self._mode_create:
            self._activity_intro.setText(
                "Save first — events appear here once the customer record is created."
            )
        else:
            self._refresh_activity()

    def _refresh_activity(self) -> None:
        """Re-read the audit log into the table. Called on open and after
        a successful save when the dialog stays open."""
        if self._initial_slug is None:
            return
        customer_dir = customer_toml_path(self._repo_root, self._initial_slug).parent
        rows = build_activity_rows(customer_dir)
        self._activity_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for col, value in enumerate((row.when, row.event_type, row.actor, row.summary)):
                self._activity_table.setItem(i, col, QTableWidgetItem(value))
        audit_log_path = customer_dir / "audit_log.jsonl"
        if rows:
            self._activity_intro.setText(
                f"{len(rows)} event(s) recorded. Most recent first."
            )
        else:
            self._activity_intro.setText(
                "No events recorded yet. (Edits and archives append here as they happen.)"
            )
        self._activity_path_label.setText(f"Raw log: {audit_log_path}")

    # ------------------------------------------------------------------
    # behavior
    # ------------------------------------------------------------------

    def _on_legal_name_changed(self, text: str) -> None:
        if not self._slug_auto_derived:
            return
        self._slug.setText(slugify(text))

    def _on_slug_user_edited(self, _text: str) -> None:
        self._slug_auto_derived = False

    def _on_naics_changed(self, _text: str) -> None:
        """React to NAICS edits — show/hide the stewardship callout."""
        self._sync_naics_stewardship_hint()

    def _sync_naics_stewardship_hint(self) -> None:
        """Show :data:`STEWARDSHIP_CALLOUT_TEXT` iff the current NAICS
        matches a :data:`STEWARDSHIP_NAICS_PREFIXES` entry.

        Idempotent + cheap; called from the textChanged signal and
        from :meth:`_populate` so an edit-mode load with a stewardship
        NAICS surfaces the hint immediately rather than waiting for
        the operator to retype the field.
        """
        if is_stewardship_naics(self._naics.text()):
            self._naics_stewardship_hint.show_hint(STEWARDSHIP_CALLOUT_TEXT)
        else:
            self._naics_stewardship_hint.clear_hint()

    def _populate(self, payload: CustomerPayload) -> None:
        self._legal_name.setText(payload.legal_name)
        self._trade_name.setText(payload.trade_name)
        self._slug.setText(payload.slug)
        self._naics.setText(payload.naics)
        self._master_agreement.setText(payload.master_agreement)
        self._nda_on_file.setChecked(payload.nda_on_file)
        self._date_onboarded.setText(payload.date_onboarded)
        self._primary_name.setText(payload.primary_name)
        self._primary_title.setText(payload.primary_title)
        self._primary_email.setText(payload.primary_email)
        self._primary_phone.setText(payload.primary_phone)
        self._technical_name.setText(payload.technical_name)
        self._technical_title.setText(payload.technical_title)
        self._technical_email.setText(payload.technical_email)
        self._technical_phone.setText(payload.technical_phone)
        self._billing_name.setText(payload.billing_name)
        self._billing_email.setText(payload.billing_email)
        self._billing_phone.setText(payload.billing_phone)
        self._billing_address.setText(payload.billing_address)
        self._ap_email.setText(payload.ap_email)
        self._po_required.setChecked(payload.po_required)
        self._payment_terms.setText(payload.payment_terms)
        self._total_sites.setValue(payload.total_sites)
        self._total_capacity_mw.setValue(payload.total_capacity_mw)
        self._recurring_inspections.setChecked(payload.recurring_inspections)
        for i in range(self._inspection_cadence.count()):
            if self._inspection_cadence.itemData(i) == payload.inspection_cadence:
                self._inspection_cadence.setCurrentIndex(i)
                break
        self._storm_response_oncall.setChecked(payload.storm_response_oncall)
        for i in range(self._delivery_method.count()):
            if self._delivery_method.itemData(i) == payload.delivery_method:
                self._delivery_method.setCurrentIndex(i)
                break
        self._secure_link_ttl_days.setValue(payload.secure_link_ttl_days)
        self._customer_s3_bucket.setText(payload.customer_s3_bucket)
        self._customer_s3_path.setText(payload.customer_s3_path)
        self._delivery_sla_hours.setValue(payload.delivery_sla_hours)
        self._weekend_delivery_ok.setChecked(payload.weekend_delivery_ok)
        # §4 — Technical
        self._set_combo_data(self._module_technology, payload.module_technology)
        self._module_w_dc.setValue(payload.module_w_dc)
        self._set_combo_data(self._mounting, payload.mounting)
        self._set_combo_data(self._dc_architecture, payload.dc_architecture)
        self._module_level_monitoring.setChecked(payload.module_level_monitoring)
        self._mlpe_vendor.setText(payload.mlpe_vendor)
        self._scada_platform.setText(payload.scada_platform)
        self._string_addressing_convention.setText(
            payload.string_addressing_convention
        )
        # §5 — Economics
        self._tariff_usd_per_kwh.setValue(payload.tariff_usd_per_kwh)
        self._specific_yield_kwh_per_kw.setValue(
            payload.specific_yield_kwh_per_kw
        )
        self._performance_ratio.setValue(payload.performance_ratio)
        self._currency.setText(payload.currency)
        # §6 — Branding + report preferences
        self._logo_path.setText(payload.logo_path)
        self._co_brand_on_cover.setChecked(payload.co_brand_on_cover)
        self._report_color_accent.setText(payload.report_color_accent)
        self._custom_footer_text.setText(payload.custom_footer_text)
        self._report_formats.setText(payload.report_formats)
        self._include_executive_summary.setChecked(payload.include_executive_summary)
        self._include_compliance_section.setChecked(payload.include_compliance_section)
        self._include_methodology_section.setChecked(payload.include_methodology_section)
        self._include_per_inverter_heatmap.setChecked(
            payload.include_per_inverter_heatmap
        )
        self._anonymize_for_marketing.setChecked(payload.anonymize_for_marketing)
        self._custom_sections.setText(payload.custom_sections)
        self._naming_convention.setText(payload.naming_convention)
        self._override_iec_defaults.setChecked(payload.override_iec_defaults)
        # §8 — Operations
        self._site_access_notes.setText(payload.site_access_notes)
        self._preflight_notification_to.setText(payload.preflight_notification_to)
        self._notification_lead_time_h.setValue(payload.notification_lead_time_h)
        self._set_combo_data(
            self._airspace_coordination, payload.airspace_coordination
        )
        self._loto_required.setChecked(payload.loto_required)
        self._insurance_certificate_required.setChecked(
            payload.insurance_certificate_required
        )
        self._additional_insured.setText(payload.additional_insured)
        # §9 — Compliance
        self._require_iec_62446_3.setChecked(payload.require_iec_62446_3)
        self._require_iea_pvps_t13_10.setChecked(payload.require_iea_pvps_t13_10)
        self._additional_standards.setText(payload.additional_standards)
        self._jurisdiction.setText(payload.jurisdiction)
        self._data_residency_required.setText(payload.data_residency_required)
        self._retention_period_years.setValue(payload.retention_period_years)
        # §10 — Notes (multi-line)
        self._onboarding_summary.setPlainText(payload.onboarding_summary)
        self._known_pain_points.setPlainText(payload.known_pain_points)
        self._buying_decision_driver.setPlainText(payload.buying_decision_driver)
        # Substation (optional)
        self._set_combo_data(self._nerc_cip_default, payload.nerc_cip_default)
        self._bay_id_convention.setText(payload.bay_id_convention)
        self._voltage_levels_kv.setText(payload.voltage_levels_kv)
        self._set_combo_data(
            self._neta_inspection_class, payload.neta_inspection_class,
        )

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: str) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return

    def to_payload(self) -> CustomerPayload:
        return CustomerPayload(
            slug=self._slug.text().strip(),
            legal_name=self._legal_name.text().strip(),
            trade_name=self._trade_name.text().strip(),
            naics=self._naics.text().strip(),
            master_agreement=self._master_agreement.text().strip(),
            nda_on_file=self._nda_on_file.isChecked(),
            date_onboarded=self._date_onboarded.text().strip(),
            primary_name=self._primary_name.text().strip(),
            primary_title=self._primary_title.text().strip(),
            primary_email=self._primary_email.text().strip(),
            primary_phone=self._primary_phone.text().strip(),
            technical_name=self._technical_name.text().strip(),
            technical_title=self._technical_title.text().strip(),
            technical_email=self._technical_email.text().strip(),
            technical_phone=self._technical_phone.text().strip(),
            billing_name=self._billing_name.text().strip(),
            billing_email=self._billing_email.text().strip(),
            billing_phone=self._billing_phone.text().strip(),
            billing_address=self._billing_address.text().strip(),
            ap_email=self._ap_email.text().strip(),
            po_required=self._po_required.isChecked(),
            payment_terms=self._payment_terms.text().strip() or "Net 30",
            total_sites=int(self._total_sites.value()),
            total_capacity_mw=float(self._total_capacity_mw.value()),
            recurring_inspections=self._recurring_inspections.isChecked(),
            inspection_cadence=self._inspection_cadence.currentData() or "annual",
            storm_response_oncall=self._storm_response_oncall.isChecked(),
            delivery_method=self._delivery_method.currentData() or "secure-link",
            secure_link_ttl_days=int(self._secure_link_ttl_days.value()),
            customer_s3_bucket=self._customer_s3_bucket.text().strip(),
            customer_s3_path=self._customer_s3_path.text().strip(),
            delivery_sla_hours=int(self._delivery_sla_hours.value()),
            weekend_delivery_ok=self._weekend_delivery_ok.isChecked(),
            module_technology=(
                self._module_technology.currentData() or "monocrystalline"
            ),
            module_w_dc=float(self._module_w_dc.value()),
            mounting=self._mounting.currentData() or "fixed-tilt",
            dc_architecture=(
                self._dc_architecture.currentData() or "string-inverter"
            ),
            module_level_monitoring=self._module_level_monitoring.isChecked(),
            mlpe_vendor=self._mlpe_vendor.text().strip(),
            scada_platform=self._scada_platform.text().strip(),
            string_addressing_convention=(
                self._string_addressing_convention.text().strip()
                or "INV-{inv:02d}/STR-{str:02d}/MOD-{mod:02d}"
            ),
            tariff_usd_per_kwh=float(self._tariff_usd_per_kwh.value()),
            specific_yield_kwh_per_kw=float(
                self._specific_yield_kwh_per_kw.value()
            ),
            performance_ratio=float(self._performance_ratio.value()),
            currency=self._currency.text().strip() or "USD",
            logo_path=self._logo_path.text().strip(),
            co_brand_on_cover=self._co_brand_on_cover.isChecked(),
            report_color_accent=self._report_color_accent.text().strip(),
            custom_footer_text=self._custom_footer_text.text().strip(),
            report_formats=self._report_formats.text().strip(),
            include_executive_summary=(
                self._include_executive_summary.isChecked()
            ),
            include_compliance_section=(
                self._include_compliance_section.isChecked()
            ),
            include_methodology_section=(
                self._include_methodology_section.isChecked()
            ),
            include_per_inverter_heatmap=(
                self._include_per_inverter_heatmap.isChecked()
            ),
            anonymize_for_marketing=self._anonymize_for_marketing.isChecked(),
            custom_sections=self._custom_sections.text().strip(),
            naming_convention=(
                self._naming_convention.text().strip()
                or "{site_slug}_{flight_date}_{deliverable_type}"
            ),
            override_iec_defaults=self._override_iec_defaults.isChecked(),
            site_access_notes=self._site_access_notes.text().strip(),
            preflight_notification_to=(
                self._preflight_notification_to.text().strip()
            ),
            notification_lead_time_h=int(
                self._notification_lead_time_h.value()
            ),
            airspace_coordination=(
                self._airspace_coordination.currentData() or "self"
            ),
            loto_required=self._loto_required.isChecked(),
            insurance_certificate_required=(
                self._insurance_certificate_required.isChecked()
            ),
            additional_insured=self._additional_insured.text().strip(),
            require_iec_62446_3=self._require_iec_62446_3.isChecked(),
            require_iea_pvps_t13_10=(
                self._require_iea_pvps_t13_10.isChecked()
            ),
            additional_standards=self._additional_standards.text().strip(),
            jurisdiction=self._jurisdiction.text().strip() or "USA",
            data_residency_required=(
                self._data_residency_required.text().strip()
            ),
            retention_period_years=int(self._retention_period_years.value()),
            onboarding_summary=self._onboarding_summary.toPlainText().strip(),
            known_pain_points=self._known_pain_points.toPlainText().strip(),
            buying_decision_driver=(
                self._buying_decision_driver.toPlainText().strip()
            ),
            nerc_cip_default=self._nerc_cip_default.currentData() or "",
            bay_id_convention=self._bay_id_convention.text().strip(),
            voltage_levels_kv=self._voltage_levels_kv.text().strip(),
            neta_inspection_class=(
                self._neta_inspection_class.currentData() or ""
            ),
        )

    def _validate(self, payload: CustomerPayload) -> str | None:
        if not payload.legal_name:
            return "Legal name is required."
        if not payload.slug:
            return "Slug is required."
        if not is_valid_slug(payload.slug):
            return (
                "Slug must be lowercase a–z, 0–9, hyphens (3–64 chars) and "
                "cannot be '_template'."
            )
        if self._mode_create and slug_exists(self._repo_root, payload.slug):
            return f"A customer with slug {payload.slug!r} already exists."
        if not payload.module_w_dc or payload.module_w_dc <= 0:
            return ("Module nameplate (W DC) is required: every MW and $ figure "
                    "multiplies by it — read it off the module datasheet "
                    "(Technical defaults tab).")
        return None

    def _on_save(self) -> None:
        payload = self.to_payload()
        err = self._validate(payload)
        if err is not None:
            self._status_label.setText(err)
            return
        try:
            save_customer(self._repo_root, payload)
        except (OSError, ValueError) as exc:
            self._status_label.setText(f"Save failed: {exc}")
            return
        self._status_label.setText("")
        self.customerSaved.emit(payload.slug)
        self.accept()

    # Test affordance ---------------------------------------------------
    def is_create_mode(self) -> bool:
        return self._mode_create
