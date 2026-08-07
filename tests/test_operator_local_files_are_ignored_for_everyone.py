"""Guard: operator-local files are ignored by the COMMITTED .gitignore.

`CLAUDE.local.md` is the documented Claude Code convention for per-operator
instructions that are deliberately not shared (the committed `CLAUDE.md` is the
project's). It was ignored on the author's machine via `.git/info/exclude` — which is
never committed — so every other clone was unprotected and would offer the file up on
the next `git add -A`.

🔴 **Why this reads `.gitignore` instead of asking "is it ignored?".** On the machine
where `.git/info/exclude` carries the entry, a plain `git check-ignore` assertion
passes *whether or not* `.gitignore` has the rule: it is a guard that cannot fail where
it is written, and would only start failing for someone else, on another clone, later —
the exact shape of the bug this file exists to prevent.

Asking git which source *won* is no better, because a local exclude can outrank the
committed rule for unrelated reasons (this repo's `.git/info/exclude` blanket-ignores
`.claude/`, so it wins over `.gitignore`'s narrower `.claude/settings.local.json`
entry). That would make the test fail for a machine-specific reason rather than a real
one. Reading the committed file is both portable and sufficient: a rule that exists
only in `.git/info/exclude` is precisely a rule missing from `.gitignore`.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

#: Patterns every clone must carry, and what each protects.
REQUIRED_PATTERNS = {
    "/CLAUDE.local.md": "per-operator Claude Code instructions, never shared",
    ".claude/settings.local.json": "per-operator Claude Code settings",
}


def _gitignore_lines() -> list[str]:
    text = (REPO / ".gitignore").read_text(encoding="utf-8")
    return [ln.strip() for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def test_the_gitignore_is_readable_and_non_trivial() -> None:
    """Non-empty assertion: if the file moved or emptied, every check below would
    pass over nothing."""
    lines = _gitignore_lines()

    assert len(lines) > 20, f".gitignore looks truncated — only {len(lines)} rules"


@pytest.mark.parametrize("pattern,why", sorted(REQUIRED_PATTERNS.items()))
def test_the_rule_is_in_the_committed_gitignore(pattern: str, why: str) -> None:
    """🔴 A rule in `.git/info/exclude` protects ONE machine. Only `.gitignore`
    travels with the repo."""
    assert pattern in _gitignore_lines(), (
        f"{pattern!r} ({why}) is not in the committed .gitignore. If it is only in "
        f".git/info/exclude it protects this clone and no other."
    )


def test_claude_local_md_is_actually_ignored() -> None:
    """The pattern is present — confirm it also WORKS, so a typo'd rule that never
    matches cannot pass the check above."""
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", "CLAUDE.local.md"],
        cwd=REPO, capture_output=True)

    assert result.returncode == 0, "CLAUDE.local.md is not ignored despite the rule"


def test_the_shared_claude_md_is_still_tracked() -> None:
    """The other half: `CLAUDE.md` is the PROJECT's instructions and must stay in the
    repo. An over-broad `CLAUDE*` pattern would silently drop it."""
    tracked = subprocess.run(["git", "ls-files", "CLAUDE.md"], cwd=REPO,
                             capture_output=True, text=True).stdout.strip()
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", "CLAUDE.md"],
        cwd=REPO, capture_output=True).returncode == 0

    assert tracked == "CLAUDE.md", "CLAUDE.md is no longer tracked"
    assert not ignored, "CLAUDE.md is being ignored — the pattern is too broad"
