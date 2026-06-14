"""Tests for ``tnv.wizard._common`` — shared wizard helpers.

PR β of the operator-wizard substation-arc extracted these from the
solar + substation wizards so both could reuse them. This test file
pins the behaviour the wizards depend on, particularly the
case-handling contracts:

* ``ask_choice`` is **case-insensitive** so a first-time operator
  typing ``Y`` / ``N`` / ``Yes`` / ``Yes`` at a ``[y/n]`` prompt
  isn't rejected as "invalid" (fixed 2026-06-14 newcomer-onboarding
  polish pass — the slug-confirm path already accepted uppercase
  but the boolean prompts didn't, which was an inconsistency).
* ``ask_exact`` stays **case-sensitive** because it's used for
  safety-gate fields (NERC CIP classification) where the platform
  owner's "never silently classify" intent requires verbatim typing.

This split — ergonomic case-insensitivity for ordinary prompts,
strict case-sensitivity for safety gates — is a working agreement;
the divergence is intentional.
"""
from __future__ import annotations

import pytest

from tnv.wizard._common import ask_choice, ask_exact


# ---------------------------------------------------------------------------
# ask_choice — case-insensitive, returns canonical lowercase
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw_input", ["y", "Y"])
def test_ask_choice_accepts_uppercase_y(raw_input):
    """Uppercase ``Y`` was rejected as 'invalid' before the
    2026-06-14 polish pass — first-time operators hit this on every
    boolean prompt. Abbreviation-expansion (``yes`` → ``y``) is
    intentionally *not* added — the prompt shows ``(y / n)`` so the
    choice surface is the single letters."""
    answers = iter([raw_input])
    result = ask_choice(
        lambda _msg: next(answers),
        "nda_on_file",
        choices=("y", "n"),
        default="n",
    )
    assert result == "y"


@pytest.mark.parametrize("raw_input", ["n", "N"])
def test_ask_choice_accepts_uppercase_n(raw_input):
    answers = iter([raw_input])
    result = ask_choice(
        lambda _msg: next(answers),
        "nda_on_file",
        choices=("y", "n"),
        default="y",
    )
    assert result == "n"


def test_ask_choice_blank_returns_default():
    answers = iter([""])
    result = ask_choice(
        lambda _msg: next(answers),
        "nda_on_file",
        choices=("y", "n"),
        default="n",
    )
    assert result == "n"


def test_ask_choice_returns_canonical_lowercase_for_enum():
    """An enum prompt accepts mixed-case input but returns the
    canonical lowercase form so downstream code can compare with
    `== "monocrystalline"` directly."""
    answers = iter(["Monocrystalline"])
    result = ask_choice(
        lambda _msg: next(answers),
        "module_technology",
        choices=("monocrystalline", "polycrystalline", "thinfilm"),
        default="monocrystalline",
    )
    assert result == "monocrystalline"


def test_ask_choice_loops_on_invalid_then_accepts(capsys):
    answers = iter(["bogus", "Y"])
    result = ask_choice(
        lambda _msg: next(answers),
        "nda_on_file",
        choices=("y", "n"),
        default="n",
    )
    assert result == "y"
    captured = capsys.readouterr()
    assert "invalid" in captured.out


# ---------------------------------------------------------------------------
# ask_exact — case-sensitive (intentional, for safety-gate fields)
# ---------------------------------------------------------------------------


def test_ask_exact_rejects_lowercase_when_choice_is_uppercase(capsys):
    """``ask_exact`` is the strict variant used for NERC CIP
    classification. The platform owner's "never silently classify"
    intent requires verbatim typing — typing ``bcsi`` when the
    canonical value is ``BCSI`` must be rejected so the operator
    has to think about it.

    This test pins the divergence from ``ask_choice``: a future
    refactor that "consistently" lowercases ``ask_exact`` would
    break the substation-arc Q2 resolution."""
    answers = iter(["bcsi", "BCSI"])
    result = ask_exact(
        lambda _msg: next(answers),
        "NERC CIP classification",
        choices=("BCSI", "CEII", "public", "unknown"),
    )
    assert result == "BCSI"
    captured = capsys.readouterr()
    assert "invalid" in captured.out


def test_ask_exact_rejects_blank():
    answers = iter(["", "public"])
    result = ask_exact(
        lambda _msg: next(answers),
        "NERC CIP classification",
        choices=("BCSI", "CEII", "public", "unknown"),
    )
    assert result == "public"
