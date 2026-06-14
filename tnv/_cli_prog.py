"""Helper for per-module CLI parser prog-name resolution.

When a per-module CLI is invoked via the top-level launcher
(``python -m tnv <name>`` / ``.\\bin\\tnv.cmd <name>``), the launcher
sets ``TNV_CLI_PROG`` to its own invocation string. The per-module
CLI's argparse parser reads this env var so its usage / error
messages quote the launcher form the operator actually typed,
instead of the hardcoded per-module form (which only the
``python -m tnv.<name>`` direct invocation actually matches).

Resolved 2026-06-14 second newcomer polish pass — without this a
newcomer hitting ``tnv detect`` would see ``usage: python -m tnv.detect ...``
and learn the wrong canonical incantation. With this, the usage
message matches the way the operator invoked the CLI.

Direct invocation (``python -m tnv.detect``) leaves ``TNV_CLI_PROG``
unset; the per-module CLI falls back to the hardcoded prog name
which is correct in that path.
"""
from __future__ import annotations

import os


def resolve_prog(default: str) -> str:
    """Return ``TNV_CLI_PROG`` if set, otherwise ``default``.

    ``default`` is the per-module CLI's hardcoded fallback —
    typically the ``python -m tnv.<module>`` form that matches a
    direct ``python -m`` invocation. The launcher's env var
    override is the canonical form when invoked via the launcher
    or its shim.
    """
    override = os.environ.get("TNV_CLI_PROG")
    return override if override else default


__all__ = ["resolve_prog"]
