from __future__ import annotations

"""Keyboard-driven adjudication.

Before this there was not ONE keyboard shortcut in the whole operator app —
`QShortcut`, `setShortcut`, `keyPressEvent` and `QKeySequence` appeared
nowhere. A verdict cost 3-6 precise clicks on ~26px combo targets with no
auto-advance, so a 300-item holdout pass was roughly 1,350 pointer actions.
Adjudication is the platform's only remaining human bottleneck, so the input
rate IS the feature.

These drive the same public `set_verdict` state machine the other panel tests
use; what is new here is that a KEY reaches it, and that navigating can no
longer rewrite a judgement.
"""

import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.pipeline_panels.review_adjudication import (
    ReviewAdjudicationPanel,
    _VERDICT_KEYS,
)

from tests.operator.test_review_adjudication_panel import _make_site


REPO_ROOT = Path(__file__).resolve().parents[2]


def _panel(qtbot, tmp_path, n=3):
    # The class catalog is read from `config/iec_thresholds.toml` under the
    # panel's repo_root, and the load falls back to an EMPTY list on any
    # failure. Without the real config every class assertion below would pass
    # vacuously against an empty catalog — so copy the real one in.
    cfg = tmp_path / "config"
    cfg.mkdir(exist_ok=True)
    shutil.copy2(
        REPO_ROOT / "config" / "iec_thresholds.toml", cfg / "iec_thresholds.toml"
    )
    _make_site(
        tmp_path,
        [{"id": f"d{i}", "delta_t_c": 9.0 - i} for i in range(n)],
    )
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    return panel


# ---------------------------------------------------------------------------
# The hazard the buttons exist to remove
# ---------------------------------------------------------------------------

def test_no_verdict_control_can_take_focus(qtbot, tmp_path):
    """⛔ THE REASON THE COMBO IS GONE.

    The verdict was a QComboBox wired to `currentTextChanged`. After clicking a
    verdict the focus sat on that combo, so pressing Down — the natural "next
    item" gesture — silently rewrote `confirmed` to `rejected` on the only
    irreplaceable human output this platform produces.

    Controls that cannot hold focus cannot be changed by an arrow key, so the
    arrows always belong to the item list.
    """
    from PySide6.QtCore import Qt

    panel = _panel(qtbot, tmp_path)
    for btn in panel._verdict_buttons.values():
        assert btn.focusPolicy() == Qt.NoFocus
    assert panel._class_combo.focusPolicy() == Qt.NoFocus
    assert panel._reason_combo.focusPolicy() == Qt.NoFocus


# ---------------------------------------------------------------------------
# One key, one verdict, next item
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("verdict", sorted(_VERDICT_KEYS))
def test_a_single_key_records_each_verdict_and_advances(qtbot, tmp_path, verdict):
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)

    panel._record_and_advance(verdict)

    assert panel.pending()["d0"]["verdict"] == verdict
    # …and the operator is already on the next item, hands still on the keys.
    assert panel.current_detection_id() == "d1"


def test_clearing_does_not_advance(qtbot, tmp_path):
    """Backspace is "let me look at that again" — advancing would move away
    from the item the operator just said they were unsure about."""
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    assert panel.current_detection_id() == "d1"

    panel._items_list.setCurrentRow(0)
    panel._apply_verdict(None)
    assert "d0" not in panel.pending()
    assert panel.current_detection_id() == "d0"


def test_advancing_off_the_end_is_not_an_error(qtbot, tmp_path):
    panel = _panel(qtbot, tmp_path, n=2)
    panel._items_list.setCurrentRow(1)
    panel._record_and_advance("rejected")
    # Stays on the last item rather than clearing the selection.
    assert panel.current_detection_id() == "d1"
    assert panel.pending()["d1"]["verdict"] == "rejected"


def test_a_verdict_key_with_nothing_selected_is_a_no_op(qtbot, tmp_path):
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel._record_and_advance("confirmed")
    assert panel.pending() == {}


# ---------------------------------------------------------------------------
# Class digits
# ---------------------------------------------------------------------------

def test_a_digit_sets_the_class_on_a_confirmed_item(qtbot, tmp_path):
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    panel._items_list.setCurrentRow(0)

    slug, _label = panel._digit_classes()[0]
    panel._apply_class_key(slug)
    assert panel.pending()["d0"]["verdict_class"] == slug


def test_a_digit_cannot_attach_a_class_to_a_rejection(qtbot, tmp_path):
    """A class only means something on a confirmed defect. A stray digit must
    not quietly attach one to a rejection — nor silently convert it."""
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("rejected")
    panel._items_list.setCurrentRow(0)

    slug, _label = panel._digit_classes()[0]
    panel._apply_class_key(slug)
    assert panel.pending()["d0"]["verdict"] == "rejected"
    assert panel.pending()["d0"].get("verdict_class") is None


def test_digit_classes_come_from_the_same_catalog_as_the_combo(qtbot, tmp_path):
    """A digit must never name a class the combo does not offer — two
    independently-maintained lists would drift, and the drift is invisible."""
    panel = _panel(qtbot, tmp_path)
    assert panel._digit_classes(), "catalog is empty — the assertions below would be vacuous"
    combo_slugs = {
        panel._class_combo.itemData(i) for i in range(panel._class_combo.count())
    }
    for slug, _label in panel._digit_classes():
        assert slug in combo_slugs


def test_the_legend_names_every_bound_verdict_key(qtbot, tmp_path):
    """The shortcuts are worthless if nobody knows them, and a legend that
    drifts from the bindings is worse than none."""
    panel = _panel(qtbot, tmp_path)
    legend = panel._keys_label.text()
    for key in _VERDICT_KEYS.values():
        assert f"[{key}]" in legend
    assert "Ctrl+S" in legend


# ---------------------------------------------------------------------------
# The stale criterion
# ---------------------------------------------------------------------------

def test_the_class_criterion_follows_the_selected_item(qtbot, tmp_path):
    """🔴 The signature separates `bypass_diode` (derate 0.333) from
    `multi_cell` (0.1) — 3.3x the money — and it refreshed ONLY from the class
    combo's own handler, which is blockSignals-suppressed for the whole of
    `_load_detail`. Navigating left the PREVIOUS item's criterion on screen.
    Showing the wrong shape test is worse than showing none.
    """
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")

    # Give d0 a class that HAS a signature, then move away and back.
    panel._items_list.setCurrentRow(0)
    classed = next(
        (s for s, _ in panel._digit_classes() if panel._class_signature(s)),
        None,
    )
    if classed is None:
        pytest.skip("no class in the catalog carries a signature")
    panel._apply_class_key(classed)
    with_class = panel._keys_label.text() and panel._signature_label.text()
    assert with_class, "expected a signature for a classed item"

    # d1 is unadjudicated and has no class — its criterion is empty, and the
    # label must not still be showing d0's.
    panel._items_list.setCurrentRow(1)
    assert panel._signature_label.text() != with_class


# ---------------------------------------------------------------------------
# A verdict's keypress instant is its own field, written when the key is pressed
# ---------------------------------------------------------------------------

def _pin_clock(monkeypatch, instants):
    """Each verdict consumes the next instant; running out is a test error."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    it = iter(instants)
    monkeypatch.setattr(mod, "_now_utc_iso", lambda: next(it))


def _site(tmp_path):
    return tmp_path / "sites" / "s1"


def test_each_verdict_carries_the_instant_its_key_was_pressed(qtbot, tmp_path, monkeypatch):
    """🔴 Before this the only stamp, `decided_at_utc`, was written at SAVE
    time: block 087's 314 stamps cover 3 instants, so "how long does a verdict
    take" — the number every unit-economics discussion assumed — was
    unmeasurable. `keyed_at_utc` must be the keypress, two keypresses must
    not share one, and the save-time field keeps its own meaning."""
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00", "2026-10-19T15:00:07+00:00"])
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    panel._record_and_advance("rejected")
    # The decision record itself stays exactly the human judgement.
    assert "keyed_at_utc" not in panel.pending()["d0"]
    assert panel._keyed_at == {"d0": "2026-10-19T15:00:00+00:00",
                               "d1": "2026-10-19T15:00:07+00:00"}
    # ⛔ The clock at SAVE time must reach no record: an implementation that
    # stamps per record while building the save would otherwise pass this
    # test by consuming the pinned instants in order (test review).
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod
    monkeypatch.setattr(mod, "_now_utc_iso", lambda: "SAVE-TIME")

    assert panel.save() is not None
    assert "SAVE-TIME" not in json.dumps(load_adjudications(_site(tmp_path)))
    saved = load_adjudications(_site(tmp_path))
    assert saved["d0"]["keyed_at_utc"] == "2026-10-19T15:00:00+00:00"
    assert saved["d1"]["keyed_at_utc"] == "2026-10-19T15:00:07+00:00"
    # The save-time stamp is still written, still the save, still shared.
    assert saved["d0"]["decided_at_utc"] == saved["d1"]["decided_at_utc"]
    assert saved["d0"]["decided_at_utc"] not in ("2026-10-19T15:00:00+00:00", "2026-10-19T15:00:07+00:00")


def test_a_stamp_survives_reload_and_a_save_that_decides_nothing_new(
    qtbot, tmp_path, monkeypatch,
):
    """Re-entering the panel reloads verdicts from disk; saving again must not
    re-date them to the reload or the save."""
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00", "2026-10-19T15:12:00+00:00"])
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    assert panel.save() is not None

    panel.refresh()                               # d0 now comes from disk
    assert "d0" not in panel._keyed_at            # ...not from memory
    panel._items_list.setCurrentRow(1)
    panel._record_and_advance("rejected")
    assert panel.save() is not None

    saved = load_adjudications(_site(tmp_path))
    assert saved["d0"]["keyed_at_utc"] == "2026-10-19T15:00:00+00:00"
    assert saved["d1"]["keyed_at_utc"] == "2026-10-19T15:12:00+00:00"


def test_a_changed_mind_is_a_new_decision_with_a_new_instant(qtbot, tmp_path, monkeypatch):
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00", "2026-10-19T15:00:40+00:00"])
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("rejected")
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))
    assert saved["d0"]["verdict"] == "rejected"
    assert saved["d0"]["keyed_at_utc"] == "2026-10-19T15:00:40+00:00"


def test_clearing_a_verdict_drops_its_instant_too(qtbot, tmp_path, monkeypatch):
    """A cleared verdict is not written, so neither is a time for it: an instant
    without a decision would be a verdict-shaped hole in the throughput data."""
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00", "2026-10-19T15:00:05+00:00"])  # the clear is a keypress too
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    panel._items_list.setCurrentRow(0)
    panel._apply_verdict(None)
    assert panel._keyed_at == {}
    assert panel.save() is not None
    assert "d0" not in load_adjudications(_site(tmp_path))


def test_the_throughput_report_reads_what_the_panel_wrote(qtbot, tmp_path, monkeypatch, capsys):
    """End to end: twelve keypresses 10 s apart → eleven intervals, mean and
    median 10 s, one session, indicative (under 30 intervals)."""
    from datetime import datetime, timedelta

    from tnv.adjudication_throughput import cli

    t0 = datetime.fromisoformat("2026-10-19T15:00:00+00:00")
    _pin_clock(monkeypatch, [(t0 + timedelta(seconds=10 * i)).isoformat() for i in range(12)])
    panel = _panel(qtbot, tmp_path, n=12)
    panel._items_list.setCurrentRow(0)
    for i in range(12):
        panel._record_and_advance(("confirmed", "rejected", "unsure")[i % 3])
    assert panel.save() is not None
    assert cli([str(_site(tmp_path)), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdicts_timed"] == 12
    assert data["n_intervals"] == 11 and data["sessions"] == 1
    assert data["mean_s_per_verdict"] == 10.0 and data["median_s_per_verdict"] == 10.0
    assert data["status"] == "indicative"


def test_pressing_the_key_an_item_already_has_keeps_its_first_instant(qtbot, tmp_path, monkeypatch):
    """🔴 Measurement review: a "check my verdicts" re-walk at ~2 s an item,
    pressing the same keys, would otherwise overwrite every first-pass instant
    and report 2 s per verdict. An unchanged decision is not a new one."""
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00", "2026-10-19T15:00:30+00:00",
                             "2026-10-20T09:00:02+00:00", "2026-10-20T09:00:04+00:00"])
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    panel._record_and_advance("rejected")
    assert panel.save() is not None
    panel.refresh()                                   # next day, from disk
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")           # same keys again
    panel._record_and_advance("rejected")
    assert panel._keyed_at == {}                      # nothing new was decided
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))
    assert saved["d0"]["keyed_at_utc"] == "2026-10-19T15:00:00+00:00"
    assert saved["d1"]["keyed_at_utc"] == "2026-10-19T15:00:30+00:00"


def test_a_class_picked_after_the_verdict_moves_the_instant_to_the_class_key(
    qtbot, tmp_path, monkeypatch,
):
    """The decision is complete at the class; done immediately after C the two
    instants are adjacent and the interval is unaffected (measurement review)."""
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00", "2026-10-19T15:00:03+00:00"])
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")
    panel._items_list.setCurrentRow(0)
    slug = panel._class_combo.itemData(1)           # first real class in the catalog
    assert slug
    panel._apply_class_key(slug)
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))
    assert saved["d0"]["verdict_class"] == slug
    assert saved["d0"]["keyed_at_utc"] == "2026-10-19T15:00:03+00:00"


def test_a_verdict_whose_flush_failed_keeps_its_instant_for_the_retry(
    qtbot, tmp_path, monkeypatch,
):
    """Test review: the carry path in `refresh()` was unpinned. A verdict the
    flush could not write stays on screen WITH its keypress instant, so the
    retry writes the real time, not none."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod
    from tnv.review_queue import load_adjudications

    _pin_clock(monkeypatch, ["2026-10-19T15:00:00+00:00"])
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(0)
    panel._record_and_advance("confirmed")

    real_save = mod.save_adjudications
    monkeypatch.setattr(mod, "save_adjudications", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    monkeypatch.setattr(mod.QMessageBox, "critical", lambda *a, **k: None)
    panel.refresh()                                   # flush fails, verdict carried
    assert panel.pending()["d0"]["verdict"] == "confirmed"
    assert panel._keyed_at == {"d0": "2026-10-19T15:00:00+00:00"}

    monkeypatch.setattr(mod, "save_adjudications", real_save)
    assert panel.save() is not None
    assert load_adjudications(_site(tmp_path))["d0"]["keyed_at_utc"] == "2026-10-19T15:00:00+00:00"


# ---------------------------------------------------------------------------
# shown_at_utc + on_screen_s + actor (2026-10-20): first look, time on screen
# before the key (all visits), whose seat
# ---------------------------------------------------------------------------

def _pin_display_clock(monkeypatch, instants):
    """Each ROW CHANGE consumes the next instant: the panel's own `refresh`
    selects row 0; a list clear consumes ONE when an item is current (it
    closes that item's visit) and none otherwise. Running out is a test
    error."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    it = iter(instants)
    monkeypatch.setattr(mod, "_shown_now_utc_iso", lambda: next(it))


def _pin_actor(monkeypatch, name="operator:test@terranova"):
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    calls = []

    def fake(repo_root):
        calls.append(repo_root)
        return name
    monkeypatch.setattr(mod, "operator_actor", fake)
    return calls


def _t(seconds: int) -> str:
    return f"2026-10-20T15:{seconds // 60:02d}:{seconds % 60:02d}+00:00"


def test_each_verdict_carries_its_first_look_its_time_on_screen_and_whose_seat(
    qtbot, tmp_path, monkeypatch,
):
    """`on_screen_s` is the time the item was the current row before its key —
    which times the first item of a sitting, the one the interval method
    cannot — and `actor` names the seat. Both ride with the keypress; neither
    reaches the decision record; the display clock never re-dates the key."""
    from tnv.review_queue import load_adjudications

    _pin_display_clock(monkeypatch, [_t(0), _t(6), _t(15)])
    _pin_clock(monkeypatch, [_t(6), _t(15)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)                 # refresh selects row 0 → shown 0 s
    panel._record_and_advance("confirmed")          # d0 keyed at 6 s; row 1 shown 6 s
    panel._record_and_advance("rejected")           # d1 keyed at 15 s; row 2 shown 15 s
    assert not {"shown_at_utc", "on_screen_s", "actor"} & set(panel.pending()["d0"])
    assert panel._keyed_at == {"d0": _t(6), "d1": _t(15)}
    assert panel._keyed_shown_at == {"d0": _t(0), "d1": _t(6)}
    assert panel._keyed_on_screen_s == {"d0": 6.0, "d1": 9.0}
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))
    assert (saved["d0"]["shown_at_utc"], saved["d0"]["on_screen_s"]) == (_t(0), 6.0)
    assert (saved["d1"]["shown_at_utc"], saved["d1"]["on_screen_s"]) == (_t(6), 9.0)
    assert saved["d0"]["actor"] == saved["d1"]["actor"] == "operator:test@terranova"


def test_the_keyboard_classify_path_keeps_the_look_before_confirm(qtbot, tmp_path, monkeypatch):
    """🔴 Measurement review 2026-10-20. The keyboard path is C (auto-advance),
    Up, digit: the digit is a REVISIT, so "time since the item was last
    shown" would be the digit press alone — a 40 s look read as 2 s, and the
    top of the 072 queue (29–58 % confirm-and-classify) would read ~3x low.
    The time on screen must be the SUM over visits, and the first-look
    instant must stay the first look."""
    from tnv.review_queue import load_adjudications

    from PySide6.QtGui import QShortcut

    def press(key: str) -> None:                    # the panel's OWN binding, not a method call
        [s for s in panel.findChildren(QShortcut) if s.key().toString() == key][0].activated.emit()

    _pin_display_clock(monkeypatch, [_t(0), _t(40), _t(41)])
    _pin_clock(monkeypatch, [_t(40), _t(42)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)                 # d0 shown at 0 s
    press("C")                                      # C at 40 s → d1 shown at 40 s
    assert panel._keyed_on_screen_s["d0"] == 40.0
    panel._items_list.setCurrentRow(0)              # Up at 41 s: d0 revisited
    press("1")                                      # digit 1 at 42 s
    assert panel.pending()["d0"]["verdict_class"]   # the digit did apply
    assert panel._keyed_at["d0"] == _t(42)          # re-decided: new instant...
    assert panel._keyed_shown_at["d0"] == _t(0)     # ...same first look...
    assert panel._keyed_on_screen_s["d0"] == 41.0   # ...40 s before C + 1 s revisit
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))["d0"]
    assert (saved["shown_at_utc"], saved["on_screen_s"], saved["keyed_at_utc"]) == (_t(0), 41.0, _t(42))


def test_a_section_click_between_confirm_and_the_digit_does_not_lose_the_look(
    qtbot, tmp_path, monkeypatch,
):
    """Measurement review, second pass: `refresh()` runs on EVERY section
    click. C at 40 s, a click on Punchlist and back, Up, digit at 47 s read
    as a 2 s look with a fresh first look — the original collapse, back. The
    sitting is the panel's life on the site, not the time since the last
    section click."""
    from tnv.review_queue import load_adjudications

    # row changes: open→d0 @0, C→d1 @40, list clear closes d1's visit @45, reload→d0 @45
    _pin_display_clock(monkeypatch, [_t(0), _t(40), _t(45), _t(45)])
    _pin_clock(monkeypatch, [_t(40), _t(47)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")          # d0: 40 s, then d1 current
    panel.refresh()                                 # section away and back; d0 current again @45
    assert panel.current_detection_id() == "d0"
    # The list clear must close d1's open visit (40 → 45) BEFORE `_items` is
    # emptied: cleared afterwards, the row change sees no current item and
    # the visit is lost silently — this test would still read 42.0 for d0.
    assert panel._dwell_s == {"d0": 40.0, "d1": 5.0}
    panel._apply_class_index(0)                     # digit at 47 s
    assert panel._keyed_at["d0"] == _t(47)
    assert panel._keyed_shown_at["d0"] == _t(0)     # first look survives the click
    assert panel._keyed_on_screen_s["d0"] == 42.0   # 40 before C + 2 after coming back
    assert panel.save() is not None
    assert load_adjudications(_site(tmp_path))["d0"]["on_screen_s"] == 42.0


def test_a_visit_that_cannot_be_timed_leaves_the_field_absent_not_zero(qtbot, tmp_path, monkeypatch):
    """A clock that steps BACKWARDS between the row change and the key is not
    a 0 s verdict. The record gets no `on_screen_s` at all, which the report
    counts as excluded; the keypress and first look are still written."""
    from tnv.review_queue import load_adjudications

    _pin_display_clock(monkeypatch, [_t(30)])
    _pin_clock(monkeypatch, [_t(20)])               # earlier than the row change
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._apply_verdict("confirmed")
    assert "d0" not in panel._keyed_on_screen_s and panel._keyed_shown_at["d0"] == _t(30)
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))["d0"]
    assert "on_screen_s" not in saved and saved["keyed_at_utc"] == _t(20) and saved["shown_at_utc"] == _t(30)


def test_time_on_screen_is_the_sum_of_every_visit_not_the_last_one(qtbot, tmp_path, monkeypatch):
    """Test review: every other test leaves the item exactly once before its
    key, so "last completed visit + current" passes them. Two completed
    visits (0→10, 20→25) plus the current one (30→32) must read 17 s."""
    _pin_display_clock(monkeypatch, [_t(0), _t(10), _t(20), _t(25), _t(30)])
    _pin_clock(monkeypatch, [_t(32)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)                 # d0 @0
    panel._items_list.setCurrentRow(1)              # leave d0 @10 (10 s)
    panel._items_list.setCurrentRow(0)              # back @20
    panel._items_list.setCurrentRow(1)              # leave d0 @25 (+5 s)
    panel._items_list.setCurrentRow(0)              # back @30
    panel._apply_verdict("confirmed")               # key @32 (+2 s)
    assert panel._keyed_on_screen_s["d0"] == 17.0
    assert panel._keyed_shown_at["d0"] == _t(0)


def test_a_class_picked_without_leaving_the_item_counts_the_whole_look(qtbot, tmp_path, monkeypatch):
    """The mouse path: Confirm, then the class combo, never leaving the row.
    Re-deciding re-stamps the key; the time on screen runs from the first
    look to the LAST keypress, not from the verdict to the class."""
    _pin_display_clock(monkeypatch, [_t(0)])
    _pin_clock(monkeypatch, [_t(6), _t(15)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._apply_verdict("confirmed")                       # stays on d0
    assert panel._keyed_on_screen_s["d0"] == 6.0
    panel.set_verdict("d0", "confirmed", "multi_cell_hotspot")
    assert panel._keyed_at["d0"] == _t(15)
    assert (panel._keyed_shown_at["d0"], panel._keyed_on_screen_s["d0"]) == (_t(0), 15.0)


def test_a_verdict_set_on_an_item_not_on_screen_has_no_screen_time(qtbot, tmp_path, monkeypatch):
    """A programmatic verdict on an item that is not the current row has no
    "shown" moment and no time on screen. It must get neither — never the
    current row's — while the keypress instant and the actor are written."""
    from tnv.review_queue import load_adjudications

    _pin_display_clock(monkeypatch, [_t(0)])
    _pin_clock(monkeypatch, [_t(6)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)                 # row 0 is current
    panel.set_verdict("d2", "rejected")
    assert "d2" not in panel._keyed_shown_at and "d2" not in panel._keyed_on_screen_s
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))["d2"]
    assert "shown_at_utc" not in saved and "on_screen_s" not in saved
    assert saved["keyed_at_utc"] == _t(6) and saved["actor"] == "operator:test@terranova"


def test_screen_time_and_actor_survive_reload_and_a_save_that_decides_nothing_new(
    qtbot, tmp_path, monkeypatch,
):
    from tnv.review_queue import load_adjudications

    _pin_display_clock(monkeypatch, [_t(0), _t(6), _t(20), _t(20), _t(25), _t(40)])
    _pin_clock(monkeypatch, [_t(6), _t(30)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")          # d0: 0 → 6 s; d1 current from 6 s
    assert panel.save() is not None
    panel.refresh()                                 # list clear closes d1's visit @20 (14 s); row 0 shown 20 s
    assert "d0" not in panel._keyed_shown_at and "d0" not in panel._keyed_on_screen_s
    # A SECOND seat continues the file. Test review: with the same actor on
    # both sittings, a panel that stamped `actor` on every pending record —
    # disk-loaded ones included — would silently re-attribute d0 to seat B.
    panel._actor_cache = None
    _pin_actor(monkeypatch, "operator:b")
    panel._items_list.setCurrentRow(1)              # d1 current again at 25 s
    panel._record_and_advance("rejected")           # keyed 30 s → 14 s before the clear + 5 s now
    assert panel.save() is not None
    saved = load_adjudications(_site(tmp_path))
    assert (saved["d0"]["shown_at_utc"], saved["d0"]["on_screen_s"], saved["d0"]["actor"]) == (
        _t(0), 6.0, "operator:test@terranova")
    assert (saved["d1"]["shown_at_utc"], saved["d1"]["on_screen_s"], saved["d1"]["actor"]) == (
        _t(6), 19.0, "operator:b")


def test_clearing_a_verdict_drops_its_screen_time_too(qtbot, tmp_path, monkeypatch):
    _pin_display_clock(monkeypatch, [_t(0)])
    _pin_clock(monkeypatch, [_t(6), _t(9)])             # the clear is a keypress too
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._apply_verdict("confirmed")
    assert panel._keyed_shown_at == {"d0": _t(0)} and panel._keyed_on_screen_s == {"d0": 6.0}
    panel._apply_verdict(None)
    assert panel._keyed_shown_at == {} and panel._keyed_on_screen_s == {} and panel._keyed_at == {}


def test_the_actor_is_resolved_once_per_panel_not_per_keypress(qtbot, tmp_path, monkeypatch):
    """It is a git call. Once per panel is the right price; once per verdict
    would put a subprocess on every keypress."""
    _pin_display_clock(monkeypatch, [_t(0), _t(1), _t(2)])
    _pin_clock(monkeypatch, [_t(1), _t(2), _t(3)])
    calls = _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    for v in ("confirmed", "rejected", "unsure"):
        panel._record_and_advance(v)
    assert panel.save() is not None
    assert panel.save() is not None
    assert len(calls) == 1 and calls[0] == tmp_path


# ---------------------------------------------------------------------------
# The keypress log: every key, as it happens (review_queue/keypresses.jsonl)
# ---------------------------------------------------------------------------

def _log_lines(tmp_path) -> list:
    from tnv.keypress_log import keypress_log_path

    p = keypress_log_path(_site(tmp_path))
    if not p.is_file():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_every_keypress_is_appended_at_the_key_not_at_save(qtbot, tmp_path, monkeypatch):
    """The record keeps one keypress per item; the log keeps them all, and
    it is written at the KEY — a save that fails or never happens does not
    un-spend the time. Same instant, screen facts and seat as the record,
    so a keypress in both is one keypress."""
    _pin_display_clock(monkeypatch, [_t(0), _t(6)])
    _pin_clock(monkeypatch, [_t(6)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    assert _log_lines(tmp_path) == []
    panel._record_and_advance("confirmed")
    lines = _log_lines(tmp_path)                    # before any save
    assert lines == [{
        "schema_version": 1, "keyed_at_utc": _t(6), "detection_id": "d0",
        "verdict": "confirmed", "verdict_class": None, "prior": None,
        "shown_at_utc": _t(0), "on_screen_s": 6.0, "on_item_since_key_s": 6.0,
        "window_rows_s": {"d0": 6.0},
        "actor": "operator:test@terranova", "site_short_id": "s1",
    }]
    assert panel.save() is not None
    assert len(_log_lines(tmp_path)) == 1           # a save appends nothing
    assert panel.save() is not None
    assert len(_log_lines(tmp_path)) == 1


def test_the_c_then_digit_class_pick_is_two_lines_on_one_item_and_the_record_keeps_the_last(
    qtbot, tmp_path, monkeypatch,
):
    """The path that lost labour: C auto-advances, Up + digit refines the
    verdict and OVERWRITES the C's instant in the record. The log keeps
    both, the second naming the C as `prior`, so the report can sum them
    into one item instead of reading the item as its digit press alone."""
    from PySide6.QtGui import QShortcut

    from tnv.review_queue import load_adjudications

    def press(key: str) -> None:
        [s for s in panel.findChildren(QShortcut) if s.key().toString() == key][0].activated.emit()

    _pin_display_clock(monkeypatch, [_t(0), _t(40), _t(41)])
    _pin_clock(monkeypatch, [_t(40), _t(42)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    press("C")
    panel._items_list.setCurrentRow(0)
    press("1")
    slug = panel.pending()["d0"]["verdict_class"]
    assert slug
    lines = _log_lines(tmp_path)
    assert [(l["detection_id"], l["keyed_at_utc"], l["verdict_class"], l["prior"], l["on_screen_s"])
            for l in lines] == [
        ("d0", _t(40), None, None, 40.0),
        ("d0", _t(42), slug, {"verdict": "confirmed", "verdict_class": None}, 41.0),
    ]
    assert panel.save() is not None
    assert load_adjudications(_site(tmp_path))["d0"]["keyed_at_utc"] == _t(42)


def test_a_changed_mind_keeps_both_instants_in_the_log(qtbot, tmp_path, monkeypatch):
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(60)])
    _pin_clock(monkeypatch, [_t(5), _t(70)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")          # d0 at 5 s
    panel._items_list.setCurrentRow(0)              # back at 60 s
    panel._apply_verdict("rejected")                # 70 s: changed mind
    assert [(l["keyed_at_utc"], l["verdict"], l["prior"]) for l in _log_lines(tmp_path)] == [
        (_t(5), "confirmed", None),
        (_t(70), "rejected", {"verdict": "confirmed", "verdict_class": None}),
    ]


def test_a_backspace_clear_is_a_keypress_in_the_log_and_not_in_the_record(
    qtbot, tmp_path, monkeypatch,
):
    """Backspace on a decided item: the look behind it cost time, and the
    record forgets the item entirely. The log keeps the clear (verdict
    null, `prior` the decision it undid, and the look measured as a
    verdict's would be: first shown at 0 s, 5 s before the first key + 2 s
    since coming back at 7 s). Backspace on an item holding nothing is not
    a keypress and appends nothing — and reads no clock."""
    from tnv.review_queue import load_adjudications

    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(7)])
    _pin_clock(monkeypatch, [_t(5), _t(9)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("unsure")
    panel._items_list.setCurrentRow(0)
    panel._apply_verdict(None)                      # Backspace at 9 s
    lines = _log_lines(tmp_path)
    assert [(l["keyed_at_utc"], l["verdict"], l["prior"]) for l in lines] == [
        (_t(5), "unsure", None),
        (_t(9), None, {"verdict": "unsure", "verdict_class": None}),
    ]
    assert (lines[1]["shown_at_utc"], lines[1]["on_screen_s"]) == (_t(0), 7.0)
    assert panel.save() is not None
    assert "d0" not in load_adjudications(_site(tmp_path))
    panel._apply_verdict(None)                      # nothing to clear: no line, no clock read
    assert len(_log_lines(tmp_path)) == 2


def test_the_log_line_carries_the_rejection_reason_only_when_recorded(qtbot, tmp_path, monkeypatch):
    from tnv.review_queue import REJECTION_REASONS

    reason = next(iter(REJECTION_REASONS))
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(8)])
    _pin_clock(monkeypatch, [_t(5), _t(9)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("rejected")
    panel._items_list.setCurrentRow(0)
    panel.set_verdict("d0", "rejected", rejection_reason=reason)
    lines = _log_lines(tmp_path)
    assert "rejection_reason" not in lines[0]
    assert lines[1]["rejection_reason"] == reason
    assert lines[1]["prior"] == {"verdict": "rejected", "verdict_class": None}


def test_a_log_line_that_cannot_be_written_never_blocks_the_verdict_and_is_said_on_screen(
    qtbot, tmp_path, monkeypatch,
):
    """A labour log must not cost a save of human judgement — and must not
    pretend: the failure is counted, said on screen at the key and again
    at the save."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    def boom(site_dir, line):
        raise OSError("disk full")
    monkeypatch.setattr(mod, "append_keypress", boom)
    _pin_display_clock(monkeypatch, [_t(0), _t(5)])
    _pin_clock(monkeypatch, [_t(5)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")
    assert panel.pending()["d0"]["verdict"] == "confirmed"
    assert panel._keyed_at["d0"] == _t(5)
    assert panel._log_failures == 1
    assert "keypress log NOT written (1)" in panel._status_label.text()
    assert panel.save() is not None
    assert "1 line(s) NOT written" in panel._status_label.text()
    assert _log_lines(tmp_path) == []


def test_pressing_the_key_an_item_already_has_appends_nothing(qtbot, tmp_path, monkeypatch):
    """A "check my verdicts" re-walk at 2 s an item is not a decision and
    not a keypress on the timeline (same rule as the record's instant)."""
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(8)])
    _pin_clock(monkeypatch, [_t(5)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")
    panel._items_list.setCurrentRow(0)
    panel._apply_verdict("confirmed")               # same again: no clock read, no line
    assert len(_log_lines(tmp_path)) == 1


# ---------------------------------------------------------------------------
# One letter rejects WITH the reason (G / F / S / E / O)
# ---------------------------------------------------------------------------

from terranova_operator.screens.pipeline_panels.review_adjudication import _REASON_KEYS  # noqa: E402
from tnv.review_queue import REJECTION_REASONS  # noqa: E402


def _press(panel, key: str) -> None:
    """The panel's OWN binding, not a method call."""
    from PySide6.QtGui import QShortcut

    matches = [s for s in panel.findChildren(QShortcut) if s.key().toString() == key]
    assert len(matches) == 1, (key, len(matches))
    matches[0].activated.emit()


@pytest.mark.parametrize("reason", REJECTION_REASONS)
def test_a_reason_key_rejects_with_that_reason_in_one_keypress_and_advances(
    qtbot, tmp_path, monkeypatch, reason,
):
    """🔴 Before this a reason cost R → Up → mouse on the combo, and 541 of
    988 rejects on block 087 carry none. One key: the record holds the
    reason, ONE keypress is logged (no refinement, no revisit), and the
    operator is on the next item."""
    _pin_display_clock(monkeypatch, [_t(0), _t(5)])
    _pin_clock(monkeypatch, [_t(5)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    _press(panel, _REASON_KEYS[reason])
    assert panel.pending()["d0"] == {"verdict": "rejected", "verdict_class": None,
                                     "rejection_reason": reason}
    assert panel.current_detection_id() == "d1"
    lines = _log_lines(tmp_path)
    assert len(lines) == 1 and lines[0]["rejection_reason"] == reason and lines[0]["prior"] is None
    assert panel.save() is not None
    from tnv.review_queue import load_adjudications
    saved = load_adjudications(_site(tmp_path))["d0"]
    assert (saved["rejection_reason"], saved["keyed_at_utc"], saved["shown_at_utc"],
            saved["on_screen_s"], saved["actor"]) == (reason, _t(5), _t(0), 5.0, "operator:test@terranova")


def test_every_rejection_reason_has_a_key_and_the_legend_names_each(qtbot, tmp_path):
    """The vocabulary is the gates' own (`REJECTION_REASONS`); a reason added
    there without a key here is a decision someone must make, not a silent
    combo-only reason. And the legend must name the keys, or nobody uses them."""
    # The letters the daily workflow promises, literally — a map compared
    # only to the vocabulary would pass swapped, or empty.
    assert _REASON_KEYS == {"ground": "G", "reflection": "F", "shadow": "S", "edge": "E", "other": "O"}
    assert set(_REASON_KEYS) == set(REJECTION_REASONS)
    assert len(set(_REASON_KEYS.values())) == len(_REASON_KEYS)
    assert not set(_REASON_KEYS.values()) & set(_VERDICT_KEYS.values())
    panel = _panel(qtbot, tmp_path)
    legend = panel._keys_label.text()
    for reason, key in _REASON_KEYS.items():
        assert f"[{key}] {reason}" in legend
    assert "Reject because:" in legend


def test_a_reason_key_with_nothing_selected_is_a_no_op(qtbot, tmp_path):
    panel = _panel(qtbot, tmp_path)
    panel._items_list.setCurrentRow(-1)
    _press(panel, "G")
    assert panel.pending() == {} and not panel.has_unsaved_adjudications()


def test_an_unknown_reason_records_nothing_rather_than_a_bare_reject(qtbot, tmp_path):
    """Without the guard `set_verdict` would drop the unknown word and record
    a reason-LESS reject, then advance — the exact outcome the keys exist
    to prevent."""
    panel = _panel(qtbot, tmp_path)
    panel._reject_because_and_advance("bogus")
    assert panel.pending() == {} and panel.current_detection_id() == "d0"
    assert _log_lines(tmp_path) == []


def test_a_reason_key_on_a_bare_reject_refines_it_and_the_stats_line_says_so(
    qtbot, tmp_path, monkeypatch,
):
    """R then the reason: a new decision (new keypress, kind refined in the
    log), not a second reject. The stats line moves the item from "rejected
    w/o reason" to "because: shadow 1"."""
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(8), _t(9)])
    _pin_clock(monkeypatch, [_t(5), _t(9)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    _press(panel, "R")
    assert "1 rejected w/o reason" in panel._stats_label.text()
    panel._items_list.setCurrentRow(0)
    _press(panel, "S")
    assert panel.pending()["d0"]["rejection_reason"] == "shadow"
    assert panel.current_detection_id() == "d1"
    text = panel._stats_label.text()
    assert "because: shadow 1" in text and "w/o reason" not in text
    lines = _log_lines(tmp_path)
    assert [(l["keyed_at_utc"], l.get("rejection_reason"), l["prior"]) for l in lines] == [
        (_t(5), None, None),
        (_t(9), "shadow", {"verdict": "rejected", "verdict_class": None}),
    ]


def test_a_reason_key_replaces_a_confirmation_and_drops_its_class(qtbot, tmp_path):
    """Changing your mind from confirmed to rejected-because must not leave
    the class on the record — the same rule `set_verdict` already enforces."""
    panel = _panel(qtbot, tmp_path)
    _press(panel, "C")
    panel._items_list.setCurrentRow(0)
    _press(panel, "1")
    assert panel.pending()["d0"]["verdict_class"]
    panel._items_list.setCurrentRow(0)
    _press(panel, "E")
    assert panel.pending()["d0"] == {"verdict": "rejected", "verdict_class": None,
                                     "rejection_reason": "edge"}


def test_pressing_the_reason_an_item_already_has_changes_nothing(qtbot, tmp_path, monkeypatch):
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(8), _t(9)])   # the key still advances
    _pin_clock(monkeypatch, [_t(5)])                # a second instant would be an error
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    _press(panel, "G")
    panel._items_list.setCurrentRow(0)
    _press(panel, "G")
    assert len(_log_lines(tmp_path)) == 1 and panel.current_detection_id() == "d1"


def test_a_real_letter_keypress_on_the_focused_list_rejects_and_does_not_type_ahead(qtbot, tmp_path):
    """The list has focus after every advance, and a QListWidget searches
    its rows on a bare letter. The shortcut must win: a real `G` key event
    on the focused list rejects with ground and advances; the row never
    moves by type-ahead (code review 2026-10-20, probed; now in the suite)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    panel = _panel(qtbot, tmp_path)
    panel.show()
    qtbot.waitExposed(panel)
    panel._items_list.setFocus()
    qtbot.waitUntil(panel._items_list.hasFocus)
    searched = []
    panel._items_list.keyboardSearch = lambda text: searched.append(text)
    QTest.keyClick(panel._items_list, Qt.Key_G)
    assert panel.pending()["d0"] == {"verdict": "rejected", "verdict_class": None,
                                     "rejection_reason": "ground"}
    assert panel.current_detection_id() == "d1" and searched == []


# ---------------------------------------------------------------------------
# on_item_since_key_s: the keyed row's share of its own keypress window
# ---------------------------------------------------------------------------

def test_an_auto_advanced_keypress_has_the_row_current_for_its_whole_window(qtbot, tmp_path, monkeypatch):
    """d0 shown at 0, keyed at 6 (d1 shown at 6), d1 keyed at 15: d1's window
    is 6 → 15 and d1 was current for all 9 s of it."""
    _pin_display_clock(monkeypatch, [_t(0), _t(6), _t(15)])
    _pin_clock(monkeypatch, [_t(6), _t(15)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")
    panel._record_and_advance("rejected")
    assert panel._keyed_on_item_s == {"d0": 6.0, "d1": 9.0}
    lines = _log_lines(tmp_path)
    assert [l["on_item_since_key_s"] for l in lines] == [6.0, 9.0]
    assert panel.save() is not None
    from tnv.review_queue import load_adjudications
    saved = load_adjudications(_site(tmp_path))
    assert (saved["d0"]["on_item_since_key_s"], saved["d1"]["on_item_since_key_s"]) == (6.0, 9.0)


def test_browsing_another_row_inside_the_window_is_not_on_the_keyed_item(qtbot, tmp_path, monkeypatch):
    """After keying d0 at 6 the operator goes down to d2 at 10, looks 20 s,
    comes back to d1 at 30 and keys it at 35: d1's window is 6 → 35 (29 s),
    d1 current for 4 + 5 = 9 s; the 20 s on d2 are another row's."""
    _pin_display_clock(monkeypatch, [_t(0), _t(6), _t(10), _t(30), _t(35)])
    _pin_clock(monkeypatch, [_t(6), _t(35)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")          # d0 keyed at 6; d1 current from 6
    panel._items_list.setCurrentRow(2)              # d2 at 10 (d1: 4 s since the key)
    panel._items_list.setCurrentRow(1)              # back to d1 at 30
    panel._record_and_advance("confirmed")          # d1 keyed at 35
    assert panel._keyed_on_item_s["d1"] == 9.0
    assert panel._keyed_on_screen_s["d1"] == 9.0    # the per-item total agrees here...


def test_the_digit_after_a_c_reports_only_the_time_back_on_the_item(qtbot, tmp_path, monkeypatch):
    """C on d0 at 40 (whole window on d0), d1 current 40 → 46, Up at 46, digit
    at 48: the digit's window is 40 → 48 with d0 current for 2 s. The
    per-item total (`on_screen_s`) reads 42 s for d0 — it cannot say which
    6 s were on d1; this field can."""
    from PySide6.QtGui import QShortcut

    def press(key: str) -> None:
        [s for s in panel.findChildren(QShortcut) if s.key().toString() == key][0].activated.emit()

    _pin_display_clock(monkeypatch, [_t(0), _t(40), _t(46)])
    _pin_clock(monkeypatch, [_t(40), _t(48)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    press("C")
    panel._items_list.setCurrentRow(0)
    press("1")
    assert panel._keyed_on_item_s["d0"] == 2.0 and panel._keyed_on_screen_s["d0"] == 42.0
    lines = _log_lines(tmp_path)
    assert [l["on_item_since_key_s"] for l in lines] == [40.0, 2.0]


def test_a_clear_carries_its_window_and_a_window_that_cannot_be_timed_leaves_the_field_absent(
    qtbot, tmp_path, monkeypatch,
):
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(7)])
    _pin_clock(monkeypatch, [_t(5), _t(9)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("unsure")
    panel._items_list.setCurrentRow(0)              # d1: 2 s since the key, then d0 at 7
    panel._apply_verdict(None)                      # cleared at 9: d0 current 2 s of the 4 s window
    assert _log_lines(tmp_path)[1]["on_item_since_key_s"] == 2.0
    # a clock stepped back: the window cannot be timed — absent, never 0.0
    _pin_display_clock(monkeypatch, [_t(20)])
    _pin_clock(monkeypatch, [_t(12)])
    panel._items_list.setCurrentRow(1)              # shown at 20
    panel._apply_verdict("confirmed")               # keyed at 12
    assert "d1" not in panel._keyed_on_item_s
    assert "on_item_since_key_s" not in _log_lines(tmp_path)[2]


def test_the_window_field_survives_a_reload_and_is_not_inherited_by_a_disk_loaded_verdict(
    qtbot, tmp_path, monkeypatch,
):
    _pin_display_clock(monkeypatch, [_t(0), _t(6), _t(20), _t(20)])
    _pin_clock(monkeypatch, [_t(6)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")
    assert panel.save() is not None
    panel.refresh()
    assert panel._keyed_on_item_s == {}             # reloaded from disk, where it already lives
    assert panel.save() is not None
    from tnv.review_queue import load_adjudications
    assert load_adjudications(_site(tmp_path))["d0"]["on_item_since_key_s"] == 6.0


# ---------------------------------------------------------------------------
# window_rows_s: every row's seconds inside the keypress window
# ---------------------------------------------------------------------------

def test_every_row_s_seconds_in_the_window_are_logged_so_browsing_can_be_told_from_a_later_verdict(
    qtbot, tmp_path, monkeypatch,
):
    """d0 keyed at 6; the operator goes down to d2 at 10, looks 20 s, comes
    back to d1 at 30 and keys it at 35: the window held d1 for 9 s and d2
    for 20 s. The self-check needs both to say the 20 s were a look at d2
    (keyed later) rather than browsing."""
    _pin_display_clock(monkeypatch, [_t(0), _t(6), _t(10), _t(30), _t(35)])
    _pin_clock(monkeypatch, [_t(6), _t(35)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")          # d0: window {d0: 6}
    panel._items_list.setCurrentRow(2)
    panel._items_list.setCurrentRow(1)
    panel._record_and_advance("confirmed")          # d1: window {d1: 9, d2: 20}
    lines = _log_lines(tmp_path)
    assert lines[0]["window_rows_s"] == {"d0": 6.0}
    assert lines[1]["window_rows_s"] == {"d1": 9.0, "d2": 20.0}
    assert lines[1]["on_item_since_key_s"] == 9.0


def test_the_digit_after_a_c_logs_the_next_row_s_six_seconds_as_the_next_row_s(qtbot, tmp_path, monkeypatch):
    from PySide6.QtGui import QShortcut

    def press(key: str) -> None:
        [s for s in panel.findChildren(QShortcut) if s.key().toString() == key][0].activated.emit()

    _pin_display_clock(monkeypatch, [_t(0), _t(40), _t(46)])
    _pin_clock(monkeypatch, [_t(40), _t(48)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    press("C")
    panel._items_list.setCurrentRow(0)
    press("1")
    lines = _log_lines(tmp_path)
    assert lines[0]["window_rows_s"] == {"d0": 40.0}
    assert lines[1]["window_rows_s"] == {"d1": 6.0, "d0": 2.0}


def test_a_row_whose_visit_could_not_be_timed_is_left_out_of_the_window_rows(qtbot, tmp_path, monkeypatch):
    _pin_display_clock(monkeypatch, [_t(0), _t(5), _t(3)])     # d1 shown at 5, d0 re-shown "at 3": d1's visit untimed
    _pin_clock(monkeypatch, [_t(5), _t(9)])
    _pin_actor(monkeypatch)
    panel = _panel(qtbot, tmp_path)
    panel._record_and_advance("confirmed")
    panel._items_list.setCurrentRow(0)
    panel._apply_verdict("rejected")                # d0 keyed at 9: d0 current 3 → 9 = 6 s; d1's visit None
    lines = _log_lines(tmp_path)
    assert lines[1]["window_rows_s"] == {"d0": 6.0}            # d1 absent, never 0
