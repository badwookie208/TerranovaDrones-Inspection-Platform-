"""Tests for scripts/export_gold_set_frames.py.

The script exports real R-JPEG frames for hand-labelling — the gold set
(``docs/scoping/gold-set-arc-2026-07-15.md``) and the module-segmentation corpus
(``docs/adr/ADR-0032-module-segmentation-permian-corpus.md``).

Two properties matter enough to lock, and both have already failed once:

1. **It must refuse to write inside the repo.** The renders are a customer's array
   imagery (confidential Ørsted data). "Never commit them" is an owner decision, and
   a decision that lives only in a comment does not survive somebody in a hurry.
2. **Console output must be cp1252-encodable.** This is a Windows operator platform
   and the default console codepage is cp1252. Printing a "⚠" raises
   UnicodeEncodeError — so a decorated warning CRASHES AT THE MOMENT IT FIRES. That
   shipped in #403 and went unnoticed only because the `_V`-pair warning never
   triggered.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "export_gold_set_frames.py"

sys.path.insert(0, str(REPO_ROOT / "scripts"))


def _source() -> str:
    return SCRIPT.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Console output must survive the Windows console                             #
# --------------------------------------------------------------------------- #


def _console_string_literals(src: str) -> list[str]:
    """Every string literal passed to print(), via the AST.

    Parsed rather than regexed so f-strings and implicit concatenation are
    handled the same way the interpreter handles them.
    """
    out: list[str] = []
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"):
            continue
        for arg in node.args:
            for sub in ast.walk(arg):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    out.append(sub.value)
    return out


def test_console_output_is_cp1252_encodable():
    """A warning that crashes when it fires is worse than no warning.

    U+26A0 (⚠) is not in cp1252. `print("⚠ ...")` on a stock Windows console
    raises UnicodeEncodeError — so the wide-scale warning would kill the run at
    exactly the moment it had something to say. Found 2026-07-15; the same bug
    shipped in #403 on the `_V`-pair warning and survived only because that path
    never ran.
    """
    offenders = []
    for lit in _console_string_literals(_source()):
        for ch in lit:
            if ord(ch) < 128:
                continue
            try:
                ch.encode("cp1252")
            except UnicodeEncodeError:
                offenders.append(f"{ch!r} (U+{ord(ch):04X}) in {lit[:60]!r}")
    assert not offenders, (
        "console output must be cp1252-encodable (Windows operator platform); "
        f"offenders: {offenders}"
    )


def test_degree_sign_is_still_allowed():
    """Guard the guard: U+00B0 IS in cp1252, so the rule must not be
    'ASCII-only paranoia' that strips legitimate, readable output."""
    assert "°".encode("cp1252")


# --------------------------------------------------------------------------- #
# It must refuse to write customer imagery into the repo                       #
# --------------------------------------------------------------------------- #


def test_refuses_to_write_inside_the_repo():
    from export_gold_set_frames import _refuse_if_inside_repo

    with pytest.raises(SystemExit) as exc:
        _refuse_if_inside_repo(REPO_ROOT / "gold-set")
    msg = str(exc.value)
    assert "REFUSING" in msg
    # The message must say WHY, or the next person just picks another in-repo path.
    assert "confidential" in msg.lower()


def test_refuses_nested_paths_inside_the_repo():
    """A path buried deep inside the tree is still inside the tree."""
    from export_gold_set_frames import _refuse_if_inside_repo

    with pytest.raises(SystemExit):
        _refuse_if_inside_repo(REPO_ROOT / "docs" / "scratch" / "crops")


def test_allows_paths_outside_the_repo(tmp_path):
    from export_gold_set_frames import _refuse_if_inside_repo

    _refuse_if_inside_repo(tmp_path / "gold-set")  # must not raise


# --------------------------------------------------------------------------- #
# The _V pairing that a naive filename swap gets wrong                         #
# --------------------------------------------------------------------------- #


def test_rgb_pair_matches_on_index_not_timestamp(tmp_path):
    """DJI writes the `_T` and `_V` of a pair with timestamps that can differ by a
    second, so `name.replace("_T", "_V")` MISSES. Real example from the
    2026-07-14 Permian flight: DJI_20260714124708_0001_T -> ..._124707_0001_V.
    """
    from export_gold_set_frames import _rgb_pair_for

    t = tmp_path / "DJI_20260714124708_0001_T.JPG"
    v = tmp_path / "DJI_20260714124707_0001_V.JPG"  # note: 124707, not 124708
    for p in (t, v):
        p.write_bytes(b"\xff\xd8")

    assert _rgb_pair_for(t) == v


def test_rgb_pair_absent_is_none(tmp_path):
    """No pair -> None, not an exception. The caller counts it and carries on."""
    from export_gold_set_frames import _rgb_pair_for

    t = tmp_path / "DJI_20260714124708_0001_T.JPG"
    t.write_bytes(b"\xff\xd8")
    assert _rgb_pair_for(t) is None


# --------------------------------------------------------------------------- #
# Sampling                                                                     #
# --------------------------------------------------------------------------- #


def test_sample_takes_every_nth_in_capture_order(tmp_path):
    from export_gold_set_frames import _sample_frames

    for i in range(1, 21):
        (tmp_path / f"DJI_2026071412470{i:02d}_{i:04d}_T.JPG").write_bytes(b"\xff\xd8")
    got = _sample_frames(tmp_path, every=5)
    assert len(got) == 4
    # Systematic, not random: cherry-picking is how you get a flattering sample.
    assert [p.stem.split("_")[-2] for p in got] == ["0001", "0006", "0011", "0016"]


def test_sample_empty_dir_exits_loudly(tmp_path):
    from export_gold_set_frames import _sample_frames

    with pytest.raises(SystemExit):
        _sample_frames(tmp_path, every=50)
