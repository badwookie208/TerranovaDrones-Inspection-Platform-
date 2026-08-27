"""`docs/scoping/INDEX.md` must not drift from the memos it indexes.

⭐ Why the index exists, measured: on 2026-08-27 a fix for `is_ground_crop` was
scoped and designed against a refuted approach for an hour before anyone found
`ground-gate-ceiling-2026-08-13.md`, which had CLOSED that line of attack on 500
labels two weeks earlier. It is 1 of 101 memos in that directory and nothing
surfaced it.

⛔ Why it is GENERATED and guarded: this repo has now been bitten three times in
one week by a fact written in two places and updated in one — the model card's
model version, the suppression threshold, and `MEMORY.md`. A hand-maintained
index of 101 memos would be the fourth.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import index_scoping_memos as idx  # noqa: E402


def test_the_index_on_disk_is_current():
    """The drift guard. Regenerates and compares byte-for-byte."""
    built = idx.build()
    current = idx.INDEX.read_text(encoding="utf-8") if idx.INDEX.is_file() else ""
    assert current == built, (
        "docs/scoping/INDEX.md is stale — run "
        "`python scripts/index_scoping_memos.py`"
    )


def test_every_memo_appears_exactly_once():
    """Anti-vacuity: a generator that silently dropped memos would still produce
    a self-consistent index, and the drift guard above would pass."""
    memos = [p for p in idx.SCOPING.glob("*.md") if p.name != idx.INDEX.name]
    assert len(memos) > 50, f"only {len(memos)} memos found — is the glob right?"

    text = idx.INDEX.read_text(encoding="utf-8")
    for p in memos:
        assert text.count(f"[`{p.name}`]") == 1, (
            f"{p.name} appears {text.count(f'[`{p.name}`]')} times in the index")


def test_a_CLOSED_memo_is_classified_closed():
    """The one that matters. If this memo ever stops landing in the closed
    bucket, the index has stopped doing the job it was built for."""
    memo = idx.parse(idx.SCOPING / "ground-gate-ceiling-2026-08-13.md")
    assert memo["bucket"] == "closed"
    assert "registration-robust-rgb-gates-2026-08-13.md" in memo["supersedes"], (
        "the supersession relation is the other half of the signal")


def test_the_closed_section_comes_FIRST():
    """Ordering is the feature. A closed line of attack found after the work is
    already scoped has cost its reader the hour it existed to save."""
    text = idx.INDEX.read_text(encoding="utf-8")
    headings = [ln for ln in text.splitlines() if ln.startswith("## ")]
    assert headings, "no sections rendered"
    assert "CLOSED" in headings[0], f"first section is {headings[0]!r}"


def test_a_NEGATED_closure_is_not_read_as_a_closure():
    """🔴 Regression. `platform-status-walkthrough-2026-08-03.md` says
    "Supersedes NO decision" and was classified CLOSED on that substring — the
    index would have told a reader a live question was settled, which is the
    same failure it exists to prevent, pointed the other way.
    """
    memo = idx.parse(idx.SCOPING / "platform-status-walkthrough-2026-08-03.md")
    assert memo["bucket"] != "closed", (
        f"a survey that supersedes NOTHING is classified {memo['bucket']!r}")


@pytest.mark.parametrize("status,expected", [
    ("**Status:** CLOSES the hand-tuned line of attack.", "closed"),
    ("**Status:** Supersedes no decision; a survey.", "unclassified"),
    ("**Status:** This does not close the question.", "unclassified"),
    ("**Status:** ARC COMPLETE. All four PRs shipped.", "complete"),
    ("**Status:** SCOPED, not started.", "scoped"),
    ("**Status:** BLOCKED on a second flight.", "blocked"),
])
def test_classification_of_representative_status_lines(tmp_path, status, expected):
    """Pins the classifier against the shapes the directory actually contains,
    including both negated forms — asserting on synthetic text so a memo being
    edited cannot quietly change what this test means."""
    p = tmp_path / "memo-2026-01-01.md"
    p.write_text(f"# A title\n\n{status}\n", encoding="utf-8")
    assert idx.parse(p)["bucket"] == expected


def test_the_generator_source_has_no_stray_control_characters():
    """⛔ How the negation guard silently failed: a `\\b` word boundary was
    written into the source as a literal BACKSPACE (0x08), so the pattern read
    `no<backspace>` and matched nothing. The file parsed, imported and ran; only
    the classification was wrong, and only for one memo.

    Regex escapes are exactly the thing a shell heredoc mangles, so the source is
    checked for control bytes rather than trusting that it looks right.
    """
    raw = (ROOT / "scripts" / "index_scoping_memos.py").read_bytes()
    stray = sorted({b for b in raw if b < 32 and b not in (9, 10, 13)})
    assert not stray, f"control byte(s) {[hex(b) for b in stray]} in the generator"
