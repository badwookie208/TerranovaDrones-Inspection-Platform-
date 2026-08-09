"""The RTK card in the intake panel (G8 β3c).

⭐ THE TEST THAT MATTERS IS `test_switching_base_station_clears_the_confirmation`.

The catalog offers a `typical_antenna_height_m` PREFILL. The confirmation tick is
the whole difference between a number the operator affirmed for THIS setup and
one that was merely shown to them. If the tick survives a change of station or a
change of number, a prefill ships wearing an affirmation nobody made — the
"prefill laundered into a measurement" failure this entire arc exists to prevent,
and the same family as #571 (a fabricated sun elevation), #590 and #591 (a config
constant printed in a column headed *measured*).

⚠️ These drive real widgets. "Untested" means nobody has ever RUN it — the GUI
audit lesson, where sending a real key event turned a coverage finding into a
live consent bypass.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from terranova_operator.screens.intake_panels.acquisition import (  # noqa: E402
    AcquisitionPanel,
)
from terranova_operator.services.basestations import (  # noqa: E402
    save_basestation,
)
from terranova_operator.services.intake_draft import IntakeDraft  # noqa: E402
from tnv.basestation_profiles import BasestationProfile  # noqa: E402
from tnv.rtk_setup import SOURCE_LOCAL_BASE, SOURCE_NTRIP  # noqa: E402


@pytest.fixture
def panel(qtbot, tmp_path, monkeypatch):
    """A panel whose catalog is a throwaway directory with two stations."""
    save_basestation(repo_root=tmp_path, is_new=True, profile=BasestationProfile(
        serial="BS-A", model="DJI D-RTK 2", display_name="Yellow",
        typical_antenna_height_m=1.80,
    ))
    save_basestation(repo_root=tmp_path, is_new=True, profile=BasestationProfile(
        serial="BS-B", model="Emlid Reach RS2", display_name="Blue",
        typical_antenna_height_m=2.10,
    ))
    monkeypatch.setattr(
        "terranova_operator.services.config.locate_repo_root",
        lambda *a, **k: tmp_path,
    )
    p = AcquisitionPanel()
    qtbot.addWidget(p)
    return p


def _pick(panel, serial):
    idx = panel._basestation_picker.findData(serial)
    assert idx >= 0, f"{serial} not in the picker"
    panel._basestation_picker.setCurrentIndex(idx)


def _source(panel, value):
    idx = panel._rtk_source.findData(value)
    assert idx >= 0
    panel._rtk_source.setCurrentIndex(idx)


# --------------------------------------------------------------------------- #
# ⭐ The confirmation cannot outlive what it affirmed                           #
# --------------------------------------------------------------------------- #


def test_switching_base_station_clears_the_confirmation(panel):
    """⭐ THE POINT OF THE WHOLE ARC. Confirm A's height, switch to B — B's
    prefill must NOT inherit A's affirmation."""
    _source(panel, SOURCE_LOCAL_BASE)
    _pick(panel, "BS-A")
    panel._rtk_height_confirmed.setChecked(True)
    assert panel._rtk_height_confirmed.isChecked()

    _pick(panel, "BS-B")
    assert not panel._rtk_height_confirmed.isChecked(), (
        "the tick survived a change of base station — B's prefill would ship "
        "wearing A's confirmation"
    )


def test_editing_the_height_clears_the_confirmation(panel):
    """The tick means "I measured THIS number". Editing after ticking would
    leave an affirmation attached to a value nobody affirmed, so the tick has to
    be the last act."""
    _source(panel, SOURCE_LOCAL_BASE)
    _pick(panel, "BS-A")
    panel._rtk_height_confirmed.setChecked(True)

    panel._rtk_height_spin.setValue(1.95)
    assert not panel._rtk_height_confirmed.isChecked()


def test_picking_a_station_prefills_its_typical_height(panel):
    _source(panel, SOURCE_LOCAL_BASE)
    _pick(panel, "BS-B")
    assert panel._rtk_height_spin.value() == pytest.approx(2.10)
    # ...and the prefill is NOT confirmed by arriving.
    assert not panel._rtk_height_confirmed.isChecked()


def test_a_station_with_no_prefill_leaves_the_height_alone(panel, tmp_path):
    save_basestation(repo_root=tmp_path, is_new=True, profile=BasestationProfile(
        serial="BS-C", model="Other",
    ))
    panel._basestation_picker.clear()
    panel._basestation_picker.addItem("(none — hand-edit below)", "")
    panel._populate_basestation_picker()
    _source(panel, SOURCE_LOCAL_BASE)
    panel._rtk_height_spin.setValue(1.5)
    _pick(panel, "BS-C")
    # 0.0 in the catalog means "no prefill", so it must not overwrite with 0.
    assert panel._rtk_height_spin.value() == pytest.approx(1.5)


# --------------------------------------------------------------------------- #
# NTRIP has no local antenna                                                   #
# --------------------------------------------------------------------------- #


def test_ntrip_disables_the_antenna_fields(panel):
    """Disabled, not merely ignored: asking for a number that means nothing
    trains operators to type one, and a typed number is indistinguishable from a
    measured one later."""
    _source(panel, SOURCE_NTRIP)
    assert not panel._rtk_height_spin.isEnabled()
    assert not panel._rtk_height_confirmed.isEnabled()
    assert not panel._basestation_picker.isEnabled()


def test_local_base_enables_them_again(panel):
    _source(panel, SOURCE_NTRIP)
    _source(panel, SOURCE_LOCAL_BASE)
    assert panel._rtk_height_spin.isEnabled()
    assert panel._rtk_height_confirmed.isEnabled()


def test_the_default_source_is_not_recorded(panel):
    """🔑 FAILS CLOSED. Most flights will never touch this card, and the default
    must not assert an RTK claim."""
    assert panel._rtk_source.currentData() == ""


# --------------------------------------------------------------------------- #
# Draft round trip through the widgets                                         #
# --------------------------------------------------------------------------- #


def test_apply_to_draft_writes_what_the_operator_entered(panel):
    _source(panel, SOURCE_LOCAL_BASE)
    _pick(panel, "BS-A")
    panel._rtk_height_spin.setValue(1.842)
    panel._rtk_height_confirmed.setChecked(True)
    panel._rtk_survey.setText("2h static observation")

    draft = IntakeDraft(short_id="x")
    panel.apply_to_draft(draft)
    assert draft.rtk_correction_source == SOURCE_LOCAL_BASE
    assert draft.rtk_basestation_serial == "BS-A"
    assert draft.rtk_antenna_height_m == pytest.approx(1.842)
    assert draft.rtk_antenna_height_confirmed is True
    assert draft.rtk_survey_method == "2h static observation"


def test_an_untouched_card_records_nothing(panel):
    """⚠️ THE #571 SHAPE, HANDLED. An untouched spin box sits at 0.00, which is
    the not-recorded sentinel — so it must produce None, not a claim that the
    antenna sat at its own ground point."""
    draft = IntakeDraft(short_id="x")
    panel.apply_to_draft(draft)
    assert draft.rtk_antenna_height_m is None
    assert draft.rtk_antenna_height_confirmed is False
    assert draft.rtk_correction_source == ""


def test_a_confirmation_without_a_height_is_not_recorded(panel):
    """A tick with nothing behind it describes nothing."""
    _source(panel, SOURCE_LOCAL_BASE)
    panel._rtk_height_confirmed.setChecked(True)
    draft = IntakeDraft(short_id="x")
    panel.apply_to_draft(draft)
    assert draft.rtk_antenna_height_m is None
    assert draft.rtk_antenna_height_confirmed is False


def test_populate_from_draft_restores_without_unticking(panel):
    """⚠️ Restoring a saved draft must not trip the clearing handlers — a reload
    that silently unticked a REAL confirmation would be its own data-loss bug,
    and the same shape as the autosave wipes fixed in #570/#574."""
    draft = IntakeDraft(
        short_id="x",
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_basestation_serial="BS-A",
        rtk_antenna_height_m=1.842,
        rtk_antenna_height_confirmed=True,
        rtk_survey_method="known monument",
    )
    panel.populate_from_draft(draft)
    assert panel._rtk_height_confirmed.isChecked(), (
        "reloading a saved draft cleared a real confirmation"
    )
    assert panel._rtk_height_spin.value() == pytest.approx(1.842)
    assert panel._basestation_picker.currentData() == "BS-A"

    out = IntakeDraft(short_id="x")
    panel.apply_to_draft(out)
    assert out.rtk_antenna_height_confirmed is True
