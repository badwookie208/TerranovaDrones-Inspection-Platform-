"""A uniform detection's provenance must name ITS OWN frame.

Regression test for the 2026-09-01 finding. `tnv/detect.py` set
`uniform_provenance` once, on the first frame that yielded modules, and stamped
that one dict on every uniform detection in the run. So a finding's
`extraction_provenance.raw_paths` named a frame it had nothing to do with,
while its `frame_id` -- a sha256 of the real source frame -- named the right
one. Two fields disagreeing, and the wrong one was the human-readable one.

Measured on block 087: all three delivered `module_outage` findings carried
`..._0006_T.JPG` while their frame_ids resolved to `..._0046_T` / `..._0047_T`,
41 frames and ~28 s apart, panel medians 51.02 vs 57.76 C. Two consumers
trusted the readable field and measured the wrong images: the #760 scoping memo
(whose panel-fraction table it invalidates) and the workbench crop cache.

The hotspot path was never affected -- 1253 distinct provenances over 5834
records -- which is why this went unnoticed.
"""
from __future__ import annotations

import pytest

from ml.inference.solar.thermal import uniform_anomaly as ua


class _Obs:
    """Minimal ModuleObservation stand-in for to_detections."""
    def __init__(self, frame_id, lat, lon, t):
        self.frame_id = frame_id
        self.lat, self.lon = lat, lon
        self.median_temp_c = t
        self.pixel_box = None
        self.frame_hw = (512, 640)
        self.module_id = f"{frame_id}:r1m1"
        self.source_frame_name = None
        self.frame_order = 0


def _anomaly(frame_id, t):
    mods = [_Obs(frame_id, 32.12 + i * 1e-5, -102.53, t) for i in range(9)]
    return ua.UniformAnomaly(modules=mods, mean_excess_k=5.0)


def _emit(anomalies, by_frame):
    return ua.to_detections(
        anomalies, tenant_id="t", mission_id="m", site_id="s",
        source_type="rjpeg_frame", model_version="uniform_anomaly-0.1.0-prod",
        extraction_provenance={"raw_paths": ["FIRST_FRAME.JPG"],
                               "model_version": "uniform_anomaly-0.1.0-prod"},
        provenance_by_frame=by_frame,
    )


def test_each_record_names_its_own_frame():
    """The defect, exactly: two anomalies on two frames, one run-level dict."""
    by_frame = {
        "aaaa": {"raw_paths": ["DJI_0046_T.JPG"]},
        "bbbb": {"raw_paths": ["DJI_0047_T.JPG"]},
    }
    dets = _emit([_anomaly("aaaa", 60.0), _anomaly("bbbb", 61.0)], by_frame)
    got = {d.frame_id: d.extraction_provenance["raw_paths"][0] for d in dets}
    assert got == {"aaaa": "DJI_0046_T.JPG", "bbbb": "DJI_0047_T.JPG"}
    # The old behaviour: both would read FIRST_FRAME.JPG.
    assert "FIRST_FRAME.JPG" not in got.values()


def test_frame_id_and_provenance_can_never_disagree():
    """The invariant the defect broke, stated directly."""
    by_frame = {f"f{i}": {"raw_paths": [f"DJI_{i:04d}_T.JPG"]} for i in range(5)}
    dets = _emit([_anomaly(f"f{i}", 60.0 + i) for i in range(5)], by_frame)
    for d in dets:
        idx = int(d.frame_id[1:])
        assert d.extraction_provenance["raw_paths"] == [f"DJI_{idx:04d}_T.JPG"]


def test_model_version_survives_the_swap():
    """`model_version` is genuinely run-level and must not be lost."""
    dets = _emit([_anomaly("aaaa", 60.0)], {"aaaa": {"raw_paths": ["X.JPG"]}})
    assert dets[0].extraction_provenance["model_version"] == \
        "uniform_anomaly-0.1.0-prod"


def test_unknown_frame_falls_back_rather_than_emitting_nothing():
    """A frame missing from the map keeps the run-level dict -- worse, but not
    empty. Documented as a last resort, not a silent equivalence."""
    dets = _emit([_anomaly("zzzz", 60.0)], {"aaaa": {"raw_paths": ["X.JPG"]}})
    assert dets[0].extraction_provenance["raw_paths"] == ["FIRST_FRAME.JPG"]


def test_no_map_at_all_is_the_old_behaviour():
    """Back-compat: callers that pass no map still get the run-level dict."""
    dets = _emit([_anomaly("aaaa", 60.0)], None)
    assert dets[0].extraction_provenance["raw_paths"] == ["FIRST_FRAME.JPG"]
