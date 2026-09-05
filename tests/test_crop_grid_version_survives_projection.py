"""`module_id` and `crop_grid_version` must travel together, end to end.

`module_id` is a POSITION IN A GRID. On its own it is meaningless -- worse than
meaningless, because it still JOINS. `RawAnomaly.crop_grid_version` exists so
`tnv.verdicts.grid_join_decision` can refuse a verdict recorded against a
different grid instead of mis-joining it onto different glass.

`SolarDetection.to_raw_anomaly()` did not carry it until 2026-09-01. So
`solar_detections.json` had the stamp while `raw_anomalies.json` and
`anomalies.json` had `None`, and every join fell to UNGATED -- which is not the
guard passing, it is the guard being unable to run.

Measured on block 087: 622 of 1277 operator verdicts were carried across a grid
that had moved 13.5% (module dims -13%, GSD x0.894) with the check disabled, and
`summary.json` reported `orphaned: false`. It looked like the join had worked.

⚠️ `tnv/verdicts.py` diagnosed this as detections predating the 2026-08-28
stamp and predicted "re-running detect will stamp them". Detect DID re-run, on
2026-08-31, and they were still None -- the loss was one layer above the code
that writes the file. A wrong diagnosis of a real symptom kept it alive four
days, which is why this test asserts the INVARIANT rather than the line.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from shapely.geometry import Point

from ml.inference.solar.thermal.record import SolarDetection

GRID = "cropgrid-1.2.0+dims:1.002x2.008+gsd:0.8940"


def _det(**kw) -> SolarDetection:
    base = dict(
        tenant_id="t", mission_id="m", site_id="s", source_type="rjpeg_frame",
        geometry=Point(-102.53, 32.12), delta_t_c=5.0, confidence=0.9,
        pattern_hint="full_string", model_version="uniform_anomaly-0.1.0-prod",
        head_key="uniform", extraction_provenance={},
        module_id="abc123:r3m7", crop_grid_version=GRID,
    )
    base.update(kw)
    return SolarDetection(**base)


def test_the_grid_survives_projection_to_raw_anomaly():
    """The one-line defect."""
    assert _det().to_raw_anomaly().crop_grid_version == GRID


def test_a_module_id_never_arrives_without_its_grid():
    """🔴 THE INVARIANT. An id that joins without a grid is the failure --
    it does not error, it silently lands on different glass."""
    raw = _det().to_raw_anomaly()
    if raw.module_id is not None:
        assert raw.crop_grid_version is not None, (
            "module_id projected without crop_grid_version -- the grid guard "
            "cannot run and the join will be admitted UNGATED")


def test_no_module_id_no_grid_needed():
    """A detection with no module_id has nothing to key, so no grid is fine."""
    raw = _det(module_id=None, crop_grid_version=None).to_raw_anomaly()
    assert raw.module_id is None and raw.crop_grid_version is None


def test_an_unstamped_detection_stays_unstamped_rather_than_inventing_one():
    """⚠️ Never fabricate a grid. `None` must survive as `None` so
    `grid_join_decision` sees UNGATED and says so, instead of a wrong stamp
    producing a confident SAME."""
    raw = _det(crop_grid_version=None).to_raw_anomaly()
    assert raw.crop_grid_version is None


def test_the_grid_reaches_the_join_decision_as_SAME():
    """End to end: a detection projected through RawAnomaly must let the guard
    actually RUN and return a real verdict, not UNGATED."""
    from tnv.verdicts import grid_join_decision
    raw = _det().to_raw_anomaly()
    adjudication = {"crop_grid_version": GRID}
    assert grid_join_decision(
        raw.crop_grid_version, GRID, adjudication) == "same"


def test_a_moved_grid_is_refused_not_admitted():
    """The whole point: a verdict from a different grid must be REFUSED."""
    from tnv.verdicts import grid_join_decision
    raw = _det().to_raw_anomaly()
    old_grid = "cropgrid-1.2.0+dims:1.130x2.280+gsd:1.0000"
    assert grid_join_decision(
        raw.crop_grid_version, old_grid, {"crop_grid_version": old_grid}
    ) != "same"
