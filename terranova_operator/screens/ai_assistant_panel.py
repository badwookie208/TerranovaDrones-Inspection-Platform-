from __future__ import annotations

"""AI assistant panel for the Process screen (PR β'' of the
adaptive-assistant arc).

A collapsible card the operator can open after a pipeline run
completes to get a plain-language explanation of the run's
calibration warnings. Path B (non-streaming first; streaming
follow-up) — the panel does one-shot
:meth:`tnv.ai.ClaudeAPIClient.ask` calls.

Failure-mode posture per memo Q8: every backend failure surfaces
as ``response.unavailable=True`` with a reason. The panel renders
"AI assistance unavailable: <reason>" + a diagnostic block showing
the raw ``calibration.source_resolved`` events so the operator can
still inspect the data themselves. **Operator workflow MUST NOT
block on the assistant** — that's the load-bearing posture this
panel honours (PR α'' enforces at the client layer; this panel
renders the result).

The Qt panel is intentionally thin — the heavy lifting (audit-log
read, sensitivity-class resolution, prompt assembly) lives in the
pure :mod:`terranova_operator.services.calibration_narrator`
helper so the prompt-side logic is testable without Qt.
"""

import json
import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.approval_dialog import build_approval_gate
from terranova_operator.workers.assistant_worker import (
    ApprovalBridge,
    AssistantAskWorker,
    AssistantLoopWorker,
)
from terranova_operator.screens.intake_panels._base import make_card, make_section_header
from terranova_operator.services.assistant_context import (
    AssistantContext,
    ContextSnapshot,
    build_assistant_context,
)
from terranova_operator.services.assistant_runner import (
    AssistantRunResult,
    run_assistant_loop,
)
from terranova_operator.services.calibration_narrator import (
    NarratorContext,
    build_narrator_context,
)
from terranova_operator.services.suggested_actions import (
    SuggestedAction,
    build_suggested_actions,
)
from tnv.ai import (
    AskRequest,
    AskResponse,
    ToolCall,
    build_system_prompt,
    emit_query_event,
    emit_response_event,
    get_client_for,
)
from tnv.ai.tools import (
    ToolDef,
    emit_tool_call,
    filter_tools_for_sensitivity,
)

logger = logging.getLogger(__name__)


class AIAssistantPanel(QWidget):
    """Collapsible AI assistant card. Renders the
    ``operator_calibration_narrator`` surface — Path B (non-streaming).

    Public surface:

    * :meth:`set_site` — called by the Process screen when a site is
      selected (or after a pipeline run completes). Resets the panel
      to its idle state.
    * :meth:`explain_calibration_warnings` — triggered by the
      explain button. Builds the narrator context, calls the AI
      client, renders the result.

    Internal state:

    * ``_collapsed`` — the operator's preferred posture; default
      collapsed so the panel doesn't disrupt the Process screen's
      primary workflow.
    * ``_last_response`` — the most-recent :class:`AskResponse` (for
      test introspection + the "render the last result" affordance
      after toggling collapsed → expanded).
    """

    #: Emitted when the panel finishes an explain call. Carries the
    #: response (success or unavailable) for the parent screen to log
    #: or refresh related widgets if desired.
    explainFinished = Signal(object)
    #: Emitted with the AssistantRunResult when the tool loop finishes, or
    #: None if it failed. `ask_assistant` used to RETURN the result; it now
    #: starts a worker and cannot, so this is how callers observe the outcome.
    askFinished = Signal(object)

    section_title = "AI assistant"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._site_dir: Path | None = None
        self._repo_root: Path | None = None
        self._collapsed: bool = True
        self._last_response: AskResponse | None = None
        self._last_context: NarratorContext | None = None
        # PR δ''.3 — assistant-loop state. Caller injects a context
        # snapshot via :meth:`set_context_snapshot` (typically from
        # the MainWindow adapter); the agent loop builds a
        # :class:`AssistantContext` from it on each ask.
        self._snapshot: ContextSnapshot | None = None
        self._last_assistant_result: AssistantRunResult | None = None
        self._last_assistant_context: AssistantContext | None = None
        #: The in-flight worker, or None. One at a time by construction.
        self._worker = None
        self._approval_bridge = None
        # Suggested-action buttons rebuilt per set_site / per snapshot.
        # Tracked in a list so the rebuilder can tear them down cleanly.
        self._suggestion_buttons: list[QPushButton] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 24)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.addWidget(make_section_header(self.section_title, self))
        header_row.addStretch(1)
        self._toggle_btn = QPushButton("Show", self)
        self._toggle_btn.setObjectName("aiAssistantToggleBtn")
        self._toggle_btn.setProperty("secondary", True)
        self._toggle_btn.clicked.connect(self._toggle_collapsed)
        header_row.addWidget(self._toggle_btn)
        layout.addLayout(header_row)

        self._card = make_card(self)
        self._card.setObjectName("aiAssistantCard")
        card_layout: QVBoxLayout = self._card.layout()  # type: ignore[assignment]

        self._status_label = QLabel(
            "Run the pipeline first; the explain button activates once "
            "calibration audit events exist for this site.",
            self._card,
        )
        self._status_label.setObjectName("aiAssistantStatusLabel")
        self._status_label.setWordWrap(True)
        card_layout.addWidget(self._status_label)

        action_row = QHBoxLayout()
        self._explain_btn = QPushButton(
            "Explain calibration warnings", self._card
        )
        self._explain_btn.setObjectName("aiAssistantExplainBtn")
        self._explain_btn.setEnabled(False)
        self._explain_btn.clicked.connect(self.explain_calibration_warnings)
        action_row.addWidget(self._explain_btn)
        action_row.addStretch(1)
        card_layout.addLayout(action_row)

        # PR δ''.3 — suggested-action surface. Re-populated by
        # :meth:`_refresh_suggestions` on every set_site /
        # set_context_snapshot. The container exists in the layout
        # even when empty so reflows are cheap.
        self._suggestions_label = QLabel("Suggestions:", self._card)
        self._suggestions_label.setObjectName("aiAssistantSuggestionsLabel")
        self._suggestions_label.setVisible(False)
        card_layout.addWidget(self._suggestions_label)
        self._suggestions_container = QWidget(self._card)
        self._suggestions_container.setObjectName("aiAssistantSuggestionsContainer")
        self._suggestions_layout = QVBoxLayout(self._suggestions_container)
        self._suggestions_layout.setContentsMargins(0, 0, 0, 0)
        self._suggestions_layout.setSpacing(4)
        card_layout.addWidget(self._suggestions_container)

        # PR δ''.3 — free-text question input + Ask button. The
        # agent-loop call site that lights up the tool-use surface
        # δ''.2 wired.
        ask_row = QHBoxLayout()
        self._question_input = QLineEdit(self._card)
        self._question_input.setObjectName("aiAssistantQuestionInput")
        self._question_input.setPlaceholderText(
            "Ask the assistant about this site, finding, or run…"
        )
        self._question_input.returnPressed.connect(self._on_ask_clicked)
        ask_row.addWidget(self._question_input, stretch=1)
        self._ask_btn = QPushButton("Ask", self._card)
        self._ask_btn.setObjectName("aiAssistantAskBtn")
        self._ask_btn.clicked.connect(self._on_ask_clicked)
        ask_row.addWidget(self._ask_btn)
        card_layout.addLayout(ask_row)

        self._reply_box = QTextEdit(self._card)
        self._reply_box.setObjectName("aiAssistantReplyBox")
        self._reply_box.setReadOnly(True)
        self._reply_box.setPlaceholderText(
            "The assistant's plain-language explanation will appear here."
        )
        card_layout.addWidget(self._reply_box)

        self._diagnostic_label = QLabel(
            "", self._card,
        )
        self._diagnostic_label.setObjectName("aiAssistantDiagnosticLabel")
        self._diagnostic_label.setWordWrap(True)
        self._diagnostic_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        card_layout.addWidget(self._diagnostic_label)

        layout.addWidget(self._card)
        self._card.setVisible(False)

    # ------------------------------------------------------------------
    # Public surface
    # ------------------------------------------------------------------

    def set_site(self, site_dir: Path | None, repo_root: Path | None = None) -> None:
        """Bind the panel to a site directory.

        Called by the Process screen after the operator selects a
        site or a pipeline run completes. Resets the panel to its
        idle state — clears the reply box + recomputes button
        enablement against the new site's audit log.
        """
        self._site_dir = Path(site_dir) if site_dir is not None else None
        self._repo_root = Path(repo_root) if repo_root is not None else None
        self._last_response = None
        self._last_assistant_result = None
        self._reply_box.clear()
        self._diagnostic_label.clear()
        self._last_context = self._rebuild_context()
        # Auto-synthesise a minimal ContextSnapshot from the site so
        # the suggested-action surface + the agent-loop ask have a
        # workable context even when no explicit snapshot has been
        # injected. The MainWindow adapter overrides this with a
        # richer snapshot when the panel is hosted there.
        if self._site_dir is not None:
            self._snapshot = ContextSnapshot(
                screen_id="process",
                site_dir=self._site_dir,
                repo_root=self._repo_root,
            )
        else:
            self._snapshot = None
        self._last_assistant_context = self._build_assistant_context()
        self._refresh_enablement()
        self._refresh_suggestions()

    def set_context_snapshot(self, snapshot: ContextSnapshot | None) -> None:
        """Inject a richer :class:`ContextSnapshot` than what
        :meth:`set_site` auto-synthesises.

        Typically called by the MainWindow adapter (see
        :meth:`terranova_operator.main_window.MainWindow.
        current_context_snapshot`) so the agent loop knows which
        screen / customer / finding the operator is on. The
        snapshot's ``site_dir`` overrides any prior :meth:`set_site`
        binding; pass ``None`` to clear.
        """
        if snapshot is not None:
            self._snapshot = snapshot
            self._site_dir = (
                Path(snapshot.site_dir) if snapshot.site_dir is not None else None
            )
            self._repo_root = (
                Path(snapshot.repo_root) if snapshot.repo_root is not None else None
            )
        else:
            self._snapshot = None
        self._last_assistant_context = self._build_assistant_context()
        self._last_context = self._rebuild_context()
        self._refresh_enablement()
        self._refresh_suggestions()

    def ask_assistant(self, question: str) -> AssistantRunResult | None:
        """Run the context-aware assistant loop with *question*.

        Wires :class:`AssistantContext` (δ''.1) + the tool registry
        (δ''.2) into the agent loop in
        :mod:`terranova_operator.services.assistant_runner`. Each
        tool call the model invokes is audited via
        :func:`tnv.ai.tools.emit_tool_call` (event #34). Side-
        effect tools surface the :class:`ApprovalDialog` modal
        before they execute; read-only tools run without prompting.

        Returns the :class:`AssistantRunResult` so callers (tests,
        the parent screen) can introspect the outcome.
        """
        question_clean = (question or "").strip()
        if not question_clean:
            return None
        ctx = self._build_assistant_context()
        self._last_assistant_context = ctx
        if ctx is None:
            self._status_label.setText("Select a site first.")
            return None

        request = AskRequest(
            user_question=question_clean,
            system_prompt=build_system_prompt(
                role="operator",
                sensitivity_class=ctx.sensitivity_class,
                surface="operator_calibration_narrator",
                structured_context=self._compact_context_dict(ctx),
                context_label="Workflow context",
            ),
            sensitivity_class=ctx.sensitivity_class,
            role="operator",
            surface="operator_calibration_narrator",
            tenant_id=ctx.tenant_id,
        )
        tools = filter_tools_for_sensitivity(ctx.sensitivity_class)
        client = get_client_for(ctx.sensitivity_class, tenant_dir=ctx.tenant_dir)

        # Emit the parent ai_assistance.query event before the loop
        # runs so the compliance chain query → response → tool_call
        # has a deterministic top-level anchor.
        if self._site_dir is not None:
            emit_query_event(
                site_dir=self._site_dir,
                tenant_id=ctx.tenant_id,
                site_id=self._site_short_id(),
                mission_id="",
                domain="solar",
                actor="terranova_operator.screens.ai_assistant_panel",
                surface="operator_calibration_narrator",
                role="operator",
                sensitivity_class=ctx.sensitivity_class,
                backend=client.backend,
                prompt_token_count=None,
                history_turn_count=0,
            )

        # 🔴 THIS USED TO RUN INLINE, ON THE GUI THREAD. `run_assistant_loop`
        # makes up to DEFAULT_MAX_ROUNDS sequential API calls, so the window
        # froze for the whole conversation — unmovable, uncloseable, no cancel,
        # and (until `DEFAULT_REQUEST_TIMEOUT_S`) up to 600 s per call.
        #
        # 🔑 The gate is wrapped in an ApprovalBridge, not passed raw: the loop
        # calls it synchronously from the worker thread, and it shows a modal
        # QDialog, which may only be touched on the GUI thread.
        self._approval_bridge = ApprovalBridge(build_approval_gate(self), self)
        worker = AssistantLoopWorker(
            client, request, tools,
            audit_emit=self._build_audit_emit(ctx),
            approval_gate=self._approval_bridge.ask,
            parent=self,
        )
        self._worker = worker
        self._set_busy(True, "Thinking…")
        worker.finished_work.connect(
            lambda result, c=ctx: self._on_assistant_finished(result, c))
        worker.failed.connect(self._on_assistant_failed)
        worker.start()
        return None

    def _on_assistant_finished(self, result, ctx) -> None:
        self._set_busy(False)
        self._last_assistant_result = result

        if self._site_dir is not None and result.last_response is not None:
            emit_response_event(
                site_dir=self._site_dir,
                tenant_id=ctx.tenant_id,
                site_id=self._site_short_id(),
                mission_id="",
                domain="solar",
                actor="terranova_operator.screens.ai_assistant_panel",
                surface="operator_calibration_narrator",
                role="operator",
                sensitivity_class=ctx.sensitivity_class,
                backend=result.last_response.backend,
                response_token_count=result.last_response.response_token_count,
                latency_ms=result.last_response.latency_ms,
                model_version=result.last_response.model_version,
                unavailable_reason=result.reason,
            )

        self._render_assistant_result(result, ctx)
        self.askFinished.emit(result)

    def _on_assistant_failed(
        self, exc_type: str, message: str, tb: str
    ) -> None:
        """A worker-side crash must reach the operator. Qt would otherwise drop
        it: the old inline call at least raised into a slot, and even that was
        swallowed to a stderr that is None under pythonw."""
        logger.warning("assistant loop failed: %s%s%s", exc_type, chr(10), tb)
        self._set_busy(False)
        self._status_label.setText(f"Assistant failed: {exc_type}")
        self.askFinished.emit(None)

    def explain_calibration_warnings(self) -> None:
        """Trigger an AI assistance call. Idempotent; safe to click
        repeatedly — the last response is overwritten each time."""
        if self._site_dir is None:
            self._status_label.setText("No site selected.")
            return
        context = self._last_context or self._rebuild_context()
        self._last_context = context

        if context.request is None:
            # No calibration warnings → don't burn a backend call.
            self._reply_box.clear()
            self._status_label.setText(
                "No calibration warnings on this run — nothing to explain."
            )
            self._diagnostic_label.clear()
            self._last_response = None
            self.explainFinished.emit(None)
            return

        client = get_client_for(
            context.sensitivity_class, tenant_dir=context.tenant_dir
        )
        worker = AssistantAskWorker(client, context.request, parent=self)
        self._worker = worker
        self._set_busy(True, "Asking…")
        worker.finished_work.connect(
            lambda response, c=context: self._on_explain_finished(response, c))
        worker.failed.connect(self._on_explain_failed)
        worker.start()

    def _on_explain_failed(
        self, exc_type: str, message: str, tb: str
    ) -> None:
        logger.warning("assistant explain failed: %s%s%s", exc_type, chr(10), tb)
        self._set_busy(False)
        self._status_label.setText(f"Assistant failed: {exc_type}")
        self.explainFinished.emit(None)

    def _on_explain_finished(self, response, context) -> None:
        self._set_busy(False)
        self._last_response = response

        emit_query_event(
            site_dir=context.site_dir or self._site_dir,
            tenant_id=context.tenant_id,
            site_id=self._site_short_id(),
            mission_id="",
            domain="solar",  # PR β'' surface is solar-first.
            actor="terranova_operator.screens.ai_assistant_panel",
            surface="operator_calibration_narrator",
            role="operator",
            sensitivity_class=context.sensitivity_class,
            backend=response.backend or client.backend,
            prompt_token_count=response.prompt_token_count,
            history_turn_count=len(context.request.history),
        )
        emit_response_event(
            site_dir=context.site_dir or self._site_dir,
            tenant_id=context.tenant_id,
            site_id=self._site_short_id(),
            mission_id="",
            domain="solar",
            actor="terranova_operator.screens.ai_assistant_panel",
            surface="operator_calibration_narrator",
            role="operator",
            sensitivity_class=context.sensitivity_class,
            backend=response.backend or client.backend,
            response_token_count=response.response_token_count,
            latency_ms=response.latency_ms,
            model_version=response.model_version,
            unavailable_reason=response.reason,
        )

        if response.unavailable:
            self._render_unavailable(response, context)
        else:
            self._render_reply(response)
        self.explainFinished.emit(response)

    # ------------------------------------------------------------------
    # Test affordances
    # ------------------------------------------------------------------

    def is_busy(self) -> bool:
        """True while an assistant call is in flight on a worker thread."""
        return self._worker is not None and self._worker.isRunning()

    def _set_busy(self, busy: bool, message: str = "") -> None:
        """Disable the two entry points while a call is in flight.

        Not merely cosmetic: without it a second click starts a second worker,
        the first result is overwritten by whichever finishes last, and the
        audit chain gains two `ai_assistance.query` events for one visible
        answer. The old inline call was serialised by the frozen UI — the freeze
        was the concurrency control.
        """
        self._ask_btn.setEnabled(not busy)
        self._explain_btn.setEnabled(not busy)
        self._question_input.setEnabled(not busy)
        if busy:
            self._status_label.setText(message)
        if not busy:
            self._worker = None
            self._refresh_enablement()

    def shutdown(self) -> None:
        """Stop waiting on a call when the app is closing.

        A QThread still running at interpreter shutdown prints
        "QThread: Destroyed while thread is still running" and can crash on the
        way out; #566 established that panels get an explicit teardown.
        """
        worker = self._worker
        if worker is None:
            return
        try:
            worker.cancel()
            worker.wait(2000)
        except Exception:  # noqa: BLE001 — closing must not be blockable
            logger.warning("assistant worker did not stop cleanly", exc_info=True)

    def last_response(self) -> AskResponse | None:
        return self._last_response

    def last_context(self) -> NarratorContext | None:
        return self._last_context

    def last_assistant_result(self) -> AssistantRunResult | None:
        return self._last_assistant_result

    def last_assistant_context(self) -> AssistantContext | None:
        return self._last_assistant_context

    def suggestion_count(self) -> int:
        return len(self._suggestion_buttons)

    def is_collapsed(self) -> bool:
        return self._collapsed

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _toggle_collapsed(self) -> None:
        self._collapsed = not self._collapsed
        self._card.setVisible(not self._collapsed)
        self._toggle_btn.setText("Hide" if not self._collapsed else "Show")
        # If we're expanding for the first time after a site change,
        # rebuild the context so enablement is fresh.
        if not self._collapsed and self._last_context is None:
            self._last_context = self._rebuild_context()
            self._refresh_enablement()

    def _rebuild_context(self) -> NarratorContext | None:
        if self._site_dir is None:
            return None
        try:
            return build_narrator_context(
                self._site_dir, repo_root=self._repo_root
            )
        except Exception:  # pragma: no cover — narrator is best-effort
            logger.exception(
                "ai_assistant_panel: build_narrator_context raised for %s",
                self._site_dir,
            )
            return None

    def _refresh_enablement(self) -> None:
        context = self._last_context
        has_warnings = bool(context and context.has_warnings)
        self._explain_btn.setEnabled(has_warnings)
        if context is None or self._site_dir is None:
            self._status_label.setText(
                "Run the pipeline first; the explain button activates "
                "once calibration audit events exist for this site."
            )
        elif has_warnings:
            n_warn = len(context.iec_warnings)
            n_resolved = len(context.source_resolved_events)
            self._status_label.setText(
                f"Found {n_warn} validity warning(s) + {n_resolved} "
                f"source-resolved event(s) for this run. Click below "
                f"for a plain-language explanation."
            )
        else:
            self._status_label.setText(
                "No calibration audit events for this site yet — "
                "run the pipeline first."
            )

    def _render_reply(self, response: AskResponse) -> None:
        self._reply_box.setPlainText(response.text)
        latency_part = (
            f" (latency {int(response.latency_ms)} ms)"
            if response.latency_ms is not None
            else ""
        )
        self._status_label.setText(
            f"Explanation rendered via {response.backend}{latency_part}."
        )
        self._diagnostic_label.clear()

    def _render_unavailable(
        self, response: AskResponse, context: NarratorContext
    ) -> None:
        reason = response.reason or "unknown"
        self._reply_box.clear()
        self._status_label.setText(
            f"AI assistance unavailable: {reason}. "
            f"Raw calibration events are shown below for manual review."
        )
        # Diagnostic block: render the raw events so the operator can
        # still inspect the data themselves. Caps the rendered length
        # so the panel doesn't grow unboundedly on a heavily-warned
        # run; the full audit log is on disk for deep review.
        events_summary = {
            "iec_validity_warnings": list(context.iec_warnings)[:3],
            "source_resolved_events": list(context.source_resolved_events)[:3],
        }
        try:
            rendered = json.dumps(
                events_summary, indent=2, sort_keys=True, default=str
            )
        except Exception:  # pragma: no cover
            rendered = str(events_summary)
        self._diagnostic_label.setText(
            f"Diagnostic — most-recent calibration audit events:\n{rendered}"
        )

    def _site_short_id(self) -> str:
        if self._site_dir is None:
            return ""
        return self._site_dir.name

    # ------------------------------------------------------------------
    # PR δ''.3 — agent-loop + suggested-action internals
    # ------------------------------------------------------------------

    def _build_assistant_context(self) -> AssistantContext | None:
        """Build an :class:`AssistantContext` from the current
        snapshot. Returns ``None`` when no snapshot is bound (panel
        renders an empty suggestion list + disabled Ask)."""
        if self._snapshot is None:
            return None
        try:
            return build_assistant_context(self._snapshot)
        except Exception:  # pragma: no cover — best-effort
            logger.exception(
                "ai_assistant_panel: build_assistant_context raised"
            )
            return None

    def _compact_context_dict(self, ctx: AssistantContext) -> dict:
        """Render the :class:`AssistantContext` into the JSON shape
        the system prompt embeds. Metadata-only — no full audit
        event payloads (capped + summarised; the model can call
        ``audit_log.read_events`` if it wants the full data)."""
        out: dict = {"screen_id": ctx.screen_id}
        if ctx.site is not None:
            out["site"] = {
                "short_id": ctx.site.short_id,
                "name": ctx.site.name,
                "vertical": ctx.site.vertical,
                "capacity_mw": ctx.site.capacity_mw,
                "anomaly_count": ctx.site.anomaly_count,
                "high_severity_count": ctx.site.high_severity_count,
                "p1_recoverable_annual_usd": ctx.site.p1_recoverable_annual_usd,
            }
        if ctx.customer is not None:
            out["customer"] = {
                "slug": ctx.customer.slug,
                "legal_name": ctx.customer.legal_name,
                "trade_name": ctx.customer.trade_name,
            }
        if ctx.selected_finding is not None:
            out["selected_finding"] = ctx.selected_finding.payload
        if ctx.recent_audit_events:
            out["recent_audit_event_summary"] = [
                {"event_type": ev.get("event_type", ""),
                 "severity": ev.get("severity", "")}
                for ev in ctx.recent_audit_events[:8]
                if isinstance(ev, dict)
            ]
        return out

    def _build_audit_emit(self, ctx: AssistantContext):
        """Closure that emits ``ai_assistance.tool_call`` (#34)
        with the right routing metadata + site / tenant context
        attached. The agent-loop runner calls this per tool."""
        site_dir = self._site_dir

        def _emit(
            tool_call: ToolCall,
            tool_def: ToolDef,
            tool_output: dict,
            latency_ms: float,
            approved: bool,
        ) -> None:
            if site_dir is None:
                return
            summariser = tool_def.summarise_output
            try:
                summary = summariser(tool_output) if summariser is not None else {
                    "keys": sorted(tool_output.keys()),
                }
            except Exception:  # pragma: no cover — best-effort
                summary = {"summary_failed": True}
            emit_tool_call(
                site_dir=site_dir,
                tenant_id=ctx.tenant_id,
                site_id=self._site_short_id(),
                mission_id="",
                domain="solar",
                actor="terranova_operator.screens.ai_assistant_panel",
                tool_name=tool_call.name,
                tool_inputs=tool_call.inputs,
                tool_outputs_summary=summary,
                latency_ms=latency_ms,
                surface="operator_calibration_narrator",
                role="operator",
                sensitivity_class=ctx.sensitivity_class,
                side_effects=tool_def.side_effects,
                approved_by_operator=approved,
            )

        return _emit

    def _refresh_suggestions(self) -> None:
        """Tear down + rebuild the suggested-action buttons against
        the current :class:`AssistantContext`."""
        # Drop the existing buttons.
        while self._suggestion_buttons:
            btn = self._suggestion_buttons.pop()
            self._suggestions_layout.removeWidget(btn)
            btn.deleteLater()

        ctx = self._last_assistant_context
        suggestions: list[SuggestedAction] = (
            build_suggested_actions(ctx) if ctx is not None else []
        )

        for action in suggestions:
            btn = QPushButton(action.label, self._suggestions_container)
            btn.setObjectName(f"aiAssistantSuggestionBtn:{action.category}")
            if action.rationale:
                btn.setToolTip(action.rationale)
            btn.clicked.connect(
                # Capture the prompt in the default argument so each
                # button fires its own canned prompt at click time.
                lambda _checked=False, prompt=action.prompt: self.ask_assistant(prompt)
            )
            self._suggestions_layout.addWidget(btn)
            self._suggestion_buttons.append(btn)

        self._suggestions_label.setVisible(bool(suggestions))

    def _render_assistant_result(
        self, result: AssistantRunResult, ctx: AssistantContext,
    ) -> None:
        """Render the agent-loop outcome into the reply box +
        status label."""
        if result.unavailable:
            reason = result.reason or "unknown"
            self._reply_box.clear()
            self._status_label.setText(
                f"AI assistance unavailable: {reason}. "
                f"The operator workflow is unaffected."
            )
            self._diagnostic_label.clear()
            return
        self._reply_box.setPlainText(result.final_text)
        rounds_part = (
            f"{result.rounds_used} round(s); "
            f"{result.tool_calls_made} tool call(s)"
        )
        halt_part = " (round cap)" if result.halted_at_round_cap else ""
        self._status_label.setText(
            f"Assistant ran {rounds_part}{halt_part}."
        )
        self._diagnostic_label.clear()

    def _on_ask_clicked(self) -> None:
        question = self._question_input.text().strip()
        if not question:
            return
        # Clear the input so the operator can ask again quickly.
        self._question_input.clear()
        self.ask_assistant(question)
