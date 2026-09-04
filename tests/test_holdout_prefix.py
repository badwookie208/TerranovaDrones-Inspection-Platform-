"""A holdout is the fully-adjudicated PREFIX of the draw, not every label in it.

🔴 THE MISTAKE, made 2026-09-04 within an hour of redrawing the holdout
to fix a different version of the same thing.

A uniform random draw of 600 went to disk. 112 members already carried a
verdict, scattered through the draw order (positions 13, 14, 21 … 595). The
trainer withheld those 112, scored them, printed `held-out n=114  AUC 0.855`
and derived a suppression threshold from them.

That subset is `draw ∩ already-labelled`, and *already-labelled* is a SELECTED
property — this corpus was built from the top-500 by |ΔT|, then the top-400 by
the model's own score, plus a targeted ground sample. Intersecting a uniform
draw with a selected set gives a uniform sample OF THE SELECTED SET.

The tell was measurable and is the one the 2026-08-19 memo already named:

    the free part's real rate      50.9%   (57 of 112)
    the population's real rate     29.6%   (measured, n=392, CI 25.1–34.1)

⚠️ `holdout_is_random` said **holds** throughout, because it measures
RETENTION — did the members survive the re-detect — and they all had, having
just been drawn from the current corpus. A guard can be exactly right about its
own question and silent about the one that matters.

⭐ These tests are written the way `test_rejector_trainer_split.py` is,
for the same reason: the metadata all stays self-consistent when the split is
wrong, so at least one test has to assert on WHICH ROWS the model actually saw.
"""
from __future__ import annotations

import json

import pytest

from tnv.holdout import adjudicated_prefix, load, verdict_index


def _doc(n=10, order=None):
    """A drawn holdout of n members, in draw order."""
    return {"members": [{"detection_id": f"d{i}", "module_id": f"m{i}"}
                        for i in (order or range(n))],
            "ids": [f"d{i}" for i in (order or range(n))]}


def _adj(**by_module):
    """Adjudications keyed by an OLD detection_id, carrying module_id — the
    real shape: the key is whatever the id was when a human judged."""
    return {f"old-{m}": {"module_id": m, **v} for m, v in by_module.items()}


def _prefix(doc, adj):
    return adjudicated_prefix(doc, *verdict_index(adj))


def test_a_scattered_label_set_is_NOT_the_holdout(tmp_path):
    """🔴🔴 THE BUG. Members 3 and 7 carry verdicts; members 0-2 do not.

    Taking "every labelled member" gives a holdout of 2 whose membership was
    decided by which items happened to be labelled already — the selected
    corpus. The prefix is 0, and 0 is the correct answer.
    """
    adj = _adj(m3={"verdict": "confirmed"}, m7={"verdict": "rejected"})
    p = _prefix(_doc(10), adj)
    assert p["prefix_len"] == 0
    assert p["ids"] == []
    assert p["n_adjudicated_total"] == 2
    assert p["n_outside_prefix"] == 2, (
        "the two scattered labels must be REPORTED, not silently dropped — a "
        "reader has to be able to see why the holdout is empty")


def test_a_worked_prefix_IS_the_holdout(tmp_path):
    """The owner adjudicates from the top and stops. Whatever is done is a
    valid uniform sample, because the draw order is random."""
    adj = _adj(**{f"m{i}": {"verdict": "confirmed" if i % 2 else "rejected"}
                  for i in range(4)})
    p = _prefix(_doc(10), adj)
    assert p["prefix_len"] == 4
    assert p["ids"] == ["d0", "d1", "d2", "d3"]
    assert p["n_outside_prefix"] == 0


def test_the_prefix_STOPS_at_the_first_gap(tmp_path):
    """⚠️ The load-bearing half. Members 0,1,2 and 5 are adjudicated; the
    prefix is 3. Member 5 is training data — including it is exactly the bug."""
    adj = _adj(**{f"m{i}": {"verdict": "rejected"} for i in (0, 1, 2, 5)})
    p = _prefix(_doc(10), adj)
    assert p["prefix_len"] == 3
    assert "d5" not in p["ids"]
    assert p["n_outside_prefix"] == 1


def test_an_unsure_EXTENDS_the_prefix_but_contributes_no_label(tmp_path):
    """⚠️ `unsure` means the adjudicator LOOKED and could not decide. That
    is coverage, not a gap — treating it as unreviewed would let one hard crop
    truncate the holdout at that position with no way for the owner past it.
    It still carries no usable label."""
    adj = _adj(m0={"verdict": "confirmed"}, m1={"verdict": "unsure"},
               m2={"verdict": "rejected"})
    p = _prefix(_doc(10), adj)
    assert p["prefix_len"] == 3, "unsure must not truncate the prefix"
    assert p["ids"] == ["d0", "d2"], "unsure must not become a label"


def test_a_legacy_bare_list_is_reported_as_legacy_not_as_zero_work(tmp_path):
    """⚠️ A pre-2026-09-04 holdout was drawn and adjudicated wholesale, so
    its coverage is complete by construction and there is no order to take a
    prefix of. Reporting `prefix_len: 0` would read as "nothing has been done"
    about a fully worked sample."""
    f = tmp_path / "old.json"
    f.write_text(json.dumps(["a", "b", "c"]), encoding="utf-8")
    p = _prefix(load(f), _adj())
    assert p["legacy"] is True
    assert p["prefix_len"] is None
    assert p["ids"] == ["a", "b", "c"]


def test_an_ambiguous_module_is_never_GUESSED_at(tmp_path):
    """Two verdicts on one module cannot be attributed to a single crop, and
    choosing one would put a human's judgement on glass they did not look at.

    ⚠️ Without `ambiguous_mods` the caller gets the CONSERVATIVE answer —
    the member reads as unreviewed and the prefix stops — which is safe but
    was silently costing every member below it (see
    `test_ONE_duplicate_module_does_not_hand_everything_below_it_to_training`).
    A caller that passes `ambiguous_mods` gets the member counted and named
    instead. Neither picks a verdict.
    """
    adj = {"k1": {"module_id": "m0", "verdict": "confirmed"},
           "k2": {"module_id": "m0", "verdict": "rejected"}}
    p = _prefix(_doc(10), adj)
    assert p["prefix_len"] == 0


# --------------------------------------------------------------------------- #
# end to end: the rows the model actually saw                                  #
# --------------------------------------------------------------------------- #

def test_the_trainer_TRAINS_ON_the_scattered_labels_and_holds_out_the_prefix(
        tmp_path, monkeypatch, capsys):
    """☠️ THE MEMBERSHIP TEST, asserted on the fitted model and not on its
    metadata.

    `test_rejector_trainer_split.py` records why: with only metadata
    assertions, mutating the fit to train on the whole corpus passed every one
    of them. Here the equivalent mutation is subtler — taking every labelled
    member instead of the prefix keeps `train_ids`, `holdout_ids` and `n_train`
    perfectly self-consistent while the holdout is a selected subset.

    So this fixture makes the two answers differ in a way only the ROWS reveal:
    the prefix is members 0-59, and members 60+ carry labels too. A trainer
    that honours the prefix trains on 60+; one that takes "every label" does
    not.
    """
    import numpy as np

    from ml.training.solar.thermal import train_artifact_rejector as T

    rng = np.random.default_rng(7)
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    crops = tmp_path / "crops"
    crops.mkdir()

    adj, dets, medians, members = {}, [], {}, []
    for i in range(140):
        did, mod, frame = f"d{i:03d}", f"M:r1m{i}", f"F{i:03d}.JPG"
        artifact = i % 2 == 0
        base = 60.0 if artifact else 40.0
        arr = rng.normal(base, 1.0, (256, 256)).astype(np.float32)
        if not artifact:
            arr[100:130, 100:130] += 15.0
        np.save(crops / f"{did}.npy", arr)
        adj[f"old-{did}"] = {
            "module_id": mod,
            **({"verdict": "rejected", "rejection_reason": "ground"} if artifact
               else {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"})}
        dets.append({"detection_id": did, "module_id": mod,
                     "source_frame_name": frame, "baseline_temp_c": base - 1.0,
                     "delta_t_c": 6.0 if artifact else 14.0, "confidence": 0.8,
                     "defect_bbox_crop_px": None, "rgb_thumbnail": None})
        medians[frame] = base - 2.0
        members.append({"detection_id": did, "module_id": mod})

    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adj}), encoding="utf-8")
    (tmp_path / "medians.json").write_text(json.dumps(medians), encoding="utf-8")

    # Drawn: members 0..79. EVERY one of them is adjudicated, so the prefix is
    # the whole draw and members 80..139 are training data.
    hold = tmp_path / "holdout.json"
    hold.write_text(json.dumps({
        "members": members[:80], "ids": [m["detection_id"] for m in members[:80]]}),
        encoding="utf-8")

    monkeypatch.setattr(T, "REPO_ROOT", tmp_path)
    rc = T.main(["prog", str(site), str(crops), str(tmp_path / "medians.json"),
                 "--holdout-ids", str(hold)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "fully-adjudicated prefix 80 of 80" in out, out

    import joblib
    ck = joblib.load(tmp_path / "ml/training/solar/thermal/checkpoints"
                     / f"{T.MODEL_VERSION}.joblib")
    assert ck["holdout_n"] == 80
    assert set(ck["train_ids"]).isdisjoint(ck["holdout_ids"])
    # 🔑 The rows, not the counts: every member of the draw is held out and
    # every non-member is trained on. Reversing the prefix rule breaks this.
    assert {f"old-d{i:03d}" for i in range(80)} == set(ck["holdout_ids"])
    assert {f"old-d{i:03d}" for i in range(80, 140)} == set(ck["train_ids"])


def test_a_holdout_whose_prefix_is_EMPTY_yields_NO_threshold(
        tmp_path, monkeypatch, capsys):
    """⛔ The refusal that makes the rule worth having. With nothing
    adjudicated from the top there is no holdout, so there is no honest
    threshold — and `tnv.suppression` runs a checkpoint without one INERT,
    which is correct when nobody has measured a cutoff.

    The failure this prevents is silent: a threshold derived from the scattered
    selected subset looks exactly like one derived properly, and a gate that is
    too aggressive looks exactly like a clean site.
    """
    import numpy as np

    from ml.training.solar.thermal import train_artifact_rejector as T

    rng = np.random.default_rng(3)
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    crops = tmp_path / "crops"
    crops.mkdir()
    adj, dets, medians, members = {}, [], {}, []
    for i in range(120):
        did, mod, frame = f"d{i:03d}", f"M:r1m{i}", f"F{i:03d}.JPG"
        artifact = i % 2 == 0
        base = 60.0 if artifact else 40.0
        arr = rng.normal(base, 1.0, (256, 256)).astype(np.float32)
        if not artifact:
            arr[100:130, 100:130] += 15.0
        np.save(crops / f"{did}.npy", arr)
        adj[f"old-{did}"] = {
            "module_id": mod,
            **({"verdict": "rejected", "rejection_reason": "ground"} if artifact
               else {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"})}
        dets.append({"detection_id": did, "module_id": mod,
                     "source_frame_name": frame, "baseline_temp_c": base - 1.0,
                     "delta_t_c": 6.0 if artifact else 14.0, "confidence": 0.8,
                     "defect_bbox_crop_px": None, "rgb_thumbnail": None})
        medians[frame] = base - 2.0
        members.append({"detection_id": did, "module_id": mod})

    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adj}), encoding="utf-8")
    (tmp_path / "medians.json").write_text(json.dumps(medians), encoding="utf-8")

    # The draw's FIRST member is unadjudicated; 20 scattered later ones are not.
    unlabelled = {"detection_id": "ghost", "module_id": "M:r9m9"}
    hold = tmp_path / "holdout.json"
    hold.write_text(json.dumps({"members": [unlabelled] + members[:40],
                                "ids": ["ghost"]}), encoding="utf-8")

    monkeypatch.setattr(T, "REPO_ROOT", tmp_path)
    rc = T.main(["prog", str(site), str(crops), str(tmp_path / "medians.json"),
                 "--holdout-ids", str(hold)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "prefix 0 of 41" in out, out
    assert "40 adjudicated member(s) lie BEYOND the prefix" in out, out
    # ⚠️ And it says WHY there is no threshold. "no --holdout-ids given"
    # about a file that WAS given reports a real input as a missing one.
    assert "adjudicated prefix is EMPTY" in out, out

    import joblib
    ck = joblib.load(tmp_path / "ml/training/solar/thermal/checkpoints"
                     / f"{T.MODEL_VERSION}.joblib")
    assert "suppression_threshold" not in ck or ck["suppression_threshold"] is None


# --------------------------------------------------------------------------- #
# the two states that must REFUSE, not skip                                    #
# --------------------------------------------------------------------------- #

def test_ONE_duplicate_module_does_not_hand_everything_below_it_to_training():
    """🔴🔴 Found by review, 2026-09-04, and it is the worst shape here.

    `verdict_index` DROPS a module carrying two verdicts, so `verdict_for`
    returned `None` and the prefix walk stopped there — taking every fully
    adjudicated member BELOW it out of the holdout and into the training set,
    while printing a prefix length indistinguishable from "the owner stopped".

    Measured on the real file: module `33d29017888b:r1m0` sits at draw position
    540 of the block-087 holdout carrying `rejected` AND `confirmed`. With the
    top 560 adjudicated, the prefix came back 540 and **20 adjudicated holdout
    members moved into training**. Re-adjudicating cannot clear it —
    `tnv/review_queue.py` never overwrites, so a third record is minted.
    """
    from tnv.holdout import ambiguous_modules

    adj = _adj(**{f"m{i}": {"verdict": "rejected"} for i in range(10)})
    # a SECOND, contradictory verdict on m3
    adj["dup-m3"] = {"module_id": "m3", "verdict": "confirmed"}

    p = adjudicated_prefix(_doc(10), *verdict_index(adj),
                           ambiguous_mods=ambiguous_modules(adj))
    assert p["prefix_len"] == 10, (
        "one duplicate truncated the prefix and handed the members below it "
        "to training")
    assert p["n_ambiguous_in_prefix"] == 1
    assert p["blocked_modules"] == ["m3"]
    assert "m3" not in p["module_ids"], (
        "an unattributable member must not be a holdout member either")


def test_a_member_with_NO_module_id_is_UNKEYABLE_not_a_holdout_member():
    """🔴🔴 The other catastrophic direction, and the run ANNOUNCED the
    opposite.

    `verdict_for` reaches a verdict by module_id OR by detection_id, so a member
    with no module_id could be fully reviewed and enter the holdout — but the
    trainer withholds by module_id, so it matched nothing. Measured: 100 such
    members gave `prefix_len=100, module_ids=0`; `partition_by_holdout` held out
    **0 of 100** while the run printed "100 usable member(s) EXCLUDED from
    training". A member the holdout cannot key is not a member.
    """
    doc = {"members": [{"detection_id": f"d{i}", "module_id": None}
                       for i in range(10)],
           "ids": [f"d{i}" for i in range(10)]}
    adj = {f"d{i}": {"verdict": "rejected"} for i in range(10)}
    p = adjudicated_prefix(doc, *verdict_index(adj), ambiguous_mods=set())
    assert p["prefix_len"] == 10
    assert p["n_unkeyable_in_prefix"] == 10
    assert p["ids"] == [], "an unkeyable member must not count as held out"


def test_the_trainer_REFUSES_on_an_ambiguous_member_rather_than_skipping_it(
        tmp_path, monkeypatch, capsys):
    """The refusal, end to end. Skipping is what made it invisible."""
    import numpy as np

    from ml.training.solar.thermal import train_artifact_rejector as T

    rng = np.random.default_rng(5)
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    crops = tmp_path / "crops"
    crops.mkdir()
    adj, dets, medians, members = {}, [], {}, []
    for i in range(120):
        did, mod, frame = f"d{i:03d}", f"M:r1m{i}", f"F{i:03d}.JPG"
        artifact = i % 2 == 0
        base = 60.0 if artifact else 40.0
        arr = rng.normal(base, 1.0, (256, 256)).astype(np.float32)
        if not artifact:
            arr[100:130, 100:130] += 15.0
        np.save(crops / f"{did}.npy", arr)
        adj[f"old-{did}"] = {
            "module_id": mod,
            **({"verdict": "rejected", "rejection_reason": "ground"} if artifact
               else {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"})}
        dets.append({"detection_id": did, "module_id": mod,
                     "source_frame_name": frame, "baseline_temp_c": base - 1.0,
                     "delta_t_c": 6.0 if artifact else 14.0, "confidence": 0.8,
                     "defect_bbox_crop_px": None, "rgb_thumbnail": None})
        medians[frame] = base - 2.0
        members.append({"detection_id": did, "module_id": mod})
    # 🔴 A REAL label CONTRADICTION inside what would be the prefix.
    # m5 is odd, so its existing verdict is confirmed/single_cell_hotspot
    # (label 0 = real). This one is rejected (label 1 = artifact). Concordant
    # duplicates no longer block -- 11 of block 087's 14 agree -- so the
    # fixture has to disagree for the refusal to be exercised.
    adj["dup"] = {"module_id": "M:r1m5", "verdict": "rejected",
                  "rejection_reason": "ground"}

    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adj}), encoding="utf-8")
    (tmp_path / "medians.json").write_text(json.dumps(medians), encoding="utf-8")
    hold = tmp_path / "holdout.json"
    hold.write_text(json.dumps({"members": members[:60],
                                "ids": [m["detection_id"] for m in members[:60]]}),
                    encoding="utf-8")

    monkeypatch.setattr(T, "REPO_ROOT", tmp_path)
    rc = T.main(["prog", str(site), str(crops), str(tmp_path / "medians.json"),
                 "--holdout-ids", str(hold)])
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "REFUSING TO TRAIN" in out
    assert "M:r1m5" in out, "the refusal must NAME the module so it can be fixed"


# --------------------------------------------------------------------------- #
# agreement is not a contradiction                                             #
# --------------------------------------------------------------------------- #

def test_two_verdicts_that_AGREE_do_not_block_the_module():
    """🔴 Dropping every duplicated module treats agreement as a
    contradiction, and on block 087 that is the common case: of 14 modules
    carrying two usable verdicts, **11 agree outright** and only 2 genuinely
    conflict. An ambiguous module inside the prefix makes the trainer refuse
    and could not be cleared by re-adjudicating, so blocking on 12 concordant
    modules would have stopped the holdout on nothing.
    """
    from tnv.holdout import ambiguous_modules

    adj = {"k1": {"module_id": "m0", "verdict": "rejected"},
           "k2": {"module_id": "m0", "verdict": "rejected"}}
    assert ambiguous_modules(adj) == set()
    _, by_mod = verdict_index(adj)
    assert "m0" in by_mod, "a concordant module must stay attributable"


def test_agreement_is_judged_on_the_TRAINING_LABEL_not_the_verdict_string():
    """`confirmed`/`reflection_artifact` and `rejected` are different verdict
    strings that `training_label` maps to the SAME label — the config entry for
    reflection_artifact reads "(FALSE POSITIVE)" with severity Reject. One of
    block 087's three apparent contradictions is exactly this shape."""
    from tnv.holdout import ambiguous_modules

    adj = {"k1": {"module_id": "m0", "verdict": "confirmed",
                  "verdict_class": "reflection_artifact"},
           "k2": {"module_id": "m0", "verdict": "rejected"}}
    assert ambiguous_modules(adj) == set()


def test_a_REAL_disagreement_still_blocks():
    """⚠️ The half that must not be relaxed. Two humans reaching opposite
    conclusions about one piece of glass is a fact about the corpus; resolving
    it by arithmetic is what this module has no standing to do."""
    from tnv.holdout import ambiguous_modules

    adj = {"k1": {"module_id": "m0", "verdict": "rejected"},
           "k2": {"module_id": "m0", "verdict": "confirmed",
                  "verdict_class": "multi_cell_hotspot"}}
    assert ambiguous_modules(adj) == {"m0"}


def test_the_trainer_and_the_holdout_share_ONE_label_definition():
    """Two copies would let a module read as attributable to the trainer and
    ambiguous to the holdout — or the reverse, which trains on a row the
    holdout believes it is withholding."""
    from ml.training.solar.thermal.train_artifact_rejector import _label
    from tnv.holdout import training_label

    for rec in ({"verdict": "unsure"},
                {"verdict": "rejected"},
                {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"},
                {"verdict": "confirmed", "verdict_class": "reflection_artifact"},
                {}):
        assert _label(rec) == training_label(rec), rec
