"""One observation must produce one finding.

`rank_confirmed` deduped the DETECTIONS side — `by_module` drops any module
carrying more than one detection — but not the ADJUDICATIONS side. It emits one
entry per confirmed verdict, so two verdicts landing on the same module produced
two findings, which then resolved to the **same detection** through the module
fallback.

⚠️ Measured in the bundle delivered to a customer on 2026-09-07:

| | |
|---|---|
| confirmed adjudications | 516 |
| module_ids confirmed more than once | **4** |
| duplicated findings in the report | **4 pairs** (29/30, 95/96, +2) |

Each pair was identical in every printed field and referenced the same thermal
and RGB crop, because it *was* the same observation printed twice.

🔴 THE DEDUPE RUNS BEFORE THE `top_n` SLICE, and that is not cosmetic. 429
entries were eligible for 150 slots, so the four duplicate pairs consumed five
slots and pushed five genuine findings off the end. The customer received 146
distinct findings where 150 were available. Deduping after the slice would fix
the appearance and keep the loss.

⛔ A contested module is WITHHELD, not collapsed. One of the four pairs carried
two conflicting confirmed classes (`bypass_diode` and `multi_cell_hotspot`) for
the same module. This document's entire claim is that a human stood behind every
line; printing either verdict asserts a confidence nobody has, and printing the
better-ranked one hides that the call was disputed.
"""

import logging

import pytest

from tnv.screening import rank_confirmed


MODEL = "hotspot_unet-0.2.0-prod"


def _det(did, module_id, **kw):
    d = {
        "detection_id": did, "module_id": module_id, "delta_t_c": 8.8,
        "model_version": MODEL, "thermal_thumbnail": did + "_thermal.png",
        "rgb_thumbnail": did + "_rgb.png", "artifact_score": 0.1,
    }
    d.update(kw)
    return d


def _verdict(module_id, verdict_class="multi_cell_hotspot"):
    return {"verdict": "confirmed", "module_id": module_id,
            "verdict_class": verdict_class}


def _run(adjudications, detections, top_n=150):
    return rank_confirmed(adjudications, {d["detection_id"]: d
                                          for d in detections},
                          {}, top_n=top_n)


# --------------------------------------------------------------------------
# The real shape: two verdicts, one observation
# --------------------------------------------------------------------------

def test_two_verdicts_on_one_module_produce_one_finding():
    """The delivered defect, reproduced: two adjudication keys, one module."""
    det = _det("obs-1", "mod-A")
    entries = _run({"adj-1": _verdict("mod-A"), "adj-2": _verdict("mod-A")},
                   [det])
    assert len(entries) == 1


def test_two_distinct_modules_still_produce_two_findings():
    """⛔ THE CONTROL. Without it, a dedupe that collapsed everything to a
    single entry would look like success."""
    entries = _run({"adj-1": _verdict("mod-A"), "adj-2": _verdict("mod-B")},
                   [_det("obs-1", "mod-A"), _det("obs-2", "mod-B")])
    assert len(entries) == 2


def test_the_surviving_entry_keeps_its_content():
    """A dedupe that produced an empty or hollowed entry would satisfy a
    count assertion while destroying the finding."""
    entries = _run({"adj-1": _verdict("mod-A")}, [_det("obs-1", "mod-A")])
    assert entries[0].verdict_class == "multi_cell_hotspot"
    assert entries[0].thermal_thumbnail == "obs-1_thermal.png"


# --------------------------------------------------------------------------
# Before the slice, not after
# --------------------------------------------------------------------------

def test_a_duplicate_does_not_consume_a_top_n_slot():
    """🔴 THE POINT OF DEDUPING BEFORE THE SLICE.

    Two slots, one duplicated observation and two singletons. Deduping after
    the slice would return the duplicate plus one real finding; deduping
    before returns two distinct real findings.
    """
    dets = [_det("obs-1", "mod-A", artifact_score=0.1),
            _det("obs-2", "mod-B", artifact_score=0.2),
            _det("obs-3", "mod-C", artifact_score=0.3)]
    adj = {"adj-1": _verdict("mod-A"), "adj-1b": _verdict("mod-A"),
           "adj-2": _verdict("mod-B"), "adj-3": _verdict("mod-C")}
    entries = _run(adj, dets, top_n=2)
    assert len(entries) == 2
    assert {e.module_id for e in entries} == {"mod-A", "mod-B"}


# --------------------------------------------------------------------------
# A contested module is withheld, not silently resolved
# --------------------------------------------------------------------------

def test_conflicting_classes_on_one_module_withhold_both(caplog):
    """The fourth real pair: bypass_diode vs multi_cell_hotspot, same module."""
    det = _det("obs-1", "mod-A")
    with caplog.at_level(logging.WARNING):
        entries = _run({"adj-1": _verdict("mod-A", "multi_cell_hotspot"),
                        "adj-2": _verdict("mod-A", "bypass_diode")}, [det])
    assert entries == []


def test_the_withheld_module_is_named_loudly(caplog):
    """⛔ NEVER A SILENT SHRINK. A finding that vanishes without a sentence
    explaining why is indistinguishable from one that was never found — the
    same rule the stage and stale-grid withholds follow."""
    with caplog.at_level(logging.WARNING):
        _run({"adj-1": _verdict("mod-A", "multi_cell_hotspot"),
              "adj-2": _verdict("mod-A", "bypass_diode")},
             [_det("obs-1", "mod-A")])
    msg = "\n".join(r.getMessage() for r in caplog.records)
    assert "CONFLICTING" in msg
    assert "mod-A" in msg
    assert "bypass_diode" in msg and "multi_cell_hotspot" in msg


def test_agreeing_duplicates_do_not_trigger_the_conflict_warning(caplog):
    """The control for the warning. If it fired on every duplicate it would
    stop meaning "unsettled" and be scrolled past."""
    with caplog.at_level(logging.WARNING):
        entries = _run({"adj-1": _verdict("mod-A"), "adj-2": _verdict("mod-A")},
                       [_det("obs-1", "mod-A")])
    assert len(entries) == 1
    assert "CONFLICTING" not in "\n".join(r.getMessage() for r in caplog.records)


def test_a_conflict_withholds_only_the_contested_module():
    """A contested module must not take healthy findings down with it."""
    entries = _run({"adj-1": _verdict("mod-A", "multi_cell_hotspot"),
                    "adj-2": _verdict("mod-A", "bypass_diode"),
                    "adj-3": _verdict("mod-B")},
                   [_det("obs-1", "mod-A"), _det("obs-2", "mod-B")])
    assert [e.module_id for e in entries] == ["mod-B"]


# --------------------------------------------------------------------------
# Absence
# --------------------------------------------------------------------------

def test_an_entry_with_no_detection_id_is_never_collapsed():
    """⛔ FAIL OPEN. With no observation id there is nothing to prove two
    entries are the same, and dropping a genuine finding is worse than
    printing a duplicate."""
    dets = [_det("", "mod-A"), _det("", "mod-B")]
    for d in dets:
        d["detection_id"] = ""
    entries = rank_confirmed(
        {"adj-1": _verdict("mod-A"), "adj-2": _verdict("mod-B")},
        {"k1": dets[0], "k2": dets[1]}, {}, top_n=150)
    assert len(entries) == 2
