from __future__ import annotations

"""The AI approval gate — the only human consent checkpoint in the assistant path.

🔴 IT HAD NO TESTS AT ALL. `ApprovalDialog` was never constructed by anything in the
suite, and `build_approval_gate` was never called. The runner showed 100% coverage,
but only ever against `_always_approve` / `_always_reject` test doubles — the one
collaborator carrying the consent semantics was always faked. A mutation making
`_on_rejected` set `approved = True` left all 647 tests passing: the operator clicks
**Reject**, the tool runs anyway, and the audit records `approved_by_operator=True`.

🔴 AND THE UNTESTEDNESS CONCEALED A REAL FAIL-OPEN. Qt promotes the first
`autoDefault` button to the dialog's default when it is shown, and that was Approve —
so pressing **Enter** approved the call. After typing a question into the assistant,
one Return keystroke of muscle memory approved a side-effecting tool (e.g.
`classify.recategorise`, which rewrites anomalies.json on disk).

These tests drive the real dialog. They are the ones that would have caught both.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from terranova_operator.screens.approval_dialog import (
    ApprovalDialog,
    build_approval_gate,
)
from tnv.ai import ToolCall
from tnv.ai.tools import ToolDef


def _call() -> ToolCall:
    return ToolCall(id="tc-1", name="classify.recategorise",
                    inputs={"anomaly_id": "det-0007", "new_class": "module_outage"})


def _tool() -> ToolDef:
    return ToolDef(
        name="classify.recategorise",
        description="Rewrite an anomaly's class in anomalies.json.",
        input_schema={"type": "object"},
        callable=lambda **kw: {"ok": True},
        allowed_sensitivity_classes=("farmer_confidential",),
        side_effects=True,
    )


def _dialog(qtbot) -> ApprovalDialog:
    dialog = ApprovalDialog()
    qtbot.addWidget(dialog)
    dialog.set_tool_call(_call(), _tool())
    return dialog


# --------------------------------------------------------------------------- #
# The consent semantics                                                        #
# --------------------------------------------------------------------------- #


def test_reject_denies(qtbot):
    """🔴 THE MUTATION THAT SURVIVED. `_on_rejected` setting `approved = True` left
    the whole suite green, because nothing ever constructed this dialog."""
    dialog = _dialog(qtbot)

    dialog._on_rejected()

    assert dialog.approved is False


def test_approve_approves(qtbot):
    """Guards the guard: a gate that always denies is useless, and the operator would
    route around it."""
    dialog = _dialog(qtbot)

    dialog._on_approved()

    assert dialog.approved is True


def test_a_fresh_dialog_denies_by_default(qtbot):
    """Every path that does not explicitly approve must land on deny."""
    assert _dialog(qtbot).approved is False


# --------------------------------------------------------------------------- #
# Dismissal is a NO, by construction rather than by luck                       #
# --------------------------------------------------------------------------- #


def test_pressing_enter_does_not_approve(qtbot):
    """🔴 THE REAL FAIL-OPEN, found by driving the widget rather than reading it.

    Qt makes the first `autoDefault` button the default on show; Approve was first.
    One Return keystroke — muscle memory straight after typing into the assistant —
    approved a tool call that rewrites anomalies.json, and the audit recorded it as
    operator-approved. A consent dialog must not have a one-keystroke YES.
    """
    dialog = _dialog(qtbot)
    dialog.show()
    QApplication.processEvents()

    QApplication.sendEvent(dialog, QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()

    assert dialog.approved is False, "Enter approved a side-effect tool call"


def test_reject_is_the_default_button(qtbot):
    """Pins the mechanism, not just the symptom: if a later edit re-adds Approve as
    the default, the Enter test above could pass for an unrelated reason."""
    dialog = _dialog(qtbot)
    dialog.show()
    QApplication.processEvents()

    assert dialog._reject_btn.isDefault() is True
    assert dialog._approve_btn.isDefault() is False


def test_dismissing_the_dialog_denies_even_after_an_approve(qtbot):
    """Escape and the window's X call `QDialog.reject()` DIRECTLY — they never reach
    `_on_rejected`. That used to be safe only because `approved` defaults to False,
    i.e. the denial rested on an initialiser rather than on the dismissal being
    handled. This forces the stale-True case to prove it."""
    dialog = _dialog(qtbot)
    dialog.approved = True                 # as if Approve had been clicked first

    dialog.reject()                        # Escape / window close

    assert dialog.approved is False


# --------------------------------------------------------------------------- #
# The gate the runner actually receives                                        #
# --------------------------------------------------------------------------- #


def test_the_gate_returns_the_operators_decision(qtbot, monkeypatch):
    """`build_approval_gate` was never called by any test. It is the seam the runner
    depends on, so its contract — exec the dialog, return `approved` — needs pinning."""
    seen: list[ApprovalDialog] = []
    real_exec = ApprovalDialog.exec

    def _fake_exec(self):
        seen.append(self)
        self._on_approved()                # stand in for the operator clicking Approve
        return 1

    monkeypatch.setattr(ApprovalDialog, "exec", _fake_exec)
    gate = build_approval_gate(None)

    assert gate(_call(), _tool()) is True
    assert len(seen) == 1, "the gate did not construct and exec a dialog"

    monkeypatch.setattr(ApprovalDialog, "exec", real_exec)


def test_the_gate_denies_when_the_operator_rejects(qtbot, monkeypatch):
    monkeypatch.setattr(ApprovalDialog, "exec",
                        lambda self: (self._on_rejected(), 0)[1])
    gate = build_approval_gate(None)

    assert gate(_call(), _tool()) is False


def test_every_call_gets_its_own_dialog(qtbot, monkeypatch):
    """🔑 The audit-trail invariant: `approved_by_operator` on event #34 only means
    something if every side-effect invocation was approved individually. No caching,
    no "approve all future calls"."""
    count = {"n": 0}

    def _fake_exec(self):
        count["n"] += 1
        self._on_approved()
        return 1

    monkeypatch.setattr(ApprovalDialog, "exec", _fake_exec)
    gate = build_approval_gate(None)

    gate(_call(), _tool())
    gate(_call(), _tool())

    assert count["n"] == 2, "a second call reused the first approval"


def test_the_dialog_shows_what_will_happen(qtbot):
    """The operator cannot consent to something they cannot see: the tool name, what
    it does, and the exact inputs must all be on screen."""
    dialog = _dialog(qtbot)

    assert "classify.recategorise" in dialog._tool_label.text()
    assert "anomalies.json" in dialog._desc_label.text()
    inputs = dialog._inputs_box.toPlainText()
    assert "det-0007" in inputs and "module_outage" in inputs
