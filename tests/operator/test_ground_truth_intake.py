from __future__ import annotations

"""Capturing the reference reading in the operator GUI.

The measurement is taken in the field, once, and cannot be re-taken after the
crew drives away — so the capture surface has to exist BEFORE the flight, and
every value the operator types has to reach `site.toml` intact. This is the
write half; `tests/test_ground_truth_reference.py` is the read half and the
customer-report half.

Two invariants carry most of the weight:

* **Unset stays unset.** 0 °C is a real temperature, so an untaken reading must
  round-trip as absent rather than as a fabricated 0.0 in the deliverable.
* **Populate must not emit `fieldChanged`.** Refreshing the method caveat on
  load originally did, which armed the 350 ms autosave and recreated
  `.intake-draft.toml` for an already-submitted site — caught here by #568's
  `test_opening_does_not_resurrect_a_draft` while this panel was being written.
"""

import tomllib
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.intake_panels.acquisition import (
    GROUND_TRUTH_TEMP_UNSET,
    AcquisitionPanel,
)
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    preview_site_toml,
    promote_to_site_toml,
)
from tnv.ground_truth import (
    METHOD_CONTACT,
    METHOD_IR_THERMOMETER,
    load_ground_truth,
)


def _panel(qtbot) -> AcquisitionPanel:
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    return panel


def _filled(qtbot) -> AcquisitionPanel:
    panel = _panel(qtbot)
    panel._ground_truth_temp.setValue(47.2)
    panel._ground_truth_target.setText("row 12, module 8")
    panel._ground_truth_time.setText("12:40")
    panel._ground_truth_instrument.setText("type-K contact probe")
    panel._ground_truth_method.setCurrentIndex(
        panel._ground_truth_method.findData(METHOD_CONTACT))
    return panel


# --------------------------------------------------------------------------- #
# Capture → draft → site.toml → back                                           #
# --------------------------------------------------------------------------- #


def test_the_reading_reaches_the_draft(qtbot):
    draft = IntakeDraft(short_id="s1")

    _filled(qtbot).apply_to_draft(draft)

    assert draft.ground_truth_temp_c == 47.2
    assert draft.ground_truth_target == "row 12, module 8"
    assert draft.ground_truth_time_local == "12:40"
    assert draft.ground_truth_instrument == "type-K contact probe"
    assert draft.ground_truth_method == METHOD_CONTACT


def test_the_reading_reaches_site_toml(qtbot, tmp_path):
    """🔴 The stranded-key failure mode (#555): a measurement that stops at the
    draft looks, to anyone reading the form, exactly like one that was
    recorded."""
    draft = IntakeDraft(short_id="s1", site_name="S", customer_slug="acme")
    _filled(qtbot).apply_to_draft(draft)
    (tmp_path / "sites" / "s1").mkdir(parents=True)

    promote_to_site_toml(tmp_path, draft)

    with open(tmp_path / "sites" / "s1" / "site.toml", "rb") as f:
        acq = tomllib.load(f)["acquisition"]
    reading = load_ground_truth(acq)
    assert reading is not None, "the reading did not survive promotion"
    assert reading.temp_c == 47.2
    assert reading.is_independent is True


def test_it_survives_a_reload(qtbot, tmp_path):
    """Load-edit-save must not degrade it — the operator will reopen this site
    to adjudicate, and a value that decays on reload is worse than one that was
    never captured."""
    from terranova_operator.services.intake_draft import load_submitted_site

    draft = IntakeDraft(short_id="s1", site_name="S", customer_slug="acme")
    _filled(qtbot).apply_to_draft(draft)
    (tmp_path / "sites" / "s1").mkdir(parents=True)
    promote_to_site_toml(tmp_path, draft)

    reloaded = load_submitted_site(tmp_path, "s1")

    assert reloaded.ground_truth_temp_c == 47.2
    assert reloaded.ground_truth_method == METHOD_CONTACT
    assert reloaded.ground_truth_target == "row 12, module 8"


def test_the_panel_repopulates_from_a_reloaded_draft(qtbot):
    panel = _panel(qtbot)

    panel.populate_from_draft(IntakeDraft(
        short_id="s1", ground_truth_temp_c=31.5,
        ground_truth_method=METHOD_IR_THERMOMETER,
        ground_truth_target="row 3, module 1"))

    assert panel._ground_truth_temp.value() == pytest.approx(31.5)
    assert panel._ground_truth_method.currentData() == METHOD_IR_THERMOMETER
    assert panel._ground_truth_target.text() == "row 3, module 1"


# --------------------------------------------------------------------------- #
# Unset stays unset                                                            #
# --------------------------------------------------------------------------- #


def test_an_untaken_reading_writes_nothing(qtbot, tmp_path):
    """🔑 Absent is honest. Writing 0.0 would put a measurement that was never
    made into the customer's conditions table."""
    draft = IntakeDraft(short_id="s1", site_name="S", customer_slug="acme")
    _panel(qtbot).apply_to_draft(draft)

    assert draft.ground_truth_temp_c is None
    doc = preview_site_toml(tmp_path, draft)
    assert "ground_truth_temp_c" not in doc["acquisition"]
    assert load_ground_truth(doc["acquisition"]) is None


def test_the_unset_sentinel_is_below_absolute_zero(qtbot):
    """Guards the sentinel choice itself: it must be a value no thermometer can
    ever produce, or a real reading would silently read as "not taken"."""
    assert GROUND_TRUTH_TEMP_UNSET < -273.15
    panel = _panel(qtbot)
    assert panel._ground_truth_temp.value() == pytest.approx(GROUND_TRUTH_TEMP_UNSET)


def test_an_untouched_form_does_not_fabricate_a_sun_elevation(qtbot, tmp_path):
    """🔴 THE SIBLING DEFECT, found by the test above failing and fixed here.

    A `QDoubleSpinBox` starts at 0.0, NOT at its minimum. `sun_elevation_deg`
    was given the same optional-None design for the same reason — 0° is a real
    elevation (horizon) — but the widget was never initialised to its sentinel,
    so an untouched form wrote `sun_elevation_deg = 0.0` to every GUI-created
    site. `setSpecialValueText` never showed either, because it renders only AT
    the minimum.

    The consequence is worse than a missing value: the IEC gate floors at 30°,
    so the run failed with "sun elevation 0.0° < IEC §6.2 minimum 30°" — a
    measurement that was never taken, reported as one that was taken and was
    bad. There is a separate, correctly-worded "not recorded" failure for the
    absent case, and this bug routed around it.
    """
    draft = IntakeDraft(short_id="s1")

    _panel(qtbot).apply_to_draft(draft)

    assert draft.sun_elevation_deg is None
    assert "sun_elevation_deg" not in preview_site_toml(tmp_path, draft)["acquisition"]


def test_an_untouched_spin_reads_as_not_captured(qtbot):
    """Pins the mechanism, not just the symptom: the special text is what tells
    the operator nothing has been entered, and it only renders at the minimum."""
    panel = _panel(qtbot)

    assert panel._sun_elevation.text() == "not captured"
    assert panel._ground_truth_temp.text() == "not taken"


def test_zero_celsius_is_kept(qtbot, tmp_path):
    panel = _panel(qtbot)
    panel._ground_truth_temp.setValue(0.0)
    draft = IntakeDraft(short_id="s1")

    panel.apply_to_draft(draft)

    assert draft.ground_truth_temp_c == 0.0
    assert preview_site_toml(tmp_path, draft)["acquisition"][
        "ground_truth_temp_c"] == 0.0


# --------------------------------------------------------------------------- #
# The caveat is shown while the operator can still act on it                   #
# --------------------------------------------------------------------------- #


def test_an_ir_gun_is_warned_about_at_entry(qtbot):
    """🔑 The one moment the warning can change anything is while the operator is
    standing in the array with both instruments. A footnote in a report read
    weeks later cannot make them pick up the contact probe."""
    panel = _panel(qtbot)
    panel._ground_truth_temp.setValue(47.2)

    panel._ground_truth_method.setCurrentIndex(
        panel._ground_truth_method.findData(METHOD_IR_THERMOMETER))

    note = panel._ground_truth_note.text()
    assert "emissivity" in note
    assert "contact probe" in note


def test_a_contact_reading_is_confirmed_as_independent(qtbot):
    panel = _filled(qtbot)

    assert "Independent" in panel._ground_truth_note.text()


def test_no_note_until_a_reading_is_entered(qtbot):
    """Nothing taken, nothing to caveat — an unprompted warning on an untouched
    form is noise the operator learns to ignore."""
    assert _panel(qtbot)._ground_truth_note.text() == ""


def test_a_reloaded_ir_reading_still_carries_its_warning(qtbot):
    """The number and its caveat must not get separated by a reload."""
    panel = _panel(qtbot)

    panel.populate_from_draft(IntakeDraft(
        short_id="s1", ground_truth_temp_c=31.5,
        ground_truth_method=METHOD_IR_THERMOMETER))

    assert "emissivity" in panel._ground_truth_note.text()


def test_populating_does_not_report_a_field_change(qtbot):
    """🔴 REGRESSION GUARD, and it fired for real while this panel was written.
    Refreshing the caveat on load emitted `fieldChanged`, which arms the intake
    autosave — recreating `.intake-draft.toml` for an already-submitted site so
    it reappears forever under "Continue a draft". Populate updates the label;
    only an operator edit reports a change."""
    panel = _panel(qtbot)
    seen: list[int] = []
    panel.fieldChanged.connect(lambda: seen.append(1))

    panel.populate_from_draft(IntakeDraft(
        short_id="s1", ground_truth_temp_c=31.5,
        ground_truth_method=METHOD_IR_THERMOMETER))

    assert seen == [], "populate emitted fieldChanged"


def test_an_operator_edit_does_report_a_field_change(qtbot):
    """Guards the guard: suppressing the signal entirely would stop the reading
    ever being autosaved, losing it to a crash before Submit."""
    panel = _panel(qtbot)
    seen: list[int] = []
    panel.fieldChanged.connect(lambda: seen.append(1))

    panel._ground_truth_temp.setValue(47.2)

    assert seen, "an operator edit was not reported"
