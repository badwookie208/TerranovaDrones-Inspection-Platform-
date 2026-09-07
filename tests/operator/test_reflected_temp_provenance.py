"""A GUI-created site reported an ASSUMED sky temperature as measured.

`tnv/report.py` prints "(assumed = ambient; sky not measured)" beside the
reflected temperature ONLY when `[acquisition].reflected_temp_from_ambient` is
set. Until 2026-09-06 that flag was written exclusively by the CLI wizard —
**0 occurrences anywhere in `terranova_operator/`** — while the GUI offered a
"Reflected temp" field with no way to record where the number came from.

So a GUI-created site that used ambient printed a bare `33.9 C`, which reads
as a measurement of the sky.

⛔ That is the report-fabrication pattern this repo has already fixed four
times: #590/#591 (emissivity), #608 (a stabilization row asserting PASS on a
record that says BYPASSED), #612 ("0 m/s — PASS" for a wind reading IEC
requires). And it is the fifth instance of the named GUI/CLI parity gap
(#555, #563, #564, `[identity].vertical`, this).

🔑 Unlike `sun_elevation_from_frames`, this flag IS persisted to site.toml —
because `tnv/report.py` reads it. A flag with a consumer is not a stranded key.
"""
from __future__ import annotations

import pytest

from terranova_operator.services import intake_draft as idraft


def _draft(**kw):
    d = idraft.IntakeDraft()
    d.short_id = "x-2026-09-06"
    for k, v in kw.items():
        setattr(d, k, v)
    return d


def _acq(draft):
    return idraft._apply_draft_to_site_dict({}, draft).get("acquisition", {})


# --------------------------------------------------------------------------
# The flag reaches the report
# --------------------------------------------------------------------------

def test_an_assumed_reflected_temp_is_recorded_as_assumed():
    acq = _acq(_draft(reflected_temp_c=33.9, reflected_temp_from_ambient=True))
    assert acq["reflected_temp_from_ambient"] is True


def test_the_report_line_says_so():
    """The exact string `tnv/report.py` builds from this flag."""
    acq = _acq(_draft(reflected_temp_c=33.9, reflected_temp_from_ambient=True))
    refl = 33.9
    line = (f"{refl} C (assumed = ambient; sky not measured)"
            if acq.get("reflected_temp_from_ambient") else f"{refl} C")
    assert "assumed = ambient" in line


def test_a_MEASURED_value_carries_no_assumed_claim():
    """The error pointing the other way is just as wrong."""
    acq = _acq(_draft(reflected_temp_c=12.0))
    assert "reflected_temp_from_ambient" not in acq


def test_the_flag_is_never_written_without_a_value():
    """A provenance flag with no number to describe outlives its subject.

    ⚠️ `reflected_temp_c` is a float with a 0.0 UNSET sentinel, not an
    Optional — my first version of this test passed None and hit a TypeError
    deep in the writer, which is not a state the field can be in.
    """
    acq = _acq(_draft(reflected_temp_c=0.0, reflected_temp_from_ambient=True))
    assert "reflected_temp_from_ambient" not in acq


def test_clearing_the_flag_removes_it_from_an_existing_block():
    """Editing a site that had the flag must drop it, not leave it stale."""
    existing = {"acquisition": {"reflected_temp_from_ambient": True}}
    d = _draft(reflected_temp_c=12.0, reflected_temp_from_ambient=False)
    out = idraft._apply_draft_to_site_dict(existing, d)
    assert "reflected_temp_from_ambient" not in out["acquisition"]


def test_it_round_trips_through_the_draft_file():
    """The draft serialiser and the site.toml projection are DIFFERENT
    functions — wiring only one loses the value on reload (the #564 trap,
    which I walked into again while building this)."""
    d = _draft(reflected_temp_c=33.9, reflected_temp_from_ambient=True)
    doc = idraft._draft_to_toml_dict(d)
    back = idraft._toml_dict_to_draft(doc, "x-2026-09-06")
    assert back.reflected_temp_from_ambient is True


def test_it_is_NOT_inferred_from_the_value_matching_ambient():
    """The sky genuinely reads at ambient under overcast.

    A provenance claim derived from a coincidence is a wrong claim about where
    a number came from.
    """
    d = _draft(reflected_temp_c=33.9, ambient_c_takeoff=33.9)
    assert "reflected_temp_from_ambient" not in _acq(d)
