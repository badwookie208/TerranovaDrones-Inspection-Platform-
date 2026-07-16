"""The trainer and predict() must apply the SAME input transform.

WHY THIS FILE EXISTS. `hotspot_train.py` applied `image - image.mean()` beneath a
comment stating it did so "so the input distribution matches the
HotspotUNet.predict adapter's pre-normalisation step". predict() computed
`(x - median) / (1.4826 * MAD)` — a different centre AND a per-chip rescale the
trainer never applied. The comment asserted the invariant. Nothing enforced it.
They drifted for the entire life of the 0.2.0 checkpoint.

The damage was not abstract. Measured per-module on IRSAD's own held-out val:
57.1% precision through the served transform vs 38.8% through the trained one —
and the published model card's metrics were computed through the TRAINER's
transform, so every number in it described a pipeline production never ran.

A comment could not hold this invariant. A shared function plus these tests can.
"""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("torch")

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402


def _chip(seed: int = 0, *, spread: float = 5.0, centre: float = 40.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (rng.normal(centre, spread, (64, 64))).astype(np.float32)


# --------------------------------------------------------------------------- #
# The transform itself                                                          #
# --------------------------------------------------------------------------- #


def test_normalise_is_robust_z_median_and_mad():
    a = _chip()
    med = float(np.median(a))
    mad = float(np.median(np.abs(a - med)))
    expected = (a - med) / max(1.4826 * mad, 1e-3)
    np.testing.assert_allclose(HotspotUNet.normalise(a), expected, rtol=1e-5)


def test_normalise_centres_on_the_median_not_the_mean():
    """The distinction that broke: a skewed chip's mean and median differ, and a
    hotspot is exactly what skews it."""
    a = _chip()
    a[:6, :6] = 95.0                      # a hot corner drags the mean, not the median
    out = HotspotUNet.normalise(a)
    assert abs(float(np.median(out))) < 0.05, "median must map to ~0"
    assert abs(float(np.mean(out))) > 0.05, "mean-centring would be a different transform"


def test_normalise_rescales_by_a_robust_sigma_not_just_shifting():
    """Mean-subtraction preserves the input's scale; this does not. That rescale
    is the half the trainer silently omitted."""
    tight = HotspotUNet.normalise(_chip(1, spread=0.5))
    wide = HotspotUNet.normalise(_chip(1, spread=50.0))
    # Same shape of distribution, wildly different °C spread -> same z spread.
    assert abs(tight.std() - wide.std()) < 0.25, "output scale must be chip-invariant"


def test_a_hotspot_does_not_inflate_its_own_denominator():
    """MAD, not stdev, on purpose: a bright defect inflates σ and shrinks the very
    z-score meant to reveal it."""
    clean = _chip(2)
    hot = clean.copy()
    hot[30:34, 30:34] = 200.0
    z_clean = HotspotUNet.normalise(clean)
    z_hot = HotspotUNet.normalise(hot)
    # The untouched bulk must keep its scale despite the outlier.
    assert abs(z_clean[:20, :20].std() - z_hot[:20, :20].std()) < 0.1
    assert z_hot[30:34, 30:34].min() > 20, "the defect must stand out, not be absorbed"


def test_uniform_chip_does_not_divide_by_zero():
    out = HotspotUNet.normalise(np.full((32, 32), 41.0, dtype=np.float32))
    assert np.all(np.isfinite(out))


# --------------------------------------------------------------------------- #
# Parity — the actual invariant                                                 #
# --------------------------------------------------------------------------- #


def test_trainer_feeds_exactly_what_predict_feeds(tmp_path):
    """THE regression. Build one real tile, push it through the training
    Dataset, and assert the tensor equals HotspotUNet.normalise of the same
    array. Reintroducing `image - image.mean()` fails here."""
    from ml.training.solar.thermal.hotspot_train import SolarHotspotDataset

    d = tmp_path / "train"
    d.mkdir()
    img = _chip(3)
    img[10:14, 10:14] = 90.0            # skew so mean != median, and scale matters
    mask = np.zeros((64, 64), dtype=np.uint8)
    mask[10:14, 10:14] = 1
    np.savez(d / "tile_0000.npz", image=img, mask=mask)

    x, _ = SolarHotspotDataset(tmp_path, "train")[0]
    np.testing.assert_allclose(
        x.numpy()[0], HotspotUNet.normalise(img), rtol=1e-5,
        err_msg="the trainer's input transform has drifted from predict()'s",
    )


def test_trainer_does_not_reimplement_the_transform():
    """A copy is a future divergence. The trainer must CALL the model's
    function, not restate it — the last comment that promised parity was wrong
    for the life of a checkpoint."""
    import ast
    import inspect

    from ml.training.solar.thermal import hotspot_train

    src = inspect.getsource(hotspot_train)
    tree = ast.parse(src)
    ds = next(n for n in ast.walk(tree)
              if isinstance(n, ast.ClassDef) and n.name == "SolarHotspotDataset")
    getitem = next(n for n in ds.body
                   if isinstance(n, ast.FunctionDef) and n.name == "__getitem__")
    body = ast.dump(getitem)
    assert "normalise" in body, "__getitem__ must call HotspotUNet.normalise"
    assert "'mean'" not in body, (
        "__getitem__ mean-subtracts again — that is the exact drift this file "
        "exists to prevent"
    )


def test_predict_uses_the_shared_normalise(monkeypatch):
    """predict() must route through the same function, so overriding it moves
    both sides together."""
    calls = {"n": 0}
    real = HotspotUNet.normalise

    def spy(a):
        calls["n"] += 1
        return real(a)

    monkeypatch.setattr(HotspotUNet, "normalise", staticmethod(spy))
    m = HotspotUNet()
    m.predict(
        _chip(4), (0.0, 1.0, 0.0, 0.0, 0.0, 1.0), "EPSG:4326", 0.05, {},
        tenant_id="t", mission_id="m", site_id="s",
        model_version="hotspot_unet-0.0.0-scaffold",
    )
    assert calls["n"] >= 1, "predict() bypassed HotspotUNet.normalise"
