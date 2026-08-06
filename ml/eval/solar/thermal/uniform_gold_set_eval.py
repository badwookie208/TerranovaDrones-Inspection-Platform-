from __future__ import annotations

"""Score the **uniform-warm** detector against the pixel gold set.

The sibling of ``gold_set_pixel_eval`` for the platform's *other* detector, and
the reason it needs its own harness: ``uniform_anomaly`` cannot be expressed as a
``ModuleScorer``. That interface hands a scorer one module crop and asks for a
score, which is exactly the per-module framing this detector exists to escape.

Two properties break the per-crop contract, and both are load-bearing:

* **Its signal is temporal.** A module's excess is measured against a ROLLING
  baseline over neighbouring frames in capture order (``DEFAULT_BASELINE_WINDOW``
  = ±20). One crop, or even one frame, cannot supply that — and per-frame
  normalisation would cancel any fault larger than a single 21x17 m footprint,
  which a ~34 m string outage is.
* **Its decision is made on the RUN.** Modules are flagged, then linked into
  clusters within ``DEFAULT_LINK_M`` and reported only when a cluster covers
  ``DEFAULT_MIN_MODULES`` DISTINCT modules. Precision comes from the coherence of
  the group; a lone warm module is deliberately not reportable.

So this harness runs the **whole flight**, not the labelled frames. Anything less
gives the detector a population it never sees in production: a sparse subset
breaks both the rolling baseline and the clustering, and would report a recall
that is an artefact of the sampling.

How a hit is decided — no projection, anywhere
----------------------------------------------
``find_uniform_anomalies`` returns anomalies holding the ``ModuleObservation``s
that formed them, and since #537 each observation carries its ``pixel_box`` in
its own frame. So a labelled frame's predictions are simply *the boxes of that
frame's modules that ended up inside a kept cluster*, matched against the marks
with the SAME ``pixel_containment_prf`` the seg-head is scored with. The two
detectors' recall numbers are therefore directly comparable, and the ground truth
is never projected into lat/lon — projecting the labels instead of staying in the
frame they were drawn in is the mistake that produced a spurious 1.66 m offset on
2026-08-02.

Note the asymmetry this creates and do not read past it: clustering happens in
WGS84 (that is where the detector works), but scoring happens in pixels. Only the
cluster MEMBERSHIP crosses over, and membership is not a position.

What is swept
-------------
There is no confidence to threshold — a cluster is reported or it is not. The
meaningful sweep is ``excess_k``, the Kelvin-above-baseline that flags a module,
so the report carries one row per value with the shipped default marked. That
shows sensitivity without inviting a tune: the gold set is the arbiter, and a
value chosen because it maximised recall on it would stop being a measurement.
"""

import json
import logging
import pathlib
from datetime import datetime, timezone
from typing import Iterable, Optional, Sequence

from ml.eval.solar.thermal.gold_set_pixel_eval import (
    _load_gt,
    _load_vocabulary,
    _frame_ids,
    _score_at_threshold,
    _stratum_measures,
    _extract_and_crop,
    _sha256,
)

logger = logging.getLogger(__name__)

#: The component this harness scores, matched against the gold set MANIFEST's
#: ``accountable_detector`` map. Block 072 assigns ``deadstring`` and
#: ``reversepolarity`` here — the uniform classes the seg-head cannot see.
COMPONENT = "uniform_anomaly"

#: Swept around the shipped ``DEFAULT_EXCESS_K`` (4.0). The module's own
#: block-072 sweep found all four operator-marked faults at 3/4/5 K, so this
#: range is where the answer should be stable if the detector is healthy.
DEFAULT_EXCESS_SWEEP: tuple[float, ...] = (3.0, 4.0, 5.0)


def _observations_for_frame(frame_path: pathlib.Path, sink: list) -> Optional[float]:
    """Append one ``ModuleObservation`` per module in this frame; return its median.

    Deliberately calls production's own ``_sink_module_observation`` rather than
    building the observation here: it owns the projection, the median, and the
    pixel geometry, and a re-derived copy would drift from what ships. Returns
    ``None`` when the frame yielded no modules, which is the same condition
    ``tnv.detect`` uses to decide a frame contributes no baseline entry.
    """
    import numpy as np

    from ml.inference.solar.thermal.detect import (
        _frame_key,
        _sink_module_observation,
    )
    from ml.inference.solar.thermal.module_crops import crop_box_px, crop_to_array

    extraction, crops = _extract_and_crop(frame_path)
    if not crops:
        return None

    h, w = extraction.data.shape
    frame_key = _frame_key(extraction.provenance)
    before = len(sink)
    for crop in crops:
        _sink_module_observation(
            sink,
            crop_to_array(extraction.data, crop),
            crop_box_px(crop),
            extraction.geotransform,
            extraction.crs,
            extraction.capture_pose,
            (h, w),
            extraction.gsd_m_per_px,
            frame_key,
            extraction.capture_timestamp_utc,
        )
    if len(sink) == before:
        # Crops existed but none projected. Production treats a frame with no
        # observations as contributing no baseline entry; mirror it exactly, or
        # frame_order stops indexing frame_medians.
        return None
    return float(np.median(extraction.data))


def collect_observations(
    frame_paths: Sequence[pathlib.Path],
) -> tuple[list, list[float], dict[int, str], dict[str, int]]:
    """Walk the flight in capture order -> (observations, medians, order->id, examined).

    ``frame_order`` is stamped exactly as ``tnv.detect`` stamps it: it indexes
    ``frame_medians``, and a frame that produced no observations advances
    NEITHER. Getting that wrong silently shifts every module's baseline onto a
    different frame's conditions.

    ``examined`` is modules-examined per frame — the DENOMINATOR a flag rate
    needs. Without it the only available denominator is the predictions
    themselves, which yields 100% and says nothing.
    """
    observations: list = []
    frame_medians: list[float] = []
    order_to_frame: dict[int, str] = {}
    examined: dict[str, int] = {}

    for i, path in enumerate(frame_paths, 1):
        frame_modules: list = []
        try:
            median = _observations_for_frame(path, frame_modules)
        except Exception:
            logger.exception("frame failed, skipping: %s", path.name)
            continue
        if median is None or not frame_modules:
            logger.info("[%d/%d] %s modules=0", i, len(frame_paths), path.stem)
            continue
        order = len(frame_medians)
        for m in frame_modules:
            m.frame_order = order
        observations.extend(frame_modules)
        frame_medians.append(median)
        order_to_frame[order] = path.stem
        examined[path.stem] = len(frame_modules)
        logger.info("[%d/%d] %s modules=%d", i, len(frame_paths), path.stem,
                    len(frame_modules))
    return observations, frame_medians, order_to_frame, examined


def _predictions_by_frame(anomalies, order_to_frame: dict[int, str]) -> dict[str, list]:
    """Kept clusters -> ``{frame_id: [box, ...]}`` in each frame's own pixels.

    A module observation with no ``pixel_box`` (the ortho path has none) is
    dropped rather than given a fabricated one — it simply cannot be scored in
    pixel space.
    """
    out: dict[str, list] = {}
    for anomaly in anomalies:
        for m in anomaly.modules:
            if m.pixel_box is None:
                continue
            frame_id = order_to_frame.get(m.frame_order)
            if frame_id is None:
                continue
            out.setdefault(frame_id, []).append(
                [(float(x), float(y)) for x, y in m.pixel_box])
    return out


def _flag_rates(gt_frames: dict, preds: dict, examined: dict[str, int]) -> dict:
    """What share of the modules it examined did it flag — overall and on CLEAN frames.

    🔴 This is what qualifies the recall, and it is not optional.

    A detector flagging a quarter of every module it sees will match most marked
    polygons whatever it is doing, so a recall figure quoted without its flag rate
    invites the reader to assume competence that has not been measured. The
    **clean-frame** rate is the load-bearing one: those frames carry no marks, so
    every box on them is a false positive against an honest denominator — the only
    false-positive measurement available, since a fault-selected stratum has no
    clean frames at all (its ``clean`` block comes back with n_frames 0).

    ⚠️ "Clean" here means the operator marked nothing on that frame. It is the
    same negative the seg-head's precision uses, and it carries the same caveat:
    unmarked is not proof of absence.
    """
    clean = [f for f, r in gt_frames.items() if not r["polys"]]
    marked = [f for f, r in gt_frames.items() if r["polys"]]

    def _block(frames: list[str]) -> dict:
        n_examined = sum(examined.get(f, 0) for f in frames)
        n_flagged = sum(len(preds.get(f, [])) for f in frames)
        return {
            "n_frames": len(frames),
            "n_modules_examined": n_examined,
            "n_flagged": n_flagged,
            "flag_rate": (n_flagged / n_examined) if n_examined else None,
        }

    return {
        "all_labelled_frames": _block(list(gt_frames)),
        # The false-positive rate. On a RECALL-ONLY stratum this is empty by
        # construction — say so rather than leaving a reader to infer it.
        "clean_frames": _block(clean),
        "marked_frames": _block(marked),
    }


def run_uniform(
    frames_dir: pathlib.Path,
    gt_dir: pathlib.Path,
    *,
    excess_sweep: Iterable[float] = DEFAULT_EXCESS_SWEEP,
    verify_sha256: bool = True,
    frame_suffix: str = "_T.JPG",
) -> dict:
    """Score ``uniform_anomaly`` over a whole flight against a pixel gold set.

    Parameters
    ----------
    frames_dir : path
        The flight's confidential ``_T.JPG`` frames (ADR-0032, never committed).
        **Every** frame is processed — see the module docstring on why the
        labelled subset is not enough — while only the gold set's frames are
        scored.
    gt_dir : path
        Committed gold-set directory (``<id>.gt.json`` + ``MANIFEST.json``).
    excess_sweep : iterable of float
        ``excess_k`` values to run. The clustering is re-run per value; the
        expensive extraction pass happens once.
    """
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_EXCESS_K,
        find_uniform_anomalies,
    )

    frames_dir = pathlib.Path(frames_dir)
    gt_dir = pathlib.Path(gt_dir)

    frame_paths = sorted(p for p in frames_dir.glob(f"*{frame_suffix}"))
    if not frame_paths:
        raise ValueError(f"no {frame_suffix} frames under {frames_dir}")

    gt_rows = _frame_ids(gt_dir)
    vocab = _load_vocabulary(gt_dir)

    # Integrity first: a whole-flight pass is expensive, so verify the labelled
    # frames match their recorded hashes BEFORE spending it rather than after.
    gt_frames: dict[str, dict] = {}
    for row in gt_rows:
        frame_id = row["frame_id"]
        path = frames_dir / f"{frame_id}.JPG"
        if not path.exists():
            logger.warning("gold-set frame not found, will score as missing: %s", path)
            continue
        polys, classes, sha = _load_gt(gt_dir, frame_id)
        if verify_sha256 and sha is not None and _sha256(path) != sha:
            raise ValueError(
                f"sha256 mismatch for {frame_id}: the frame at {path} does not "
                f"match the GT's recorded hash. Refusing to score against the "
                f"wrong image."
            )
        gt_frames[frame_id] = {"polys": polys, "classes": classes}

    logger.info("uniform eval: %d flight frames, %d labelled frames",
                len(frame_paths), len(gt_frames))

    observations, frame_medians, order_to_frame, examined = collect_observations(
        frame_paths)
    if not observations:
        raise ValueError(
            "no module observations across the whole flight — the segmenter "
            "found nothing, so there is nothing for the uniform pass to cluster."
        )

    per_excess = []
    for excess_k in excess_sweep:
        anomalies, summary = find_uniform_anomalies(
            observations, frame_medians, excess_k=float(excess_k))
        preds = _predictions_by_frame(anomalies, order_to_frame)

        per_frame = [
            {
                "frame_id": frame_id,
                # Predictions, NOT modules examined. The seg-head harness's
                # ``n_modules`` counts everything segmented; here every box IS a
                # prediction, and calling it n_modules would invite a flag rate
                # computed as preds/preds = 100%.
                "n_predictions": len(preds.get(frame_id, [])),
                "gt_polys": rec["polys"],
                "gt_classes": rec["classes"],
                # score is a constant: a cluster is reported or it is not, so
                # every surviving box sits at the single threshold 0.0.
                "detections": [{"box": box, "score": 1.0}
                               for box in preds.get(frame_id, [])],
            }
            for frame_id, rec in gt_frames.items()
        ]
        row = _score_at_threshold(per_frame, 0.0, vocab, COMPONENT)
        row.pop("threshold", None)
        row["excess_k"] = float(excess_k)
        row["flag_rate"] = _flag_rates(gt_frames, preds, examined)
        row["is_shipped_default"] = float(excess_k) == float(DEFAULT_EXCESS_K)
        row["n_anomalies_reported"] = len(anomalies)
        row["n_distinct_modules_largest"] = max(
            (a.n_distinct_modules for a in anomalies), default=0)
        row["cluster_summary"] = summary.to_dict()
        # How much of the reported output even reaches a labelled frame. Low
        # coverage does not mean the detector is wrong — the gold set is 136 of
        # 2,017 frames — but a recall read without it invites the assumption
        # that everything it found was scored.
        row["frames_with_predictions"] = len(preds)
        row["labelled_frames_with_predictions"] = sum(
            1 for f in gt_frames if preds.get(f))
        per_excess.append(row)

    return {
        "detector_label": "uniform",
        "component_scored": COMPONENT,
        "gold_set": gt_dir.name,
        "coordinate_frame": "pixel",
        "matcher": "pixel_containment_prf(containment_frac=0.3)",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "stratum_measures": _stratum_measures(gt_dir),
        "class_vocabulary": list(vocab.classes),
        "non_defect_classes": sorted(vocab.non_defect),
        "accountable_classes": list(vocab.classes_owned_by(COMPONENT)),
        "n_flight_frames": len(frame_paths),
        "n_frames_with_modules": len(frame_medians),
        "n_module_observations": len(observations),
        "n_frames_scored": len(gt_frames),
        "n_frames_missing": len(gt_rows) - len(gt_frames),
        "n_gt_defects": sum(len(r["polys"]) for r in gt_frames.values()),
        "per_excess_k": per_excess,
        "per_frame": [
            {"frame_id": f,
             "n_gt": len(r["polys"]),
             "n_modules_examined": examined.get(f, 0)}
            for f, r in sorted(gt_frames.items())
        ],
    }


def write_report(report: dict, out_path: pathlib.Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
