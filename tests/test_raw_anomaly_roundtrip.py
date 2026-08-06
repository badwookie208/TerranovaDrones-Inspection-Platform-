from __future__ import annotations

"""``raw_anomalies.json`` is a HOP, and a hop is where fields die.

`tnv/detect.py` serialises each RawAnomaly to that file by hand, field by field, and
`tnv/analyze.py` reconstructs it by hand on the other side. Neither is generated from
the dataclass, so a new field is carried only if two humans remember it twice.

Both forgot ``affected_module_count_max`` the first time. The ml side computed the
bracket correctly (a dead LBD came out 62-428 modules), `raw_anomalies.json` stored
only the 62, and every large fault was silently priced back at its floor — the exact
under-billing the bracket exists to prevent. Nothing failed; the report just quietly
showed one number. It was found by rendering a report and reading it.

The equivalent guard on the ml side (``test_detection_pixel_geometry``'s field
enumeration) has caught this class of bug twice. This is that guard for the tnv hop.
"""

import inspect
from dataclasses import fields

import pytest

from tnv.classify import RawAnomaly

#: Fields deliberately NOT written to raw_anomalies.json, with the reason. Anything
#: else must survive the round trip.
_NOT_SERIALISED: dict[str, str] = {}


def _serialiser_block() -> str:
    """The dict literal in tnv/detect.py that writes raw_anomalies.json.

    ⚠️ SCOPED ON PURPOSE. This test first searched the WHOLE module and passed
    while `model_version` was missing from the serialiser — because the string
    `"model_version"` appears once elsewhere (the uniform provenance dict). A guard
    that can be satisfied by unrelated code is not a guard: every finding shipped
    with model_version None, so nothing was ever withheld from a deliverable and a
    run delivered its -candidate hotspot findings intact.
    """
    import tnv.detect

    src = inspect.getsource(tnv.detect)
    start = src.index("raw_rows.append({")
    end = src.index("})", start)
    return src[start:end]


def _reader_block() -> str:
    """The RawAnomaly(...) reconstruction in tnv/analyze.py, scoped for the same
    reason."""
    import tnv.analyze

    src = inspect.getsource(tnv.analyze)
    start = src.index("RawAnomaly(")
    end = src.index("))", start)
    return src[start:end]


def test_every_raw_anomaly_field_survives_the_json_hop():
    """🔴 THE LOAD-BEARING TEST.

    Reads the two hand-written blocks in tnv/detect.py and tnv/analyze.py and
    asserts each RawAnomaly field appears in both. A field added to the dataclass
    and forgotten in either place fails here instead of silently mispricing a fault
    — or, as happened with ``model_version``, silently delivering findings that
    should have been withheld.
    """
    writer = _serialiser_block()
    reader = _reader_block()

    missing_write, missing_read = [], []
    for f in fields(RawAnomaly):
        if f.name in _NOT_SERIALISED:
            continue
        if f'"{f.name}"' not in writer:
            missing_write.append(f.name)
        if f'"{f.name}"' not in reader:
            missing_read.append(f.name)

    assert not missing_write, (
        f"RawAnomaly field(s) {missing_write} are never written to "
        f"raw_anomalies.json by tnv/detect.py. Add them there, or record why not "
        f"in _NOT_SERIALISED with the reason.")
    assert not missing_read, (
        f"RawAnomaly field(s) {missing_read} are never read back by tnv/analyze.py. "
        f"A field written and not read is dropped just as completely as one never "
        f"written.")


def test_the_bracket_specifically_survives():
    """Named explicitly because this is the one that was lost, and because the
    generic test above would pass if someone deleted the field entirely."""
    names = {f.name for f in fields(RawAnomaly)}

    assert "affected_module_count" in names
    assert "affected_module_count_max" in names


def test_a_file_written_before_the_bracket_existed_still_loads():
    """Backward compatibility: an older raw_anomalies.json has no max key, which
    correctly means 'no range', not a crash."""
    r = RawAnomaly(id="x", lat=32.1, lon=-102.5, delta_t_c=5.3,
                   affected_module_count=30)

    assert r.affected_module_count_max is None
