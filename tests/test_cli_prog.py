"""Tests for ``tnv._cli_prog`` — the per-module CLI prog-name
resolution helper.

The launcher (`tnv/_top_launcher.py`) sets ``TNV_CLI_PROG`` to its
own invocation string before dispatching to a per-module CLI; the
per-module CLI's argparse parser reads the env var via
:func:`resolve_prog` so usage / error messages quote the launcher
form the operator actually typed (rather than the hardcoded
per-module form).

Resolved 2026-06-14 second newcomer polish pass — pre-fix, a
newcomer hitting ``tnv detect`` (no site_dir) saw
``usage: python -m tnv.detect <site_dir>`` and learned the wrong
canonical incantation. This module backs the fix that surfaces the
right prog in every per-module CLI's usage / error messages
regardless of how the operator invoked it.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tnv._cli_prog import resolve_prog


REPO_ROOT = Path(__file__).resolve().parent.parent
TNV_PYTHON = REPO_ROOT / "venv" / "Scripts" / "python.exe"


# ---------------------------------------------------------------------------
# Pure-function contract
# ---------------------------------------------------------------------------


def test_resolve_prog_returns_default_when_env_var_unset(monkeypatch):
    monkeypatch.delenv("TNV_CLI_PROG", raising=False)
    assert resolve_prog("python -m tnv.detect") == "python -m tnv.detect"


def test_resolve_prog_returns_env_var_when_set(monkeypatch):
    monkeypatch.setenv("TNV_CLI_PROG", "python -m tnv detect")
    assert resolve_prog("python -m tnv.detect") == "python -m tnv detect"


def test_resolve_prog_blank_env_var_falls_back_to_default(monkeypatch):
    """Empty-string env var (rare but possible — e.g. a downstream
    shell that exports `TNV_CLI_PROG=`) should fall back to the
    hardcoded default rather than rendering an empty prog."""
    monkeypatch.setenv("TNV_CLI_PROG", "")
    assert resolve_prog("python -m tnv.detect") == "python -m tnv.detect"


# ---------------------------------------------------------------------------
# End-to-end: the launcher sets the env var; per-module CLIs read it
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not TNV_PYTHON.is_file(),
    reason="venv python not present in this clone",
)
def test_launcher_routes_show_launcher_form_in_usage():
    """`python -m tnv detect` (no args → error path) should print
    usage quoting the launcher form `python -m tnv detect`, not the
    per-module form `python -m tnv.detect`. End-to-end check via
    subprocess so the env-var threading actually fires through the
    launcher → delegate → argparse pipeline."""
    result = subprocess.run(
        [str(TNV_PYTHON), "-m", "tnv", "detect"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert "python -m tnv detect" in result.stderr
    assert "python -m tnv.detect" not in result.stderr


@pytest.mark.skipif(
    not TNV_PYTHON.is_file(),
    reason="venv python not present in this clone",
)
def test_direct_invocation_shows_hardcoded_form_in_usage():
    """Direct `python -m tnv.detect` invocation (no launcher in the
    chain) should still print the hardcoded `python -m tnv.detect`
    form. Pins that the env-var fix doesn't break the direct path."""
    env = dict(os.environ)
    env.pop("TNV_CLI_PROG", None)  # ensure no inherited override
    result = subprocess.run(
        [str(TNV_PYTHON), "-m", "tnv.detect"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
        env=env,
    )
    assert "python -m tnv.detect" in result.stderr
    assert "python -m tnv detect" not in result.stderr


@pytest.mark.skipif(
    not TNV_PYTHON.is_file(),
    reason="venv python not present in this clone",
)
def test_launcher_restores_env_var_on_exit(monkeypatch):
    """The launcher must restore TNV_CLI_PROG to its pre-call value
    after the delegate returns, so a programmatic caller invoking
    `cli()` more than once in-process (e.g. tests) doesn't see
    polluted env state. We can't easily test this end-to-end without
    invoking the launcher in-process, so check the in-process path:
    after `cli()` returns the env var is gone (or restored)."""
    from tnv._top_launcher import cli as launcher_cli
    monkeypatch.delenv("TNV_CLI_PROG", raising=False)
    # Invoke the launcher's picker exit path (empty input → 130).
    # The detail doesn't matter; what matters is the env var.
    pre = os.environ.get("TNV_CLI_PROG")
    # We can't trigger _delegate without giving the launcher a real
    # subcommand. Instead trigger _delegate directly to verify the
    # restoration finally block.
    from tnv._top_launcher import _delegate
    saved_argv = list(sys.argv)
    try:
        # _delegate calls importlib + invokes the delegate's cli().
        # Use list-queries — pure-function path with no side effects.
        _delegate("audit-dashboard", ["list-queries"], None)
    except SystemExit:
        pass
    finally:
        sys.argv = saved_argv
    post = os.environ.get("TNV_CLI_PROG")
    assert pre == post  # unchanged across the delegate call
