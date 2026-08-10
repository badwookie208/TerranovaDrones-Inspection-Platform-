"""The counter's OUTPUT must be readable without outside knowledge.

🔴 WHY THIS FILE EXISTS. The first production run printed:

    No edge-ingested substation defects are missing an asset link.

which reads as "#588 damaged nothing". It was TRUE — and almost certainly
vacuous: the edge->cloud wire publishes nothing while the detector is
`-candidate`, so the scanned set was empty. **A zero-of-zero and a
zero-of-ten-thousand produced byte-identical output**, and only outside
knowledge separated them.

⭐ The fix belongs in the TOOL, not in a reader's memory: report the DENOMINATOR,
and when it is zero, say so in words. An output that needs outside context to be
read correctly will eventually be read without it.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_unmapped_substation_defects import render  # noqa: E402


def _pop(total: int, sites: int) -> SimpleNamespace:
    return SimpleNamespace(total=total, sites=sites)


def _row(**kw) -> SimpleNamespace:
    base = dict(site_id=1, site_name="Bay 7", org_name="Acme", unmapped=3,
                unmapped_with_location=3, named_an_asset=0,
                first_seen="2026-07-01", last_seen="2026-07-02")
    base.update(kw)
    return SimpleNamespace(**base)


# --------------------------------------------------------------------------- #
# ⭐ The vacuous case must announce itself                                      #
# --------------------------------------------------------------------------- #


def test_an_empty_population_says_zero_of_zero():
    text = "\n".join(render([], _pop(0, 0)))
    assert "ZERO OF ZERO" in text
    assert "does NOT show that asset matching works" in text.replace("—", "-")
    assert "Re-run" in text


def test_the_empty_case_does_not_claim_the_bug_missed_production():
    """🔴 THE EXACT MISREADING. With nothing scanned, the reassuring sentence
    must NOT appear — it is the one that would be quoted back as an all-clear."""
    text = "\n".join(render([], _pop(0, 0)))
    assert "did not reach production data" not in text


# --------------------------------------------------------------------------- #
# A genuine clean result is different, and says a different thing              #
# --------------------------------------------------------------------------- #


def test_a_real_clean_result_reports_the_denominator():
    text = "\n".join(render([], _pop(1042, 7)))
    assert "0 of 1042" in text
    assert "7 site(s)" in text
    assert "did not reach production data" in text
    assert "ZERO OF ZERO" not in text


def test_the_two_zero_cases_are_distinguishable():
    """Guards the guard: if these ever rendered alike, the whole change would
    be decorative — that indistinguishability IS the bug being fixed."""
    empty = "\n".join(render([], _pop(0, 0)))
    clean = "\n".join(render([], _pop(1042, 7)))
    assert empty != clean


# --------------------------------------------------------------------------- #
# Findings still carry the denominator                                         #
# --------------------------------------------------------------------------- #


def test_findings_are_reported_against_the_population():
    text = "\n".join(render([_row(unmapped=3)], _pop(100, 5)))
    assert "3 of 100" in text
    assert "1 of 5 site(s)" in text


def test_a_post_0032_row_is_not_blamed_on_588():
    """A row that RECORDED the id it claimed cannot be #588 — counting it would
    overstate the blast radius in the number someone acts on."""
    text = "\n".join(render([_row(unmapped=4, unmapped_with_location=4,
                                  named_an_asset=1)], _pop(50, 2)))
    assert "3 match the #588 shape" in text
    assert "DATA" in text


def test_the_unrepairable_note_survives_any_finding():
    text = "\n".join(render([_row()], _pop(10, 1)))
    assert "CANNOT be repaired" in text


def test_output_is_ascii_only():
    """⚠️ A Windows console on cp1252 raises UnicodeEncodeError on emoji, and
    that crashed this script mid-report the first time it found something —
    i.e. only on the path that matters."""
    for lines in (render([], _pop(0, 0)),
                  render([], _pop(9, 1)),
                  render([_row(named_an_asset=1)], _pop(9, 1))):
        for line in lines:
            line.encode("ascii")   # raises if a non-ASCII char slipped in
