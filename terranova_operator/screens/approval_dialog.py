from __future__ import annotations

"""Operator-approval dialog for side-effect AI tool calls (PR δ''.3
of the adaptive-assistant arc).

The agent loop in :func:`terranova_operator.services.assistant_runner
.run_assistant_loop` calls into the panel's approval gate whenever
the model invokes a tool with ``side_effects=True`` (e.g.
``classify.recategorise`` — rewrites anomalies.json on disk). The
panel passes a callback that opens this dialog and returns the
operator's decision.

The dialog is intentionally explicit: tool name + the inputs the
model wants to pass + a plain-language description of what will
happen + Approve / Reject buttons. **No "trust this tool" /
"approve all future calls" toggle** — every side-effect tool
invocation gets its own approval. The audit-trail invariant
(``approved_by_operator`` on event #34) only holds when every
approval is recorded individually.

The :func:`build_approval_gate` factory returns a closure the
panel can hand to the runner. Closes over the panel's parent
widget so the dialog inherits style + theming.
"""

import json
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from tnv.ai import ToolCall
from tnv.ai.tools import ToolDef


class ApprovalDialog(QDialog):
    """Modal dialog the operator sees when the assistant proposes
    a side-effect tool call.

    Public surface (intended primarily for testing):

    * :meth:`set_tool_call` — bind the dialog to a specific
      :class:`ToolCall` + :class:`ToolDef` before showing.
    * :attr:`approved` — set by the Approve / Reject buttons; read
      by :func:`build_approval_gate` after :meth:`exec` returns.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("aiAssistantApprovalDialog")
        self.setWindowTitle("Approve AI tool call?")
        self.setModal(True)
        self.approved: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        self._tool_label = QLabel(self)
        self._tool_label.setObjectName("approvalToolLabel")
        self._tool_label.setWordWrap(True)
        layout.addWidget(self._tool_label)

        self._desc_label = QLabel(self)
        self._desc_label.setObjectName("approvalDescLabel")
        self._desc_label.setWordWrap(True)
        self._desc_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self._desc_label)

        layout.addWidget(QLabel("Inputs the assistant wants to use:", self))
        self._inputs_box = QPlainTextEdit(self)
        self._inputs_box.setObjectName("approvalInputsBox")
        self._inputs_box.setReadOnly(True)
        self._inputs_box.setMinimumHeight(120)
        layout.addWidget(self._inputs_box)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.NoButton, parent=self
        )
        self._approve_btn = self._buttons.addButton(
            "Approve", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self._approve_btn.setObjectName("approvalApproveBtn")
        self._reject_btn = self._buttons.addButton(
            "Reject", QDialogButtonBox.ButtonRole.RejectRole
        )
        self._reject_btn.setObjectName("approvalRejectBtn")
        self._buttons.accepted.connect(self._on_approved)
        self._buttons.rejected.connect(self._on_rejected)
        layout.addWidget(self._buttons)

    # ------------------------------------------------------------------
    # Public surface
    # ------------------------------------------------------------------

    def set_tool_call(self, tool_call: ToolCall, tool_def: ToolDef) -> None:
        """Bind the dialog to *tool_call* + *tool_def*. Call before
        :meth:`exec`."""
        self._tool_label.setText(
            f"<b>Tool:</b> {tool_call.name}"
        )
        self._desc_label.setText(tool_def.description)
        try:
            rendered = json.dumps(tool_call.inputs, indent=2, sort_keys=True, default=str)
        except Exception:  # pragma: no cover — extreme edge
            rendered = str(tool_call.inputs)
        self._inputs_box.setPlainText(rendered)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _on_approved(self) -> None:
        self.approved = True
        self.accept()

    def _on_rejected(self) -> None:
        self.approved = False
        self.reject()


def build_approval_gate(
    parent: QWidget | None,
) -> Callable[[ToolCall, ToolDef], bool]:
    """Return an approval-gate callable for the agent-loop runner.

    The returned function takes a :class:`ToolCall` + :class:`ToolDef`,
    constructs + shows a fresh :class:`ApprovalDialog`, returns the
    operator's decision as a bool. Each call is independent — no
    cached approvals; every side-effect tool invocation requires a
    fresh modal traversal (the audit-trail invariant).
    """
    def _gate(tool_call: ToolCall, tool_def: ToolDef) -> bool:
        dialog = ApprovalDialog(parent)
        dialog.set_tool_call(tool_call, tool_def)
        dialog.exec()
        return dialog.approved

    return _gate
