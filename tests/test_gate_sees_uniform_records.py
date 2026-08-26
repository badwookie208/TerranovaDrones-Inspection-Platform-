from __future__ import annotations

"""The publishability gate must run AFTER the uniform post-pass, not before.

`tnv.detect.run` builds `rich_records` from the per-frame heads, then a whole-flight
uniform post-pass APPENDS its outages to the same list. The gate used to run between
those two steps. While every component shared one stage that was harmless — the
answer was the same either way.

It stopped being harmless on 2026-08-06, when `uniform_anomaly` became the only -prod
component: the gate then decided publishability from a record list that excluded
every publishable record. A real 119-frame run reported

    "No detections from a production model: ['hotspot_unet-0.4.0-candidate+...']"

in the same log that said "uniform-warm: 7 outage(s) found". Found by rendering a
report, not by a test — the ordering is invisible in any unit that calls the gate
directly with a ready-made list.

The `by_head_key` detection audit sat in the same window and was undercounting for
the same reason.
"""

import inspect
import re

import pytest

import tnv.detect


def _run_src() -> str:
    """The source of the function that actually holds the pipeline steps.

    ``_run_detect_body``, not ``run`` — ``run`` is a thin wrapper. Scoped to one
    function on purpose: searching the whole module finds
    ``_build_unpublishable_reasons``'s DEFINITION (earlier in the file) rather than
    its call site, and the test then compares two unrelated offsets.
    """
    return inspect.getsource(tnv.detect._run_detect_body)


def _positions() -> tuple[int, int, int]:
    """Character offsets of the three markers inside ``tnv.detect.run``."""
    src = _run_src()
    uniform = src.index("Step 5b: uniform-warm POST-PASS")
    gate = src.index("Step 5: Publishability")
    outputs = src.index("Step 6: Write outputs")
    return uniform, gate, outputs


def test_the_uniform_post_pass_runs_before_publishability():
    """🔴 THE LOAD-BEARING ORDER."""
    uniform, gate, _outputs = _positions()

    assert uniform < gate, (
        "the publishability gate runs before the uniform post-pass appends its "
        "records, so the only -prod detections in a run are invisible to it")


def test_both_still_run_before_outputs_are_written():
    uniform, gate, outputs = _positions()

    assert gate < outputs
    assert uniform < outputs


def test_the_gate_reads_rich_records_after_the_extend():
    """The mechanism, not just the order: the post-pass must extend the SAME list
    the gate is handed. If it ever builds a separate list, the order stops
    mattering and this protection is gone."""
    src = _run_src()

    extend_pos = src.index("rich_records.extend(u_dets)")
    gate_call = src.index("_build_unpublishable_reasons(")
    assert extend_pos < gate_call

    gate_args = src[gate_call:gate_call + 200]
    assert re.search(r"rich_records\s*=\s*rich_records", gate_args), (
        "the gate is no longer handed rich_records; check what it gates instead")


def test_the_head_key_audit_also_sees_uniform():
    """It sat in the same window and undercounted for the same reason."""
    src = _run_src()

    extend_pos = src.index("rich_records.extend(u_dets)")
    audit_pos = src.index("by_head_key_audit")
    assert extend_pos < audit_pos, (
        "the detection audit counts by head_key before uniform records exist")


# --------------------------------------------------------------------------- #
# ...and so must detect_summary.json — fixed 2026-08-25
#
# 🔴 The ORDER fix above landed on the audit EVENT. The summary FILE kept a
# hand-written three-key dict — hotspot / pattern / soiling — so `uniform` was
# never reported there at all, no matter when it ran. `frontend/report.py`
# renders those counts as pills, so a run whose entire deliverable was 7 uniform
# outages showed three zeroes and nothing else.
#
# 🔑 The generator: an ordering bug and an enumeration bug produce the SAME
# symptom, and fixing the first makes the second harder to see, because the
# obvious explanation is now accounted for.
# --------------------------------------------------------------------------- #

def _rec(head_key, model_version="hotspot_unet-0.4.0-candidate"):
    from shapely.geometry import Point

    from ml.inference.solar.thermal.record import SolarDetection

    return SolarDetection(
        tenant_id="t", mission_id="m", site_id="s", source_type="rjpeg_frame",
        geometry=Point(-102.0, 31.9), delta_t_c=8.0, confidence=0.5,
        pattern_hint="single_cell", model_version=model_version,
        head_key=head_key, extraction_provenance={},
    )


def test_the_summary_counts_uniform_records():
    """🔴 The regression itself, through the SHIPPED function. Before the fix
    this key was absent from the dict entirely."""
    from tnv.detect import _by_head_key_summary

    out = _by_head_key_summary([_rec("uniform"), _rec("uniform"), _rec("hotspot")])

    assert out["uniform"] == 2
    assert out["hotspot"] == 1


def test_the_summary_reports_every_head_that_can_emit_a_record():
    """Derived from the record's own closed set, so a component that can emit
    cannot be added without appearing here."""
    from ml.inference.solar.thermal.record import _VALID_HEAD_KEYS
    from tnv.detect import _by_head_key_summary

    assert set(_by_head_key_summary([])) == set(_VALID_HEAD_KEYS)
    for key in ("uniform", "submodule"):
        assert key in _VALID_HEAD_KEYS


def test_the_summary_dict_actually_CALLS_the_helper():
    """🔴 The carry, not the classification.

    Every other test here exercises `_by_head_key_summary` directly, and all of
    them pass while `detect_summary.json` goes on building its own hand-written
    dict — which is exactly the state this fix found the code in. That mutant
    survived until this test existed."""
    src = _run_src()

    assert '"by_head_key": _by_head_key_summary(' in src, (
        "the summary is not built by the helper; check what it enumerates "
        "instead — a hand-written list is what dropped `uniform`")


def test_a_head_that_found_nothing_reports_ZERO_not_nothing():
    """Every valid key present with an explicit 0, so "found nothing" stays
    distinguishable from "never counted". A dict built only from the records
    present collapses those two into the same output — which is precisely how
    `uniform` went unnoticed."""
    from tnv.detect import _by_head_key_summary

    out = _by_head_key_summary([_rec("hotspot")])

    assert out["uniform"] == 0
    assert out["submodule"] == 0
    assert "uniform" in out and "submodule" in out
