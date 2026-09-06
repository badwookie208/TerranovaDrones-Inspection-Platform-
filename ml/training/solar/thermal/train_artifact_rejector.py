from __future__ import annotations

"""Train the artifact rejector from operator adjudications.

    python ml/training/solar/thermal/train_artifact_rejector.py         <site_dir> <celsius_crop_dir> <frame_panel_median_json>         [--holdout-ids <json>] [--supplement <json>]

🔑 Features come from ``ArtifactRejector.extract_features`` — the SAME function
inference calls. There is no second implementation to drift, which is the failure
this arc has already paid for twice (the p2–p98 stretch invalidating a
measurement, then invalidating a trained model).

🔴 ``<celsius_crop_dir>`` holds real-°C module crops as ``<detection_id>.npy``,
regenerated from the source frames. The saved ``*_thermal.png`` thumbnails are
NOT a substitute: their per-crop p2–p98 stretch makes p99/p100 constant (sd 0.0
across 400 crops) and turns every percentile into a within-crop position rather
than a temperature.

⚠️ Those arrays derive from confidential customer imagery (ADR-0032) and must
stay outside the repo.

🔴 ``<frame_panel_median_json>`` maps ``source_frame_name -> median(temp[mask>0])``
— the frame panel median ``detect`` itself feeds the rejector. It is REQUIRED,
and a frame missing from it yields NaN rather than a substitute, because the
obvious substitute is the one this argument exists to prevent: the first version
of this script used the median of per-module BASELINES instead, which differs by
mean -0.29 K with sd 0.94 K against a feature whose entire signal is the 1.4 K
gap between real and ground. Small bias, scatter two-thirds of the signal, and
invisible — train and serve would simply have meant different things by the same
feature.

Validation is GROUPED BY SOURCE FRAME. Detections in one frame share lighting,
row geometry and segmenter behaviour, so a detection-level split leaks. A
label-permutation run is reported beside the real one: if the permuted AUC is not
~0.5, the split is not doing its job and the headline number means nothing.
"""

import collections
import json
import logging
import sys
from pathlib import Path
from typing import Optional

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT))

logger = logging.getLogger(__name__)

#: Written into the checkpoint and into the model card.
MODEL_VERSION = "artifact_rejector-0.4.0-candidate"


def _label(rec: dict):
    """1 = artifact, 0 = real defect, None = unusable.

    ``reflection_artifact`` is a CONFIRMED verdict whose config entry reads
    "(FALSE POSITIVE)" with ``severity = "Reject"`` — so it is an artifact for
    training, whatever the verdict field says.
    """
    # ⭐ ONE DEFINITION, in `tnv.holdout`. It also decides whether two
    # verdicts on a module contradict each other, and a second copy here
    # would let a module read as attributable to the trainer and ambiguous
    # to the holdout -- or the reverse, which is the direction that trains
    # on a row the holdout believes it is withholding.
    from tnv.holdout import training_label

    return training_label(rec)


#: Below this many held-out REAL defects the cost quantile is a cutoff on noise.
#: 30 is the point at which the 10% quantile stops being decided by 1-2 events.
MIN_HELDOUT_REAL_FOR_THRESHOLD = 30


def derive_suppression_threshold(scores, labels, cost: float) -> float:
    """The score at which ``cost`` of held-out REAL defects fall at or above it.

    ⛔ Raises rather than returning a number it cannot support. A gate that is too
    aggressive looks exactly like a clean site - the findings it withholds are by
    definition never shown to anyone - so an under-powered threshold is the one
    failure here that nobody would notice.

    ``labels``: 1 = artifact, 0 = real defect, matching the trainer's convention.
    """
    import numpy as _np

    scores = _np.asarray(scores, dtype=float)
    labels = _np.asarray(labels)
    real = scores[labels == 0]
    if real.size < MIN_HELDOUT_REAL_FOR_THRESHOLD:
        raise ValueError(
            f"refusing to derive a threshold from {real.size} held-out real "
            f"defect(s): the {cost:.0%} quantile of that few is noise. Hold out "
            f"more, or ship with no threshold - `tnv.suppression` then runs the "
            f"gate INERT and says so, which is correct when nobody has measured "
            f"a cutoff for this model.")
    return float(_np.quantile(real, 1.0 - cost))


def partition_by_holdout(ids, holdout_ids, mods=None, holdout_mods=None):
    """Indices of (train, holdout), given the ids/modules to withhold.

    Returns INDICES rather than ids so the caller masks X/Y with them and cannot
    accidentally reorder. The two are disjoint and cover every row - the property
    the threshold's meaning rests on, asserted in
    `tests/test_rejector_trainer_split.py`.

    🔴 TWO KEYS, OR-ed, AND THE DIRECTION OF THE OR IS THE POINT.
    `ids` are ADJUDICATION KEYS - the `detection_id` frozen at the moment a
    human judged. `mods` are the `module_id` of the detection each row RESOLVED
    to. They are different namespaces and after any re-detect they disagree:
    measured 2026-09-04 on a freshly drawn holdout, the detection_id join
    matched **0 of 600** members while 114 of them carried a verdict reachable
    by module_id. Those 114 would have been TRAINED ON, and the run would have
    printed a normal-looking held-out AUC over a set the model had seen.

    ⚠️ A membership test has two failure directions and they are not
    symmetric. Failing to recognise a member means it is trained on - silent,
    and it corrupts the one number the holdout exists to produce. Wrongly
    withholding a non-member only shrinks the training set, which shows up as a
    smaller `n` in the run's own output. So this widens: a row is held out if
    EITHER key matches, never only if both do.
    """
    hold = set(holdout_ids or ())
    hold_m = set(holdout_mods or ())
    mods = list(mods or [])

    def _held(i, d):
        if d in hold:
            return True
        # `None` is not a key. A row whose detection carries no module_id can
        # only be matched by its adjudication key, and an empty `hold_m` must
        # never match it by accident.
        m = mods[i] if i < len(mods) else None
        return m is not None and m in hold_m

    train_idx = [i for i, d in enumerate(ids) if not _held(i, d)]
    hold_idx = [i for i, d in enumerate(ids) if _held(i, d)]
    return train_idx, hold_idx


def _visible_mapping_code_version() -> str:
    from ml.inference.solar.thermal.crop_thumbnails import (
        visible_mapping_code_version,
    )
    return visible_mapping_code_version()


def build_dataset(site_dir: Path, crop_dir: Path, frame_panel_median: dict,
                  supplement: Optional[dict] = None):
    import cv2

    from ml.inference.solar.thermal.crop_thumbnails import (
        PRE_STAMP_VISIBLE_MAPPING,
    )

    #: Every distinct visible mapping the training rows were cut under. A
    #: corpus that mixes two is not trainable: see the hard gate below.
    visible_mappings: set = set()

    from ml.inference.solar.thermal.models.artifact_rejector import extract_features

    _raw = json.loads((site_dir / "analysis/solar_detections.json")
                      .read_text(encoding="utf-8"))
    dets = {d["detection_id"]: d for d in _raw}
    # 🔴 SECOND INDEX, BY `module_id`. `detection_id` is a uuid4 minted
    # fresh by every detect run -- 0 of 102 survive a re-run against 101 of 101
    # for `module_id`, which is why the review queue and `tnv.verdicts` join on
    # the latter. This loader joined on `detection_id` alone, so the FIRST
    # re-detect after any adjudication silently zeroed the corpus: measured
    # 2026-09-04, `no_detection_record: 1255` of 1277 and `n=0`.
    #
    # ⚠️ AMBIGUOUS KEYS ARE DROPPED, NOT GUESSED. A module carrying more
    # than one detection cannot be attributed to the label the operator wrote,
    # and picking one would put a human verdict on glass they did not judge.
    by_module: dict = {}
    for d in _raw:
        m = d.get("module_id")
        if m:
            by_module.setdefault(m, []).append(d)
    dets_by_module = {m: v[0] for m, v in by_module.items() if len(v) == 1}
    adj = json.loads((site_dir / "review_queue/adjudications.json").read_text(encoding="utf-8"))["adjudications"]

    # 🔴 NOT derived from the detections here. See the module docstring: the
    # median of per-module baselines is a DIFFERENT quantity from the frame panel
    # median production uses, and substituting it reintroduces the skew silently.
    frame_median = frame_panel_median

    # 🔴 `mods` rides beside `ids` because they are DIFFERENT NAMESPACES.
    # `ids` is the adjudication key; `mods` is the module_id of the detection
    # the row resolved to. The holdout is defined in the second, because the
    # first does not survive a re-detect. Returning only `ids` is what let a
    # holdout leak into training.
    X, Y, G, ids, mods, skipped = [], [], [], [], [], collections.Counter()
    for did, rec in adj.items():
        y = _label(rec)
        if y is None:
            skipped["unusable_verdict"] += 1; continue
        # 🔴 A label need not have a detection RECORD. The ground-gate sample
        # (#732 follow-up) labels crops the old gate DELETED before they could
        # become `SolarDetection`s — which is the entire population the rejector
        # has never seen. Requiring a record here would silently drop exactly the
        # labels the retrain exists to learn from, and `skipped` would report it
        # in a counter nobody reads.
        d = dets.get(did) or (supplement or {}).get(did)
        if d is None:
            # Carry the verdict across a re-detect by POSITION, the same way
            # `tnv.verdicts` does. `crop_grid_version` is checked so a label
            # recorded against a moved grid is refused rather than mis-joined.
            m = rec.get("module_id")
            cand = dets_by_module.get(m) if m else None
            if cand is not None:
                rg, cg = rec.get("crop_grid_version"), cand.get("crop_grid_version")
                if rg and cg and rg != cg:
                    skipped["stale_crop_grid"] += 1; continue
                # 🔴 And the OTHER grid, the one `crop_grid_version` is
                # silent about. `stale_crop_grid` compares a thermal-only
                # string, so it passes across #808/#812/#815 while the RGB crop
                # moved ~85 visible px. A row whose detection was cut under a
                # different visible mapping than the rest of the corpus gives
                # the 13 RGB columns two meanings in one training set, and
                # nothing downstream could detect it.
                vm = cand.get("visible_mapping_version")
                visible_mappings.add(vm or PRE_STAMP_VISIBLE_MAPPING)
                d = cand
            elif m and m in by_module:
                skipped["ambiguous_module_id"] += 1; continue
        if d is None:
            skipped["no_detection_record"] += 1; continue
        # 🔑 The crop is keyed by the DETECTION we resolved to, not by the
        # adjudication key -- after a re-detect those are different strings and
        # only the former names a crop that exists.
        # ⚠️ FALLS BACK TO THE ADJUDICATION KEY. A SUPPLEMENT record has
        # no `detection_id` by design -- it labels a crop the old gate DELETED
        # before it could become a `SolarDetection`, which is the entire
        # population this retrain exists to learn from. Requiring the field here
        # KeyErrors on exactly those labels.
        cf = crop_dir / f"{d.get('detection_id', did)}.npy"
        if not cf.is_file():
            skipped["no_celsius_crop"] += 1; continue
        vis = None
        if d.get("rgb_thumbnail"):
            vis = cv2.imread(str(site_dir / "analysis" / d["rgb_thumbnail"]))
        fn = d.get("source_frame_name")
        b = d.get("baseline_temp_c")
        rel = (b - frame_median[fn]) if (b is not None and fn in frame_median) else None
        if rel is None:
            skipped["no_frame_panel_median"] += 1
        X.append(extract_features(
            np.load(cf), vis, d.get("defect_bbox_crop_px"),
            baseline_minus_frame_median_c=rel,
            delta_t_c=d.get("delta_t_c"),
            confidence=d.get("confidence"),
        ))
        Y.append(y); G.append(fn or did); ids.append(did)
        # From the RESOLVED detection, not from the verdict: the verdict's
        # module_id is what the operator saw, the detection's is where this
        # row's features actually came from, and the holdout was drawn over the
        # latter. A supplement record has neither, and `None` correctly matches
        # no holdout module.
        mods.append(d.get("module_id"))
    # ⛔ HARD GATE, not a warning. A corpus cut under two different
    # thermal->visible mappings gives `r_dirt_*`, `r_tex`, `r_V_med` and the
    # other RGB columns two meanings at once, and the resulting checkpoint
    # would carry a `suppression_threshold` derived from a distribution that
    # exists nowhere. Nothing downstream can see it -- `crop_grid_version` is
    # thermal-only and identical across the change -- so this is the only place
    # it can be caught. Refuse, and name both mappings so the fix is obvious.
    if len(visible_mappings) > 1:
        raise SystemExit(
            "training rows were cut under %d DIFFERENT visible mappings: %s. "
            "The 13 RGB features would mean two things in one training set. "
            "Re-run detect so the whole corpus shares one mapping, or restrict "
            "the corpus to a single one."
            % (len(visible_mappings), sorted(visible_mappings)))
    return (np.array(X), np.array(Y), np.array(G), ids, mods, skipped)


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(argv) < 4:
        print(__doc__)
        return 2
    site_dir, crop_dir, medians_path = Path(argv[1]), Path(argv[2]), Path(argv[3])
    opts = {}
    rest = list(argv[4:])
    while rest:
        flag = rest.pop(0)
        if flag in ("--holdout-ids", "--supplement") and rest:
            opts[flag] = Path(rest.pop(0))
        else:
            print(f"unknown argument {flag!r}"); return 2
    supplement = (json.loads(opts["--supplement"].read_text(encoding="utf-8"))
                  if "--supplement" in opts else None)
    if supplement is not None:
        supplement = supplement.get("records", supplement)
        print(f"supplement: {len(supplement)} label(s) carrying no detection record")
        _n_supplement_asked = len(supplement)
    else:
        _n_supplement_asked = 0
    holdout_ids, holdout_mods = set(), set()
    if "--holdout-ids" in opts:
        # 🔴 THE FULLY-ADJUDICATED PREFIX, NOT EVERY LABELLED MEMBER.
        # Taking every drawn member that happens to carry a verdict makes
        # holdout membership depend on WHETHER A LABEL ALREADY EXISTED -- and
        # this corpus was built from the top-500 by |dT| and the top-400 by the
        # model's own score, so that is a selected set. Measured 2026-09-04 on
        # the first run of this very redraw: 112 scattered labelled members,
        # real rate 50.9% against a population measured at 29.6%, scored as a
        # clean `held-out n=114 AUC 0.855` with a threshold derived from it.
        # See `tnv/holdout.py`.
        import tnv.holdout as _H
        _doc = _H.load(opts["--holdout-ids"])
        _adj_all = json.loads(
            (site_dir / "review_queue/adjudications.json").read_text(
                encoding="utf-8"))["adjudications"]
        _pre = _H.adjudicated_prefix(_doc, *_H.verdict_index(_adj_all),
                                     ambiguous_mods=_H.ambiguous_modules(_adj_all))
        if _pre["legacy"]:
            holdout_ids = set(_doc.get("ids") or ())
            print(f"holdout: {len(holdout_ids)} id(s) (legacy bare list; no "
                  "draw order, so no prefix to take) EXCLUDED from training")
        else:
            holdout_ids = set(_pre["ids"])
            holdout_mods = set(_pre["module_ids"])
            print(f"holdout: fully-adjudicated prefix {_pre['prefix_len']} of "
                  f"{len(_doc.get('members') or ())} drawn -> "
                  f"{len(holdout_ids)} usable member(s) EXCLUDED from training")
            if _pre["n_outside_prefix"]:
                # ⚠️ Loud, and it does NOT stop the run: those members are
                # legitimately training data. What must never happen silently
                # is them being counted as holdout.
                print(f"  note: {_pre['n_outside_prefix']} adjudicated "
                      "member(s) lie BEYOND the prefix. They are training "
                      "data, not holdout -- including them would let 'already "
                      "labelled' decide membership.")
            # ⛔ THE TWO STATES THAT MUST STOP THE RUN. Both mean "this
            # member cannot be held out", and both are indistinguishable from
            # ordinary partial progress in the prefix length alone.
            if _pre["n_ambiguous_in_prefix"]:
                print(f"\nREFUSING TO TRAIN. {_pre['n_ambiguous_in_prefix']} "
                      "holdout member(s) inside the prefix carry MORE THAN ONE "
                      "verdict on the same module, so they cannot be attributed "
                      "to a label: " + ", ".join(
                          m for m in _pre["blocked_modules"] if m)
                      + ". Resolve the duplicate adjudications; re-adjudicating "
                        "does NOT clear it (tnv/review_queue.py never "
                        "overwrites, so a third record is minted instead).")
                return 1
            if _pre["n_unkeyable_in_prefix"]:
                print(f"\nREFUSING TO TRAIN. {_pre['n_unkeyable_in_prefix']} "
                      "holdout member(s) inside the prefix carry NO module_id. "
                      "The holdout is withheld by module_id, so those members "
                      "would be trained on while this run reported them "
                      "excluded. A member the holdout cannot key is not a "
                      "member.")
                return 1
            if not holdout_ids:
                print("  the holdout is EMPTY: nothing has been adjudicated "
                      "from the top of the draw yet. Training will proceed "
                      "with no held-out evaluation and no threshold.")
    # 🔴 THE HARD GATE, AND IT IS HARD HERE AND NOWHERE ELSE.
    # `tnv detect` and `tnv analyze` warn on a refuted claim, because a flight
    # has already been flown and a deliverable is still owed. This process owes
    # nothing: a corpus that does not join is not a smaller training set, it is
    # a DIFFERENT one, and the failure is invisible in the output.
    #
    # Measured 2026-09-04, both of them, on the same afternoon:
    #
    #   crop_cache_joins    the cache joined 0 of 9,131 live detections after a
    #                       re-detect while still matching 1,275 of the corpus
    #                       it was built from. `detection_id` is uuid4 and
    #                       survives 0 of 102 re-runs. The trainer reported
    #                       `n=0` -- a clean exit meaning "nothing to learn
    #                       from" -- and that was how it was found.
    #   holdout_is_random   the uniform-random 400 retained 90.0% of confirmed
    #                       against 72.4% of rejected. A surviving sample is
    #                       not a random one, so every threshold measured on it
    #                       was measured on the wrong population.
    #
    # Both were reachable from disk before a single feature was computed. This
    # is the only caller with the crop dir AND the holdout, so it is the only
    # one that can ask.
    from tnv.claims import check_all as _check_claims
    _gated = ("crop_cache_joins", "holdout_is_random")
    _claims = [c for c in _check_claims(
        site_dir, crop_dir=crop_dir,
        holdout=opts.get("--holdout-ids")) if c.name in _gated]
    _seen = {c.name for c in _claims}
    if _seen != set(_gated):
        # A claim that vanished from the registry cannot fail, and a shorter
        # report is not a better one.
        print(f"claims missing from the check: {sorted(set(_gated) - _seen)}")
        return 1
    for _c in _claims:
        print(f"claim {_c.status.upper():8s} {_c.name}: {_c.detail}")
    _refuted = [c for c in _claims if c.status == "refuted"]
    if _refuted:
        print("\nREFUSING TO TRAIN. A refuted claim above means the corpus "
              "this run would learn from is not the corpus it appears to be, "
              "and the resulting model would carry that silently.")
        return 1
    # ⚠️ `unknown` does NOT stop the run here, and that is a deliberate
    # narrowing rather than an oversight: `holdout_is_random` is unknown when
    # no `--holdout-ids` was given, which is a legitimate way to train, and
    # refusing it would make the gate unusable and therefore removed. It is
    # PRINTED, so a run without a holdout says so in its own log.
    frame_panel_median = {
        k: float(v) for k, v in
        json.loads(medians_path.read_text(encoding="utf-8")).items() if v is not None
    }
    print(f"frame panel medians: {len(frame_panel_median)} frames")

    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import StratifiedGroupKFold

    from ml.inference.solar.thermal.models.artifact_rejector import FEATURE_NAMES

    X, Y, G, ids, mods, skipped = build_dataset(
        site_dir, crop_dir, frame_panel_median, supplement)
    if len(Y) < 50 or len(set(Y)) < 2:
        print(f"not enough usable labels: n={len(Y)}  skipped={dict(skipped)}")
        return 1
    # ⛔ A SUPPLEMENT THAT REACHED NOTHING. Measured 2026-09-04: the run
    # printed "supplement: 150 label(s)" and then "supplemented 0" twenty lines
    # later, because all 150 ids had been quarantined out of
    # `adjudications.json` and `build_dataset`'s loop never reaches an id that
    # is not an adjudication key. Two contradictory numbers, nothing comparing
    # them -- and this is the population the retrain exists to learn from.
    _n_supplement_used = sum(1 for i in ids if supplement and i in supplement)
    if _n_supplement_asked and not _n_supplement_used:
        raise SystemExit(
            f"--supplement named {_n_supplement_asked} label(s) and NONE of "
            "them entered the dataset. `build_dataset` only reaches ids that "
            "are adjudication keys, so a supplement whose ids were quarantined "
            "out of adjudications.json is silently inert -- which is the "
            "opposite of what the printed count says.")
    print(f"n={len(Y)}  artifacts={int(Y.sum())}  real={int((Y == 0).sum())}  "
          f"frames={len(set(G))}  features={X.shape[1]}  skipped={dict(skipped)}")

    def make():
        return HistGradientBoostingClassifier(
            max_depth=3, max_iter=300, learning_rate=0.06, l2_regularization=1.0,
            class_weight="balanced", random_state=0)

    def cv(seed, labels):
        oof = np.zeros(len(labels))
        for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=seed).split(X, labels, G):
            m = make(); m.fit(X[tr], labels[tr]); oof[te] = m.predict_proba(X[te])[:, 1]
        return roc_auc_score(labels, oof), oof

    aucs = [cv(s, Y)[0] for s in range(8)]
    rng = np.random.default_rng(0)
    perm = [cv(s, rng.permutation(Y))[0] for s in range(4)]
    print(f"\nframe-grouped CV AUC: mean {np.mean(aucs):.3f}  sd {np.std(aucs):.3f}")
    print(f"label-permuted control: {np.mean(perm):.3f}   <- must be ~0.500")

    _, oof = cv(0, Y)
    real, art = oof[Y == 0], oof[Y == 1]
    print(f"\n{'real lost':>10} {'artifacts caught':>18} {'precision':>16}")
    base = (Y == 0).mean()
    for pct in (0.02, 0.05, 0.10):
        thr = float(np.quantile(real, 1 - pct))
        kr, ka = int((real < thr).sum()), int((art < thr).sum())
        print(f"{pct*100:9.0f}% {np.mean(art >= thr)*100:17.1f}% "
              f"{base*100:7.1f}% -> {kr/max(1, kr+ka)*100:.1f}%")

    # 🔴 THE SPLIT IS PART OF THE ARTIFACT. A suppression threshold is a cutoff on
    # ONE estimator's score distribution; derived against a model trained on a
    # superset of the same labels it silently means something else, and the error
    # is invisible because a withheld finding is never shown to anyone. Until
    # 2026-08-27 this script fitted the shipped model on EVERY label and persisted
    # no threshold at all — so the 0.3.0 checkpoint's `suppression_threshold` /
    # `holdout_n` came from a process that is not in this repo, and it recorded
    # only COUNTS, so nothing committed could verify the split.
    train_idx, hold_idx = partition_by_holdout(
        ids, holdout_ids, mods, holdout_mods)
    # ⛔ THE LAST LINE OF DEFENCE, and it is deliberately blunt. Every
    # catastrophic path found on 2026-09-04 had the same end state -- a holdout
    # was supplied, something upstream emptied the set it resolved to, and the
    # run trained on everything while printing that it had excluded members.
    # Rather than enumerate the causes, this asserts the OUTCOME: if a holdout
    # was named and nothing was withheld, stop. The training set is not the
    # thing at risk here; the one number the holdout exists to produce is.
    if (holdout_ids or holdout_mods) and not hold_idx:
        raise SystemExit(
            f"a holdout was supplied ({len(holdout_ids)} id(s), "
            f"{len(holdout_mods)} module_id(s)) but NOTHING was withheld from "
            "training. The holdout does not resolve against this corpus -- "
            "check the crop grid, the module_ids, and whether this is the site "
            "the holdout was drawn from.")
    mask_hold = np.zeros(len(ids), dtype=bool)
    mask_hold[hold_idx] = True
    model = make().fit(X[~mask_hold], Y[~mask_hold])

    payload = {"model": model, "feature_names": list(FEATURE_NAMES),
               "model_version": MODEL_VERSION,
               # ⭐ The mapping the 13 RGB features were READ OFF. Without it a
               # checkpoint cannot say which crops it saw, and
               # `from_pretrained` has nothing to compare -- which is how the
               # 0.3.0 checkpoint came to be served post-#812 crops with every
               # existing guard reporting "same grid".
               "visible_mapping_code_version": _visible_mapping_code_version(),
               "n_train": int((~mask_hold).sum()),
               "cv_auc_mean": float(np.mean(aucs)), "cv_auc_sd": float(np.std(aucs)),
               "permuted_auc": float(np.mean(perm)),
               # ⭐ Persisted so the split can be REPRODUCED, which the 0.3.0
               # checkpoint could not be.
               "train_ids": [ids[i] for i in train_idx],
               "holdout_ids": [ids[i] for i in hold_idx],
               # ⚠️ AND THE SURVIVABLE KEY. `train_ids`/`holdout_ids` are
               # ADJUDICATION KEYS, which resolve to 0 of 1000 live detections
               # after a re-detect -- so "persisted so the split can be
               # REPRODUCED" was already void for the checkpoint that claimed
               # it. module_ids survive 101 of 101.
               "train_module_ids": [mods[i] for i in train_idx if mods[i]],
               "holdout_module_ids": [mods[i] for i in hold_idx if mods[i]],
               "n_supplement": int(sum(1 for i in ids if supplement and i in supplement))}

    if hold_idx:
        from tnv.suppression import SUPPRESSION_REAL_DEFECT_COST as COST
        hs = model.predict_proba(X[mask_hold])[:, 1]
        hy = Y[mask_hold]
        # ⛔ A HOLDOUT TOO SMALL FOR A THRESHOLD IS NOT A FAILED TRAINING RUN.
        # This used to `raise SystemExit`, which threw away three things that
        # were all still valid -- the fitted model, the held-out AUC, and the
        # holdout itself -- because ONE derived number could not be computed.
        #
        # 🔴 AND IT CREATED A TRAP WITH EXACTLY ONE WAY OUT, THE WRONG ONE.
        # `derive_suppression_threshold` refuses below
        # `MIN_HELDOUT_REAL_FOR_THRESHOLD` real defects, so passing a small but
        # honest holdout hard-failed, while passing NO holdout succeeded. The
        # only route to a checkpoint was therefore to train on the holdout and
        # destroy it. An untracked `artifact_rejector-0.4.0-candidate.joblib`
        # dated 2026-09-04 carries `holdout_ids` of length 0 -- someone took
        # that route, and the guard that exists to protect the evaluation
        # sample is what pushed them into it.
        #
        # A checkpoint with no threshold is a WELL-DEFINED, ALREADY-HANDLED
        # state: `tnv.suppression.suppression_threshold` returns None and the
        # gate runs INERT, loudly. That is a ranker -- which is most of the
        # model's value, since the review queue is ordered by this score and
        # |dT| ordering was measured ANTI-predictive (AUC 0.337).
        #
        # So: withhold the rows, report the AUC, persist no threshold, and say
        # why. The holdout stays clean and can earn a threshold later.
        thr = None
        try:
            thr = derive_suppression_threshold(hs, hy, COST)
        except ValueError as exc:
            payload.update({
                "holdout_n": int(mask_hold.sum()),
                "holdout_auc": float(roc_auc_score(hy, hs)),
                "holdout_base_rate": float((hy == 1).mean()),
                # ⚠️ Recorded so the next run can tell "not enough real
                # defects yet" from "never attempted". Absent, the two look
                # identical in the payload.
                "suppression_threshold_refused_reason": str(exc),
            })
            print("\n[!] the holdout could not support a threshold: %s" % exc)
            print("    -> the model and its held-out AUC are KEPT; NO "
                  "suppression_threshold is persisted, so tnv.suppression "
                  "will run this checkpoint INERT (a ranker, not a gate).")
            print("    -> the holdout is UNTOUCHED and can earn a threshold "
                  "once more of its prefix is adjudicated.")
        if thr is not None:
            payload.update({
                "suppression_threshold": thr,
                "suppression_real_defect_cost": float(COST),
                "holdout_n": int(mask_hold.sum()),
                "holdout_auc": float(roc_auc_score(hy, hs)),
                "holdout_base_rate": float((hy == 1).mean()),
                "holdout_artifacts_caught": float((hs[hy == 1] >= thr).mean()),
                "holdout_real_lost_fraction": float((hs[hy == 0] >= thr).mean()),
            })
            print(f"\nheld-out n={int(mask_hold.sum())}  AUC {payload['holdout_auc']:.3f}  "
                  f"artifact base rate {payload['holdout_base_rate']:.1%}")
            print(f"threshold {thr:.6f} at the owner's {COST:.0%} cost -> "
                  f"{payload['holdout_artifacts_caught']:.1%} of artifacts caught, "
                  f"{payload['holdout_real_lost_fraction']:.1%} of real defects lost")
    else:
        # ⛔ No holdout -> no threshold, and say so. `tnv.suppression` runs a
        # checkpoint without one INERT, which is the correct behaviour when
        # nobody has measured a cutoff for that model.
        # ⚠️ WHY there is no holdout, not just that there is none. A file
        # WAS supplied whose adjudicated prefix is empty, and saying "no
        # --holdout-ids given" about it reports a real input as a missing one --
        # the #612 shape, in one print statement.
        if "--holdout-ids" in opts:
            print("\n[!] the holdout's adjudicated prefix is EMPTY -> NO "
                  "suppression_threshold persisted; tnv.suppression will run "
                  "this checkpoint INERT. Adjudicate from the TOP of "
                  f"{opts['--holdout-ids']} to earn one.")
        else:
            print("\n[!] no --holdout-ids given -> NO suppression_threshold "
                  "persisted; tnv.suppression will run this checkpoint INERT.")

    out = REPO_ROOT / "ml/training/solar/thermal/checkpoints" / f"{MODEL_VERSION}.joblib"
    out.parent.mkdir(parents=True, exist_ok=True)
    import joblib
    joblib.dump(payload, out)
    print(f"\nwrote {out}  (trained on {payload['n_train']}, "
          f"held out {len(hold_idx)}, supplemented {payload['n_supplement']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
