"""A failure must say what to do, without leaking anything unsafe.

Until 2026-09-06 `PipelineWorker.run` emitted only `type(exc).__name__` and the
traceback — `str(exc)` was never sent. `present_failure` could therefore only
match a four-entry table, so `KeyError`, `ValueError` and `FileExistsError` —
the three `tnv` uses to carry deliberately operator-readable text — all
collapsed to:

    "This step didn't finish."
    "Try again. If it keeps failing, send the error log to support."

That is advice to retry an operation that can never succeed. `tnv.detect` had
already raised `[detect].tenant_id is missing from site.toml.` A new-employee
dry run stalled here and could not get past it.

The no-traceback rule was right; discarding the MESSAGE was the bug. The
message is now carried always and shown verbatim for exactly one type.
"""
from __future__ import annotations

import pytest

from terranova_operator.error_presenter import present_failure
from tnv.errors import OperatorFacingError


ACTIONABLE = (
    "This inspection is missing a setting the pipeline needs (tenant_id). "
    "Open the inspection and press Submit once."
)


# --------------------------------------------------------------------------
# Shown verbatim — but only for the one opted-in type
# --------------------------------------------------------------------------

def test_an_operator_facing_message_is_shown_VERBATIM():
    headline, _ = present_failure(
        "OperatorFacingError", "tb", stage="pipeline", message=ACTIONABLE)
    assert headline == ACTIONABLE


def test_an_ordinary_exception_message_is_NOT_shown():
    """It can carry a path, a credential, or wording only a developer parses."""
    secret = "[Errno 13] Permission denied: 'C:/secret/out.pdf'"
    headline, action = present_failure(
        "PermissionError", "tb", stage="ship", message=secret)
    assert "secret" not in (headline + action)
    assert "Errno" not in (headline + action)
    assert headline == "A file couldn't be opened."


def test_an_UNKNOWN_type_keeps_the_generic_and_leaks_nothing():
    headline, action = present_failure(
        "SomeNewErrorNobodyMapped", "tb", stage="pipeline",
        message="internal detail nobody should read")
    assert "internal detail" not in (headline + action)
    assert headline == "This step didn't finish."


def test_an_empty_operator_message_falls_back_rather_than_showing_blank():
    """A blank headline would be worse than the canned one."""
    headline, _ = present_failure(
        "OperatorFacingError", "tb", stage="pipeline", message="   ")
    assert headline.strip()


def test_the_traceback_never_reaches_the_operator():
    tb = 'Traceback (most recent call last):\n  File "x.py", line 1\n'
    for exc_type, msg in (("OperatorFacingError", ACTIONABLE),
                          ("PermissionError", "boom"),
                          ("KeyError", "'k'")):
        headline, action = present_failure(
            exc_type, tb, stage="pipeline", message=msg)
        assert "Traceback" not in (headline + action)


def test_the_log_path_is_still_offered():
    _, action = present_failure(
        "OperatorFacingError", "tb", stage="pipeline", message=ACTIONABLE)
    assert "Technical details saved" in action


# --------------------------------------------------------------------------
# The raise sites a real operator actually hits
# --------------------------------------------------------------------------

def test_missing_detect_keys_raise_an_operator_facing_error():
    """Every GUI-created site hits this — the intake writes none of them."""
    from tnv.detect import _require_detect_cfg

    with pytest.raises(OperatorFacingError) as ei:
        _require_detect_cfg({"detect": {"source_type": "rjpeg_frame"}})
    text = str(ei.value)
    assert "tenant_id" in text
    assert "Submit" in text, "the message must name the next action"


def test_a_missing_substation_block_raises_an_operator_facing_error():
    """The first failure a substation operator meets — no GUI writes it."""
    from tnv.substation import _require_substation_cfg

    with pytest.raises(OperatorFacingError) as ei:
        _require_substation_cfg({})
    text = str(ei.value)
    assert "substation" in text.lower()
    assert "bootstrap" in text or "wizard" in text, (
        "the message must point somewhere the operator can go")


def test_operator_facing_error_is_not_a_ValueError_or_KeyError():
    """Inheriting would let an existing `except ValueError` swallow a message
    that was written to be read."""
    assert not issubclass(OperatorFacingError, (ValueError, KeyError, OSError))
    assert issubclass(OperatorFacingError, Exception)


# --------------------------------------------------------------------------
# The signal carries it
# --------------------------------------------------------------------------

def test_the_worker_emits_the_message(qtbot):
    from terranova_operator.workers.base import PipelineWorker

    class Boom(PipelineWorker):
        def execute(self):
            raise OperatorFacingError(ACTIONABLE)

    worker = Boom()
    with qtbot.waitSignal(worker.failed, timeout=2000) as blocker:
        worker.start()
    exc_type, message, traceback_text = blocker.args
    assert exc_type == "OperatorFacingError"
    assert message == ACTIONABLE
    assert "Traceback" in traceback_text
