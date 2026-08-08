from __future__ import annotations

"""Customer & Site intake panel.

Picks the customer + site short id + inspection vertical. The site
short id is the persistence key for the whole draft, so this panel
runs first in the sub-nav and the shell prompts the operator to
pick / type one before the other panels become editable.
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QButtonGroup,
    QVBoxLayout,
)

from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.customers import (
    load_customers,
    load_sites,
    sites_for_customer,
)
from terranova_operator.services.intake_draft import IntakeDraft


_VERTICALS = (
    ("solar", "Solar PV thermography"),
    ("methane", "Methane (OGI / TDLAS)"),
    ("substation", "Substation"),
    ("agriculture", "Agriculture"),
)


class CustomerSitePanel(IntakePanelBase):
    section_title = "Customer & Site"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._suspend_signals = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self._customer_picker = QComboBox(card)
        self._customer_picker.setObjectName("intakeCustomerPicker")
        self._customer_picker.setMinimumWidth(280)
        self._customer_picker.currentIndexChanged.connect(self._on_customer_changed)

        self._site_picker = QComboBox(card)
        self._site_picker.setObjectName("intakeSitePicker")
        self._site_picker.setEditable(True)
        self._site_picker.setMinimumWidth(280)
        self._site_picker.lineEdit().textEdited.connect(self._on_field_changed)
        self._site_picker.currentIndexChanged.connect(self._on_site_index_changed)

        self._site_name_edit = QLineEdit(card)
        self._site_name_edit.setObjectName("intakeSiteNameEdit")
        self._site_name_edit.textChanged.connect(self._on_field_changed)

        self._capacity_spin = QDoubleSpinBox(card)
        self._capacity_spin.setObjectName("intakeCapacitySpin")
        self._capacity_spin.setRange(0.0, 100000.0)
        self._capacity_spin.setDecimals(2)
        self._capacity_spin.setSuffix(" MW")
        self._capacity_spin.valueChanged.connect(self._on_field_changed)

        self._location_edit = QLineEdit(card)
        self._location_edit.setObjectName("intakeLocationEdit")
        self._location_edit.setPlaceholderText("e.g. Permian Basin, Reeves County, TX")
        self._location_edit.textChanged.connect(self._on_field_changed)

        form.addRow("Customer", self._customer_picker)
        form.addRow("Site short id", self._site_picker)
        form.addRow("Site name", self._site_name_edit)
        form.addRow("Capacity", self._capacity_spin)
        form.addRow("Location", self._location_edit)

        card_layout.addLayout(form)

        # Vertical radios
        vertical_label = QLabel("Vertical", card)
        vertical_label.setObjectName("fieldLabel")
        card_layout.addWidget(vertical_label)

        self._vertical_group = QButtonGroup(self)
        self._vertical_buttons: dict[str, QRadioButton] = {}
        vertical_row = QHBoxLayout()
        for key, label in _VERTICALS:
            btn = QRadioButton(label, card)
            btn.setObjectName(f"intakeVertical_{key}")
            btn.toggled.connect(self._on_field_changed)
            self._vertical_group.addButton(btn)
            self._vertical_buttons[key] = btn
            vertical_row.addWidget(btn)
        vertical_row.addStretch(1)
        card_layout.addLayout(vertical_row)
        self._vertical_buttons["solar"].setChecked(True)

        layout.addWidget(card)
        layout.addStretch(1)

        self._customers = load_customers(self._repo_root)
        self._all_sites = load_sites(self._repo_root)
        self._populate_customer_picker()

    # ------------------------------------------------------------------
    # population
    # ------------------------------------------------------------------

    def _populate_customer_picker(self) -> None:
        self._customer_picker.blockSignals(True)
        self._customer_picker.clear()
        self._customer_picker.addItem("(select a customer)", "")
        for customer in self._customers:
            self._customer_picker.addItem(customer.display_name, customer.slug)
        self._customer_picker.blockSignals(False)

    def reload_reference_data(self) -> None:
        """Re-read customers + sites from disk, keeping the operator's choice.

        🔴 The pickers were populated ONCE, in `__init__`, and `MainWindow` builds
        every screen at startup and never rebuilt them. So a customer added on
        the Customers screen did not exist as far as intake was concerned until
        the whole application was restarted — and the operator has no reason to
        suspect that, because the record is plainly there on the other screen.

        ⚠️ PRESERVING THE SELECTION IS THE POINT, not a nicety. This runs on every
        entry to the screen, so a reload that reset the picker would silently
        drop the customer an operator had already chosen mid-intake — turning a
        stale-list annoyance into a data-loss bug. The slug is captured before
        the rebuild and restored after; a customer that has since been deleted
        simply no longer matches, which is honest.
        """
        keep_slug = self._customer_picker.currentData() or ""
        # The site picker is EDITABLE — the operator types a new short_id into
        # it — so its value is the text, not a data role. Capturing currentData
        # here would silently discard a short_id being typed for a site that
        # does not exist yet, which is every new inspection.
        keep_site_text = self._site_picker.currentText()

        self._customers = load_customers(self._repo_root)
        self._all_sites = load_sites(self._repo_root)
        self._populate_customer_picker()

        if keep_slug:
            index = self._customer_picker.findData(keep_slug)
            if index >= 0:
                self._customer_picker.blockSignals(True)
                self._customer_picker.setCurrentIndex(index)
                self._customer_picker.blockSignals(False)
        self._refresh_site_picker(keep_slug)
        self._site_picker.blockSignals(True)
        self._site_picker.setEditText(keep_site_text)
        self._site_picker.blockSignals(False)

    def set_customer_slug(self, slug: str) -> None:
        """Pre-select the customer picker without touching any other
        field. Used by the Sites screen's "New inspection…" button so
        the operator doesn't have to re-pick the customer they just
        came from. If the slug doesn't match a loaded customer this
        is a no-op."""
        for index in range(self._customer_picker.count()):
            if self._customer_picker.itemData(index) == slug:
                self._customer_picker.setCurrentIndex(index)
                # currentIndexChanged fires _on_customer_changed which
                # refreshes the site list and emits fieldChanged.
                return

    def _refresh_site_picker(self, customer_slug: str) -> None:
        self._site_picker.blockSignals(True)
        prior_text = self._site_picker.currentText()
        self._site_picker.clear()
        if customer_slug:
            for site in sites_for_customer(self._all_sites, customer_slug):
                self._site_picker.addItem(site.short_id, site.short_id)
        self._site_picker.setEditText(prior_text)
        self._site_picker.blockSignals(False)

    # ------------------------------------------------------------------
    # signals
    # ------------------------------------------------------------------

    def _on_customer_changed(self, _index: int) -> None:
        if self._suspend_signals:
            return
        slug = self._customer_picker.currentData() or ""
        self._refresh_site_picker(slug)
        self.fieldChanged.emit()

    def _on_site_index_changed(self, _index: int) -> None:
        if self._suspend_signals:
            return
        # When a known site is picked, prefill site_name/capacity/location
        # from the matching Site dataclass.
        slug = self._customer_picker.currentData() or ""
        short_id = self._site_picker.currentText()
        if slug:
            for site in sites_for_customer(self._all_sites, slug):
                if site.short_id == short_id:
                    self._suspend_signals = True
                    self._site_name_edit.setText(site.name)
                    self._capacity_spin.setValue(float(site.capacity_mw))
                    self._location_edit.setText(site.location)
                    self._suspend_signals = False
                    break
        self.fieldChanged.emit()

    def _on_field_changed(self, *_args) -> None:
        if self._suspend_signals:
            return
        self.fieldChanged.emit()

    # ------------------------------------------------------------------
    # IntakePanelBase contract
    # ------------------------------------------------------------------

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._suspend_signals = True
        # Customer
        for i in range(self._customer_picker.count()):
            if self._customer_picker.itemData(i) == draft.customer_slug:
                self._customer_picker.setCurrentIndex(i)
                break
        self._refresh_site_picker(draft.customer_slug)

        if draft.short_id:
            self._site_picker.setEditText(draft.short_id)
        self._site_name_edit.setText(draft.site_name)
        self._capacity_spin.setValue(float(draft.capacity_mw))
        self._location_edit.setText(draft.location)

        vertical = draft.vertical or "solar"
        if vertical in self._vertical_buttons:
            self._vertical_buttons[vertical].setChecked(True)
        self._suspend_signals = False

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        draft.customer_slug = self._customer_picker.currentData() or ""
        # Capture the human-readable display name for offline rendering.
        text = self._customer_picker.currentText()
        draft.customer_name = "" if text == "(select a customer)" else text
        draft.short_id = self._site_picker.currentText().strip()
        draft.site_name = self._site_name_edit.text().strip()
        draft.capacity_mw = float(self._capacity_spin.value())
        draft.location = self._location_edit.text().strip()
        for key, btn in self._vertical_buttons.items():
            if btn.isChecked():
                draft.vertical = key
                break
