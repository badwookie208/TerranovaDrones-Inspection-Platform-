from __future__ import annotations

"""Turn a worker failure into operator-facing plain language — never a traceback.

The PySide6 operator app is driven by a field hire on a laptop, often with no
terminal and no signal (the GUI-first / no-traceback mandate). A raw
``traceback.format_exc()`` dumped into a ``QMessageBox`` or the run log is noise
at the exact moment the operator most needs a *next action*. This module maps a
worker's ``failed(exc_type, traceback_text)`` signal to a short **headline + next
action**, and writes the FULL trace to a user-writable log file for support — so
the technical detail is preserved, just never surfaced in the UI.

Contract: :func:`present_failure` returns strings that are ALWAYS safe to show —
they never contain the traceback. An exception type with no specific guidance
still gets the generic (safe) message, so a new/unmapped error can never leak a
trace by omission.
"""

import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

#: User-writable log the operator can attach to a support request. Cross-run and
#: cross-site (not under any one site tree), and under the user profile so it
#: needs no elevated permissions.
ERROR_LOG_PATH = Path.home() / ".terranova" / "operator-errors.log"

#: Exception class-name -> (headline, next action). Unknown types fall to
#: ``_GENERIC`` — the mapping only *improves* wording for common cases; it is
#: never load-bearing for safety (an unmapped type is still trace-free).
_GUIDANCE: dict[str, tuple[str, str]] = {
    "FileNotFoundError": (
        "A file this step needed was missing.",
        "Check the site folder is complete, then run the step again.",
    ),
    "PermissionError": (
        "A file couldn't be opened.",
        "Make sure it isn't open in another program, then try again.",
    ),
    "ConnectionError": (
        "Couldn't reach the server.",
        "Check your internet connection, then try again.",
    ),
    "TimeoutError": (
        "The server took too long to respond.",
        "Check your connection, then try again in a moment.",
    ),
}

_GENERIC: tuple[str, str] = (
    "This step didn't finish.",
    "Try again. If it keeps failing, send the error log to support.",
)


def _write_trace(exc_type: str, traceback_text: str, stage: str) -> bool:
    """Append the full trace to :data:`ERROR_LOG_PATH`. Best-effort.

    A logging failure on the error path must NEVER raise — that would replace one
    failure with another on the very path meant to explain a failure. Returns
    whether the write succeeded, so the caller can decide whether to cite the path.
    """
    try:
        ERROR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().isoformat(timespec="seconds")
        with ERROR_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(f"\n===== {stamp}  stage={stage}  {exc_type} =====\n")
            fh.write(traceback_text.rstrip() + "\n")
        return True
    except Exception:  # noqa: BLE001 — see docstring: never raise from the error path
        logger.exception("failed to write operator error log to %s", ERROR_LOG_PATH)
        return False


#: The one exception type whose own message is shown to the operator verbatim.
#: See :mod:`tnv.errors` for the contract that name is a promise about.
_OPERATOR_FACING = "OperatorFacingError"


def present_failure(
    exc_type: str, traceback_text: str, *, stage: str, message: str = ""
) -> tuple[str, str]:
    """Map a worker failure to ``(headline, next_action)`` for the UI.

    Persists the full ``traceback_text`` to :data:`ERROR_LOG_PATH` and returns
    plain-language strings that are safe to display — they NEVER contain the
    traceback. ``stage`` is a short human label for what was running (e.g.
    ``"ship"``, ``"pipeline"``), used in the log header only.

    🔴 ``message`` is ``str(exc)``, and it is shown VERBATIM only when the
    exception is :class:`tnv.errors.OperatorFacingError` — a class whose
    contract is that its text is written for a non-programmer and names the
    next action. Every other type keeps the canned guidance.

    ⛔ Deliberately an ALLOWLIST of one. An arbitrary exception message can
    carry a filesystem path, a credential inside a connection string, or
    wording that means nothing outside the codebase. Showing "whatever the
    exception said" would trade an unhelpful message for an unsafe one; a
    denylist would silently pass every new exception nobody has considered.

    ⚠️ Before 2026-09-06 the message was not merely unshown, it was never
    emitted — so this function could not have shown it even if it wanted to.
    A new-employee dry run stalled on exactly that: `tnv.detect` raised
    ``[detect].tenant_id is missing from site.toml.`` and the operator saw
    "This step didn't finish. Try again."
    """
    wrote = _write_trace(exc_type, traceback_text, stage)

    text = (message or "").strip()
    if exc_type == _OPERATOR_FACING and text:
        # The raise site wrote this for the operator; do not paraphrase it.
        headline, action = text, ""
    else:
        headline, action = _GUIDANCE.get(exc_type, _GENERIC)

    if wrote:
        note = f"(Technical details saved to {ERROR_LOG_PATH}.)"
        action = f"{action}\n{note}" if action else note
    return headline, action


__all__ = ["present_failure", "ERROR_LOG_PATH"]
