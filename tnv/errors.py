"""Exceptions whose message is written FOR AN OPERATOR.

Why this exists
---------------
`terranova_operator.workers.base.PipelineWorker` used to emit only
``type(exc).__name__`` and the traceback, discarding ``str(exc)`` entirely.
`error_presenter.present_failure` could therefore only look the type up in a
four-entry table, and everything else — ``KeyError``, ``ValueError``,
``FileExistsError``, every gate in ``tnv`` — collapsed to:

    "This step didn't finish."
    "Try again. If it keeps failing, send the error log to support."

Meanwhile the code had already raised a perfect sentence. `tnv.detect` says
``[detect].tenant_id is missing from site.toml.`` On the most common failure in
the product, the operator was told to retry an operation that could never
succeed — so they retried it several times and then phoned the owner. A
new-employee dry run on 2026-09-06 hit exactly this and could not get past it.

The no-traceback rule was right; discarding the MESSAGE was the bug.

The contract
------------
Raising :class:`OperatorFacingError` is a promise about its ``str()``:

* it is written for someone with no programming background;
* it names what to do next, not only what went wrong;
* it contains no traceback, no stack frame, no secret, and no internal
  identifier the reader cannot act on.

⛔ The presenter shows this class VERBATIM and shows nothing else verbatim.
An arbitrary exception message is not safe to put in front of a customer's
operator — it can carry paths, credentials in a connection string, or wording
that means nothing outside the codebase. Opting in per raise-site is
deliberate: a denylist of unsafe types would silently pass every new exception
nobody has thought about yet.

⚠️ It subclasses nothing but ``Exception`` on purpose. Inheriting from
``ValueError`` or ``KeyError`` would let an existing ``except ValueError``
somewhere swallow a message that was written to be read.
"""
from __future__ import annotations


class OperatorFacingError(Exception):
    """An error whose ``str()`` is safe and actionable to show verbatim.

    Use it where the code already knows what the operator should do:

        raise OperatorFacingError(
            "No photo folder is set for this inspection. Open Flight data, "
            "choose the folder your photos are in, and press Submit."
        )

    Not for internal invariants, programmer errors, or anything whose message
    would need a developer to interpret — those keep their natural type and get
    the generic guidance plus a log path.
    """


__all__ = ["OperatorFacingError"]
