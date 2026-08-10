"""The emissivity row of the IEC conditions table must state a fact.

🔴 THREE THINGS WERE WRONG WITH IT, and the customer-facing one was the worst:
it printed `iec["emissivity_pv_glass"]` — a REFERENCE CONSTANT out of
`config/iec_thresholds.toml` — in the column headed *measured*. The camera's
actual setting lives at `[acquisition].emissivity`, a key the standard site.toml
template does not even contain. So every report ever generated showed
`0.88 / PASSED` regardless of what the camera was set to. Emissivity scales
absolute temperature directly in the DJI inversion, so the row misstated the
radiometric basis of every absolute temperature in the deliverable.

It also asserted `passed: True` unconditionally against a `required` string of
"0.85 - 0.90" that nothing compared anything to, so 0.95 — the DJI factory
default — would have rendered as `0.95 / Required 0.85 - 0.90 / PASSED`, a
visible self-contradiction on a compliance document.

⚠️ THE SAME FILE STILL CONTAINS ONE OF THESE. "Module thermal stabilization"
reports "Confirmed by operator / PASSED" with nothing captured anywhere and
nobody asked. It is left alone on purpose — capturing it changes what the
operator is asked to do, which is the owner's call, not a code fix. See
`test_stabilization_row_is_still_an_unchecked_assertion`, which pins it so it
cannot be mistaken for verified.
"""
from __future__ import annotations

import pytest

from tnv.report import _emissivity_row


def _row(acq=None, iec=None):
    return _emissivity_row(acq or {}, iec or {})


def _find(rows, name):
    return next(r for r in rows if r["parameter"] == name)


# --------------------------------------------------------------------------- #
# The check now actually checks                                                #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("value", [0.85, 0.88, 0.90])
def test_an_in_band_emissivity_passes(value):
    row = _row({"emissivity": value})
    assert row["passed"] is True
    assert row["measured"] == f"{value}"


@pytest.mark.parametrize("value", [0.95, 0.80, 0.5, 1.0])
def test_an_out_of_band_emissivity_FAILS(value):
    """🔴 THE DEFECT. Every one of these used to render PASSED. 0.95 is the DJI
    factory default, so it is the value most likely to actually occur."""
    row = _row({"emissivity": value})
    assert row["passed"] is False, (
        f"{value} is outside the required band and was reported as conformant"
    )
    assert row["measured"] == f"{value}"


def test_the_required_string_and_the_check_come_from_the_same_numbers():
    """🔑 They used to be independent: the string was a literal "0.85 - 0.90" in
    report.py and the check was `True`. A band that is printed from one source
    and enforced from another drifts, and nobody notices which one is stale."""
    iec = {"emissivity_pv_min": 0.80, "emissivity_pv_max": 0.95}
    row = _row({"emissivity": 0.93}, iec)
    assert row["required"] == "0.80 - 0.95"  # 2dp: a compliance row keeps its sig figs
    assert row["passed"] is True, "the check ignored the configured band"

    assert _row({"emissivity": 0.93}, {})["passed"] is False, (
        "0.93 is outside the DEFAULT band, so the previous assertion only means "
        "something if the default differs — it does"
    )


# --------------------------------------------------------------------------- #
# An assumed value must not read as a measured one                             #
# --------------------------------------------------------------------------- #


def test_an_unrecorded_emissivity_says_so_rather_than_printing_the_reference():
    """🔴 THE WORST OF THE THREE. The reference constant was printed in the
    `measured` column with nothing marking it as a default."""
    row = _row({}, {"emissivity_pv_glass": 0.88})
    assert "0.88" in row["measured"]
    assert "not recorded" in row["measured"], row["measured"]
    assert "reference" in row["measured"], row["measured"]


def test_an_unrecorded_emissivity_still_PASSES():
    """⚠️ DELIBERATE, AND THE OPPOSITE OF THE SUN-ELEVATION FIX. IEC TS 62446-3
    requires the camera/software to SUPPORT an emissivity setting; it does not
    require the value to be measured per flight, and a typical AR-coated-glass
    value is accepted practice. Failing every historical report would assert a
    non-conformance that does not exist.

    What was wrong was the CLAIM ("measured"), not the conformance."""
    assert _row({}, {"emissivity_pv_glass": 0.88})["passed"] is True


@pytest.mark.parametrize("junk", ["", "n/a", None, True])
def test_junk_is_treated_as_not_recorded_not_as_zero(junk):
    """⚠️ A value that fails to parse must not become 0.0 and silently FAIL the
    row — that is the sun-elevation bug's shape (a fabricated number failing a
    gate as if it had been measured)."""
    row = _row({"emissivity": junk}, {"emissivity_pv_glass": 0.88})
    assert row["passed"] is True
    assert "not recorded" in row["measured"]


# --------------------------------------------------------------------------- #
# Was NOT fixed here; RESOLVED 2026-08-09 — the handoff below worked        #
# --------------------------------------------------------------------------- #


def test_stabilization_row_no_longer_asserts_an_unverified_confirmation(tmp_path):
    """✅ RESOLVED 2026-08-09 — replaces the characterisation test that pinned
    this gap.

    The old test asserted ``stab["measured"] == "Confirmed by operator"`` and
    documented a KNOWN GAP: the row claimed a confirmation nothing captured, so
    every report PASSED it unconditionally. Its own docstring said *"if someone
    implements it, this test fails and should be replaced by the real
    assertion"* — which is exactly what happened. That handoff is the reason the
    finding did not quietly rot, and is worth copying.

    The row now reads ``[pre_flight_gate]`` and reports one of three states.
    Full coverage is in ``tests/test_stabilization_attestation.py``; this keeps
    the audit's own thread intact by asserting the headline fact here: **with
    nothing recorded, the row neither claims a confirmation nor passes.**
    """
    from tnv.report import _build_conditions_table

    rows = _build_conditions_table({"acquisition": {}}, tmp_path)
    stab = _find(rows, "Module thermal stabilization")

    assert stab["measured"] != "Confirmed by operator"
    assert stab["measured"] == "Not recorded"
    assert stab["passed"] is False


# --------------------------------------------------------------------------- #
# The equipment table states the SAME fact as the conditions table             #
# --------------------------------------------------------------------------- #


def test_the_equipment_cell_was_a_flat_literal_and_now_is_not():
    """🔴 THE DEFECT. `equipment["emissivity"]` was the string
    "0.88 (PV glass)", hardcoded in render_html and printed regardless of the
    site — a shipped deliverable carries it for a site that recorded no
    emissivity at all."""
    from tnv.report import _emissivity_display

    assert _emissivity_display({"emissivity": 0.95}, {}) == "0.95 (PV glass)"


def test_an_unrecorded_equipment_emissivity_says_so_in_the_cell():
    from tnv.report import _emissivity_display

    cell = _emissivity_display({}, {"emissivity_pv_glass": 0.88})
    assert "0.88" in cell
    assert "not recorded" in cell, cell


def test_the_two_tables_cannot_contradict_each_other():
    """🔑 THE REASON THERE IS ONE RESOLVER. After the conditions table started
    reading the real value, a camera set to 0.95 rendered `0.95 / FAIL` there
    while the equipment table still said `0.88 (PV glass)` — two statements of
    one fact, on the same page, disagreeing."""
    from tnv.report import _emissivity_display

    for acq in ({"emissivity": 0.95}, {"emissivity": 0.88}, {}, {"emissivity": "junk"}):
        iec = {"emissivity_pv_glass": 0.88,
               "emissivity_pv_min": 0.85, "emissivity_pv_max": 0.90}
        row_value = _emissivity_row(acq, iec)["measured"].split()[0]
        cell_value = _emissivity_display(acq, iec).split()[0]
        assert row_value == cell_value, (
            f"acq={acq}: conditions table says {row_value}, "
            f"equipment table says {cell_value}"
        )


# --------------------------------------------------------------------------- #
# The BAND and its SOURCE (2026-08-09)                                         #
# --------------------------------------------------------------------------- #


def test_the_band_is_the_iec_perpendicular_band():
    """0.85-0.90 is what IEC TS 62446-3 gives for measurement PERPENDICULAR to
    the module, which is the geometry IEC specifies for imaging.

    Pinned as values, not just as behaviour: an audit once marked this
    CONFIRMED against a source that does not contain it, so the numbers are
    worth stating where a reader will see them.
    """
    import tomllib
    from pathlib import Path

    cfg = tomllib.loads(
        (Path(__file__).resolve().parent.parent / "config" / "iec_thresholds.toml")
        .read_text(encoding="utf-8")
    )["acquisition"]

    assert cfg["emissivity_pv_min"] == 0.85
    assert cfg["emissivity_pv_max"] == 0.90
    # The reference value must sit inside the band it is checked against.
    assert cfg["emissivity_pv_min"] <= cfg["emissivity_pv_glass"] <= cfg["emissivity_pv_max"]


def test_no_file_attributes_a_glass_emissivity_range_to_astm_e1933():
    """🔴 REGRESSION PIN FOR A MISATTRIBUTED STANDARD.

    Four files claimed the 0.85-0.94 glass range came from ASTM E1933, and the
    2026-05-22 threshold audit marked the value CONFIRMED on that basis.
    **E1933 contains no materials table**: it is a Standard Practice for
    MEASURING AND COMPENSATING FOR emissivity with an IR radiometer, and its
    scope says its emissivity values "are defined only in terms of the
    procedure". The value was right; the citation was not, so the row read
    CONFIRMED while confirming nothing.

    ⚠️ This guards the CLAIM SHAPE, not the string "E1933" — the corrected note
    in iec_thresholds.toml names the standard in order to explain why it is the
    wrong source, and must keep being allowed to.
    """
    import re
    from pathlib import Path

    repo = Path(__file__).resolve().parent.parent
    bad = re.compile(r"ASTM\s+E1933[^.\n]{0,40}(typical|range|glass emissivity)",
                     re.IGNORECASE)

    # 🔴 THIS FILE IS EXCLUDED, and that exclusion is load-bearing. It contains
    # the offending phrases as CANARY FIXTURES below; without the skip the guard
    # matches its own test data and fails permanently — the mirror image of the
    # bug where a corpus contains the very lines its keys were extracted from.
    self_path = Path(__file__).resolve()

    offenders = []
    for sub in ("tnv", "config", "terranova_operator", "tests", "thermography"):
        for p in (repo / sub).rglob("*"):
            if p.suffix not in {".py", ".toml", ".md"} or "__pycache__" in str(p):
                continue
            if p.resolve() == self_path:
                continue
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if bad.search(line):
                    offenders.append(f"{p.relative_to(repo)}:{i}: {line.strip()}")

    assert not offenders, (
        "ASTM E1933 is cited as a source of glass emissivity values again:\n  "
        + "\n  ".join(offenders)
        + "\nE1933 is a measurement PROCEDURE. The band's source is IEC TS 62446-3."
    )


def test_the_guard_can_actually_fire():
    """Canary: the detector must be able to return BOTH answers, or the test
    above is a green light that checks nothing."""
    import re
    bad = re.compile(r"ASTM\s+E1933[^.\n]{0,40}(typical|range|glass emissivity)",
                     re.IGNORECASE)
    assert bad.search("emissivity 0.88 for AR-coated PV glass (ASTM E1933 typical)")
    assert bad.search("ASTM E1933 glass emissivity range; conventional value")
    # ...and must NOT fire on the corrected note, which names the standard in
    # order to reject it.
    assert not bad.search("the 0.85-0.94 figure was attributed to ASTM E1933, which")
