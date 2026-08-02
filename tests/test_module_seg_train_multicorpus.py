from __future__ import annotations

"""
Multi-corpus training + epoch-selection guards for ``module_seg_train``.

Two behaviours here are not conveniences, they are safety properties, and both
are cheap to break silently:

**1. The held-out split must come from the corpus you asked for.** The segmenter
is trained on ``permian_modules_v1`` (January, no faults) *and*
``block072_rows_v1`` (July, operator-marked faults), but the arc's bar is measured
only on block-072's 9 held-out frames. If ``val_root`` silently fell back to the
first training root, every reported number would be against the wrong split and
would still look perfectly reasonable.

**2. ``select="last"`` must not return the best-val epoch.** The val split here is
also the reported bar, so picking the epoch that scores best on it is selecting on
the test set — the circularity that made the DJI Terra work worthless
(``docs/scoping/train-detectors-arc-2026-07-13.md``). A regression that quietly
restores best-val selection would *raise* the headline number, which is exactly
why nobody would question it.

Structural smoke only, in the spirit of ``tests/test_training_smoke.py``: tiny
on-disk tiles, one or two epochs, CPU. No accuracy assertions.
"""

import numpy as np
import pytest
import torch

from ml.training.solar.thermal import module_seg_train as mst

TILE = 32


def _corpus(root, *, n_train: int, n_val: int, seed: int = 0) -> None:
    """Write a minimal npz corpus: a bright horizontal band is the 'panel row'."""
    rng = np.random.default_rng(seed)
    for split, n in (("train", n_train), ("val", n_val)):
        d = root / split
        d.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            image = rng.random((TILE, TILE)).astype("float32") * 0.2
            mask = np.zeros((TILE, TILE), dtype="uint8")
            mask[8:16, :] = 1
            image[8:16, :] += 0.6
            np.savez_compressed(d / f"tile_{split}{i:02d}.npz", image=image, mask=mask)


def _cfg(roots, val_root, **over):
    cfg = {
        "data_root": [str(r) for r in roots],
        "val_root": str(val_root),
        "epochs": 1,
        "batch_size": 2,
        "lr": 1e-3,
        "base_channels": 2,
        "device": "cpu",
    }
    cfg.update(over)
    return cfg


def test_build_train_dataset_concatenates_every_root(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _corpus(a, n_train=3, n_val=1)
    _corpus(b, n_train=4, n_val=1, seed=1)

    assert len(mst.build_train_dataset([a])) == 3
    assert len(mst.build_train_dataset([a, b])) == 7


def test_val_split_comes_from_val_root_not_the_first_training_root(tmp_path):
    """The bar lives in one corpus while training draws on several."""
    train_only, bar = tmp_path / "train_only", tmp_path / "bar"
    _corpus(train_only, n_train=4, n_val=9)     # a val split that must be IGNORED
    _corpus(bar, n_train=2, n_val=3, seed=2)

    seen: dict = {}
    real_eval = mst.evaluate

    def spy(model, loader, device, **kw):
        seen["n_val_tiles"] = len(loader.dataset)
        return real_eval(model, loader, device, **kw)

    cfg = _cfg([train_only, bar], bar)
    mst.evaluate = spy
    try:
        mst.train(cfg)
    finally:
        mst.evaluate = real_eval

    # 3, not 9: the val split followed val_root, not the first --data-root.
    assert seen["n_val_tiles"] == 3
    assert len(cfg["_history"]) == 1


def test_single_root_may_be_passed_unwrapped(tmp_path):
    """A bare path still works — the old single-corpus call site is unchanged."""
    a = tmp_path / "a"
    _corpus(a, n_train=2, n_val=2)
    cfg = _cfg([a], a)
    cfg["data_root"] = str(a)          # not a list
    mst.train(cfg)
    assert len(cfg["_history"]) == 1


def _states_equal(x, y) -> bool:
    return all(torch.equal(x[k], y[k]) for k in x)


@pytest.mark.parametrize("select,expect_best", [("last", False), ("best_val", True)])
def test_select_controls_which_epoch_the_model_carries(tmp_path, select, expect_best):
    """Forced-declining val: best is epoch 1, last is epoch 3. They must differ."""
    a = tmp_path / "a"
    _corpus(a, n_train=2, n_val=2)

    ious = iter([0.9, 0.5, 0.4])          # strictly declining => best is epoch 1

    def fake_eval(model, loader, device, **kw):
        return {"iou": next(ious), "precision": 0.5, "recall": 0.5,
                "negative_frames": 0, "negative_frames_with_false_positives": 0}

    cfg = _cfg([a], a, epochs=3, select=select)
    real_eval = mst.evaluate
    mst.evaluate = fake_eval
    try:
        model = mst.train(cfg)
    finally:
        mst.evaluate = real_eval

    assert cfg["_best_val_epoch"] == 1
    got = {k: v.detach().cpu() for k, v in model.state_dict().items()}
    best, last = cfg["_best_val_state"], cfg["_last_epoch_state"]
    # Sanity: training actually moved the weights, so the two states are
    # distinguishable and this assertion can fail.
    assert not _states_equal(best, last)
    assert _states_equal(got, best if expect_best else last)


def test_default_selection_is_last_epoch(tmp_path):
    """Omitting `select` must not silently select on the reported split."""
    a = tmp_path / "a"
    _corpus(a, n_train=2, n_val=2)
    cfg = _cfg([a], a, epochs=2)
    cfg.pop("select", None)
    model = mst.train(cfg)
    got = {k: v.detach().cpu() for k, v in model.state_dict().items()}
    assert _states_equal(got, cfg["_last_epoch_state"])


@pytest.mark.parametrize("script", ["train_module_segmenter_permian.py",
                                    "eval_module_segmenter_vs_truth.py"])
def test_help_survives_a_cp1252_console(script):
    """`--help` must not die on the operator's own terminal.

    Both scripts' help text is their module docstring, and those docstrings carry
    ⚠ / → / em-dashes. On the Windows console (cp1252) argparse writes help to
    stdout and raises UnicodeEncodeError *before printing anything* — the script
    appears simply broken. Reproduced here by forcing the encoding, so the guard
    fails on a Linux runner too rather than only where the bug bites.
    """
    import os
    import subprocess
    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    p = subprocess.run([sys.executable, str(repo / "scripts" / script), "--help"],
                       capture_output=True, env=env, cwd=str(repo))
    assert p.returncode == 0, (
        f"{script} --help failed on a cp1252 console:\n"
        f"{p.stderr.decode('utf-8', 'replace')[-800:]}"
    )


def test_block072_manifest_pins_a_val_only_bar():
    """The bar must be reproducible off this machine, not just on the labeller's.

    ``scripts/eval_module_segmenter_vs_truth.py`` reads the held-out frame list and
    the baseline out of this manifest. Tiles are gitignored (ADR-0032), so the
    manifest is the only committed record of *which* frames were held out and what
    the shipped model scored on them — a retrain compared against a drifted or
    absent bar is a number with nothing behind it.
    """
    import json
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    mf = repo / "ml/training/solar/thermal/data/block072_rows_v1/MANIFEST.json"
    assert mf.is_file(), f"{mf} must be committed (see .gitignore: MANIFEST.json IS committed)"

    m = json.loads(mf.read_text(encoding="utf-8"))
    val_frames = m["split"]["val_frames"]
    assert len(val_frames) == m["n_val"] == 9
    assert len(set(val_frames)) == len(val_frames)
    # Every held-out frame must have provenance, or the split cannot be rebuilt.
    assert set(val_frames) <= set(m["source"]["sha256"])
    assert m["n_train"] + m["n_val"] == len(m["source"]["sha256"])

    bar = m["baseline_to_beat"]["VAL_ONLY_the_actual_bar"]
    assert bar["n"] == 9
    # The pinned numbers themselves — a silent edit here moves the goalposts.
    assert (bar["iou"], bar["recall"], bar["precision"]) == (0.548, 0.613, 0.839)
    assert m["normalisation"]["percentiles"] == [1.0, 99.0], (
        "must match module_segmenter.NORM_PCTL or the model is served an input "
        "distribution it never saw (#413)"
    )


def test_driver_default_does_not_overwrite_the_served_checkpoint():
    """A retrain must never land on the weights the pipeline loads by default."""
    import importlib.util
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "_train_seg_driver", repo / "scripts" / "train_module_segmenter_permian.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod.DEFAULT_OUT_NAME != mod.SERVED_NAME
    assert not mod.DEFAULT_OUT_NAME.startswith("module_segmenter-0.")

    # SERVED_NAME must TRACK the served checkpoint, not a copy of its name at the
    # time this was written. A duplicated literal keeps guarding 0.1.0 after 0.2.0
    # is promoted — guarding the wrong file while still reading as correct.
    from ml.inference.solar.thermal.models.module_segmenter import _DEFAULT_CKPT

    assert mod.SERVED_NAME == _DEFAULT_CKPT
