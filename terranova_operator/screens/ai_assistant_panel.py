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
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.intake_panels._base import make_card, make_section_header
from terranova_operator.services.calibration_narrator import (
    NarratorContext,
    build_narrator_context,
)
from tnv.ai import (
    AskResponse,
    emit_query_event,
    emit_response_event,
    get_client_for,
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

    section_title = "AI assistant"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._site_dir: Path | None = None
        self._repo_root: Path | None = None
        self._collapsed: bool = True
        self._last_response: AskResponse | None = None
        self._last_context: NarratorContext | None = None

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
        self._reply_box.clear()
        self._diagnostic_label.clear()
        self._last_context = self._rebuild_context()
        self._refresh_enablement()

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
        response = client.ask(context.request)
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

    def last_response(self) -> AskResponse | None:
        return self._last_response

    def last_context(self) -> NarratorContext | None:
        return self._last_context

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
