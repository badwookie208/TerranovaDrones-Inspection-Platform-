"""A zero-finding substation run must say WHY it is zero.

`detect()` swallows head exceptions by design, so that one unreadable frame
cannot abort a mission. The cost is that an empty return is ambiguous, and
before 2026-09-07 nothing downstream resolved the ambiguity: a run in which
every head raised produced the same `detection_count: 0`, the same
`any_blocking_gate_fired: False`, the same audit event and the same zero-row
XLSX/KML/GeoJSON as a run that scanned every frame and found nothing wrong.

For a substation that is the difference between "we could not inspect this
yard" and "this yard is healthy". These tests hold the two apart.

Both guards were verified RED before shipping: with the corresponding branch
in `_build_unpublishable_reasons` removed, `test_all_heads_failed_blocks` and
`test_thermal_head_never_ran_blocks` fail.
"""

from tnv.substation import _build_unpublishable_reasons
from ml.inference.substation.detect import _record

NO_HEAD = "no detector head completed"
NEVER_RAN = "thermal anomaly head never ran"


def _reasons(head_outcomes, *, detections=(), extractor="1.0.0-prod"):
    """Gate call with everything else deliberately publishable.

    The extractor version is a PROD-shaped one on purpose. The scaffold
    version masked this defect in the field: it made every substation run
    unpublishable for an unrelated reason, so the hole only becomes live
    when the extractor is promoted. A test that inherited that mask would
    pass whether or not the guard existed.
    """
    return _build_unpublishable_reasons(
        detections=list(detections),
        seen_extractor_versions={extractor},
        seen_nerc_classifications={"public"},
        union_quality_flags=set(),
        any_blocking_gate_fired=False,
        total_extractions=12,
        head_outcomes=head_outcomes,
    )


# --------------------------------------------------------------------------
# The control: this fixture must be publishable, or every assertion below
# passes for the wrong reason.
# --------------------------------------------------------------------------

def test_clean_scan_is_publishable():
    outcomes = [{"head": "component", "status": "ok", "error": None, "detections": 1},
                {"head": "thermal_anomaly", "status": "ok", "error": None, "detections": 0}]
    assert _reasons(outcomes) == []


# --------------------------------------------------------------------------
# Guard 1 — every head call raised
# --------------------------------------------------------------------------

def test_all_heads_failed_blocks():
    outcomes = [
        {"head": "component", "status": "failed",
         "error": "RuntimeError: boom", "detections": 0}
        for _ in range(12)
    ]
    reasons = _reasons(outcomes)
    assert any(NO_HEAD in r for r in reasons), reasons
    assert any("NOT INSPECTED" in r for r in reasons), reasons


def test_partial_head_failure_does_not_block():
    """A mission where some frames scanned is a real, if partial, inspection.

    The guard is scoped to "not one head completed anywhere" so that a
    single bad frame does not void a whole flight. The partial failure is
    still recorded in the summary — it just does not gate delivery.
    """
    outcomes = [{"head": "component", "status": "ok", "error": None, "detections": 2},
                {"head": "component", "status": "failed",
                 "error": "RuntimeError: one bad frame", "detections": 0},
                {"head": "thermal_anomaly", "status": "ok", "error": None, "detections": 0}]
    assert not any(NO_HEAD in r for r in _reasons(outcomes))


def test_no_head_outcomes_at_all_does_not_invent_a_reason():
    """An empty list must not fire the guard.

    `head_outcomes` is empty on a run that yielded zero extractions, which
    already has its own reason. Firing here too would double-report, and an
    empty accumulator is also what a caller that never passed the out-param
    produces — that is absence of evidence, not evidence of failure.
    """
    assert not any(NO_HEAD in r for r in _reasons([]))


# --------------------------------------------------------------------------
# Guard 2 — nothing raised, but the fault detector never ran
# --------------------------------------------------------------------------

def test_thermal_head_never_ran_blocks():
    """The failure the 2026-09-07 rehearsal actually produced.

    The component classifier completed on all 12 extractions and found no
    apparatus, so the thermal anomaly head was skipped on every one. No
    exception anywhere; `detection_count: 0`; reads as a clean yard.
    """
    outcomes = ([{"head": "component", "status": "ok", "error": None, "detections": 0}] * 12
                + [{"head": "thermal_anomaly", "status": "skipped",
                    "error": "RuntimeError: no components", "detections": 0}] * 12)
    reasons = _reasons(outcomes)
    assert any(NEVER_RAN in r for r in reasons), reasons
    assert any("NOTHING WAS RECOGNISED" in r for r in reasons), reasons
    # Every head SUCCEEDED, so guard 1 must stay out of it — otherwise the
    # two guards are one guard and the distinct diagnoses collapse.
    assert not any(NO_HEAD in r for r in reasons), reasons


def test_thermal_head_that_ran_once_does_not_block():
    """Fires on 'never', not on 'sometimes'.

    A yard where the classifier recognised apparatus on some frames and not
    others was inspected. Blocking that would make the guard fire on almost
    every real flight and it would be switched off.
    """
    outcomes = ([{"head": "thermal_anomaly", "status": "skipped",
                  "error": "RuntimeError: no components", "detections": 0}] * 11
                + [{"head": "thermal_anomaly", "status": "ok",
                    "error": None, "detections": 0}])
    assert not any(NEVER_RAN in r for r in _reasons(outcomes))


def test_modality_without_a_thermal_head_is_untouched():
    """uv_corona and visual_rgb runs never invoke thermal_anomaly at all.

    Absence of the head from the record is not the same as the head being
    skipped, and grading a corona flight against a thermal head it does not
    have would block a modality this guard knows nothing about.
    """
    outcomes = [{"head": "corona", "status": "ok", "error": None, "detections": 0}]
    assert not any(NEVER_RAN in r for r in _reasons(outcomes))


# --------------------------------------------------------------------------
# The recorder
# --------------------------------------------------------------------------

def test_record_is_a_noop_without_an_accumulator():
    """Callers that pass no out-param must be completely unaffected."""
    assert _record(None, "component", "ok") is None


def test_record_stores_errors_as_json_safe_text():
    """The record is written into substation_summary.json and the audit log.

    Storing the exception object would serialise as a repr or blow up at
    json.dumps, and the failure would surface only on the run that had
    already failed.
    """
    import json
    out: list[dict] = []
    _record(out, "component", "failed", error=ValueError("bad frame"), detections=0)
    assert out == [{"head": "component", "status": "failed",
                    "error": "ValueError: bad frame", "detections": 0}]
    json.dumps(out)  # must not raise


# --------------------------------------------------------------------------
# Skip attribution
# --------------------------------------------------------------------------

def test_skip_reason_distinguishes_a_crash_from_an_empty_result():
    """Section 5b gates on `if component_detections:`, which is empty in two
    very different situations: the classifier recognised no apparatus, or it
    raised and was swallowed. Recording one cause for both would put a wrong
    diagnosis in the very record this change exists to provide.
    """
    import sys
    from types import SimpleNamespace
    import numpy as np
    M = sys.modules["ml.inference.substation.detect"]

    def _extraction():
        return SimpleNamespace(
            data=np.zeros((8, 8), dtype="float32"),
            modality="thermal_radiometric",
            quality_flags=[],
            has_blocking_quality_issue=lambda: False,
            load_context=SimpleNamespace(bay_id="Bay 1", voltage_level_kv=138.0),
            capture_pose=SimpleNamespace(bay_name="Bay 1"),
            ambient=SimpleNamespace(air_temp_c=25.0),
            provenance={"tenant_id": "t", "mission_id": "m", "site_id": "s",
                        "nerc_cip_classification": "public"},
        )

    real = M._get_head
    try:
        # (a) the head RAISES
        M._get_head = lambda k: (_ for _ in ()).throw(RuntimeError("boom"))
        out_a: list[dict] = []
        M.detect(_extraction(), outcomes=out_a)

        # (b) the head SUCCEEDS and returns nothing
        M._get_head = lambda k: SimpleNamespace(predict=lambda *a, **kw: [])
        out_b: list[dict] = []
        M.detect(_extraction(), outcomes=out_b)
    finally:
        M._get_head = real

    skip_a = next(o for o in out_a if o["head"] == "thermal_anomaly")
    skip_b = next(o for o in out_b if o["head"] == "thermal_anomaly")
    assert skip_a["status"] == "skipped" and skip_b["status"] == "skipped"
    assert "RAISED" in skip_a["error"]
    assert "RAISED" not in skip_b["error"]
    assert "returned no components" in skip_b["error"]

    # And the component head's own record must not agree in the two cases.
    comp_a = next(o for o in out_a if o["head"] == "component")
    comp_b = next(o for o in out_b if o["head"] == "component")
    assert comp_a["status"] == "failed" and comp_b["status"] == "ok"


# --------------------------------------------------------------------------
# Guard 3 — the head ran, on components it could not measure
# --------------------------------------------------------------------------
#
# `_polygon_pixel_bbox` returns None unconditionally today (the inverse
# projector does not exist), so every component takes the `bbox is None`
# branch and the thermal head emits nothing on any input. Recording that as
# "ok" would put "clean scan" into the record — the exact reading the head
# outcome channel was added to prevent, one layer deeper.

def test_measured_nothing_blocks():
    outcomes = [{"head": "component", "status": "ok", "error": None, "detections": 40},
                {"head": "thermal_anomaly", "status": "measured_nothing",
                 "error": "RuntimeError: saw 40 component(s) and measured none",
                 "detections": 0}]
    reasons = _reasons(outcomes)
    assert any("measured nothing" in r for r in reasons), reasons
    assert any("INVENTORY, not a thermal survey" in r for r in reasons), reasons
    # It is a distinct diagnosis from "never ran" — the head DID run.
    assert not any(NEVER_RAN in r for r in reasons), reasons
    # And nothing raised, so guard 1 stays out of it.
    assert not any(NO_HEAD in r for r in reasons), reasons


def test_a_head_that_measured_something_does_not_block():
    """The negative control. A bay where components were measured and none
    were hot is a healthy bay and must publish — otherwise the guard fires
    on every good survey and gets switched off."""
    outcomes = [{"head": "component", "status": "ok", "error": None, "detections": 40},
                {"head": "thermal_anomaly", "status": "ok", "error": None, "detections": 0}]
    reasons = _reasons(outcomes)
    assert reasons == [], reasons


def test_measured_nothing_suppresses_the_never_ran_reason():
    """A mission with both dispositions gets the more specific diagnosis.

    Reporting "never ran" alongside "measured nothing" would tell the reader
    two contradictory things about the same head in the same document.
    """
    outcomes = ([{"head": "thermal_anomaly", "status": "skipped",
                  "error": "RuntimeError: no components", "detections": 0}] * 6
                + [{"head": "thermal_anomaly", "status": "measured_nothing",
                    "error": "RuntimeError: measured none", "detections": 0}] * 6)
    reasons = _reasons(outcomes)
    assert any("measured nothing" in r for r in reasons), reasons
    assert not any(NEVER_RAN in r for r in reasons), reasons


def test_head_reports_measurement_counts():
    """The counters must come from the head itself, not be inferred.

    Asserting on the real head with a real component record is the only way
    to catch the counters drifting away from the loop they count.
    """
    import numpy as np
    from types import SimpleNamespace
    from ml.inference.substation.models.thermal_anomaly_detector import (
        ThermalAnomalyDetector,
    )
    det = ThermalAnomalyDetector.__new__(ThermalAnomalyDetector)
    comp = SimpleNamespace(
        component_material="porcelain_insulator",
        component_class="insulator",
        geometry=SimpleNamespace(bounds=(0.0, 0.0, 1.0, 1.0)),
        detection_id="c1",
    )
    stats: dict = {}
    out = det.predict(
        np.zeros((16, 16), dtype="float32"),
        SimpleNamespace(), {},
        tenant_id="t", mission_id="m", site_id="s", model_version="v",
        nerc_cip_classification="public", bay_id="b", bay_name=None,
        voltage_level_kv=138.0,
        load_context=SimpleNamespace(inspection_load_class="full_load",
                                     load_percent=65.0),
        ambient=SimpleNamespace(air_temp_c=25.0),
        assumed_emissivity_value=0.9,
        component_detections=[comp],
        stats=stats,
    )
    assert out == []
    assert stats["components_seen"] == 1
    assert stats["components_measured"] == 0
    # The reason it measured nothing is the missing inverse projector.
    assert stats["components_skipped_no_bbox"] == 1
