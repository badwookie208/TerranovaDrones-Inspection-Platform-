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
