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
