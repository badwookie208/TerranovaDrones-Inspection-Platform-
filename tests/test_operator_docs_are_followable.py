from __future__ import annotations

"""The operator documentation must not name things that do not exist.

⛔ It did, in five places, every one on the path a new hire is told to walk:
`tnv validate`, `tnv analyze`, `tnv customer-pdf <site>`, `tnv delivery <site>`
and `templates/mission_templates/`. Stale instructions are worse than missing
ones because they are followed confidently — the last command in START-HERE.md,
under a "no undo" banner, simply did not parse.

These tests read the docs and check them against the REAL CLI surface, so the
next renamed subcommand fails here rather than in front of a new hire.
"""

import inspect
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
OPERATOR_DOCS = REPO_ROOT / "docs" / "operator"

#: Docs a new hire is actually pointed at. Reference documents describing older
#: screens are deliberately out of scope — see docs/operator/README.md.
PATH_DOCS = ["README.md", "START-HERE.md", "GLOSSARY.md", "field-reference.md"]

_FENCED = re.compile(r"```[a-z]*\n(.*?)```", re.S)
_TNV_CALL = re.compile(r"(?<![.\w])tnv(?:\.cmd)?\s+([a-z][a-z0-9-]*)")


def _real_subcommands() -> set[str]:
    """The subcommands `python -m tnv` actually offers, from the launcher."""
    from tnv._top_launcher import _TOP_TABLE

    return {e.name for e in _TOP_TABLE}


def _command_blocks(text: str) -> str:
    """Only the fenced code blocks — the lines a reader copy-pastes.

    ⚠️ Deliberately NOT the whole document. Prose legitimately names a command
    in order to say it does NOT exist ("there is no `tnv validate`"), and a
    checker that cannot tell an instruction from an explanation would force the
    docs to stop explaining themselves.
    """
    return "".join(_FENCED.findall(text))


def _tnv_invocations(text: str) -> list[str]:
    """Every `tnv <word>` used as a COMMAND. Skips `python -m tnv.<module>`."""
    return [m.group(1) for m in _TNV_CALL.finditer(_command_blocks(text))]


@pytest.mark.parametrize("doc", PATH_DOCS)
def test_the_new_hire_path_runs_only_real_subcommands(doc):
    """🔴 `tnv validate` was the gate field-reference.md told a pilot to run
    before loading anything into the pipeline. There is no such subcommand."""
    text = (OPERATOR_DOCS / doc).read_text(encoding="utf-8")
    real = _real_subcommands()
    bogus = sorted({w for w in _tnv_invocations(text) if w not in real})
    assert not bogus, f"{doc} runs subcommands that do not exist: {bogus}"


def test_the_checker_would_actually_catch_one():
    """The guard above is only worth having if it can fail. A doc that runs a
    subcommand the launcher does not offer must be rejected."""
    fake = "```powershell" + chr(10) + "tnv definitely-not-a-subcommand x" + chr(10) + "```"
    assert _tnv_invocations(fake) == ["definitely-not-a-subcommand"]
    assert "definitely-not-a-subcommand" not in _real_subcommands()


def test_prose_may_still_say_a_command_does_not_exist():
    """…and the guard must not force the docs to stop explaining themselves."""
    prose = "There is no `tnv validate` subcommand; use the module instead."
    assert _tnv_invocations(prose) == []


def test_no_doc_points_at_the_mission_templates_directory():
    """It does not exist, and no `.kmz` ships in the repo — a pilot was sent
    there before a flight."""
    assert not (REPO_ROOT / "templates" / "mission_templates").exists()
    for doc in PATH_DOCS:
        text = _command_blocks((OPERATOR_DOCS / doc).read_text(encoding="utf-8"))
        assert "templates/mission_templates" not in text, doc


def test_delivery_ship_is_documented_with_the_arguments_it_requires():
    """The last command in START-HERE.md, under a "no undo" banner, used to
    omit --site/--customer and exit with "the following arguments are
    required"."""
    text = (OPERATOR_DOCS / "START-HERE.md").read_text(encoding="utf-8")
    ship = [ln for ln in text.splitlines() if "delivery ship" in ln]
    assert ship, "START-HERE.md no longer documents the send step"
    for line in ship:
        assert "--site" in line and "--customer" in line, line


def test_the_front_door_matches_the_apps_learn_screen():
    """The written path and the in-app Learn screen are ONE ordering. Two
    hand-maintained lists drift, and the drift is invisible until a new hire
    follows the wrong one."""
    pytest.importorskip("PySide6")
    from terranova_operator.screens.learn import LEARN_RESOURCES

    readme = (OPERATOR_DOCS / "README.md").read_text(encoding="utf-8")
    for i, resource in enumerate(LEARN_RESOURCES, start=1):
        assert f"### {i}. {resource.title}" in readme, resource.title
        assert resource.relative_path in readme, resource.relative_path


def test_every_document_on_the_path_exists():
    """A front door linking to a missing file is worse than no front door."""
    pytest.importorskip("PySide6")
    from terranova_operator.screens.learn import LEARN_RESOURCES

    for resource in LEARN_RESOURCES:
        assert (REPO_ROOT / resource.relative_path).is_file(), resource.relative_path


def test_the_unpublishable_readme_names_a_real_command():
    """The generated README in `deliverable_unpublishable/` told the operator
    to re-run `tnv analyze`. Every real site on disk carries that text, and the
    command has never existed."""
    import tnv.analyze as analyze_mod

    source = inspect.getsource(analyze_mod)
    assert "re-run `tnv analyze`" not in source
    assert "python -m tnv run" in source
