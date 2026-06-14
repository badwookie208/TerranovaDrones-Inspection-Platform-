"""Tests for ``tnv.__main__`` / ``tnv._top_launcher`` — the
top-level launcher (Move A of the daily-workflow rollup arc).

The launcher consolidates the platform's nine operator-facing
CLI entry points under a single flat dispatcher + a bare-call
interactive picker that mirrors PR #135's wizard-level pattern.

Covers:
- ``_format_top_menu`` renders all categories + entries + the
  stewardship callout marker.
- ``_resolve_top_pick`` accepts numbers + names + rejects
  garbage.
- ``_run_picker`` returns 0 on valid pick + 130 on EOF / Ctrl-C
  + prints the stewardship callout for methane / agriculture.
- ``cli()`` bare call routes to picker; subcommand calls
  delegate to the underlying CLI with forwarded args.
- Delegation drift-guards: every ``_TOP_TABLE`` entry resolves
  to an importable module + a callable; every ``_DELEGATIONS``
  key matches a ``_TOP_TABLE`` entry.
- ``argv`` swap on delegation is restored even when the
  delegate raises.
"""
from __future__ import annotations

import importlib
import sys
from unittest.mock import patch

import pytest

from tnv import _top_launcher as launcher


# ---------------------------------------------------------------------------
# _format_top_menu — categorized rendering
# ---------------------------------------------------------------------------


def test_format_top_menu_includes_all_categories() -> None:
    text = launcher._format_top_menu()
    for category in ("Setup:", "Run:", "Deliver:", "Status:"):
        assert category in text, f"category {category!r} missing from menu"


def test_format_top_menu_lists_all_entries_numbered() -> None:
    text = launcher._format_top_menu()
    for idx, entry in enumerate(launcher._TOP_TABLE, start=1):
        assert f"{idx}. {entry.name:<16}" in text


def test_format_top_menu_marks_stewardship_pipelines() -> None:
    text = launcher._format_top_menu()
    # Methane + agriculture are stewardship per ADR-0025.
    for line in text.splitlines():
        if "methane " in line.lower() or "agriculture " in line.lower():
            if line.strip().startswith(("4.", "5.")):
                assert "(stewardship)" in line


def test_format_top_menu_points_at_daily_workflow_doc() -> None:
    text = launcher._format_top_menu()
    assert "docs/operator/daily-workflow.md" in text


# ---------------------------------------------------------------------------
# _resolve_top_pick — numbered, named, invalid
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected_name",
    [
        ("1", "wizard"),
        ("2", "ingest"),
        ("3", "detect"),
        ("4", "substation"),
        ("5", "methane"),
        ("6", "agriculture"),
        ("7", "customer-pdf"),
        ("8", "delivery"),
        ("9", "dashboard"),
        ("10", "audit-dashboard"),
    ],
)
def test_resolve_top_pick_numbered(raw: str, expected_name: str) -> None:
    pick = launcher._resolve_top_pick(raw)
    assert pick is not None
    assert pick.name == expected_name


@pytest.mark.parametrize(
    "raw, expected_name",
    [
        ("wizard", "wizard"),
        ("DETECT", "detect"),
        ("  substation  ", "substation"),
        ("methane", "methane"),
        ("Audit-Dashboard", "audit-dashboard"),
    ],
)
def test_resolve_top_pick_named_case_insensitive(
    raw: str, expected_name: str,
) -> None:
    pick = launcher._resolve_top_pick(raw)
    assert pick is not None
    assert pick.name == expected_name


@pytest.mark.parametrize(
    "raw",
    ["", "0", "11", "99", "garbage", "audit_dashboard", "   "],
)
def test_resolve_top_pick_rejects_garbage(raw: str) -> None:
    assert launcher._resolve_top_pick(raw) is None


def test_resolve_top_pick_walkthroughs_resolve_to_real_files() -> None:
    """Drift-guard: every walkthrough path exists in repo."""
    from pathlib import Path
    repo_root = Path(__file__).resolve().parent.parent
    for entry in launcher._TOP_TABLE:
        path_part = entry.walkthrough.split(" ", 1)[0]
        full = repo_root / path_part
        if path_part == "docs/operator/daily-workflow.md":
            # PR β creates this; PR α references it.
            continue
        assert full.is_file(), (
            f"launcher walkthrough {entry.walkthrough!r} does not resolve"
        )


# ---------------------------------------------------------------------------
# _run_picker — input loop + stewardship callout
# ---------------------------------------------------------------------------


def test_run_picker_happy_path(capsys: pytest.CaptureFixture) -> None:
    with patch("builtins.input", side_effect=["1"]):
        rc = launcher._run_picker()
    assert rc == 0
    out = capsys.readouterr().out
    assert "Which subcommand?" in out
    assert "Next: python -m tnv wizard" in out


def test_run_picker_stewardship_callout(
    capsys: pytest.CaptureFixture,
) -> None:
    """Methane pick prints the ADR-0025 callout before next-cmd."""
    with patch("builtins.input", side_effect=["methane"]):
        rc = launcher._run_picker()
    assert rc == 0
    out = capsys.readouterr().out
    assert "stewardship mode" in out
    assert "ADR-0025" in out
    assert "Next: python -m tnv methane" in out


def test_run_picker_no_stewardship_callout_for_solar(
    capsys: pytest.CaptureFixture,
) -> None:
    with patch("builtins.input", side_effect=["detect"]):
        rc = launcher._run_picker()
    assert rc == 0
    out = capsys.readouterr().out
    # The menu always labels methane / agriculture as stewardship,
    # so check only the post-prompt callout block doesn't fire.
    post_pick = out.split("Next: ")[0].split("> ")[-1]
    assert "this pipeline is in stewardship mode" not in post_pick


def test_run_picker_invalid_then_valid(
    capsys: pytest.CaptureFixture,
) -> None:
    with patch("builtins.input", side_effect=["bogus", "9"]):
        rc = launcher._run_picker()
    assert rc == 0
    captured = capsys.readouterr()
    assert "invalid pick" in captured.err
    assert "Next: python -m tnv dashboard" in captured.out


def test_run_picker_eof_returns_130(capsys: pytest.CaptureFixture) -> None:
    with patch("builtins.input", side_effect=EOFError):
        rc = launcher._run_picker()
    assert rc == 130


def test_run_picker_keyboard_interrupt_returns_130() -> None:
    with patch("builtins.input", side_effect=KeyboardInterrupt):
        rc = launcher._run_picker()
    assert rc == 130


# ---------------------------------------------------------------------------
# Delegation drift-guards — _TOP_TABLE ↔ _DELEGATIONS ↔ importable modules
# ---------------------------------------------------------------------------


def test_delegations_keys_match_top_table() -> None:
    table_names = {e.name for e in launcher._TOP_TABLE}
    deleg_names = set(launcher._DELEGATIONS.keys())
    assert table_names == deleg_names, (
        f"_TOP_TABLE vs _DELEGATIONS mismatch: "
        f"table-only={table_names - deleg_names}; "
        f"deleg-only={deleg_names - table_names}"
    )


@pytest.mark.parametrize("name", sorted(launcher._DELEGATIONS.keys()))
def test_each_delegation_is_importable(name: str) -> None:
    module_name, attr = launcher._DELEGATIONS[name]
    module = importlib.import_module(module_name)
    fn = getattr(module, attr, None)
    assert callable(fn), (
        f"{module_name}.{attr} is not callable — broken delegation"
    )


# ---------------------------------------------------------------------------
# cli() integration — bare call + delegation
# ---------------------------------------------------------------------------


def test_cli_bare_call_routes_to_picker(
    capsys: pytest.CaptureFixture,
) -> None:
    with patch("builtins.input", side_effect=["1"]):
        rc = launcher.cli([])
    assert rc == 0
    assert "Which subcommand?" in capsys.readouterr().out


def test_cli_subcommand_delegates_with_forwarded_args() -> None:
    """`python -m tnv detect <site> --force` should invoke
    ``tnv.detect.cli`` with sys.argv containing the forwarded args.
    """
    captured_argv: list[list[str]] = []

    def fake_cli() -> int:
        captured_argv.append(sys.argv[:])
        return 0

    with patch.object(launcher, "_resolve_delegate", return_value=fake_cli):
        rc = launcher.cli(["detect", "sites/foo", "--force"])
    assert rc == 0
    assert captured_argv == [["python -m tnv detect", "sites/foo", "--force"]]


def test_cli_restores_argv_after_delegation() -> None:
    """sys.argv must be restored even if the delegate raises."""
    saved = sys.argv[:]

    def bad_cli() -> int:
        raise RuntimeError("delegate boom")

    with patch.object(launcher, "_resolve_delegate", return_value=bad_cli):
        with pytest.raises(RuntimeError, match="delegate boom"):
            launcher.cli(["detect", "sites/foo"])
    assert sys.argv == saved


def test_cli_delegate_returning_none_normalizes_to_zero() -> None:
    """Some legacy CLIs return None on success; the launcher
    coerces that to 0 so the exit-code contract is honored."""
    with patch.object(launcher, "_resolve_delegate", return_value=lambda: None):
        rc = launcher.cli(["dashboard"])
    assert rc == 0


def test_main_module_imports_launcher_cli() -> None:
    """`python -m tnv` reads ``tnv/__main__.py``; confirm the
    thin entry point imports ``cli`` from the launcher module."""
    import tnv.__main__ as main_mod
    assert main_mod.cli is launcher.cli
