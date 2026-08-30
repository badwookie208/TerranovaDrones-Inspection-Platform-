"""A finding that reached the customer must be adjudicable.

🔴 WHY. Measured 2026-08-30 on block 087: the three findings carrying 100% of
the run's delivered value were absent from a 150-item review queue drawn from
5,837 detections, so no operator was ever asked about them. Two compounding
causes, both fixed here:

1. They came from the `uniform` head, which the artifact rejector is expressly
   forbidden to score, so `artifact_score is None` was True — and True sorts
   LAST. The ordering buried the delivered population precisely BECAUSE it is
   the one the ranker cannot score.
2. The producer hard-coded `module_id=None` into every uniform observation, so
   the findings could not be re-keyed after a detect run and could not carry a
   verdict.
"""
from __future__ import annotations

import pytest

from tnv.review_queue import ReviewItem, queue_sort_key


def _item(did, *, delivered, score=None, dt=5.0, cls="module_outage"):
    return ReviewItem(detection_id=did, delivered=delivered, delta_t_c=dt,
                      class_slug=cls, artifact_score=score)


def test_a_delivered_finding_outranks_a_well_scored_withheld_one():
    """⭐ The regression. An unscoreable delivered finding must beat a withheld
    one the ranker is confident about."""
    delivered = _item("delivered", delivered=True, score=None)
    withheld = _item("withheld", delivered=False, score=0.0001)
    assert queue_sort_key(delivered) < queue_sort_key(withheld)


def test_the_three_uniform_findings_would_now_reach_a_short_queue():
    """Reproduces the shape of the real failure: 3 unscoreable delivered items
    against a large scored withheld population, capped at 150."""
    pop = [_item("w%d" % i, delivered=False, score=i / 5000.0)
           for i in range(5000)]
    pop += [_item("u%d" % i, delivered=True, score=None) for i in range(3)]
    top = sorted(pop, key=queue_sort_key)[:150]
    assert sum(1 for i in top if i.delivered) == 3, (
        "the delivered findings did not survive the cap — nobody would ever be "
        "asked about the only findings the customer sees")


def test_a_missing_artifact_score_no_longer_decides_the_order_on_its_own():
    """The `score is None` term still ranks WITHIN a delivery class; it just no
    longer outranks delivery itself."""
    a = _item("scored", delivered=False, score=0.2)
    b = _item("unscored", delivered=False, score=None)
    assert queue_sort_key(a) < queue_sort_key(b)


def test_delivery_is_read_from_the_anomaly_record():
    from tnv.review_queue import _item_from_anomaly

    kept = _item_from_anomaly({"id": "a", "delta_t_c": 5.0}, {})
    held = _item_from_anomaly(
        {"id": "b", "delta_t_c": 5.0, "withheld_from_deliverable": True}, {})
    assert kept.delivered is True
    assert held.delivered is False


# --------------------------------------------------------------------------
# provenance: the join key the producer was throwing away
# --------------------------------------------------------------------------
def test_a_uniform_observation_can_carry_its_module_and_frame():
    from ml.inference.solar.thermal.uniform_anomaly import ModuleObservation

    fields = ModuleObservation.__dataclass_fields__
    assert "module_id" in fields and "source_frame_name" in fields


def test_the_producer_builds_a_module_id_instead_of_hard_coding_none():
    import importlib
    import inspect

    # `from ...thermal import detect` binds the FUNCTION the package re-exports,
    # which shadows the module of the same name.
    md = importlib.import_module("ml.inference.solar.thermal.detect")
    src = inspect.getsource(md._sink_module_observation)
    assert "module_id=None," not in src, (
        "the uniform producer is discarding the platform's only "
        "re-run-survivable join key again")
    assert 'f"{frame_key}:{module_key}"' in src
    assert "source_frame_name=source_frame_name" in src


def test_the_emitter_stamps_the_grid_that_gives_module_id_meaning():
    """A module_id without its grid version can be joined ACROSS grids, which is
    the exact failure the stamp exists to refuse."""
    import inspect

    from ml.inference.solar.thermal import uniform_anomaly as ua

    assert "crop_grid_version" in inspect.signature(ua.to_detections).parameters
    src = inspect.getsource(ua.to_detections)
    assert "module_id=primary.module_id" in src
    assert "crop_grid_version=crop_grid_version" in src


def test_the_run_passes_the_grid_version_to_the_uniform_emitter():
    import inspect

    from tnv import detect as td

    src = inspect.getsource(td)
    assert "crop_grid_version=_crop_grid_version(" in src, (
        "the uniform head emits a module_id but no grid, so a verdict could "
        "join across grid versions")
