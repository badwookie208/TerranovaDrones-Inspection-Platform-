from __future__ import annotations

"""
Pixel-space gold-set evaluation for the crop-to-module solar detector.

This is the sanctioned, in-repo home of the scratch harness that first measured
the in-house detector against hand-labelled ground truth (R1 Permian, the
2026-07-14 flight). It runs the **real production building blocks** — the same
``extract_frame`` -> ``ModuleSegmenter`` -> ``module_crops_from_mask`` ->
per-module decision recipe that ``ml/inference/solar/thermal/detect.py`` runs —
captures each module's box in **frame pixel space**, and containment-matches
those boxes to the committed per-module GT via
``ml.eval.solar.thermal.metrics.pixel_containment_prf``.

Why pixel space, not WGS84
--------------------------
This flight has **no RTK**: GPS error is 1-3 m (~68 px), far larger than a 1.13 m
module. A WGS84 match would be smeared by an error bigger than the objects being
matched, so a georeferenced score would measure the GPS, not the detector. The
gold set is therefore labelled, stored, and scored entirely in each frame's own
pixel grid — the same rationale documented on ``pixel_containment_prf`` itself.
Segmentation, cropping, and scoring all happen per frame; nothing is projected.

Frames are operator-supplied and never committed
------------------------------------------------
The ``_T.JPG`` frames are **confidential Ørsted array imagery** (ADR-0032). They
live on the operator's machine / an external drive and are passed in at run time
via ``frames_dir``; only the pixel geometry in ``gt_dir`` is committable. The
harness verifies each frame's sha256 against the GT's recorded hash, so a mislaid
or altered frame fails loudly rather than scoring against the wrong image.

One harness, three detectors
----------------------------
The three scratch scripts (seg-head / DefectClassifier / one-class anomaly) differ
in exactly one thing: the **per-module decision**. Everything upstream — extract,
segment, subdivide into module crops — is identical, because the *detector* being
measured is the per-module verdict, not the segmentation. This harness makes that
explicit: it owns the shared recipe and takes a pluggable ``scorer`` for the
per-module decision. A scorer maps one module — its 256×256 °C thermal crop plus
the co-registered visible (``_V``) crop — to an optional defect score (``float`` =
higher is more defective; ``None`` = this method declines to flag the module at
any threshold — e.g. the seg-head returned no detection or was gated out, or the
classifier's argmax was ``healthy``). The visible crop is what lets the seg-head
scorer run the SAME reflection / ground RGB gates as production. The harness then
sweeps a confidence/score threshold and, at each, flags modules whose score clears it.

No ``__main__`` here (matching ``evaluate.py``): the driver lives at
``scripts/run_gold_set_pixel_eval.py``.
"""

import hashlib
import json
import logging
import pathlib
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional

import numpy as np
from shapely.geometry import Polygon as _ShapelyPolygon

from ml.eval.solar.thermal.metrics import pixel_containment_prf

logger = logging.getLogger(__name__)

#: A per-module scorer: ``(thermal_crop, vis_crop) -> optional defect score``.
#: ``thermal_crop`` is a 256×256 °C module crop; ``vis_crop`` is the co-registered
#: visible (``_V``) crop for the same module, or ``None`` when the frame has no
#: ``_V`` sibling. ``None`` return means "no detection at any threshold" (a
#: structural decline), NOT "score 0". The visible crop lets a scorer apply the
#: SAME RGB false-positive gates (reflection / ground) the production path runs —
#: without it the eval measured a pre-gate number (fidelity gap C4).
ModuleScorer = Callable[[np.ndarray, "Optional[np.ndarray]"], Optional[float]]

#: The three defect classes the R1 gold set labels, reported separately because a
#: single roll-up recall hides that a detector may see diodes and miss cells.
#: Used only as a fallback: a gold set that declares its own vocabulary in its
#: MANIFEST is scored in THAT vocabulary. Block 072 labels ``deadstring`` and
#: ``reversepolarity``, which have no R1 equivalent — hard-coding this trio made
#: every per-class recall on that set report ``null``, i.e. the harness silently
#: measured nothing for the classes the block was flown for.
_CLASSES = ("single_cell", "multi_cell", "diode")


class GoldSetVocabulary:
    """What a gold set labels, and which detector owns each class.

    Read from the gold set's own MANIFEST so the harness never has to be edited
    to score a new vocabulary. Three distinctions the roll-up numbers cannot make:

    * **non-defect classes** (block 072's ``reflection``) are labelled as
      false-positive *probes*. They are not faults to find, so counting them in
      the recall denominator would penalise a detector for correctly ignoring
      glint, and counting a hit on one as a match would score a false positive as
      a success. Both happen with a flat vocabulary.
    * **accountable classes** — the platform runs two detectors with disjoint
      competencies. HotspotUNet segments hot regions WITHIN a crop, so a
      uniformly hot module (``deadstring``, ``reversepolarity``) offers it
      nothing to find; those belong to ``uniform_anomaly``. Scoring the seg-head
      against them understates it by construction.
    * everything else is a real defect some OTHER component owns — see
      ``precision_any_real_defect``.
    """

    def __init__(self, classes, non_defect, accountable):
        self.classes = tuple(classes)
        self.non_defect = frozenset(non_defect)
        self.accountable = dict(accountable)

    def defect_classes(self) -> tuple[str, ...]:
        """Real faults — everything the operator marked that is not a probe."""
        return tuple(c for c in self.classes if c not in self.non_defect)

    def classes_owned_by(self, component: Optional[str]) -> tuple[str, ...]:
        """Real defect classes ``component`` is accountable for finding."""
        if not component:
            return ()
        return tuple(c for c in self.defect_classes()
                     if self.accountable.get(c) == component)


def _load_vocabulary(gt_dir: pathlib.Path) -> GoldSetVocabulary:
    """Gold set MANIFEST -> vocabulary. Falls back to the R1 trio."""
    manifest_path = gt_dir / "MANIFEST.json"
    manifest = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    classes = manifest.get("class_vocabulary") or _CLASSES
    return GoldSetVocabulary(
        classes=classes,
        non_defect=manifest.get("non_defect_classes") or (),
        accountable=manifest.get("accountable_detector") or {},
    )


# --------------------------------------------------------------------------- #
# GT + frame IO                                                                #
# --------------------------------------------------------------------------- #


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_gt(gt_dir: pathlib.Path, frame_id: str) -> tuple[list, list[str], Optional[str]]:
    """Committed ``<id>.gt.json`` -> (shapely polygons, classes, sha256).

    A frame with no GT file is a **verified-clean** frame: empty polygons, not a
    missing one. The MANIFEST records it as a negative on purpose.
    """
    p = gt_dir / f"{frame_id}.gt.json"
    if not p.exists():
        return [], [], None
    doc = json.loads(p.read_text(encoding="utf-8"))
    polys = [_ShapelyPolygon(ring) for ring in doc.get("polygons", [])]
    classes = list(doc.get("classes", []))
    return polys, classes, doc.get("source_thermal_sha256")


def _frame_ids(gt_dir: pathlib.Path) -> list[dict]:
    """All frames from the gold-set MANIFEST (labelled AND verified-clean)."""
    manifest = json.loads((gt_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    return manifest["frames"]


def _stratum_measures(gt_dir: pathlib.Path) -> Optional[str]:
    """What this stratum can measure, in its own words. ``None`` if unstated."""
    p = gt_dir / "MANIFEST.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8")).get("measures")


def measures_recall_only(report: dict) -> bool:
    """Does this report come from a stratum whose frames were SELECTED for faults?

    Such a stratum's precision describes the frame picker, not the detector: every
    frame holds a fault by construction, so there is no verified-clean denominator
    in which a false positive could have occurred. Callers use this to refuse to
    print a precision number rather than print one nobody should read.
    """
    return "RECALL ONLY" in (report.get("stratum_measures") or "").upper()


# --------------------------------------------------------------------------- #
# The shared recipe: extract -> segment -> module crops -> score              #
# --------------------------------------------------------------------------- #


def _extract_and_crop(frame_path: pathlib.Path):
    """Run the production extraction + segmentation + module subdivision.

    Returns ``(temp_array_gsd, crops)`` — the crops are ``ModuleCrop`` boxes in
    frame pixel space. Imports are local so the eval package stays importable
    without torch/cv2/the DJI SDK on the path (mirrors ``detect.py``'s laziness).
    """
    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import extract_frame, RJPEGExtractionParams
    from ml.inference.solar.thermal.module_crops import module_crops_from_mask

    # Mission-level ambient/calibration. Values match the scratch harness so the
    # committed results reproduce; they are eval constants, not customer config.
    ambient = SolarAmbient(air_temp_c=25.0, rh_percent=30.0)
    calibration = SolarCalibration(
        emissivity=0.85,
        reflected_apparent_temp_c=25.0,
        sensor_calibration_id="M3T-gold-set-eval",
        calibration_date_utc=datetime(2026, 3, 1, tzinfo=timezone.utc),
        camera_model="M3T",
    )
    extraction = list(extract_frame(
        image_paths=[str(frame_path)],
        ambient=ambient,
        calibration=calibration,
        tenant_id="eval",
        site_id="permian-gold",
        mission_id="r1",
        # No RTK on this flight; the gate would otherwise block every frame. We
        # bypass it because the gold set exists precisely to measure this data.
        params=RJPEGExtractionParams(rtk_gate_bypass=True),
    ))[0]

    segmenter = _default_segmenter()
    mask = segmenter.segment(extraction.data)
    crops = module_crops_from_mask(mask, gsd_m_per_px=extraction.gsd_m_per_px)
    return extraction, crops


_SEGMENTER_CACHE: dict[str, object] = {}


def _default_segmenter():
    """The panel-row segmenter, memoised. Shared by every detector — the
    segmentation is upstream of the per-module decision being measured."""
    seg = _SEGMENTER_CACHE.get("m")
    if seg is None:
        from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter

        seg = ModuleSegmenter.from_pretrained()
        _SEGMENTER_CACHE["m"] = seg
    return seg


def _score_frame(frame_path: pathlib.Path, scorer: ModuleScorer):
    """Segment + crop one frame, score each module.

    Returns ``(n_modules, detections)`` where each detection is
    ``{"box": [(x, y), ...], "score": float}`` for every module the scorer did
    NOT decline (score is not ``None``). The threshold sweep is applied later, so
    this heavy step runs once per frame regardless of how many thresholds.

    The co-registered visible (``_V``) crop is warped per module and passed to the
    scorer, so a gate-aware scorer runs the SAME RGB false-positive gates as
    production. ``visible`` is best-effort: ``None`` when the frame has no ``_V``
    sibling, exactly as on the production path.
    """
    from ml.inference.solar.thermal.module_crops import crop_to_array, crop_box_px
    from ml.inference.solar.thermal.crop_thumbnails import (
        resolve_visible_frame,
        warp_visible_to_crop,
    )

    extraction, crops = _extract_and_crop(frame_path)
    visible = resolve_visible_frame(extraction.provenance)
    h, w = extraction.data.shape
    detections = []
    for crop in crops:
        thermal_crop = crop_to_array(extraction.data, crop)
        box = crop_box_px(crop)
        vis_crop = warp_visible_to_crop(visible, box, (h, w))
        score = scorer(thermal_crop, vis_crop)
        if score is None:
            continue
        detections.append({
            "box": [(float(x), float(y)) for x, y in box],
            "score": float(score),
        })
    return len(crops), detections


# --------------------------------------------------------------------------- #
# Threshold sweep + scoring                                                    #
# --------------------------------------------------------------------------- #


def _score_at_threshold(
    per_frame: list[dict],
    threshold: float,
    vocab: Optional[GoldSetVocabulary] = None,
    component: Optional[str] = None,
) -> dict:
    """Aggregate precision/recall/per-class-recall at one score threshold.

    Uses ``pixel_containment_prf`` per frame (the sanctioned matcher — matching
    is one-to-one per frame, so two boxes on one GT module count once) and sums
    tp/fp/fn across frames. Per-class recall re-runs the matcher with GT
    restricted to each class: its ``recall`` is then exactly that class's recall.

    Two levels of number come out, and they answer different questions:

    * the **top-level** ``precision``/``recall`` treat every labelled polygon as
      something to find. On a gold set with non-defect probes or classes another
      component owns, that is a floor, not the detector's score — a seg-head is
      charged for every dead string it structurally cannot see.
    * the **``accountable``** block scores ``component`` against only the classes
      the MANIFEST says it owns. That is the number to quote.
    """
    vocab = vocab or GoldSetVocabulary(_CLASSES, (), {})
    owned = set(vocab.classes_owned_by(component))
    real_defect = set(vocab.defect_classes())

    tp = fp = fn = 0
    total_flagged = 0
    dets_on_clean = 0
    dets_on_defect = 0
    class_matched = {c: 0 for c in vocab.classes}
    class_gt = {c: 0 for c in vocab.classes}
    owned_matched = owned_gt = 0
    any_defect_matched = 0
    matched_any_label = 0

    for fr in per_frame:
        gt_polys = fr["gt_polys"]
        gt_classes = fr["gt_classes"]
        pred_boxes = [
            _ShapelyPolygon(d["box"])
            for d in fr["detections"]
            if d["score"] >= threshold
        ]
        total_flagged += len(pred_boxes)
        if gt_polys:
            dets_on_defect += len(pred_boxes)
        else:
            dets_on_clean += len(pred_boxes)

        prf = pixel_containment_prf(pred_boxes, gt_polys)
        tp += prf["matched"]
        fp += prf["unmatched_pred"]
        fn += prf["unmatched_gt"]
        matched_any_label += prf["matched"]

        # Per-class recall: same matcher, GT filtered to the class, all preds.
        for cls in vocab.classes:
            cls_polys = [g for g, c in zip(gt_polys, gt_classes) if c == cls]
            if not cls_polys:
                continue
            class_gt[cls] += len(cls_polys)
            cls_prf = pixel_containment_prf(pred_boxes, cls_polys)
            class_matched[cls] += cls_prf["matched"]

        # Accountable: GT restricted to the classes this component owns.
        if owned:
            owned_polys = [g for g, c in zip(gt_polys, gt_classes) if c in owned]
            owned_gt += len(owned_polys)
            if owned_polys:
                owned_matched += pixel_containment_prf(
                    pred_boxes, owned_polys)["matched"]

        # ... and against every REAL defect, whoever owns it. The gap between
        # this and the accountable count is mis-attribution, not error.
        defect_polys = [g for g, c in zip(gt_polys, gt_classes) if c in real_defect]
        if defect_polys:
            any_defect_matched += pixel_containment_prf(
                pred_boxes, defect_polys)["matched"]

    precision = 1.0 if (tp + fp) == 0 else tp / (tp + fp)
    recall = 1.0 if (tp + fn) == 0 else tp / (tp + fn)
    f1 = 0.0 if (precision + recall) == 0 else 2 * precision * recall / (precision + recall)
    row = {
        "threshold": float(threshold),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "tp": int(tp),
        "fp": int(fp),
        "fn": int(fn),
        "n_flagged": int(total_flagged),
        "dets_on_clean_frames": int(dets_on_clean),
        "dets_on_defect_frames": int(dets_on_defect),
        "recall_by_class": {
            cls: {
                "matched": int(class_matched[cls]),
                "gt": int(class_gt[cls]),
                "recall": (
                    float(class_matched[cls] / class_gt[cls])
                    if class_gt[cls] else None
                ),
            }
            for cls in vocab.classes
        },
    }

    if component:
        row["accountable"] = {
            "component": component,
            "classes": sorted(owned),
            "gt": int(owned_gt),
            "matched": int(owned_matched),
            "recall": float(owned_matched / owned_gt) if owned_gt else None,
            # Strict: a flag on anything this component does not own is an FP —
            # the convention stratum A's headline used, kept for comparability.
            "precision_strict": (
                float(owned_matched / total_flagged) if total_flagged else None
            ),
            # Lenient: a flag on ANY real defect counts, whoever owns the class.
            # Reported beside the strict figure rather than instead of it: the
            # difference is the share of "false positives" that are real faults
            # found by the wrong head, which is a different problem to fix.
            "precision_any_real_defect": (
                float(any_defect_matched / total_flagged) if total_flagged else None
            ),
            "flags_on_unmarked_area": int(total_flagged - matched_any_label),
        }
    return row


def run(
    frames_dir: pathlib.Path,
    gt_dir: pathlib.Path,
    scorer: ModuleScorer,
    *,
    thresholds: Iterable[float] = (0.0, 0.3, 0.4, 0.5),
    detector_label: str = "unspecified",
    verify_sha256: bool = True,
    component: Optional[str] = None,
) -> dict:
    """Evaluate one detector against the pixel gold set and return a report.

    Parameters
    ----------
    frames_dir : path
        Directory of operator-supplied confidential ``_T.JPG`` frames. Each GT
        frame ``<id>`` is expected at ``frames_dir/<id>.JPG``. Never committed.
    gt_dir : path
        The committed gold-set directory (``<id>.gt.json`` + ``MANIFEST.json``).
    scorer : ModuleScorer
        ``(thermal_crop, vis_crop) -> optional defect score`` (see module
        docstring). This is the ONLY thing that differs between the seg-head, the
        DefectClassifier, and the anomaly detectors.
    thresholds : iterable of float
        Score thresholds to sweep. Appropriate range depends on the scorer
        (0-1 for the seg-head / classifier confidences; open-ended for an anomaly
        score) — the driver supplies them.
    detector_label : str
        Recorded in the report (e.g. ``"hotspot_unet-0.4.0"``).
    verify_sha256 : bool
        If set, each frame's sha256 must match the GT's recorded hash. Guards
        against scoring the detector on the wrong (or a tampered) frame.
    component : str, optional
        Which pipeline component this scorer IS (e.g. ``"hotspot_unet"``), matched
        against the gold set MANIFEST's ``accountable_detector`` map to produce
        the ``accountable`` block — the number to quote. Omit and only the
        charge-it-for-everything roll-up is reported.

    Returns
    -------
    dict
        ``per_threshold`` rows, per-frame module/flag/GT counts, and totals
        (modules, clean vs defect frames). The caller writes it to disk.
    """
    frames_dir = pathlib.Path(frames_dir)
    gt_dir = pathlib.Path(gt_dir)

    frames = _frame_ids(gt_dir)
    vocab = _load_vocabulary(gt_dir)
    per_frame: list[dict] = []
    total_modules = 0
    n_clean_frames = 0
    n_defect_frames = 0
    missing: list[str] = []

    for i, row in enumerate(frames, 1):
        frame_id = row["frame_id"]
        frame_path = frames_dir / f"{frame_id}.JPG"
        if not frame_path.exists():
            missing.append(frame_id)
            logger.warning("frame not found, skipping: %s", frame_path)
            continue

        gt_polys, gt_classes, gt_sha = _load_gt(gt_dir, frame_id)
        if verify_sha256 and gt_sha is not None:
            actual = _sha256(frame_path)
            if actual != gt_sha:
                raise ValueError(
                    f"sha256 mismatch for {frame_id}: the frame at {frame_path} "
                    f"does not match the GT's recorded hash. Refusing to score "
                    f"the detector against the wrong image."
                )

        n_modules, detections = _score_frame(frame_path, scorer)
        total_modules += n_modules
        if gt_polys:
            n_defect_frames += 1
        else:
            n_clean_frames += 1

        per_frame.append({
            "frame_id": frame_id,
            "n_modules": n_modules,
            "detections": detections,
            "gt_polys": gt_polys,
            "gt_classes": gt_classes,
            "n_gt": len(gt_polys),
        })
        logger.info(
            "[%2d/%2d] %s modules=%d scored=%d gt=%d",
            i, len(frames), frame_id, n_modules, len(detections), len(gt_polys),
        )

    per_threshold = [
        _score_at_threshold(per_frame, thr, vocab, component) for thr in thresholds
    ]

    flag_rate_at_min = (
        per_threshold[0]["n_flagged"] / total_modules
        if total_modules and per_threshold else None
    )

    return {
        "detector_label": detector_label,
        "gold_set": gt_dir.name,
        "coordinate_frame": "pixel",
        "matcher": "pixel_containment_prf(containment_frac=0.3)",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "component_scored": component,
        # Carried through from the gold set so a consumer of the report cannot
        # read a precision figure off a stratum that was SELECTED for containing
        # faults. Block 072's stratum B says "RECALL ONLY" and means it.
        "stratum_measures": _stratum_measures(gt_dir),
        "class_vocabulary": list(vocab.classes),
        "non_defect_classes": sorted(vocab.non_defect),
        "accountable_classes": list(vocab.classes_owned_by(component)),
        "n_frames_scored": len(per_frame),
        "n_frames_missing": len(missing),
        "frames_missing": missing,
        "n_clean_frames": n_clean_frames,
        "n_defect_frames": n_defect_frames,
        "total_modules_segmented": total_modules,
        "n_gt_defects": sum(fr["n_gt"] for fr in per_frame),
        "flag_rate_at_min_threshold": flag_rate_at_min,
        "per_threshold": per_threshold,
        "per_frame": [
            {
                "frame_id": fr["frame_id"],
                "n_modules": fr["n_modules"],
                "n_scored": len(fr["detections"]),
                "n_gt": fr["n_gt"],
            }
            for fr in per_frame
        ],
    }


__all__ = ["run", "ModuleScorer"]
