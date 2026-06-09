"""Drift-guard for the ``stewardship`` pytest marker.

Per ADR-0025 (2026-06-21 strategic-focus pivot) + the
stewardship-mode enforcement arc scoping memo at
``docs/scoping/stewardship-mode-arc-2026-06-08.md``: NEW tests
in stewarded domains (methane / agriculture) must opt in to
the ``stewardship`` marker.

The allowlist freezes the four existing methane / agriculture
test files at PR α's commit. Renaming an existing file (or
introducing a new test_methane*.py / test_agriculture*.py file)
without adding the marker fails this drift-guard at code-review
time — making the new investment a deliberate, ADR-0025-aware
decision instead of an accidental one.

Mechanism:

- ``_EXISTING_STEWARDSHIP_TEST_FILES`` is the snapshot.
- Any new file under ``tests/`` matching the stewardship
  glob (test_methane*.py / test_agriculture*.py) must either be
  added to the allowlist (signalling a rename) OR carry the
  marker on every top-level test function / class.

This avoids the noisier alternative of requiring the marker on
all 50+ existing test items.

Resolved via AskUserQuestion 2026-06-08 (Q2 of PR α): snapshot
strategy over dynamic discovery — CI-deterministic across
machines + clones, forces a deliberate marker-add when a
stewardship test file is renamed.
"""
from __future__ import annotations

from pathlib import Path

import pytest

# --------------------------------------------------------------------------- #
# Snapshot of stewardship test files as of PR α commit (2026-06-08).          #
# Add to this set ONLY when renaming an existing file. New files require the  #
# `@pytest.mark.stewardship` marker on every top-level test instead.          #
# --------------------------------------------------------------------------- #

_EXISTING_STEWARDSHIP_TEST_FILES: frozenset[str] = frozenset(
    {
        "test_methane.py",
        "test_methane_punchlist.py",
        "test_agriculture.py",
        "test_agriculture_punchlist.py",
    }
)


def _stewardship_test_files(tests_dir: Path) -> list[Path]:
    """Return all test files under ``tests_dir`` matching the
    stewardship glob (methane + agriculture)."""
    out: list[Path] = []
    for pattern in ("test_methane*.py", "test_agriculture*.py"):
        out.extend(sorted(tests_dir.glob(pattern)))
    return out


def _file_has_stewardship_marker(path: Path) -> bool:
    """Cheap textual check: does the file mention the
    ``stewardship`` marker decoration anywhere?

    We don't import + introspect because a test file with bad
    deps (missing optional packages, etc.) would crash collection
    here. Textual match catches the common pattern:
    ``@pytest.mark.stewardship`` or ``pytestmark = pytest.mark.
    stewardship``.
    """
    text = path.read_text(encoding="utf-8")
    return (
        "pytest.mark.stewardship" in text
        or "@pytest.mark.stewardship" in text
    )


def test_existing_stewardship_files_allowlist_is_frozen(repo_root: Path):
    """The allowlist matches exactly the files present at PR α's
    commit. Adding a file requires explicitly editing the
    allowlist (which is the moment to add the marker on the new
    file instead)."""
    tests_dir = repo_root / "tests"
    actual = {p.name for p in _stewardship_test_files(tests_dir)}

    # Subtract files that opt in to the marker — those are
    # legitimately stewardship-aware additions and don't need to
    # be in the allowlist.
    marker_opted_in = {
        p.name for p in _stewardship_test_files(tests_dir)
        if _file_has_stewardship_marker(p)
    }
    unmarked = actual - marker_opted_in

    assert unmarked == _EXISTING_STEWARDSHIP_TEST_FILES, (
        "Stewardship test file drift detected.\n"
        f"  Existing-files allowlist: {sorted(_EXISTING_STEWARDSHIP_TEST_FILES)}\n"
        f"  Actually present (unmarked): {sorted(unmarked)}\n"
        f"  Marker-opted-in: {sorted(marker_opted_in)}\n"
        "Add @pytest.mark.stewardship to new files (preferred), or "
        "update _EXISTING_STEWARDSHIP_TEST_FILES if this is a rename."
    )


def test_new_stewardship_test_files_carry_marker(repo_root: Path):
    """Any test file under ``tests/`` matching the stewardship
    glob AND not in the existing-file allowlist must carry the
    ``stewardship`` marker.

    The check is sufficient if the file declares
    ``pytestmark = pytest.mark.stewardship`` at module scope
    (applies to every test in the module) OR decorates every
    top-level test with ``@pytest.mark.stewardship``.
    """
    tests_dir = repo_root / "tests"
    for path in _stewardship_test_files(tests_dir):
        if path.name in _EXISTING_STEWARDSHIP_TEST_FILES:
            continue
        assert _file_has_stewardship_marker(path), (
            f"{path.name} is a new stewardship test file but does "
            "not apply @pytest.mark.stewardship. Add the marker "
            "(module-level `pytestmark = pytest.mark.stewardship` "
            "or decorate every top-level test) to acknowledge "
            "that this investment is reviewable against ADR-0025."
        )


def test_stewardship_marker_registered_in_conftest(repo_root: Path):
    """Sanity-check that the marker registration we depend on
    actually lives in ``tests/conftest.py``."""
    conftest = (repo_root / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "pytest_configure" in conftest
    assert '"stewardship:' in conftest


def test_marker_usage_does_not_warn(pytestconfig: pytest.Config):
    """The marker is registered so applying it in a test doesn't
    raise ``PytestUnknownMarkWarning``. We use the
    ``getini("markers")`` accessor (a list of strings) to verify
    pytest sees the registration."""
    markers = pytestconfig.getini("markers")
    assert any(m.startswith("stewardship:") for m in markers), (
        f"`stewardship` marker not registered with pytest. "
        f"Markers seen: {markers}"
    )
