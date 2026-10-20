from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tests.operator.conftest import make_synthetic_customer

from terranova_operator.screens.customer_form import CustomerFormDialog
from terranova_operator.services.customer_write import (
    customer_toml_path,
    load_payload,
)


def test_form_opens_in_create_mode(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert dialog.is_create_mode()
    assert dialog._slug.isReadOnly() is False
    assert dialog.windowTitle() == "New customer"


def test_legal_name_auto_derives_slug_in_create_mode(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Acme Energy Holdings")
    assert dialog._slug.text() == "acme-energy-holdings"


def test_user_edit_freezes_slug_auto_derivation(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Acme Energy")
    # Simulate the user editing the slug manually.
    dialog._slug.setText("my-acme")
    dialog._on_slug_user_edited("my-acme")
    dialog._legal_name.setText("Acme Energy Holdings, LLC")
    assert dialog._slug.text() == "my-acme"


def test_save_writes_customer_toml(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Save Path Co")
    dialog._total_capacity_mw.setValue(150.0)
    dialog._inspection_cadence.setCurrentIndex(1)  # semi-annual

    received: list[str] = []
    dialog.customerSaved.connect(received.append)
    dialog._on_save()

    assert received == ["save-path-co"]
    payload = load_payload(tmp_path, "save-path-co")
    assert payload is not None
    assert payload.legal_name == "Save Path Co"
    assert payload.total_capacity_mw == 150.0
    assert payload.inspection_cadence == "semi-annual"


def test_save_blocks_when_legal_name_missing(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._on_save()
    assert "Legal name is required" in dialog._status_label.text()
    assert not customer_toml_path(tmp_path, "").is_file()


def test_save_blocks_when_slug_collides_in_create(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Acme Original")
    # Slug auto-derives to "acme-original"; rewrite to collide.
    dialog._slug.setText("acme")
    dialog._on_save()
    assert "already exists" in dialog._status_label.text()


def test_edit_mode_locks_slug_and_loads_existing(qtbot, tmp_path):
    make_synthetic_customer(
        tmp_path,
        "acme",
        trade_name="Acme Energy",
        legal_name="Acme Holdings LLC",
        total_capacity_mw=200.0,
    )
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="acme")
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert not dialog.is_create_mode()
    assert dialog._slug.isReadOnly() is True
    assert dialog._legal_name.text() == "Acme Holdings LLC"
    assert dialog._trade_name.text() == "Acme Energy"
    assert dialog._total_capacity_mw.value() == 200.0


def test_edit_saves_back_with_updates(qtbot, tmp_path):
    make_synthetic_customer(
        tmp_path, "acme", legal_name="Original Name", total_capacity_mw=100.0
    )
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="acme")
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Updated Name")
    dialog._on_save()

    payload = load_payload(tmp_path, "acme")
    assert payload is not None
    assert payload.legal_name == "Updated Name"


# ---------------------------------------------------------------------------
# Activity tab
# ---------------------------------------------------------------------------


def test_activity_tab_present_in_both_modes(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    titles = [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())]
    assert "Activity" in titles


def test_activity_tab_empty_state_in_create_mode(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert "Save first" in dialog._activity_intro.text()
    assert dialog._activity_table.rowCount() == 0


def test_activity_tab_populates_from_audit_log_in_edit_mode(
    qtbot, tmp_path
):
    from terranova_operator.services.customer_write import save_customer, CustomerPayload

    # Save twice → one create + one edit event in the audit log.
    save_customer(
        tmp_path, CustomerPayload(slug="acme", legal_name="Original Name")
    )
    save_customer(
        tmp_path,
        CustomerPayload(slug="acme", legal_name="Renamed", total_capacity_mw=42.0),
    )

    dialog = CustomerFormDialog(tmp_path, slug_to_edit="acme")
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert dialog._activity_table.rowCount() == 2
    # Most-recent first → row 0 is the edit, row 1 is the create.
    assert dialog._activity_table.item(0, 1).text() == "customer.edited"
    assert dialog._activity_table.item(1, 1).text() == "customer.created"
    # Path label shows the audit-log file path.
    assert "audit_log.jsonl" in dialog._activity_path_label.text()


# ---------------------------------------------------------------------------
# §4-10 + substation tab parity — PR β (2026-06-14)
# ---------------------------------------------------------------------------


def test_form_has_all_section_tabs(qtbot, tmp_path):
    """Resolved 2026-06-14: one tab per wizard section. The full set
    is: Identity, Contacts, Portfolio, Technical, Economics, Branding
    & reports, Delivery, Operations, Compliance, Notes, Substation,
    Activity = 12 tabs."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    titles = [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())]
    expected = [
        "Identity", "Contacts", "Portfolio",
        "Technical", "Economics", "Branding & reports", "Delivery",
        "Operations", "Compliance", "Notes",
        "Substation", "Activity",
    ]
    assert titles == expected


def test_technical_defaults_round_trip(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Technical Co")
    dialog._mlpe_vendor.setText("Tigo")
    dialog._scada_platform.setText("Locus")
    dialog._module_w_dc.setValue(620.0)
    # Pick "single-axis" from the mounting combo
    for i in range(dialog._mounting.count()):
        if dialog._mounting.itemData(i) == "single-axis":
            dialog._mounting.setCurrentIndex(i)
            break
    dialog._on_save()

    payload = load_payload(tmp_path, "technical-co")
    assert payload is not None
    assert payload.mlpe_vendor == "Tigo"
    assert payload.scada_platform == "Locus"
    assert payload.module_w_dc == 620.0
    assert payload.mounting == "single-axis"


def test_economics_defaults_round_trip(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Econ Co")
    dialog._tariff_usd_per_kwh.setValue(0.068)
    dialog._specific_yield_kwh_per_kw.setValue(1950.0)
    dialog._performance_ratio.setValue(0.86)
    dialog._currency.setText("EUR")
    dialog._on_save()

    payload = load_payload(tmp_path, "econ-co")
    assert payload is not None
    assert payload.tariff_usd_per_kwh == 0.068
    assert payload.specific_yield_kwh_per_kw == 1950.0
    assert payload.performance_ratio == 0.86
    assert payload.currency == "EUR"


def test_branding_reports_round_trip(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Brand Co")
    dialog._logo_path.setText("logo.png")
    dialog._co_brand_on_cover.setChecked(False)
    dialog._report_color_accent.setText("#FF8800")
    dialog._report_formats.setText("pdf, xlsx, geojson")
    dialog._custom_sections.setText("Methodology, Glossary")
    dialog._anonymize_for_marketing.setChecked(True)
    dialog._override_iec_defaults.setChecked(True)
    dialog._on_save()

    payload = load_payload(tmp_path, "brand-co")
    assert payload is not None
    assert payload.logo_path == "logo.png"
    assert payload.co_brand_on_cover is False
    assert payload.report_color_accent == "#FF8800"
    assert payload.report_formats == "pdf, xlsx, geojson"
    assert payload.custom_sections == "Methodology, Glossary"
    assert payload.anonymize_for_marketing is True
    assert payload.override_iec_defaults is True


def test_branding_writes_formats_as_toml_array(qtbot, tmp_path):
    """The wizard projects report_formats as a TOML array, not a
    CSV string. A drift-guard would catch if the GUI silently wrote
    a string and broke wizard/GUI shape parity at the file level."""
    import tomllib
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Brand Shape Co")
    dialog._report_formats.setText("pdf, kml")
    dialog._on_save()
    with open(customer_toml_path(tmp_path, "brand-shape-co"), "rb") as f:
        doc = tomllib.load(f)
    assert doc["report_preferences"]["formats"] == ["pdf", "kml"]


def test_branding_writes_override_iec_under_severity_thresholds(
    qtbot, tmp_path,
):
    """The wizard puts override_iec_defaults under
    [severity_thresholds] (its own block), not under
    [report_preferences]. PR β preserves that placement so a
    GUI-saved file and a CLI-wizard-generated file have identical
    section structure."""
    import tomllib
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Severity Co")
    dialog._override_iec_defaults.setChecked(True)
    dialog._on_save()
    with open(customer_toml_path(tmp_path, "severity-co"), "rb") as f:
        doc = tomllib.load(f)
    assert doc["severity_thresholds"]["override_iec_defaults"] is True
    assert "override_iec_defaults" not in doc.get("report_preferences", {})


def test_operations_round_trip(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Ops Co")
    dialog._site_access_notes.setText("badge required at front gate")
    dialog._preflight_notification_to.setText("ops@customer.com")
    dialog._notification_lead_time_h.setValue(72)
    for i in range(dialog._airspace_coordination.count()):
        if dialog._airspace_coordination.itemData(i) == "customer-flightdesk":
            dialog._airspace_coordination.setCurrentIndex(i)
            break
    dialog._loto_required.setChecked(True)
    dialog._additional_insured.setText("Ops Co Operations LLC")
    dialog._on_save()

    payload = load_payload(tmp_path, "ops-co")
    assert payload is not None
    assert payload.site_access_notes == "badge required at front gate"
    assert payload.preflight_notification_to == "ops@customer.com"
    assert payload.notification_lead_time_h == 72
    assert payload.airspace_coordination == "customer-flightdesk"
    assert payload.loto_required is True
    assert payload.additional_insured == "Ops Co Operations LLC"


def test_compliance_round_trip(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Comp Co")
    dialog._require_iec_62446_3.setChecked(False)
    dialog._additional_standards.setText("UL 1703, NEC 690")
    dialog._jurisdiction.setText("EU")
    dialog._data_residency_required.setText("EU-only")
    dialog._retention_period_years.setValue(10)
    dialog._on_save()

    payload = load_payload(tmp_path, "comp-co")
    assert payload is not None
    assert payload.require_iec_62446_3 is False
    assert payload.additional_standards == "UL 1703, NEC 690"
    assert payload.jurisdiction == "EU"
    assert payload.data_residency_required == "EU-only"
    assert payload.retention_period_years == 10


def test_compliance_writes_additional_standards_as_toml_array(
    qtbot, tmp_path,
):
    import tomllib
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Std Co")
    dialog._additional_standards.setText("UL 1703, NEC 690")
    dialog._on_save()
    with open(customer_toml_path(tmp_path, "std-co"), "rb") as f:
        doc = tomllib.load(f)
    assert doc["compliance"]["additional_standards"] == ["UL 1703", "NEC 690"]


def test_notes_round_trip_multiline(qtbot, tmp_path):
    """Resolved 2026-06-14: QTextEdit for the three §10 fields so
    operators can paste paragraph-shaped notes from a call
    transcript. The text gets stripped on save."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Notes Co")
    dialog._onboarding_summary.setPlainText(
        "Two-paragraph summary.\nSecond paragraph with detail."
    )
    dialog._known_pain_points.setPlainText("Slow turnaround from vendor X")
    dialog._buying_decision_driver.setPlainText("data ownership")
    dialog._on_save()

    payload = load_payload(tmp_path, "notes-co")
    assert payload is not None
    assert "Two-paragraph summary" in payload.onboarding_summary
    assert "Second paragraph" in payload.onboarding_summary
    assert payload.known_pain_points == "Slow turnaround from vendor X"
    assert payload.buying_decision_driver == "data ownership"


# ---------------------------------------------------------------------------
# Substation defaults + NERC CIP gate
# ---------------------------------------------------------------------------


def test_substation_nerc_cip_blank_skips_toml_block(qtbot, tmp_path):
    """Resolved 2026-06-14: blank NERC CIP skips the
    [substation_defaults] block at save time (matches CLI wizard
    behavior)."""
    import tomllib
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Solar Only Co")
    # Default NERC CIP combo index = 0 = "(blank — skip block)"
    dialog._on_save()
    with open(customer_toml_path(tmp_path, "solar-only-co"), "rb") as f:
        doc = tomllib.load(f)
    assert "substation_defaults" not in doc


def test_substation_nerc_cip_set_writes_toml_block(qtbot, tmp_path):
    import tomllib
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._legal_name.setText("Substation Co")
    for i in range(dialog._nerc_cip_default.count()):
        if dialog._nerc_cip_default.itemData(i) == "BCSI":
            dialog._nerc_cip_default.setCurrentIndex(i)
            break
    dialog._on_save()
    with open(customer_toml_path(tmp_path, "substation-co"), "rb") as f:
        doc = tomllib.load(f)
    assert doc["substation_defaults"]["nerc_cip_default"] == "BCSI"


def test_substation_clearing_nerc_cip_removes_block(qtbot, tmp_path):
    """When the operator opens an edit of a customer with a previously
    set NERC CIP default, clears it, and saves, the
    [substation_defaults] block should be removed from the TOML so
    the file converges to the wizard's create-time shape."""
    import tomllib
    from terranova_operator.services.customer_write import (
        CustomerPayload, save_customer,
    )
    save_customer(
        tmp_path,
        CustomerPayload(
            slug="changing-co",
            legal_name="Changing Co",
            nerc_cip_default="CEII",
        ),
    )
    with open(customer_toml_path(tmp_path, "changing-co"), "rb") as f:
        before = tomllib.load(f)
    assert before["substation_defaults"]["nerc_cip_default"] == "CEII"

    dialog = CustomerFormDialog(tmp_path, slug_to_edit="changing-co")
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._nerc_cip_default.setCurrentIndex(0)  # blank
    dialog._on_save()

    with open(customer_toml_path(tmp_path, "changing-co"), "rb") as f:
        after = tomllib.load(f)
    assert "substation_defaults" not in after


def test_substation_nerc_cip_hint_is_visible(qtbot, tmp_path):
    """The ValidationHintWidget on the substation tab is always
    visible — it explains the 'leave blank if not applicable' policy
    so operators understand what a blank value means."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert dialog._nerc_cip_hint.is_visible() is True
    assert "Leave blank" in dialog._nerc_cip_hint.text()


# ---------------------------------------------------------------------------
# Drift-guard — every wizard PROMPT_CONTEXT key has a GUI field
# ---------------------------------------------------------------------------


def test_customer_form_field_parity(qtbot, tmp_path):
    """Every field in the wizard's PROMPT_CONTEXT (the canonical
    list of customer-onboarding questions) must have a corresponding
    attribute on :class:`CustomerPayload` so a wizard schema change
    can't silently outrun the GUI port. The mapping ensures the
    payload field's name matches the wizard's PROMPT_CONTEXT key
    1:1; the GUI form's :meth:`to_payload` populates the payload
    from the widgets, so a field present on the payload but missing
    from the form would fail one of the section round-trip tests
    above.

    Exception list: the slug + legal_name are wizard-side answers
    that map to GUI widgets with non-matching names (the wizard
    prompts for ``customer_name`` and derives the slug; the GUI
    has a slug + legal_name field directly)."""
    from dataclasses import fields
    from tnv.wizard.customer_defaults import PROMPT_CONTEXT
    from terranova_operator.services.customer_write import CustomerPayload

    payload_field_names = {f.name for f in fields(CustomerPayload)}
    # legal_name + slug are payload-side; wizard derives them from
    # `customer_name` (not in PROMPT_CONTEXT). Everything else must
    # round-trip name-for-name.
    expected_payload_fields = set(PROMPT_CONTEXT.keys())
    missing = expected_payload_fields - payload_field_names
    assert not missing, (
        f"CustomerPayload missing fields for wizard PROMPT_CONTEXT "
        f"keys: {sorted(missing)!r}. Add them to the payload + form "
        "or document why the GUI intentionally diverges."
    )


def test_legacy_customer_toml_loads_with_defaults(qtbot, tmp_path):
    """A pre-PR-β customer.toml (only sections 1, 2, 3, 7 — no
    technical/economics/branding/operations/compliance/notes blocks)
    should load into the GUI without crashing. Missing sections fall
    back to the wizard's documented defaults."""
    make_synthetic_customer(tmp_path, "legacy", legal_name="Legacy Co")
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="legacy")
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    # The new tab widgets are present + populated from defaults:
    assert dialog._module_technology.currentData() == "monocrystalline"
    assert dialog._tariff_usd_per_kwh.value() == pytest.approx(0.052)
    assert dialog._currency.text() == "USD"
    assert dialog._airspace_coordination.currentData() == "self"
    assert dialog._jurisdiction.text() == "USA"
    assert dialog._retention_period_years.value() == 7
    assert dialog._onboarding_summary.toPlainText() == ""
    assert dialog._nerc_cip_default.currentData() == ""


# ---------------------------------------------------------------------------
# ValidationHintWidget unit tests
# ---------------------------------------------------------------------------


def test_validation_hint_hidden_when_empty(qtbot):
    from terranova_operator.screens._hint_widget import ValidationHintWidget
    widget = ValidationHintWidget()
    qtbot.addWidget(widget)
    assert widget.is_visible() is False
    assert widget.text() == ""


def test_validation_hint_visible_when_initial_text_set(qtbot):
    from terranova_operator.screens._hint_widget import ValidationHintWidget
    widget = ValidationHintWidget("Heads-up: this is advisory.")
    qtbot.addWidget(widget)
    assert widget.is_visible() is True
    assert "advisory" in widget.text()


def test_validation_hint_show_then_clear(qtbot):
    from terranova_operator.screens._hint_widget import ValidationHintWidget
    widget = ValidationHintWidget()
    qtbot.addWidget(widget)
    widget.show_hint("First message")
    assert widget.is_visible() is True
    assert widget.text() == "First message"
    widget.show_hint("Replaced message")
    assert widget.text() == "Replaced message"
    widget.clear_hint()
    assert widget.is_visible() is False
    assert widget.text() == ""


def test_validation_hint_blank_text_clears(qtbot):
    """show_hint('') is equivalent to clear() so callers can route
    show_hint(maybe_text) without a conditional at every call site."""
    from terranova_operator.screens._hint_widget import ValidationHintWidget
    widget = ValidationHintWidget("initial")
    qtbot.addWidget(widget)
    widget.show_hint("   ")
    assert widget.is_visible() is False


# ---------------------------------------------------------------------------
# Stewardship NAICS callout — PR γ (2026-06-14)
#
# Reuses PR β's ValidationHintWidget on the Identity tab beneath the
# NAICS field. Hint text comes from tnv._stewardship.STEWARDSHIP_CALLOUT_TEXT
# so the CLI customer wizard + GUI customer form can't drift.
# ---------------------------------------------------------------------------


def test_naics_default_solar_has_no_stewardship_hint(qtbot, tmp_path):
    """The default NAICS (221114, Solar Electric Power Generation) is
    the platform's bread-and-butter modality — hint stays hidden so
    the operator doesn't see a stewardship warning on a normal solar
    onboarding."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert dialog._naics.text() == "221114"
    assert dialog._naics_stewardship_hint.is_visible() is False


def test_naics_blank_has_no_stewardship_hint(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._naics.setText("")
    assert dialog._naics_stewardship_hint.is_visible() is False


@pytest.mark.parametrize(
    "naics_code",
    [
        "211110",  # Oil + Gas Extraction
        "213111",  # Drilling Oil + Gas Wells
        "111110",  # Soybean Farming
        "112511",  # Finfish Farming + Fish Hatcheries
    ],
)
def test_naics_stewardship_prefixes_trigger_hint(qtbot, tmp_path, naics_code):
    """Each STEWARDSHIP_NAICS_PREFIXES entry (211 / 213 / 111 / 112)
    fires the hint regardless of the sub-code. Prefix-match is
    intentional per `tnv._stewardship.STEWARDSHIP_NAICS_PREFIXES`'s
    docstring — a small false-positive risk for non-O&G 213 sub-codes
    is acceptable since the callout is informational, not a block."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._naics.setText(naics_code)
    assert dialog._naics_stewardship_hint.is_visible() is True
    assert "stewardship mode" in dialog._naics_stewardship_hint.text()


@pytest.mark.parametrize(
    "naics_code",
    [
        "221114",  # Solar Electric Power Generation (platform default)
        "221122",  # Electric Power Distribution
        "237130",  # Power + Communication Line + Related Structures
        "541330",  # Engineering Services
    ],
)
def test_non_stewardship_naics_does_not_trigger_hint(
    qtbot, tmp_path, naics_code,
):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._naics.setText(naics_code)
    assert dialog._naics_stewardship_hint.is_visible() is False


def test_naics_hint_clears_when_operator_corrects_code(qtbot, tmp_path):
    """Typing a stewardship code + correcting it must clear the hint,
    not leave a stale message in place."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._naics.setText("211110")
    assert dialog._naics_stewardship_hint.is_visible() is True
    dialog._naics.setText("221114")
    assert dialog._naics_stewardship_hint.is_visible() is False


def test_naics_hint_loads_with_edit_mode_payload(qtbot, tmp_path):
    """An edit-mode load with a stewardship NAICS must surface the
    hint without the operator having to retype the field.
    `_populate` calls `self._naics.setText(payload.naics)` which
    fires textChanged → _on_naics_changed → sync."""
    make_synthetic_customer(tmp_path, "oilgas", legal_name="OilGas Co")
    # Overwrite the synthetic customer's NAICS to a stewardship code.
    customer_toml = tmp_path / "customers" / "oilgas" / "customer.toml"
    text = customer_toml.read_text(encoding="utf-8")
    customer_toml.write_text(
        text.replace('naics          = "221114"', 'naics          = "211110"'),
        encoding="utf-8",
    )

    dialog = CustomerFormDialog(tmp_path, slug_to_edit="oilgas")
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    assert dialog._naics.text() == "211110"
    assert dialog._naics_stewardship_hint.is_visible() is True


def test_gui_naics_hint_uses_canonical_text(qtbot, tmp_path):
    """Drift-guard: the hint text shown by the GUI must be literally
    `STEWARDSHIP_CALLOUT_TEXT` from `tnv._stewardship`. A future edit
    to the wizard's wording propagates to the GUI automatically;
    inlining the text in the form would break this."""
    from tnv._stewardship import STEWARDSHIP_CALLOUT_TEXT
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._module_w_dc.setValue(405.0)          # required; no default
    dialog._naics.setText("211110")
    assert dialog._naics_stewardship_hint.text() == STEWARDSHIP_CALLOUT_TEXT


def test_cli_wizard_uses_canonical_callout_text(tmp_path, capsys):
    """Drift-guard: the CLI customer wizard's NAICS-prompt callout
    must be sourced from `STEWARDSHIP_CALLOUT_TEXT`. Walks the wizard
    end-to-end with a stewardship NAICS and asserts the canonical
    text appears verbatim in the printed output."""
    import shutil
    from tnv._stewardship import STEWARDSHIP_CALLOUT_TEXT
    from tnv.wizard.customer import run_wizard

    # The wizard scaffolds new dirs by copying customers/_template;
    # set up a minimal one in tmp_path.
    template_src = Path(__file__).resolve().parents[2] / "customers" / "_template"
    template_dst = tmp_path / "customers" / "_template"
    shutil.copytree(template_src, template_dst)

    answers = iter([
        "y",          # accept derived slug
        "OilGas",     # legal_name
        "",           # trade_name
        "211110",     # naics — triggers callout
        "",           # master_agreement
        "n",          # nda_on_file
        "2026-06-14", # date_onboarded
    ])

    def _prompt(_msg: str) -> str:
        try:
            return next(answers)
        except StopIteration:
            # Every default accepted — except the nameplate, which has none.
            return "405" if "module_w_dc" in _msg else ""

    run_wizard(
        repo_root=tmp_path,
        customer_name="OilGas",
        prompt=_prompt,
    )
    out = capsys.readouterr().out
    assert STEWARDSHIP_CALLOUT_TEXT in out


def test_the_nameplate_opens_as_required_and_blocks_the_save(qtbot, tmp_path):
    """🔴 The spin box used to open at 550 W, and that number multiplied into
    every MW and $ figure of every customer whose datasheet nobody read."""
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert dialog._module_w_dc.value() == 0.0
    assert dialog._module_w_dc.specialValueText() == "required"
    dialog._legal_name.setText("No Nameplate Co")
    dialog._on_save()
    assert "Module nameplate (W DC) is required" in dialog._status_label.text()
    assert not customer_toml_path(tmp_path, "no-nameplate-co").is_file()
    dialog._module_w_dc.setValue(405.0)
    dialog._on_save()
    payload = load_payload(tmp_path, "no-nameplate-co")
    assert payload is not None and payload.module_w_dc == 405.0


def test_a_customer_file_without_a_nameplate_loads_as_required_not_550(qtbot, tmp_path):
    from tests.operator.conftest import make_synthetic_customer as _mk

    _mk(tmp_path, "legacy-co")                       # the synthetic file has no nameplate
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="legacy-co")
    qtbot.addWidget(dialog)
    assert dialog._module_w_dc.value() == 0.0 and dialog._module_w_dc.text() == "required"


def test_editing_a_legacy_customer_without_a_nameplate_is_blocked_until_one_is_typed(qtbot, tmp_path):
    """Edit mode too: a customer onboarded before the field was required
    cannot be re-saved without one — else every legacy file would keep
    pricing on nothing, and the form would be the one place that let it."""
    from tests.operator.conftest import make_synthetic_customer as _mk

    _mk(tmp_path, "legacy-co", legal_name="Legacy Co")
    before = customer_toml_path(tmp_path, "legacy-co").read_text(encoding="utf-8")
    dialog = CustomerFormDialog(tmp_path, slug_to_edit="legacy-co")
    qtbot.addWidget(dialog)
    dialog._on_save()                                   # the spin box untouched
    assert "Module nameplate (W DC) is required" in dialog._status_label.text()
    assert customer_toml_path(tmp_path, "legacy-co").read_text(encoding="utf-8") == before
    dialog._module_w_dc.setValue(405.0)
    dialog._on_save()
    assert load_payload(tmp_path, "legacy-co").module_w_dc == 405.0


def test_the_legal_name_is_checked_before_the_nameplate(qtbot, tmp_path):
    dialog = CustomerFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._on_save()                                   # both blank
    assert "Legal name is required" in dialog._status_label.text()
