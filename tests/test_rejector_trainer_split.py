"""The rejector trainer must be able to reproduce its own split.

⛔ It could not. Until 2026-08-27 `train_artifact_rejector.py` fitted the shipped
model on EVERY label and persisted no threshold — while the shipped
`artifact_rejector-0.3.0-candidate` checkpoint carries `suppression_threshold`,
`holdout_n=392` and `n_train=673`. Those came from a process that is not in this
repo, and the checkpoint records only COUNTS, not ids, so the split could not be
verified from anything committed.

That matters more here than in most places: `tnv.suppression` withholds customer
findings at that threshold, and a threshold derived against a model trained on a
superset of the same labels silently means something else. The failure is
invisible by construction — a gate that is too aggressive looks exactly like a
clean site.
"""
from __future__ import annotations

import numpy as np
import pytest

from ml.training.solar.thermal.train_artifact_rejector import (
    MIN_HELDOUT_REAL_FOR_THRESHOLD,
    build_dataset,
    derive_suppression_threshold,
)


# --------------------------------------------------------------------------- #
# The threshold refuses to be a number it cannot support                       #
# --------------------------------------------------------------------------- #


def test_the_threshold_is_the_cost_quantile_of_HELD_OUT_REAL_scores():
    """1 = artifact, 0 = real. The cutoff is placed so that `cost` of the REAL
    defects land at or above it — artifacts must not move it."""
    real = np.linspace(0.0, 1.0, 100)
    scores = np.concatenate([real, np.full(500, 0.999)])       # 500 artifacts
    labels = np.concatenate([np.zeros(100), np.ones(500)])

    thr = derive_suppression_threshold(scores, labels, 0.10)
    assert thr == pytest.approx(0.90, abs=0.02), (
        "the 10% cost point is the 90th percentile of the REAL scores; a "
        "different value means the artifacts leaked into the quantile")


def test_it_REFUSES_rather_than_ship_an_underpowered_cutoff():
    """⛔ The one failure mode nobody would notice: an over-aggressive gate looks
    exactly like a clean site, because what it withholds is never shown."""
    n = MIN_HELDOUT_REAL_FOR_THRESHOLD - 1
    scores = np.concatenate([np.linspace(0, 1, n), np.ones(200)])
    labels = np.concatenate([np.zeros(n), np.ones(200)])

    with pytest.raises(ValueError, match="refusing to derive a threshold"):
        derive_suppression_threshold(scores, labels, 0.10)


def test_the_refusal_counts_REAL_defects_not_rows():
    """A holdout of 5,000 artifacts and 4 real defects is not a holdout. Without
    this the guard could be satisfied by volume that carries no information about
    the quantity being measured."""
    scores = np.concatenate([np.linspace(0, 1, 4), np.ones(5000)])
    labels = np.concatenate([np.zeros(4), np.ones(5000)])

    with pytest.raises(ValueError, match="4 held-out real defect"):
        derive_suppression_threshold(scores, labels, 0.10)


# --------------------------------------------------------------------------- #
# A label need not have a detection record                                     #
# --------------------------------------------------------------------------- #


def _site(tmp_path, adjudications, detections):
    import json

    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps(detections), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adjudications}), encoding="utf-8")
    return site


def test_a_label_with_NO_detection_record_is_used_when_supplemented(tmp_path):
    """⭐ THE POINT OF THE SUPPLEMENT. The ground-gate sample labels crops the old
    gate DELETED before they could become `SolarDetection`s — the exact population
    the rejector has never seen. Requiring a record would silently drop precisely
    the labels a retrain exists to learn from, reporting it only in a `skipped`
    counter nobody reads.
    """
    crops = tmp_path / "crops"
    crops.mkdir()
    np.save(crops / "ghost.npy", np.full((256, 256), 40.0, dtype=np.float32))

    site = _site(tmp_path, {"ghost": {"verdict": "rejected",
                                      "rejection_reason": "ground"}}, [])
    supplement = {"ghost": {"source_frame_name": "F.JPG", "baseline_temp_c": 38.0,
                            "delta_t_c": 9.0, "confidence": 0.8,
                            "defect_bbox_crop_px": None, "rgb_thumbnail": None}}

    X, Y, G, ids, mods, skipped = build_dataset(
        site, crops, {"F.JPG": 37.0}, supplement)

    assert ids == ["ghost"], f"the supplemented label was dropped: {dict(skipped)}"
    # A supplement record labels a crop the old gate DELETED, so it has no
    # detection and no module_id. `None` must match no holdout module rather
    # than matching an empty set by accident -- see `partition_by_holdout`.
    assert mods == [None]
    assert Y.tolist() == [1], "rejected/ground is an ARTIFACT label"
    assert G.tolist() == ["F.JPG"], (
        "must group by SOURCE FRAME — grouping by detection id would let the "
        "frame-grouped CV leak, which is the whole reason the split is grouped")


def test_without_the_supplement_that_same_label_is_dropped(tmp_path):
    """The other half: proves the test above passes because of the supplement and
    not because `build_dataset` ignores missing records anyway."""
    crops = tmp_path / "crops"
    crops.mkdir()
    np.save(crops / "ghost.npy", np.full((256, 256), 40.0, dtype=np.float32))

    site = _site(tmp_path, {"ghost": {"verdict": "rejected",
                                      "rejection_reason": "ground"}}, [])

    X, Y, G, ids, mods, skipped = build_dataset(site, crops, {"F.JPG": 37.0}, None)

    assert ids == []
    assert skipped["no_detection_record"] == 1


# --------------------------------------------------------------------------- #
# The split itself                                                             #
# --------------------------------------------------------------------------- #


def test_the_partition_is_disjoint_and_total():
    """The property the threshold's meaning rests on. If a held-out id also
    trained, the cutoff is measured on the model's own training data and reads
    optimistic — invisibly, because withheld findings are never shown."""
    from ml.training.solar.thermal.train_artifact_rejector import partition_by_holdout

    ids = [f"d{i}" for i in range(10)]
    hold = {"d2", "d5", "d9"}
    tr, ho = partition_by_holdout(ids, hold)

    assert set(tr).isdisjoint(ho), "an id is in BOTH arms"
    assert sorted(tr + ho) == list(range(10)), "the partition lost or duplicated rows"
    assert {ids[i] for i in ho} == hold
    assert {ids[i] for i in tr} == set(ids) - hold


def test_no_holdout_means_everything_trains_and_nothing_is_held():
    """The documented degenerate case: without `--holdout-ids` the checkpoint
    ships with NO threshold and `tnv.suppression` runs it inert."""
    from ml.training.solar.thermal.train_artifact_rejector import partition_by_holdout

    tr, ho = partition_by_holdout(["a", "b", "c"], set())
    assert tr == [0, 1, 2] and ho == []


def test_an_unknown_holdout_id_does_not_silently_shrink_the_holdout():
    """An id that is not in the dataset must simply not appear — it must never
    knock a real row out of training by position."""
    from ml.training.solar.thermal.train_artifact_rejector import partition_by_holdout

    tr, ho = partition_by_holdout(["a", "b"], {"zzz", "b"})
    assert ho == [1] and tr == [0]


def _synthetic_site(tmp_path, n=120, held=60):
    """A minimal but REAL corpus: enough labels to clear the trainer's n>=50 floor
    and the threshold's 30-held-out-real floor, with separable classes so the fit
    converges to something meaningful.
    """
    import json

    rng = np.random.default_rng(11)
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    crops = tmp_path / "crops"
    crops.mkdir()

    adj, dets, medians = {}, [], {}
    for i in range(n):
        did = f"d{i:03d}"
        artifact = i % 2 == 0
        frame = f"F{i:03d}.JPG"          # one frame each: grouping cannot collapse
        # Artifacts run hotter and flatter than real defects, so the model has
        # something to learn; the exact separation does not matter here.
        base = 60.0 if artifact else 40.0
        arr = (rng.normal(base, 1.0, (256, 256))).astype(np.float32)
        if not artifact:
            arr[100:130, 100:130] += 15.0
        np.save(crops / f"{did}.npy", arr)
        adj[did] = ({"verdict": "rejected", "rejection_reason": "ground"} if artifact
                    else {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"})
        dets.append({"detection_id": did, "source_frame_name": frame,
                     "baseline_temp_c": base - 1.0, "delta_t_c": 6.0 if artifact else 14.0,
                     "confidence": 0.8, "defect_bbox_crop_px": None, "rgb_thumbnail": None})
        medians[frame] = base - 2.0

    # ☠️ POISON ROWS, and they are the only thing that can detect training-set
    # membership from outside. Each looks exactly like a REAL defect (cool, with a
    # hot patch) but is labelled ARTIFACT, and all of them are held out. A model
    # that never saw them scores them like their neighbours — real, low P(artifact).
    # A model that trained on them memorises the contradiction and scores them high.
    # Metadata assertions cannot see this: `train_ids`, `holdout_ids` and `n_train`
    # are all built from the partition and stay correct even when the FIT ignores it.
    poison = []
    for j in range(20):
        did = f"p{j:03d}"
        frame = f"P{j:03d}.JPG"
        arr = (rng.normal(40.0, 1.0, (256, 256))).astype(np.float32)
        arr[100:130, 100:130] += 15.0                      # the REAL-defect signature
        np.save(crops / f"{did}.npy", arr)
        adj[did] = {"verdict": "rejected", "rejection_reason": "ground"}   # ...labelled ARTIFACT
        dets.append({"detection_id": did, "source_frame_name": frame,
                     "baseline_temp_c": 39.0, "delta_t_c": 14.0,
                     "confidence": 0.8, "defect_bbox_crop_px": None, "rgb_thumbnail": None})
        medians[frame] = 38.0
        poison.append(did)

    (site / "analysis" / "solar_detections.json").write_text(json.dumps(dets), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adj}), encoding="utf-8")
    (tmp_path / "medians.json").write_text(json.dumps(medians), encoding="utf-8")

    hold = [f"d{i:03d}" for i in range(n)][:held] + poison
    (tmp_path / "holdout.json").write_text(json.dumps(hold), encoding="utf-8")
    return site, crops, tmp_path / "medians.json", tmp_path / "holdout.json", hold, poison


def test_main_actually_EXCLUDES_the_holdout_from_the_fitted_model(tmp_path, monkeypatch, capsys):
    """⭐ The invariant the whole change exists for, asserted END TO END.

    Testing `partition_by_holdout` alone is not enough and this test exists
    because of that: with only the unit tests, mutating main's fit back to
    `make().fit(X, Y)` — training on the holdout — passed the entire file. The
    helper being right does not make the caller use it.
    """
    import joblib

    from ml.training.solar.thermal import train_artifact_rejector as T

    site, crops, medians, holdout, hold_ids, poison = _synthetic_site(tmp_path)
    monkeypatch.setattr(T, "REPO_ROOT", tmp_path)

    rc = T.main(["prog", str(site), str(crops), str(medians),
                 "--holdout-ids", str(holdout)])
    assert rc == 0, capsys.readouterr().out

    ck = joblib.load(tmp_path / "ml/training/solar/thermal/checkpoints"
                     / f"{T.MODEL_VERSION}.joblib")

    assert set(ck["holdout_ids"]) == set(hold_ids), "the holdout was not honoured"
    assert set(ck["train_ids"]).isdisjoint(ck["holdout_ids"]), (
        "a held-out label also trained — the threshold would then be measured on "
        "the model's own training data and read optimistic, invisibly")
    assert ck["n_train"] == len(ck["train_ids"]) < 140, (
        f"n_train={ck['n_train']} looks like the WHOLE corpus; the model was "
        f"fitted on everything and the split is decorative")
    assert "suppression_threshold" in ck and 0.0 <= ck["suppression_threshold"] <= 1.0
    assert ck["holdout_n"] == len(hold_ids)

    # ☠️ The membership test. Everything above passes even when main fits on the
    # WHOLE corpus — measured: that mutation survived all ten metadata assertions.
    import json as _json

    X, Y, G, ids, _mods, _sk = build_dataset(
        site, crops, _json.loads(medians.read_text(encoding="utf-8")))
    idx = [i for i, d in enumerate(ids) if d in set(poison)]
    assert len(idx) == len(poison), "poison rows missing from the rebuilt dataset"
    pmean = float(ck["model"].predict_proba(X[idx])[:, 1].mean())
    assert pmean < 0.5, (
        f"mean P(artifact) on the held-out poison rows is {pmean:.2f}: the model "
        f"has memorised labels it was supposed to never see, so it TRAINED on the "
        f"holdout and any threshold derived there is measured on its own training "
        f"data")


def test_main_persists_NO_threshold_when_nothing_is_held_out(tmp_path, monkeypatch, capsys):
    """Without a holdout there is no honest cutoff, so none is written and
    `tnv.suppression` runs the checkpoint inert. Silence must not read as zero."""
    import joblib

    from ml.training.solar.thermal import train_artifact_rejector as T

    site, crops, medians, _, _, _ = _synthetic_site(tmp_path)
    monkeypatch.setattr(T, "REPO_ROOT", tmp_path)

    assert T.main(["prog", str(site), str(crops), str(medians)]) == 0
    ck = joblib.load(tmp_path / "ml/training/solar/thermal/checkpoints"
                     / f"{T.MODEL_VERSION}.joblib")

    assert "suppression_threshold" not in ck
    assert ck["holdout_ids"] == []
    assert ck["n_train"] == 140, "with no holdout every label (120 + 20 poison) should train"


# ---------------------------------------------------------------------------
# A holdout too small for a threshold must not destroy the training run
# ---------------------------------------------------------------------------

def test_a_small_holdout_DEGRADES_to_a_ranker_rather_than_exiting():
    """🔴 THE TRAP THIS REMOVES HAD EXACTLY ONE WAY OUT, AND IT WAS THE WRONG
    ONE.

    `derive_suppression_threshold` refuses below
    `MIN_HELDOUT_REAL_FOR_THRESHOLD` real defects. The trainer turned that
    refusal into `raise SystemExit` — so passing a small but HONEST holdout
    hard-failed, while passing NO holdout succeeded. The only route to a
    checkpoint was to train on the holdout and destroy it.

    An untracked `artifact_rejector-0.4.0-candidate.joblib` dated 2026-09-04
    carries `holdout_ids` of length 0. Someone took that route — and the guard
    that exists to PROTECT the evaluation sample is what pushed them into it.

    A checkpoint with no threshold is already a well-defined state:
    `tnv.suppression` runs it INERT and says so. That is a ranker, which is
    most of the model's value — the review queue is ordered by this score, and
    |ΔT| ordering was measured ANTI-predictive at AUC 0.337.
    """
    import inspect

    import ml.training.solar.thermal.train_artifact_rejector as T

    src = inspect.getsource(T)
    # ⚠️ Scoped to the threshold block, and to CODE rather than prose. The
    # module legitimately ends in `raise SystemExit(main(sys.argv))` -- the CLI
    # entry point -- and the block itself now explains the removed exit in a
    # comment. A naive substring search over the whole file matches both and
    # fails for the wrong reason.
    threshold_block = src[src.index("if hold_idx:"):src.index("    out = REPO_ROOT")]
    code = "\n".join(l for l in threshold_block.splitlines()
                     if not l.lstrip().startswith("#"))
    assert "raise SystemExit" not in code, (
        "a holdout too small for a threshold still kills the training run, "
        "and the only way past it is to destroy the holdout")
    assert "suppression_threshold_refused_reason" in threshold_block, (
        "the payload must record WHY no threshold was derived, or 'not enough "
        "real defects yet' and 'never attempted' look identical")


def test_the_refusal_still_persists_the_HOLDOUT_AUC():
    """The model and its held-out AUC are both still valid when the threshold
    is not. Throwing them away was the expensive part of the old behaviour —
    the AUC is the number that says whether the retrain was worth shipping."""
    import inspect

    import ml.training.solar.thermal.train_artifact_rejector as T

    src = inspect.getsource(T)
    block = src[src.index("except ValueError as exc:"):]
    block = block[:block.index("if thr is not None:")]
    for key in ("holdout_auc", "holdout_n", "holdout_base_rate"):
        assert key in block, (
            "%s is lost when the threshold cannot be derived" % key)


def test_a_derived_threshold_is_STILL_persisted_when_it_can_be():
    """The control. A change that simply stopped deriving thresholds would
    satisfy both tests above and silently disable suppression forever."""
    import inspect

    import ml.training.solar.thermal.train_artifact_rejector as T

    src = inspect.getsource(T)
    assert '"suppression_threshold": thr,' in src
    assert "holdout_artifacts_caught" in src
    assert "holdout_real_lost_fraction" in src
