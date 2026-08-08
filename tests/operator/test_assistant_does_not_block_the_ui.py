from __future__ import annotations

"""The assistant runs off the GUI thread, and its consent gate still runs on it.

🔴 THE DEFECT. Both entry points called the backend inline from a Qt slot:
`client.ask` for "Explain calibration warnings", and `run_assistant_loop` — up to
`DEFAULT_MAX_ROUNDS` sequential API calls, each possibly invoking tools — for the
question box. Every other long-running call in this application is on a
`PipelineWorker`; these two were not. So the window froze for the whole
conversation: unmovable, uncloseable, no cancel, nothing on screen to say why.

🔴 AND NOTHING PASSED A TIMEOUT, so each call inherited the anthropic SDK default
of **600 s**. One stalled connection froze the application for ten minutes; a
stalled tool loop, considerably longer.

🔑 THE HARD PART IS THE CONSENT GATE, NOT THE THREADING. `run_assistant_loop`
calls `approval_gate(...)` synchronously whenever the model requests a
side-effecting tool, and that gate shows a modal `ApprovalDialog`. Qt widgets may
only be touched from the GUI thread. Moving the loop to a worker without moving
the dialog back would crash or corrupt — so `ApprovalBridge` marshals it. The
operator sees the same modal at the same moment; only the constructing thread
changes, and #567's semantics (deny by default, deny on dismissal, asked once per
invocation) are untouched.
"""

import threading

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QThread

from terranova_operator.workers.assistant_worker import (
    ApprovalBridge,
    AssistantAskWorker,
)
from tnv.ai import AskRequest, AskResponse


# --------------------------------------------------------------------------- #
# The timeout                                                                  #
# --------------------------------------------------------------------------- #


def _fake_anthropic(monkeypatch, captured: dict):
    """Stand in for the SDK so the constructor's kwargs are observable."""
    import sys
    import types

    mod = types.ModuleType("anthropic")

    class _Messages:
        def create(self, **kw):
            raise RuntimeError("no network in tests")

    class _Anthropic:
        def __init__(self, **kw):
            captured.update(kw)
            self.messages = _Messages()

    mod.Anthropic = _Anthropic
    monkeypatch.setitem(sys.modules, "anthropic", mod)


def test_ask_passes_an_explicit_timeout(monkeypatch):
    """🔴 `anthropic.Anthropic()` took the SDK default of 600 s. On the GUI
    thread that was a ten-minute freeze per call."""
    from tnv.ai.client import DEFAULT_REQUEST_TIMEOUT_S, ClaudeAPIClient

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured: dict = {}
    _fake_anthropic(monkeypatch, captured)

    ClaudeAPIClient().ask(AskRequest(user_question="q", system_prompt="s"))

    assert captured.get("timeout") == DEFAULT_REQUEST_TIMEOUT_S


def test_ask_with_tools_passes_it_too(monkeypatch):
    """The tool loop is the WORSE path — it makes several of these in sequence,
    so a missing timeout there multiplies."""
    from tnv.ai.client import DEFAULT_REQUEST_TIMEOUT_S, ClaudeAPIClient

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured: dict = {}
    _fake_anthropic(monkeypatch, captured)

    ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="q", system_prompt="s"), tools=[])

    assert captured.get("timeout") == DEFAULT_REQUEST_TIMEOUT_S


def test_the_timeout_is_survivable_and_graceful(monkeypatch):
    """A timeout must degrade the way every other backend failure does, not
    raise into a slot: the surface renders "unavailable", it does not crash."""
    from tnv.ai.client import ClaudeAPIClient

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _fake_anthropic(monkeypatch, {})

    response = ClaudeAPIClient().ask(
        AskRequest(user_question="q", system_prompt="s"))

    assert response.unavailable is True
    assert response.reason == "api_call_failed"


def test_the_timeout_is_bounded_and_generous():
    """Pins the VALUE, not just its presence. Too low truncates a real answer;
    too high is the bug again with extra steps."""
    from tnv.ai.client import DEFAULT_REQUEST_TIMEOUT_S

    assert 30.0 <= DEFAULT_REQUEST_TIMEOUT_S <= 180.0


# --------------------------------------------------------------------------- #
# Off the GUI thread                                                           #
# --------------------------------------------------------------------------- #


class _ThreadRecordingClient:
    """Records which thread the backend call actually happened on."""

    backend = "test"

    def __init__(self) -> None:
        self.called_on: int | None = None

    def ask(self, request):
        self.called_on = threading.get_ident()
        return AskResponse(text="ok", backend=self.backend)


def test_the_backend_call_happens_on_another_thread(qtbot):
    """🔴 THE DEFECT ITSELF, stated as the thing that is actually true or false.
    Everything else here is a consequence."""
    client = _ThreadRecordingClient()
    worker = AssistantAskWorker(
        client, AskRequest(user_question="q", system_prompt="s"))

    with qtbot.waitSignal(worker.finished_work, timeout=5000):
        worker.start()

    assert client.called_on is not None
    assert client.called_on != threading.get_ident(), (
        "the backend call ran on the GUI thread")


def test_the_result_comes_back(qtbot):
    """Guards the guard: a worker that never returns anything would satisfy the
    thread assertion above perfectly."""
    worker = AssistantAskWorker(
        _ThreadRecordingClient(), AskRequest(user_question="q", system_prompt="s"))

    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()

    assert blocker.args[0].text == "ok"


def test_a_crash_in_the_worker_reaches_the_caller(qtbot):
    """A worker exception is not printed anywhere useful under pythonw. It has
    to arrive as a signal or it is invisible."""
    class _Boom:
        backend = "test"

        def ask(self, request):
            raise RuntimeError("synthetic")

    worker = AssistantAskWorker(
        _Boom(), AskRequest(user_question="q", system_prompt="s"))

    with qtbot.waitSignal(worker.failed, timeout=5000) as blocker:
        worker.start()

    assert "RuntimeError" in blocker.args[0]


# --------------------------------------------------------------------------- #
# The consent gate still runs on the GUI thread                                #
# --------------------------------------------------------------------------- #


def test_the_gate_runs_on_the_gui_thread_when_called_from_a_worker(qtbot):
    """🔑 THE LOAD-BEARING ONE. `ApprovalDialog` is a QDialog; constructing it on
    a worker thread is undefined behaviour. The bridge must hop back."""
    seen: dict = {}
    gui_thread = threading.get_ident()

    def _gate(call, tool):
        seen["thread"] = threading.get_ident()
        return True

    bridge = ApprovalBridge(_gate)
    answers: list[bool] = []

    class _Caller(QThread):
        def run(self):
            answers.append(bridge.ask("call", "tool"))

    caller = _Caller()
    with qtbot.waitSignal(caller.finished, timeout=5000):
        caller.start()

    assert answers == [True], "the worker never got an answer back"
    assert seen["thread"] == gui_thread, "the dialog would have run off-thread"


def test_the_gates_answer_travels_back(qtbot):
    """A bridge that always approved would pass the thread test above. The
    operator's actual decision is the payload."""
    bridge = ApprovalBridge(lambda call, tool: False)
    answers: list[bool] = []

    class _Caller(QThread):
        def run(self):
            answers.append(bridge.ask("call", "tool"))

    caller = _Caller()
    with qtbot.waitSignal(caller.finished, timeout=5000):
        caller.start()

    assert answers == [False], "a denial did not survive the hop"


def test_calling_on_the_gui_thread_does_not_deadlock(qtbot):
    """The bridge is reachable from the GUI thread too (tests, and any future
    inline caller). A queued round-trip would wait on an event loop that is not
    running and hang forever, so that case calls straight through."""
    bridge = ApprovalBridge(lambda call, tool: True)

    assert bridge.ask("call", "tool") is True


def test_a_gate_that_raises_denies(qtbot):
    """Fail closed. An approval that could not be obtained is not an approval —
    #567's whole point."""
    def _boom(call, tool):
        raise RuntimeError("dialog exploded")

    bridge = ApprovalBridge(_boom)
    answers: list[bool] = []

    class _Caller(QThread):
        def run(self):
            answers.append(bridge.ask("call", "tool"))

    caller = _Caller()
    with qtbot.waitSignal(caller.finished, timeout=5000):
        caller.start()

    assert answers == [False]


# --------------------------------------------------------------------------- #
# What the operator sees while it runs                                         #
# --------------------------------------------------------------------------- #


def test_the_panel_disables_its_entry_points_while_running(qtbot, tmp_path):
    """Not cosmetic: a second click used to be impossible because the UI was
    frozen — the freeze WAS the concurrency control. Without the freeze, two
    workers race, the later result overwrites the earlier, and the audit chain
    gains two query events for one visible answer."""
    from terranova_operator.screens.ai_assistant_panel import AIAssistantPanel

    panel = AIAssistantPanel()
    qtbot.addWidget(panel)

    panel._set_busy(True, "Thinking…")
    assert panel._ask_btn.isEnabled() is False
    assert panel._explain_btn.isEnabled() is False
    assert panel._question_input.isEnabled() is False
    assert "Thinking" in panel._status_label.text()

    panel._set_busy(False)
    assert panel._question_input.isEnabled() is True


def test_shutdown_is_safe_with_no_worker(qtbot):
    """Called on every app close, including the overwhelmingly common case where
    the assistant was never used."""
    from terranova_operator.screens.ai_assistant_panel import AIAssistantPanel

    panel = AIAssistantPanel()
    qtbot.addWidget(panel)

    panel.shutdown()          # must not raise


def test_the_process_panel_forwards_shutdown(qtbot, tmp_path, monkeypatch):
    """The assistant lives INSIDE the Process panel, and the shell's closeEvent
    walks the pipeline panels. Without the hop the worker outlives the window —
    the same wiring gap #566 found in the field-tablet server."""
    from terranova_operator.screens.pipeline_panels.process import (
        ProcessPipelinePanel,
    )

    panel = ProcessPipelinePanel(tmp_path)
    qtbot.addWidget(panel)
    called: list[str] = []
    monkeypatch.setattr(panel._ai_panel, "shutdown",
                        lambda: called.append("shutdown"))

    panel.shutdown()

    assert called == ["shutdown"]
