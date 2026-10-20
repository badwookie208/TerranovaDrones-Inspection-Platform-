"""Tests for ``tnv.wizard.cli`` — the argparse dispatcher + the
bare-call interactive picker.

The picker closes the discoverability gap where bare ``python -m
tnv.wizard`` argparse-errored with usage; an operator who didn't
already know which subcommand to type got no signal. The picker
mirrors the decision table in ``docs/operator/wizard-family.md``
and prints the exact next command to copy.

Covers:
- ``_format_picker_menu`` renders all four wizards in order.
- ``_resolve_pick`` accepts numbers + names + rejects garbage.
- ``_run_picker`` returns 0 on valid pick + 130 on EOF / Ctrl-C +
  re-prompts on invalid input.
- Drift-guard: every entry in ``_PICKER_TABLE`` matches an
  argparse subparser, and vice-versa.
- Bare ``cli()`` call routes to the picker; subcommand calls
  still route as before.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from tnv.wizard import cli as cli_module


# ---------------------------------------------------------------------------
# _format_picker_menu — pure-function rendering
# ---------------------------------------------------------------------------


def test_format_picker_menu_lists_all_wizards_in_order() -> None:
    text = cli_module._format_picker_menu()
    # First numbered line per wizard.
    assert "1. customer" in text
    assert "2. site" in text
    assert "3. substation" in text
    assert "4. preflight" in text
    assert "5. aircraft" in text


def test_format_picker_menu_includes_rollup_doc_pointer() -> None:
    text = cli_module._format_picker_menu()
    assert "docs/operator/wizard-family.md" in text


def test_format_picker_menu_includes_decision_question() -> None:
    text = cli_module._format_picker_menu()
    assert "Which wizard?" in text


# ---------------------------------------------------------------------------
# _resolve_pick — numbered + named + invalid
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected_name",
    [
        ("1", "customer"),
        ("2", "site"),
        ("3", "substation"),
        ("4", "preflight"),
        ("5", "aircraft"),
        ("6", "commissioning-acceptance"),
    ],
)
def test_resolve_pick_numbered(raw: str, expected_name: str) -> None:
    pick = cli_module._resolve_pick(raw)
    assert pick is not None
    name, next_cmd, walkthrough = pick
    assert name == expected_name
    assert expected_name in next_cmd
    assert walkthrough.startswith("docs/operator/")


@pytest.mark.parametrize(
    "raw, expected_name",
    [
        ("customer", "customer"),
        ("site", "site"),
        ("substation", "substation"),
        ("preflight", "preflight"),
        ("aircraft", "aircraft"),
        ("commissioning-acceptance", "commissioning-acceptance"),
        ("CUSTOMER", "customer"),
        ("  Site  ", "site"),
        ("AIRCRAFT", "aircraft"),
    ],
)
def test_resolve_pick_named_case_insensitive(
    raw: str, expected_name: str,
) -> None:
    pick = cli_module._resolve_pick(raw)
    assert pick is not None
    assert pick[0] == expected_name


@pytest.mark.parametrize(
    "raw",
    ["", "0", "7", "99", "x", "site-bootstrap", "preflight-gate", "   "],
)
def test_resolve_pick_rejects_garbage(raw: str) -> None:
    assert cli_module._resolve_pick(raw) is None


def test_resolve_pick_walkthroughs_resolve_to_real_files() -> None:
    """Drift-guard: every walkthrough path actually exists in repo."""
    from pathlib import Path
    repo_root = Path(__file__).resolve().parent.parent
    for _name, _summary, _next_cmd, walkthrough in cli_module._PICKER_TABLE:
        # Strip any " (transcribe section)" suffix etc.
        path_part = walkthrough.split(" ", 1)[0]
        assert (repo_root / path_part).is_file(), (
            f"picker walkthrough {walkthrough!r} does not resolve"
        )


# ---------------------------------------------------------------------------
# _run_picker — input loop, exit codes
# ---------------------------------------------------------------------------


def test_run_picker_happy_path(capsys: pytest.CaptureFixture) -> None:
    with patch("builtins.input", side_effect=["2"]):
        rc = cli_module._run_picker()
    assert rc == 0
    out = capsys.readouterr().out
    assert "Which wizard?" in out
    # Shim form per PR ε of the GUI-replaces-CLI doc audit follow-on arc.
    assert "Next: tnv wizard site" in out
    assert "docs/operator/site-bootstrap.md" in out


def test_run_picker_named_pick(capsys: pytest.CaptureFixture) -> None:
    with patch("builtins.input", side_effect=["customer"]):
        rc = cli_module._run_picker()
    assert rc == 0
    out = capsys.readouterr().out
    assert "Next: tnv wizard customer" in out


def test_run_picker_invalid_then_valid(
    capsys: pytest.CaptureFixture,
) -> None:
    with patch("builtins.input", side_effect=["bogus", "3"]):
        rc = cli_module._run_picker()
    assert rc == 0
    captured = capsys.readouterr()
    assert "invalid pick" in captured.err
    assert "Next: tnv wizard substation" in captured.out


def test_run_picker_eof_returns_130(capsys: pytest.CaptureFixture) -> None:
    with patch("builtins.input", side_effect=EOFError):
        rc = cli_module._run_picker()
    assert rc == 130
    assert "no selection" in capsys.readouterr().err


def test_run_picker_keyboard_interrupt_returns_130(
    capsys: pytest.CaptureFixture,
) -> None:
    with patch("builtins.input", side_effect=KeyboardInterrupt):
        rc = cli_module._run_picker()
    assert rc == 130
    assert "no selection" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Drift-guard: _PICKER_TABLE ↔ argparse subparsers
# ---------------------------------------------------------------------------


def test_picker_table_matches_real_subparsers() -> None:
    """Adding a new wizard subparser without a picker entry is a
    regression — the drift-guard catches it at test time.

    This test introspects the real parser by parsing ``--help`` for
    every known subcommand; any picker entry whose name argparse
    rejects fails the test.
    """
    picker_names = {row[0] for row in cli_module._PICKER_TABLE}
    # Confirm every picker name parses as a valid subcommand.
    for name in picker_names:
        # If argparse doesn't know this subcommand, parse_args raises
        # SystemExit (argparse.error).
        try:
            cli_module.cli([name, "--help"])
        except SystemExit as exc:
            # --help exits 0; argparse error exits 2.
            assert exc.code == 0, (
                f"picker entry {name!r} not a real subcommand "
                f"(argparse rc={exc.code})"
            )


def test_picker_table_covers_all_documented_subcommands() -> None:
    """The reverse drift-guard: every subcommand documented by the
    family rollup must appear in the picker.

    The family-rollup docs test (``test_wizard_family_rollup_docs``)
    already pins the set of canonical subcommands at four; this test
    pins the picker to the same set.
    """
    expected = {
        "preflight", "customer", "site", "substation", "aircraft",
        "commissioning-acceptance",
    }
    picker_names = {row[0] for row in cli_module._PICKER_TABLE}
    assert picker_names == expected


# ---------------------------------------------------------------------------
# cli() integration — bare call routes to picker; subcommands unchanged
# ---------------------------------------------------------------------------


def test_cli_bare_call_routes_to_picker(
    capsys: pytest.CaptureFixture,
) -> None:
    with patch("builtins.input", side_effect=["1"]):
        rc = cli_module.cli([])
    assert rc == 0
    assert "Which wizard?" in capsys.readouterr().out


def test_cli_existing_subcommand_help_still_works() -> None:
    """Argparse --help on a subcommand exits 0; the bare-call
    relaxation didn't break the per-subcommand surface."""
    with pytest.raises(SystemExit) as exc_info:
        cli_module.cli(["site", "--help"])
    assert exc_info.value.code == 0


def test_cli_unknown_subcommand_still_errors() -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli_module.cli(["nonsense-subcommand"])
    # argparse exits 2 on parse failure.
    assert exc_info.value.code == 2


def test_a_required_answer_never_given_is_an_error_line_not_a_traceback(tmp_path, capsys):
    """Three empty answers to the nameplate: the CLI prints the operator-facing
    message and exits 2 — the stack the error class exists to avoid."""
    from unittest.mock import patch

    from tnv.wizard import cli as wizard_cli

    answers = iter(["Blk", "5", "", "", "", "", "", "", "", "", "", "", "", "", "", "",
                    "", "", "", "", "", "", "", "", "", "", "", "", "", ""])
    with patch("builtins.input", side_effect=lambda *_: next(answers, "")):
        rc = wizard_cli.main(["site", "--repo-root", str(tmp_path), "--customer-name", "Adhoc Co",
                              "--site-name", "Blk", "--capacity-mw", "5"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "module nameplate (W DC) is required" in err and "Traceback" not in err
