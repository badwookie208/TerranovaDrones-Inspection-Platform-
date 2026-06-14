from __future__ import annotations

"""Reusable inline hint widget for form fields.

Introduced 2026-06-14 in PR β of the operator-GUI parity arc to
surface non-blocking guidance next to form fields — the substation-
defaults explainer in the customer form's §9 NERC CIP field is the
first user. PR γ reuses this for the stewardship NAICS callout on
§1 (when an operator types a NAICS code in the stewardship prefix
set 211 / 213 / 111 / 112).

Design constraints:

* **Non-blocking** — never modal, never raises, never prevents Save.
  The form's existing red ``_status_label`` is the only blocking
  validation channel; hints are advisory.
* **Non-modal** — inline in the form layout; no popup, no dialog.
* **Hidden by default** — :meth:`show_hint` reveals; :meth:`clear`
  hides + drops the text. Tests can verify hint state via
  :meth:`is_visible` + :meth:`text` without poking widget internals.
* **Single source of truth** — the calling code passes the message
  text; this widget owns presentation only. PR γ pulls its
  stewardship text from :mod:`tnv._stewardship` so CLI + GUI can't
  drift.
"""

from PySide6.QtWidgets import QLabel, QWidget

_HINT_STYLE = (
    "QLabel { color: #5C6577; font-size: 9pt; padding: 2px 4px; "
    "background-color: #F4F6F8; border-left: 3px solid #4A90E2; }"
)


class ValidationHintWidget(QLabel):
    """Inline advisory hint shown beneath a form field.

    Subclass of :class:`QLabel` so it slots into a :class:`QFormLayout`
    or :class:`QVBoxLayout` without wrapping; the hint text wraps
    when the parent layout shrinks. Hidden by default; call
    :meth:`show_hint` to surface a message + :meth:`clear` to hide.
    Re-calling :meth:`show_hint` with new text updates in place.
    """

    def __init__(
        self,
        text: str = "",
        *,
        parent: QWidget | None = None,
        object_name: str = "",
    ) -> None:
        super().__init__(text, parent)
        if object_name:
            self.setObjectName(object_name)
        self.setWordWrap(True)
        self.setStyleSheet(_HINT_STYLE)
        if text:
            self.show()
        else:
            self.hide()

    def show_hint(self, text: str) -> None:
        """Set the hint text and make the widget visible.

        Empty / whitespace-only text is treated as a clear so the
        caller can route ``show_hint(maybe_text)`` without a
        conditional at every call site.
        """
        stripped = text.strip()
        if not stripped:
            self.clear_hint()
            return
        self.setText(stripped)
        self.show()

    def clear_hint(self) -> None:
        """Hide the hint and drop its text.

        Distinct from :meth:`QLabel.clear` (which only empties the
        text) — this method also hides the widget so a previously-
        shown hint doesn't leave a blank box in the layout.
        """
        self.setText("")
        self.hide()

    def is_visible(self) -> bool:
        """Return True iff the hint is currently shown.

        Test-friendly wrapper around :meth:`QWidget.isVisible` —
        Qt's ``isVisible`` returns False for any widget whose ancestor
        chain isn't shown, which is the wrong answer in unit tests
        where the parent dialog isn't ``show()``'d. We track the
        intent here via the widget's own ``isHidden`` state instead.
        """
        return not self.isHidden()


__all__ = ["ValidationHintWidget"]
