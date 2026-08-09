"""Base stations screen + form (G8 β2b).

⭐ THE TEST THAT MATTERS MOST IS `test_selection_survives_sorting`. The table
sorts, so a view row and a source row diverge the moment a header is clicked.
#577 fixed exactly this bug elsewhere in the app, where a sort proxy made a
row-index accessor return the NEIGHBOURING record — here that would decommission
the wrong base station. β2a's model test proved the two row-spaces genuinely
diverge; this proves the screen resolves through the proxy.

⚠️ These drive real widgets rather than asserting on construction. "Untested"
means nobody has ever RUN it — the lesson from the GUI audit, where sending a
real key event turned a coverage finding into a live consent bypass.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QDialogButtonBox, QMessageBox  # noqa: E402

from terranova_operator.models.basestation_model import (  # noqa: E402
    COLUMN_SERIAL,
)
from terranova_operator.screens.basestation_form import (  # noqa: E402
    PREFILL_HINT,
    BasestationFormDialog,
)
from terranova_operator.screens.basestations import (  # noqa: E402
    BasestationsScreen,
)
from terranova_operator.services.basestations import (  # noqa: E402
    save_basestation,
)
from tnv.basestation_profiles import (  # noqa: E402
    BasestationProfile,
    load_profiles,
)


def _seed(repo_root, *profiles):
    for p in profiles:
        save_basestation(repo_root=repo_root, profile=p, is_new=True)


def _p(serial, **kw):
    return BasestationProfile(
        serial=serial, model=kw.pop("model", "DJI D-RTK 2"), **kw
    )


# --------------------------------------------------------------------------- #
# Screen basics                                                                #
# --------------------------------------------------------------------------- #


def test_an_empty_catalog_shows_actionable_empty_state(qtbot, tmp_path):
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    text = screen._status.text()
    assert "New base station" in text, text
    # No file paths in operator-facing copy.
    assert ".toml" not in text and "config/" not in text, text


def test_the_footer_counts_active_and_decommissioned(qtbot, tmp_path):
    _seed(tmp_path, _p("A"), _p("B"), _p("C", decommissioned_at_utc="2026-01-01"))
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen._status.text() == "2 active, 1 decommissioned"


def test_refresh_picks_up_an_external_edit(qtbot, tmp_path):
    """The screen is stateless across refreshes — a hand-edit or CLI change
    appears without a file watcher."""
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 0

    _seed(tmp_path, _p("LATER"))
    screen.refresh()
    assert screen.model().rowCount() == 1


def test_action_buttons_start_disabled_with_no_selection(qtbot, tmp_path):
    _seed(tmp_path, _p("A"))
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    screen._table.clearSelection()
    screen._table.setCurrentIndex(screen._table.model().index(-1, -1))
    screen._refresh_action_enabled()
    assert not screen._edit_btn.isEnabled()
    assert not screen._decommission_btn.isEnabled()


def test_decommission_is_disabled_for_an_already_retired_record(qtbot, tmp_path):
    """Disabled rather than erroring: the service would reject it anyway, but an
    alarming dialog for a no-op intent is worse than a greyed button."""
    _seed(tmp_path, _p("RETIRED", decommissioned_at_utc="2026-01-01"))
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    screen._table.setCurrentIndex(screen._table.model().index(0, 0))
    screen._refresh_action_enabled()
    assert screen._edit_btn.isEnabled()
    assert not screen._decommission_btn.isEnabled()


# --------------------------------------------------------------------------- #
# ⭐ The sort-proxy hazard                                                      #
# --------------------------------------------------------------------------- #


def test_selection_survives_sorting(qtbot, tmp_path):
    """⭐ THE #577 SHAPE. Insertion order Z, A, M; sorting ascending puts A at
    view row 0 while SOURCE row 0 is still Z. Selecting view row 0 must resolve
    to A. Without mapToSource() this returns Z — and Decommission would retire
    the wrong base station."""
    _seed(tmp_path, _p("Z"), _p("A"), _p("M"))
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)

    screen._table.sortByColumn(COLUMN_SERIAL, Qt.SortOrder.AscendingOrder)
    view_row_0 = screen._table.model().data(
        screen._table.model().index(0, COLUMN_SERIAL),
        Qt.ItemDataRole.DisplayRole,
    )
    assert view_row_0 == "A", "the view did not sort; this test proves nothing"
    # Source row 0 is still the insertion-order first record.
    assert screen.model().basestation_at(0).serial == "Z"

    screen._table.setCurrentIndex(screen._table.model().index(0, 0))
    assert screen.selected_basestation().serial == "A", (
        "selection resolved against the SOURCE row — an action would hit the "
        "wrong base station"
    )


def test_filtering_also_resolves_through_the_proxy(qtbot, tmp_path):
    """Same hazard from the other direction: a filter changes which records the
    view holds at all."""
    _seed(tmp_path, _p("AAA"), _p("BBB"), _p("CCC"))
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)

    screen._filter.setText("CCC")
    assert screen._table.model().rowCount() == 1
    screen._table.setCurrentIndex(screen._table.model().index(0, 0))
    assert screen.selected_basestation().serial == "CCC"


# --------------------------------------------------------------------------- #
# Form                                                                         #
# --------------------------------------------------------------------------- #


def test_the_form_saves_a_new_record(qtbot, tmp_path):
    dialog = BasestationFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("NEW-1")
    dialog._model.setCurrentIndex(dialog._model.findText("Emlid Reach RS2"))
    dialog._display_name.setText("Yellow tripod")
    dialog._on_save()

    saved = load_profiles(tmp_path)
    assert [p.serial for p in saved] == ["NEW-1"]
    assert saved[0].model == "Emlid Reach RS2"
    assert saved[0].display_name == "Yellow tripod"


def test_a_blank_serial_is_refused_without_closing_the_dialog(qtbot, tmp_path):
    dialog = BasestationFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("   ")
    dialog._on_save()
    assert "Serial is required" in dialog._status_label.text()
    assert load_profiles(tmp_path) == []


def test_a_duplicate_serial_surfaces_in_the_status_label(qtbot, tmp_path):
    """The service raises; the dialog must SHOW it rather than crash or close
    silently."""
    _seed(tmp_path, _p("DUP"))
    dialog = BasestationFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("DUP")
    dialog._on_save()
    assert "already in use" in dialog._status_label.text()


def test_edit_mode_locks_the_serial(qtbot, tmp_path):
    """🔑 Re-assigning the primary key mid-life would silently change the
    identity of every audit record and flight pointing at the old serial."""
    _seed(tmp_path, _p("LOCKED", display_name="before"))
    dialog = BasestationFormDialog(tmp_path, serial_to_edit="LOCKED")
    qtbot.addWidget(dialog)
    assert dialog._serial.isReadOnly()
    assert dialog._serial.text() == "LOCKED"


def test_edit_preserves_the_decommissioned_stamp(qtbot, tmp_path):
    """⚠️ Editing a retired record (updating notes for the audit trail) must not
    silently re-activate it."""
    _seed(tmp_path, _p("OLD", decommissioned_at_utc="2026-01-01"))
    dialog = BasestationFormDialog(tmp_path, serial_to_edit="OLD")
    qtbot.addWidget(dialog)
    dialog._notes.setPlainText("sold to a contractor")
    dialog._on_save()

    saved = load_profiles(tmp_path)[0]
    assert saved.decommissioned_at_utc == "2026-01-01", "record was reactivated"
    assert saved.notes == "sold to a contractor"


# --------------------------------------------------------------------------- #
# ⚠️ The prefill must announce itself                                          #
# --------------------------------------------------------------------------- #


def test_the_height_field_is_labelled_typical_not_antenna_height(qtbot, tmp_path):
    """The label is half the guard against the number being read as a
    measurement. The other half is the standing hint below."""
    dialog = BasestationFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    labels = [
        dialog.layout().itemAt(0).layout().itemAt(i, dialog.layout()
                                                  .itemAt(0).layout()
                                                  .ItemRole.LabelRole)
        for i in range(dialog.layout().itemAt(0).layout().rowCount())
    ]
    texts = [x.widget().text() for x in labels if x is not None]
    assert "Typical antenna height" in texts, texts
    assert "Antenna height" not in texts, texts


def test_the_prefill_hint_is_permanent_not_conditional(qtbot, tmp_path):
    """🔑 A STANDING STATEMENT, not a validation warning. The field is a prefill
    whether or not a value has been typed, so the hint shows from the moment the
    dialog opens — including in edit mode with a real value loaded."""
    dialog = BasestationFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert PREFILL_HINT in dialog._height_hint.text()
    assert "measured" in PREFILL_HINT and "per flight" in PREFILL_HINT

    _seed(tmp_path, _p("HAS-HEIGHT", typical_antenna_height_m=1.8))
    edit = BasestationFormDialog(tmp_path, serial_to_edit="HAS-HEIGHT")
    qtbot.addWidget(edit)
    assert PREFILL_HINT in edit._height_hint.text(), (
        "the hint vanished once a value was present — exactly when a reader is "
        "most likely to mistake it for a measurement"
    )


def test_an_untouched_height_box_saves_zero_meaning_no_prefill(qtbot, tmp_path):
    """⚠️ THE #571 SHAPE, INVERTED ON PURPOSE. There, an untouched spin box
    wrote a fabricated 0.0 sun elevation that read as a measurement. Here 0.0 is
    the documented no-prefill sentinel and the minimum of the range, so an
    untouched box means exactly what it appears to."""
    dialog = BasestationFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("UNTOUCHED")
    dialog._on_save()
    assert load_profiles(tmp_path)[0].typical_antenna_height_m == 0.0


# --------------------------------------------------------------------------- #
# Nav rail                                                                     #
# --------------------------------------------------------------------------- #


def test_the_screen_is_reachable_from_the_nav_rail():
    """⚠️ #568 was an entire pipeline that existed and could not be reached. A
    screen nobody can open is not a feature."""
    from terranova_operator.navigation import NAV_ENTRIES

    ids = [e.screen_id for e in NAV_ENTRIES]
    assert "basestations" in ids
    # Grouped with the other operator-org setup resource, per G7 D2.
    assert ids.index("basestations") == ids.index("aircraft") + 1


def test_the_main_window_registers_the_screen(qtbot, monkeypatch, tmp_path):
    """The nav entry and the stack must agree — a NavEntry with no screen
    raises a KeyError at construction."""
    from terranova_operator.navigation import NAV_ENTRIES
    import terranova_operator.main_window as mw

    assert "basestations" in {e.screen_id for e in NAV_ENTRIES}
    src = (mw.__file__ and open(mw.__file__, encoding="utf-8").read()) or ""
    assert '"basestations": self.basestations_screen' in src


def test_the_saved_row_is_reselected_correctly_when_sorted(qtbot, tmp_path):
    """⭐ THE SECOND #577 CALL SITE — and mutation testing found it UNCOVERED.

    After a save the screen moves the selection onto the saved record so a
    follow-up Edit re-targets it. That handler iterates SOURCE rows and maps
    FORWARD (`mapFromSource`) — the inverse direction from
    `selected_basestation()`, and equally load-bearing. Indexing the proxy with
    a source row instead selects a different record once the table is sorted,
    so the next 'Edit selected…' would silently edit the WRONG base station.

    Insertion order Z, A, M then saving B: source row 3, but view row 1 once
    sorted ascending. The two numbers must not be confused.
    """
    _seed(tmp_path, _p("Z"), _p("A"), _p("M"))
    screen = BasestationsScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    screen._table.sortByColumn(COLUMN_SERIAL, Qt.SortOrder.AscendingOrder)

    save_basestation(repo_root=tmp_path, profile=_p("B"), is_new=True)
    screen._on_basestation_saved("B")

    # Source row of B is 3 (insertion order); its view row is 1 (A, B, M, Z).
    assert screen.model().basestation_at(3).serial == "B", "seed assumption"
    assert screen._table.currentIndex().row() == 1, (
        "the selection landed on the source row number, not the view row"
    )
    assert screen.selected_basestation().serial == "B", (
        "a follow-up Edit would have targeted the wrong base station"
    )
