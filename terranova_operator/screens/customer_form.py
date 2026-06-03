from __future__ import annotations

"""Customer create / edit modal dialog.

QTabWidget with four tabs (Identity / Contacts / Portfolio / Delivery)
that map 1:1 onto the sections in
``customers/_template/customer.toml`` that the operator wants to
manage through the UI. Other sections (technical_defaults,
economics_defaults, branding, report_preferences, severity_thresholds,
operations, compliance, notes) stay TOML-editable; the form's save
path preserves them via
:func:`terranova_operator.services.customer_write.save_customer`.

Slug field auto-derives from legal_name as the user types until the
user manually edits it (after which the slug "sticks" and is no
longer auto-rewritten). On Save, the form validates slug format and
checks for collisions when in create mode. Required fields:
legal_name + slug.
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
    QVBoxLayout,
    QWidget,
)

from terranova_operator.services.customer_audit_view import build_activity_rows
from terranova_operator.services.customer_write import (
    CADENCE_CHOICES,
    DELIVERY_METHOD_CHOICES,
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
        self._build_delivery_tab()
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
