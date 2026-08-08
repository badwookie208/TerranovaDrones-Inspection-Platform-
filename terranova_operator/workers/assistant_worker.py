from __future__ import annotations

"""QThread wrappers for the AI assistant, and the bridge its consent gate needs.

🔴 WHY. Both assistant entry points ran on the GUI thread — `client.ask` straight
from a slot, and `run_assistant_loop` (up to `DEFAULT_MAX_ROUNDS` sequential API
calls, each of which may invoke tools) likewise. Every other long-running call in
this application is on a `PipelineWorker`; these two were not, so the whole
window froze for the duration and could not be cancelled, moved, or closed.
Compounded by `tnv.ai.client` passing no timeout, one stalled connection froze
the app for the SDK default of 600 s.

🔑 THE HARD PART IS THE APPROVAL GATE, NOT THE THREADING. `run_assistant_loop`
calls `approval_gate(...)` synchronously whenever the model asks for a
side-effecting tool, and that gate shows a modal `ApprovalDialog`. Qt widgets may
only be touched from the GUI thread, so moving the loop to a worker without
moving the dialog back would either crash or corrupt. :class:`ApprovalBridge`
marshals the call: the worker thread blocks, the GUI thread shows the dialog, the
answer travels back. The operator sees the same modal at the same moment; only
the thread it is constructed on changes.

⚠️ The consent semantics are deliberately untouched. #567 established that the
gate must deny by default, deny on dismissal, and be asked once per invocation —
this bridge forwards a decision, it does not make one, and a bridge failure
denies.
"""

from typing import Any, Callable

from PySide6.QtCore import QMutex, QObject, Qt, QThread, QWaitCondition, Signal

from terranova_operator.workers.base import PipelineWorker


class ApprovalBridge(QObject):
    """Runs an approval gate on the GUI thread on behalf of a worker thread.

    Lives on the GUI thread (parent it to a widget). The worker calls
    :meth:`ask`; that emits a queued signal and blocks on a wait condition until
    the GUI thread has run the real gate and stored the answer.

    Deliberately NOT using ``BlockingQueuedConnection``: it deadlocks hard if the
    emitting thread turns out to be the receiving thread, and this class is used
    from tests and from panels that may legitimately call through on the GUI
    thread. :meth:`ask` checks for that case and calls the gate directly.
    """

    _requested = Signal(object, object)

    def __init__(self, gate: Callable[[Any, Any], bool], parent: QObject | None = None):
        super().__init__(parent)
        self._gate = gate
        self._mutex = QMutex()
        self._condition = QWaitCondition()
        self._answer: bool | None = None
        # Queued: the emit happens on the worker thread, the slot must run where
        # this object lives, which is the GUI thread.
        self._requested.connect(self._run_gate, Qt.ConnectionType.QueuedConnection)

    def ask(self, tool_call: Any, tool_def: Any) -> bool:
        """Block the calling thread until the operator answers. Returns their
        decision — and ``False`` if anything at all goes wrong, because an
        approval that cannot be obtained is not an approval."""
        if QThread.currentThread() is self.thread():
            # Already on the GUI thread; a queued round-trip would wait for an
            # event loop that is not running yet and hang.
            return bool(self._gate(tool_call, tool_def))

        self._mutex.lock()
        try:
            self._answer = None
            self._requested.emit(tool_call, tool_def)
            while self._answer is None:
                self._condition.wait(self._mutex)
            return bool(self._answer)
        finally:
            self._mutex.unlock()

    def _run_gate(self, tool_call: Any, tool_def: Any) -> None:
        try:
            answer = bool(self._gate(tool_call, tool_def))
        except Exception:  # noqa: BLE001 — a gate that raised did not approve
            answer = False
        self._mutex.lock()
        self._answer = answer
        self._condition.wakeAll()
        self._mutex.unlock()


class AssistantAskWorker(PipelineWorker):
    """One-shot ``client.ask`` — the "Explain calibration warnings" button.

    No tools, so no approval gate and nothing to marshal.
    """

    def __init__(self, client: Any, request: Any, parent: QObject | None = None):
        super().__init__(parent)
        self._client = client
        self._request = request

    def execute(self) -> Any:
        return self._client.ask(self._request)


class AssistantLoopWorker(PipelineWorker):
    """The tool-using assistant loop.

    ``approval_gate`` must already be marshalled — pass
    ``ApprovalBridge(...).ask``, not the raw gate. The worker cannot check that
    for itself, which is why the panel builds both together.
    """

    def __init__(
        self,
        client: Any,
        request: Any,
        tools: list,
        *,
        audit_emit: Any,
        approval_gate: Callable[[Any, Any], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._request = request
        self._tools = tools
        self._audit_emit = audit_emit
        self._approval_gate = approval_gate

    def execute(self) -> Any:
        from terranova_operator.services.assistant_runner import run_assistant_loop

        return run_assistant_loop(
            client=self._client,
            request=self._request,
            tools=self._tools,
            audit_emit=self._audit_emit,
            approval_gate=self._approval_gate,
        )
