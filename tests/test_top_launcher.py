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
from pathlib import Path
from unittest.mock import patch

import pytest

from tnv import _top_launcher as launcher


# ---------------------------------------------------------------------------
# The launcher surface, pinned.
#
# Several tests below iterate `_TOP_TABLE` / `_DELEGATIONS` and assert inside
# the loop. That shape passes vacuously the moment the collection is empty —
# the failure mode that killed the multi-tenant isolation guard (#462) and
# blinded the untrained-head guard (#463). Pinning the surface to an explicit
# ORDERED literal makes an empty or reordered table fail here first, which in
# turn gives every loop below a non-empty collection to iterate.
#
# Order is load-bearing, not incidental: it IS the menu numbering the operator
# picks by. New subcommands append LAST so existing numbers don't shift under
# muscle memory.
# ---------------------------------------------------------------------------

_EXPECTED_TOP_TABLE: tuple[str, ...] = (
    "wizard",          # 1  Setup
    "ingest",          # 2  Setup
    "docs",            # 3  Setup
    "detect",          # 4  Run
    "substation",      # 5  Run
    "methane",         # 6  Run   (stewardship, ADR-0025)
    "agriculture",     # 7  Run   (stewardship, ADR-0025)
    "customer-pdf",    # 8  Deliver
    "delivery",        # 9  Deliver
    "dashboard",       # 10 Status
    "audit-dashboard", # 11 Status
    "saas-audit",      # 12 Status
    "shadow",          # 13 Status
    "run",             # 14 Run
    "pair-check",      # 15 Status
    "screening",       # 16 Deliver
    "substation-screening",  # 17 Deliver
    "substation-adjudicate", # 18 Deliver
    "substation-telemetry-check",  # 19 Run
    "agriculture-spectral",
    "validate",        # 20 Deliver
    "adjudication-throughput",  # 22 Status
)

#: Pipelines that must carry the ADR-0025 stewardship callout in the menu.
_STEWARDSHIP_SUBCOMMANDS: frozenset[str] = frozenset(
    {"methane", "agriculture", "agriculture-spectral"}
)


def test_top_table_matches_the_pinned_surface() -> None:
    """Anti-vacuity anchor for every loop over `_TOP_TABLE` in this file.

    Exact ORDERED equality against a non-empty literal, so an emptied,
    reordered, or silently-extended table fails here rather than turning the
    loop-based tests into no-ops.

    Adding a subcommand: append it LAST in `_top_launcher._TOP_TABLE` and last
    here. Inserting mid-table renumbers the picker under the operator.
    """
    actual = tuple(e.name for e in launcher._TOP_TABLE)
    assert actual == _EXPECTED_TOP_TABLE, (
        "launcher subcommand surface drifted.\n"
        f"  expected: {_EXPECTED_TOP_TABLE}\n"
        f"  actual:   {actual}\n"
        "Append new subcommands LAST (menu numbers are operator muscle memory), "
        "then update _EXPECTED_TOP_TABLE."
    )


# ---------------------------------------------------------------------------
# _format_top_menu — categorized rendering
# ---------------------------------------------------------------------------


def _menu_line_by_name() -> dict[str, str]:
    """Map each table entry to its rendered menu line."""
    lines = launcher._format_top_menu().splitlines()
    out: dict[str, str] = {}
    for idx, entry in enumerate(launcher._TOP_TABLE, start=1):
        prefix = f"{idx}. {entry.name:<16}"
        for line in lines:
            if prefix in line:
                out[entry.name] = line
                break
    return out


def test_format_top_menu_includes_all_categories() -> None:
    text = launcher._format_top_menu()
    for category in ("Setup:", "Run:", "Deliver:", "Status:"):
        assert category in text, f"category {category!r} missing from menu"


def test_format_top_menu_lists_all_entries_numbered() -> None:
    text = launcher._format_top_menu()
    assert launcher._TOP_TABLE, "empty _TOP_TABLE would make this test a no-op"
    for idx, entry in enumerate(launcher._TOP_TABLE, start=1):
        assert f"{idx}. {entry.name:<16}" in text


def test_format_top_menu_marks_stewardship_pipelines() -> None:
    """Every stewarded pipeline carries the ADR-0025 callout — and nothing else does.

    This previously matched on hardcoded menu positions (``"4."`` / ``"5."``).
    methane/agriculture have since moved to 6/7 as subcommands were appended,
    so the inner assertion ran on ZERO lines and the marker went unverified for
    an unknown period. Resolve position from the table instead of hardcoding
    it, and count what was actually checked.
    """
    by_name = _menu_line_by_name()

    checked = 0
    for name in sorted(_STEWARDSHIP_SUBCOMMANDS):
        line = by_name.get(name)
        assert line is not None, (
            f"{name!r} has no rendered menu line — it is a stewarded pipeline "
            "per ADR-0025 and must appear in the menu carrying the callout."
        )
        assert "(stewardship)" in line, (
            f"{name!r} is stewarded per ADR-0025 but its menu line lacks the "
            f"'(stewardship)' callout:\n  {line.strip()}"
        )
        checked += 1

    # Positive control: the assertions above must have actually run.
    assert checked == len(_STEWARDSHIP_SUBCOMMANDS), (
        f"checked {checked} stewardship entries, expected "
        f"{len(_STEWARDSHIP_SUBCOMMANDS)} — this guard is not guarding."
    )

    # Negative control: the callout must mean something. If every line carried
    # it, the assertions above would pass while conveying nothing.
    non_stewarded = {
        name: line for name, line in by_name.items()
        if name not in _STEWARDSHIP_SUBCOMMANDS and "(stewardship)" in line
    }
    assert not non_stewarded, (
        "non-stewarded subcommands carry the ADR-0025 callout: "
        f"{sorted(non_stewarded)}"
    )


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
        ("3", "docs"),
        ("4", "detect"),
        ("5", "substation"),
        ("6", "methane"),
        ("7", "agriculture"),
        ("8", "customer-pdf"),
        ("9", "delivery"),
        ("10", "dashboard"),
        ("11", "audit-dashboard"),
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
    # "19" was out of range until substation-telemetry-check was appended
    # there; "21" held the line until `validate` was appended (2026-09-14) and
    # "22" until `adjudication-throughput` (2026-10-19), so "23" is the new
    # first-past-the-end. Keeping a just-past-the-end value is
    # the point of this case — an off-by-one in the picker shows up here and
    # nowhere else.
    ["", "0", "23", "99", "garbage", "audit_dashboard", "   "],
)
def test_resolve_top_pick_rejects_garbage(raw: str) -> None:
    assert launcher._resolve_top_pick(raw) is None


def test_resolve_top_pick_walkthroughs_resolve_to_real_files() -> None:
    """Drift-guard: every walkthrough path exists in repo."""
    from pathlib import Path
    repo_root = Path(__file__).resolve().parent.parent
    checked = 0
    for entry in launcher._TOP_TABLE:
        path_part = entry.walkthrough.split(" ", 1)[0]
        full = repo_root / path_part
        if path_part == "docs/operator/daily-workflow.md":
            # PR β creates this; PR α references it.
            continue
        assert full.is_file(), (
            f"launcher walkthrough {entry.walkthrough!r} does not resolve"
        )
        checked += 1
    # Positive control: an empty table (or one where every entry took the
    # skip branch) would otherwise make this drift-guard a no-op.
    assert checked, "no walkthrough paths were checked — this guard is not guarding"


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
    with patch("builtins.input", side_effect=["bogus", "10"]):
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
    """Both sides must also match the pinned surface — comparing the two
    collections to each other alone would pass if BOTH were empty."""
    table_names = {e.name for e in launcher._TOP_TABLE}
    deleg_names = set(launcher._DELEGATIONS.keys())
    assert table_names == deleg_names, (
        f"_TOP_TABLE vs _DELEGATIONS mismatch: "
        f"table-only={table_names - deleg_names}; "
        f"deleg-only={deleg_names - table_names}"
    )
    assert deleg_names == set(_EXPECTED_TOP_TABLE), (
        f"_DELEGATIONS drifted from the pinned surface: "
        f"unpinned={sorted(deleg_names - set(_EXPECTED_TOP_TABLE))}; "
        f"missing={sorted(set(_EXPECTED_TOP_TABLE) - deleg_names)}"
    )


# Parametrised over the PINNED literal, not `_DELEGATIONS.keys()`: an empty
# registry would give pytest an empty parameter set, which it silently reports
# as one skipped test rather than a failure. Driving from the literal means a
# missing delegation raises KeyError instead of quietly generating no cases.
@pytest.mark.parametrize("name", _EXPECTED_TOP_TABLE)
def test_each_delegation_is_importable(name: str) -> None:
    assert name in launcher._DELEGATIONS, (
        f"{name!r} is a pinned subcommand but has no _DELEGATIONS entry"
    )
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


# ---------------------------------------------------------------------------
# `tnv X --help` parity — added 2026-06-15 CLI Tier 3 polish
#
# Pre-polish, `tnv X --help` was broken four different ways across the
# 10 subcommands because the launcher used `parse_known_args` with
# `argparse.REMAINDER` — argparse pre-strips `--help` into `unknown`
# before REMAINDER sees it, so the delegate received empty argv.
#
# Effects on each subcommand:
#   - wizard / audit-dashboard: bare-call picker fired (rc=0 / 130)
#   - dashboard: ran the dashboard against real customer data (rc=0!)
#   - detect / substation / methane / agriculture / ingest:
#     treated `--help` as the positional site_dir → "Not a directory"
#     (or in ingest's case, ran audit_folder against `Path('--help')`)
#   - customer-pdf / delivery: correctly showed argparse help (the two
#     subcommands whose argparse had been processing the argv directly)
#
# Now the launcher manually carves argv on the first `_DELEGATIONS`
# key + the 5 manual-usage CLIs short-circuit `-h`/`--help` to a clean
# usage print with rc=0. The drift-guard below pins both behaviors.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "subcommand",
    sorted(launcher._DELEGATIONS),
)
def test_help_forwarding_per_subcommand(subcommand: str) -> None:
    """End-to-end via subprocess: `python -m tnv <subcommand> --help`
    must exit rc=0 and print a usage line that quotes the launcher
    form `python -m tnv <subcommand>`.

    Subprocess (not in-process) so the test exercises the real
    argv-parsing path with the real `python -m` entrypoint.
    """
    import subprocess
    repo_root = Path(__file__).resolve().parent.parent
    pyexe = repo_root / "venv" / "Scripts" / "python.exe"
    if not pyexe.is_file():
        pytest.skip("venv python not present in this clone")

    result = subprocess.run(
        [str(pyexe), "-m", "tnv", subcommand, "--help"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=15,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, (
        f"`tnv {subcommand} --help` exited rc={result.returncode!r}; "
        f"output:\n{output[:500]}"
    )
    # Every subcommand's help text must include "usage:" + the launcher
    # form prog name (`python -m tnv <subcommand>`). Validates that the
    # delegate's argparse OR the manual-usage short-circuit honored the
    # `--help` flag instead of doing something else.
    assert "usage:" in output.lower(), (
        f"`tnv {subcommand} --help` output lacked a usage line:\n"
        f"{output[:500]}"
    )
    assert f"python -m tnv {subcommand}" in output, (
        f"`tnv {subcommand} --help` usage doesn't quote the launcher "
        f"form `python -m tnv {subcommand}`; output:\n{output[:500]}"
    )


def test_help_does_not_execute_dashboard_or_open_picker() -> None:
    """Anti-regression for the three subcommands whose `--help`
    pre-polish did the wrong thing entirely (not just an error
    message — actually executed unrelated behavior):

      - `tnv dashboard --help` used to render the portfolio dashboard
        against real customer data
      - `tnv wizard --help` opened the wizard picker
      - `tnv audit-dashboard --help` opened the audit-dashboard picker

    Verifies that none of these surface their executor-mode markers
    in the `--help` output now."""
    import subprocess
    repo_root = Path(__file__).resolve().parent.parent
    pyexe = repo_root / "venv" / "Scripts" / "python.exe"
    if not pyexe.is_file():
        pytest.skip("venv python not present in this clone")

    forbidden_markers = {
        "dashboard": "Portfolio Dashboard",
        "wizard": "Which wizard?",
        "audit-dashboard": "Which audit-dashboard command?",
    }
    for subcommand, marker in forbidden_markers.items():
        result = subprocess.run(
            [str(pyexe), "-m", "tnv", subcommand, "--help"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        output = result.stdout + result.stderr
        assert marker not in output, (
            f"`tnv {subcommand} --help` regressed: output still "
            f"contains executor-mode marker {marker!r}.\n{output[:500]}"
        )
