from __future__ import annotations

"""
Section O — Training-script runtime smoke tests.

Closes the runtime-coverage gap that Section N's static cfg-pattern checks
explicitly carved out (see `tests/test_invariants.py` Section N header and
`docs/compliance/regulatory-threshold-audit-2026-05-22.md` thirty-second
follow-up — "the **runtime training-script coverage** remains zero").

Each of the six `ml/training/<domain>/<script>.py` `train(cfg)` entry points
is exercised here for one mini-epoch against tiny in-memory / on-disk
synthetic data, with `wandb` and `mlflow` stubbed via `sys.modules`. The
checks are STRUCTURAL: one forward + backward pass completes without
exception, a checkpoint is written, and the experiment-tracking call
sequence fires as gated by the unified cfg flags.

Test budget per script (per the brief):

* 4 train tiles + 2 val tiles, 32×32 spatial, 1 epoch, batch_size=2, CPU.
* < 1 s per `train()` invocation.
* 3 tests per script (smoke / wandb-on / mlflow-on) → 18 tests in the
  segmentation + classification slots, plus 2 agriculture backward-compat
  bridge tests → 20 total. Total runtime target < 10 s.

Hard constraints from the brief:
* No new audit-log event types (tests do not emit audit events).
* No new runtime dependencies — `wandb` / `mlflow` are NOT in
  `requirements.txt`; they are stubbed in `sys.modules` via the
  `stub_wandb_mlflow` fixture.
* Tests are STRUCTURAL smoke, not training-quality validation. Do not
  assert accuracy / loss values; only assert that one forward+backward
  pass completes without exception + the expected call sequence fires.

Option choice per script (Option A = write tiny tiles to tmp_path that
exercise the actual Dataset class; Option B = monkeypatch the Dataset
class to return mock tensors). As of 2026-05-23 all six scripts use
Option A — the two dataset-format decisions landed under ADR-0002
(substation thermal anomaly) and ADR-0003 (agriculture plant counter):

* solar hotspot              — Option A (npz-per-tile loader)
* methane OGI                — Option A (npz-per-tile loader)
* substation component       — Option A (npz-per-crop with class_id)
* substation thermal anomaly — Option A (npz-per-sample with `features`
                               + `target` + `severity_class_id`; ADR-0002)
* agriculture crop stress    — Option A (npz-per-tile loader)
* agriculture plant counter  — Option A (npz-per-tile with `input` +
                               `density` + `plant_count_gt`; ADR-0003)
"""

import importlib.util
import logging
import sys
import warnings
from pathlib import Path
from typing import Any, Iterable
from unittest.mock import MagicMock

import numpy as np
import pytest

# Torch is pinned in requirements.txt but may be uninstalled in stripped-
# down environments (e.g., compliance-only laptop snapshots). When torch
# is absent each test is collected and reported as "skipped" with a clear
# reason — that keeps the test count surface visible in `--collect-only`
# without hard-erroring the whole suite. This is exactly the "honest skip"
# the brief asks for.
_HAS_TORCH = importlib.util.find_spec("torch") is not None
_SKIP_NO_TORCH = pytest.mark.skipif(
    not _HAS_TORCH,
    reason=(
        "torch is required for the training-smoke tests "
        "(pinned in requirements.txt; install via "
        "`pip install -r requirements.txt` to exercise the ml/training/ "
        "scaffolds). Skipping rather than failing because the platform's "
        "compliance-only laptop snapshots may strip torch from the venv."
    ),
)
pytestmark = _SKIP_NO_TORCH

if _HAS_TORCH:
    import torch
else:
    # Provide a minimal placeholder so module-level class defs that
    # subclass torch.utils.data.Dataset still parse without ImportError.
    # Every test that uses torch is guarded by `pytestmark` above, so no
    # placeholder method is ever actually called.
    torch = MagicMock(name="torch_placeholder")
    torch.utils.data.Dataset = object  # type: ignore[assignment]


# ===========================================================================
# Fixtures
# ===========================================================================


@pytest.fixture
def tiny_cfg(tmp_path: Path) -> dict[str, Any]:
    """Minimum-viable cfg shared across every training-script smoke test.

    Per-script tests override the specific cfg keys their loader needs
    (in particular, the training scripts use ``data_root`` and ``lr``,
    not ``data_dir`` / ``learning_rate`` — the per-test dicts below map
    the shared keys onto the script-specific names).
    """
    return {
        "data_dir": str(tmp_path / "data"),
        "checkpoint_dir": str(tmp_path / "ckpt"),
        "epochs": 1,
        "batch_size": 2,
        "learning_rate": 1e-4,
        "seed": 42,
        "device": "cpu",
        # cfg flags off by default
        "use_wandb": False,
        "use_mlflow": False,
    }


@pytest.fixture
def stub_wandb_mlflow(monkeypatch: pytest.MonkeyPatch):
    """Install permissive `MagicMock` stubs for ``wandb`` and ``mlflow``.

    The stubs are inserted into ``sys.modules`` so that ``import wandb`` /
    ``import mlflow`` inside the training scripts resolve to the stub
    regardless of whether the real packages are installed. We use
    ``MagicMock()`` (not ``types.SimpleNamespace``) so that attribute
    access auto-creates child mocks — the agriculture scripts call
    ``mlflow.log_metrics`` (plural; not in the brief's hand-rolled stub
    list) and ``wandb_run.log`` on the object returned by ``wandb.init``,
    both of which the auto-mock handles cleanly.
    """
    wandb_stub = MagicMock(name="wandb_stub")
    # wandb.init returns a "run" object whose .log / .finish are called
    # by the training loop; MagicMock auto-creates those.
    wandb_stub.init.return_value = MagicMock(name="wandb_run")
    mlflow_stub = MagicMock(name="mlflow_stub")
    # mlflow.start_run returns a run handle; MagicMock auto-creates it.
    mlflow_stub.start_run.return_value = MagicMock(name="mlflow_run")
    mlflow_stub.active_run.return_value = None

    monkeypatch.setitem(sys.modules, "wandb", wandb_stub)
    monkeypatch.setitem(sys.modules, "mlflow", mlflow_stub)
    yield wandb_stub, mlflow_stub


# ===========================================================================
# Helpers — Option A synthetic tile writers
# ===========================================================================


_TINY_H = 32
_TINY_W = 32
_N_TRAIN = 4
_N_VAL = 2


def _write_segmentation_tiles(
    root: Path,
    *,
    image_shape: tuple[int, ...],
    mask_shape: tuple[int, ...],
    mask_dtype: str = "uint8",
    image_key: str = "image",
    mask_key: str = "mask",
    mask_max: int = 1,
) -> None:
    """Write tiny segmentation tiles (Option A) for the solar / methane /
    crop_stress loaders.

    Layout matches the per-script Dataset class: ``<root>/<split>/tile_*.npz``
    each with an ``<image_key>`` float32 array and a ``<mask_key>`` integer
    array (mask values in ``[0, mask_max]``).
    """
    rng = np.random.default_rng(0)
    for split, n in (("train", _N_TRAIN), ("val", _N_VAL)):
        split_dir = root / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            image = rng.standard_normal(image_shape).astype("float32")
            mask = rng.integers(0, mask_max + 1, size=mask_shape).astype(mask_dtype)
            np.savez(
                split_dir / f"tile_{i:04d}.npz",
                **{image_key: image, mask_key: mask},
            )


def _write_component_classifier_crops(root: Path, num_classes: int = 10) -> None:
    """Write tiny classification crops for the substation component loader.

    Layout: ``<root>/<split>/tile_*.npz`` with ``image`` (float32 HxW) and
    ``class_id`` (int) — matches ``SubstationComponentDataset``.
    """
    rng = np.random.default_rng(0)
    for split, n in (("train", _N_TRAIN), ("val", _N_VAL)):
        split_dir = root / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            image = rng.standard_normal((_TINY_H, _TINY_W)).astype("float32")
            class_id = np.int64(i % num_classes)
            np.savez(
                split_dir / f"tile_{i:04d}.npz",
                image=image,
                class_id=class_id,
            )


# Substation thermal-anomaly bias-correction tile writer.
# Mirrors the on-disk shape produced by
# ``scripts/generate_substation_thermal_anomaly_synthetic_dataset.py`` at
# ULTRA-small scale (4 train + 2 val, single-sample per file). FEATURE_DIM=19
# matches ``ThermalAnomalyBiasCorrectionHead.FEATURE_DIM`` per ADR-0002.
_SUBSTATION_THERMAL_FEATURE_DIM = 19


def _write_substation_thermal_anomaly_tiles(root: Path) -> None:
    """Option A tile writer for ``SubstationThermalAnomalyDataset``.

    Layout: ``<root>/<split>/tile_*.npz`` with ``features`` (float32[19]),
    ``target`` (float32 scalar), ``severity_class_id`` (int64 scalar).
    Matches ADR-0002.
    """
    rng = np.random.default_rng(0)
    for split, n in (("train", _N_TRAIN), ("val", _N_VAL)):
        split_dir = root / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            feats = rng.standard_normal(_SUBSTATION_THERMAL_FEATURE_DIM).astype(
                "float32"
            )
            target_dt = float(feats[0])  # plausibly correlated with the raw ΔT
            severity_id = np.int64(i % 5)
            np.savez(
                split_dir / f"tile_{i:04d}.npz",
                features=feats,
                target=np.float32(target_dt),
                severity_class_id=severity_id,
            )


def _write_plant_counter_tiles(root: Path) -> None:
    """Option A tile writer for ``PlantCountDataset``.

    Layout: ``<root>/<split>/tile_*.npz`` with ``input`` (float32 3xHxW),
    ``density`` (float32 1xHxW), ``plant_count_gt`` (int64 scalar).
    Matches ADR-0003.
    """
    rng = np.random.default_rng(0)
    for split, n in (("train", _N_TRAIN), ("val", _N_VAL)):
        split_dir = root / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            rgb = np.clip(
                rng.standard_normal((3, _TINY_H, _TINY_W)).astype("float32") * 0.1
                + 0.4,
                0.0,
                1.0,
            )
            # Density is non-negative; abs the noise + scale small so the
            # MSE loss does not blow up on the tiny smoke-test loop.
            density = np.abs(
                rng.standard_normal((1, _TINY_H, _TINY_W)).astype("float32") * 0.01
            )
            plant_count_gt = np.int64(int(round(float(density.sum()))))
            np.savez(
                split_dir / f"tile_{i:04d}.npz",
                input=rgb,
                density=density,
                plant_count_gt=plant_count_gt,
            )


# ===========================================================================
# Helpers — cfg adapters
# ===========================================================================


def _base_cfg_for(tiny_cfg: dict[str, Any], data_root: Path) -> dict[str, Any]:
    """Translate the shared ``tiny_cfg`` to the per-script cfg shape.

    The training scripts use ``data_root`` + ``lr``; the brief's tiny_cfg
    uses ``data_dir`` + ``learning_rate``. We translate here and drop
    ``num_workers=0`` so the loader is in-process (Windows + CPU + tiny
    data — multi-worker is needless overhead and a Windows pickling risk).
    """
    return {
        **tiny_cfg,
        "data_root": str(data_root),
        "lr": tiny_cfg["learning_rate"],
        "num_workers": 0,
        # Disable AMP — these tests are CPU-only.
        "mixed_precision": False,
    }


# ===========================================================================
# Warnings hygiene
# ===========================================================================


@pytest.fixture(autouse=True)
def _silence_amp_deprecations():
    """Agriculture scripts still call the legacy ``torch.cuda.amp`` API.

    These emit ``FutureWarning`` / ``DeprecationWarning`` on import-and-use.
    Filter them locally so the smoke-test output stays readable; the
    Section N static test already covers the cfg-pattern correctness.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=FutureWarning)
        warnings.simplefilter("ignore", category=DeprecationWarning)
        warnings.simplefilter("ignore", category=UserWarning)
        yield


# ===========================================================================
# 1. Solar hotspot — Option A
# ===========================================================================


def _solar_data_root(tmp_path: Path) -> Path:
    root = tmp_path / "solar_data"
    _write_segmentation_tiles(
        root,
        image_shape=(_TINY_H, _TINY_W),
        mask_shape=(_TINY_H, _TINY_W),
    )
    return root


def _solar_cfg(tiny_cfg: dict[str, Any], tmp_path: Path) -> dict[str, Any]:
    return _base_cfg_for(tiny_cfg, _solar_data_root(tmp_path))


def _patch_solar_checkpoint_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    """Redirect the module-global CHECKPOINT_DIR to tmp_path so the smoke
    test does not clobber the real ``ml/training/solar/thermal/checkpoints/``.
    """
    import ml.training.solar.thermal.hotspot_train as mod

    ckpt = tmp_path / "solar_ckpt"
    monkeypatch.setattr(mod, "CHECKPOINT_DIR", ckpt)
    return ckpt


def test_smoke_solar_hotspot(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    """train() runs 1 mini-epoch on tiny on-disk tiles (Option A).

    Verifies the SolarHotspotDataset npz-per-tile loader composes
    end-to-end with HotspotUNet + focal_tversky_loss + AdamW. CHECKPOINT_DIR
    is redirected to tmp_path so the existing checkpoints under
    ``ml/training/solar/thermal/checkpoints/`` are not clobbered.
    """
    import ml.training.solar.thermal.hotspot_train as mod

    ckpt = _patch_solar_checkpoint_dir(monkeypatch, tmp_path)
    cfg = _solar_cfg(tiny_cfg, tmp_path)
    mod.train(cfg)
    assert (ckpt / "epoch_0000.pt").is_file(), (
        "solar hotspot smoke: epoch_0000.pt was not written"
    )


def test_smoke_solar_hotspot_wandb_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    """use_wandb=True invokes wandb.init with the configured project."""
    import ml.training.solar.thermal.hotspot_train as mod

    _patch_solar_checkpoint_dir(monkeypatch, tmp_path)
    wandb_stub, _mlflow_stub = stub_wandb_mlflow
    cfg = {**_solar_cfg(tiny_cfg, tmp_path), "use_wandb": True,
           "wandb_project": "test-tnv-solar"}
    mod.train(cfg)
    assert wandb_stub.init.called, "use_wandb=True must invoke wandb.init"
    init_kwargs = wandb_stub.init.call_args.kwargs
    assert init_kwargs.get("project") == "test-tnv-solar"


def test_smoke_solar_hotspot_mlflow_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    """use_mlflow=True invokes set_tracking_uri + start_run + log_metric."""
    import ml.training.solar.thermal.hotspot_train as mod

    _patch_solar_checkpoint_dir(monkeypatch, tmp_path)
    _wandb_stub, mlflow_stub = stub_wandb_mlflow
    cfg = {**_solar_cfg(tiny_cfg, tmp_path), "use_mlflow": True,
           "mlflow_uri": "http://test-mlflow"}
    mod.train(cfg)
    mlflow_stub.set_tracking_uri.assert_called_with("http://test-mlflow")
    assert mlflow_stub.start_run.called
    assert mlflow_stub.log_metric.called


# ===========================================================================
# 2. Methane OGI — Option A
# ===========================================================================


def _methane_data_root(tmp_path: Path) -> Path:
    root = tmp_path / "methane_data"
    _write_segmentation_tiles(
        root,
        image_shape=(_TINY_H, _TINY_W),
        mask_shape=(_TINY_H, _TINY_W),
    )
    return root


def _methane_cfg(tiny_cfg: dict[str, Any], tmp_path: Path) -> dict[str, Any]:
    return _base_cfg_for(tiny_cfg, _methane_data_root(tmp_path))


def _patch_methane_checkpoint_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    import ml.training.oil_gas.methane.ogi_train as mod

    ckpt = tmp_path / "methane_ckpt"
    monkeypatch.setattr(mod, "CHECKPOINT_DIR", ckpt)
    return ckpt


def test_smoke_methane_ogi(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    """train() runs 1 mini-epoch on tiny OGI tiles (Option A)."""
    import ml.training.oil_gas.methane.ogi_train as mod

    ckpt = _patch_methane_checkpoint_dir(monkeypatch, tmp_path)
    cfg = _methane_cfg(tiny_cfg, tmp_path)
    mod.train(cfg)
    assert (ckpt / "epoch_0000.pt").is_file()


def test_smoke_methane_ogi_wandb_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    import ml.training.oil_gas.methane.ogi_train as mod

    _patch_methane_checkpoint_dir(monkeypatch, tmp_path)
    wandb_stub, _ = stub_wandb_mlflow
    cfg = {**_methane_cfg(tiny_cfg, tmp_path), "use_wandb": True,
           "wandb_project": "test-tnv-methane"}
    mod.train(cfg)
    assert wandb_stub.init.called
    assert wandb_stub.init.call_args.kwargs.get("project") == "test-tnv-methane"


def test_smoke_methane_ogi_mlflow_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    import ml.training.oil_gas.methane.ogi_train as mod

    _patch_methane_checkpoint_dir(monkeypatch, tmp_path)
    _, mlflow_stub = stub_wandb_mlflow
    cfg = {**_methane_cfg(tiny_cfg, tmp_path), "use_mlflow": True,
           "mlflow_uri": "http://test-mlflow-methane"}
    mod.train(cfg)
    mlflow_stub.set_tracking_uri.assert_called_with("http://test-mlflow-methane")
    assert mlflow_stub.start_run.called


# ===========================================================================
# 3. Substation component classifier — Option A
# ===========================================================================


def _substation_component_data_root(tmp_path: Path) -> Path:
    root = tmp_path / "subcomp_data"
    _write_component_classifier_crops(root)
    return root


def _substation_component_cfg(
    tiny_cfg: dict[str, Any], tmp_path: Path
) -> dict[str, Any]:
    cfg = _base_cfg_for(tiny_cfg, _substation_component_data_root(tmp_path))
    cfg["in_channels"] = 1   # ComponentClassifier reads thermal-mono crops
    return cfg


def _patch_substation_component_checkpoint_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    import ml.training.substation.component_classifier_train as mod

    ckpt = tmp_path / "subcomp_ckpt"
    monkeypatch.setattr(mod, "CHECKPOINT_DIR", ckpt)
    return ckpt


def test_smoke_substation_component(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    """train() runs 1 mini-epoch on tiny classification crops (Option A)."""
    import ml.training.substation.component_classifier_train as mod

    ckpt = _patch_substation_component_checkpoint_dir(monkeypatch, tmp_path)
    cfg = _substation_component_cfg(tiny_cfg, tmp_path)
    mod.train(cfg)
    assert (ckpt / "epoch_0000.pt").is_file()


def test_smoke_substation_component_wandb_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    import ml.training.substation.component_classifier_train as mod

    _patch_substation_component_checkpoint_dir(monkeypatch, tmp_path)
    wandb_stub, _ = stub_wandb_mlflow
    cfg = {**_substation_component_cfg(tiny_cfg, tmp_path),
           "use_wandb": True, "wandb_project": "test-tnv-subcomp"}
    mod.train(cfg)
    assert wandb_stub.init.called
    assert wandb_stub.init.call_args.kwargs.get("project") == "test-tnv-subcomp"


def test_smoke_substation_component_mlflow_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    import ml.training.substation.component_classifier_train as mod

    _patch_substation_component_checkpoint_dir(monkeypatch, tmp_path)
    _, mlflow_stub = stub_wandb_mlflow
    cfg = {**_substation_component_cfg(tiny_cfg, tmp_path),
           "use_mlflow": True, "mlflow_uri": "http://test-mlflow-subcomp"}
    mod.train(cfg)
    mlflow_stub.set_tracking_uri.assert_called_with("http://test-mlflow-subcomp")
    assert mlflow_stub.start_run.called


# ===========================================================================
# 4. Substation thermal-anomaly bias-correction — Option A (ADR-0002)
# ===========================================================================
#
# As of 2026-05-23 the real `SubstationThermalAnomalyDataset` consumes
# `features` + `target` + `severity_class_id` .npz tiles per ADR-0002.
# The smoke test writes ULTRA-small (4 train + 2 val, FEATURE_DIM = 19)
# tiles that match the on-disk shape produced by
# `scripts/generate_substation_thermal_anomaly_synthetic_dataset.py`.


def _substation_thermal_anomaly_data_root(tmp_path: Path) -> Path:
    root = tmp_path / "subthermal_data"
    _write_substation_thermal_anomaly_tiles(root)
    return root


def _patch_substation_thermal_anomaly_checkpoint_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    import ml.training.substation.thermal_anomaly_train as mod

    ckpt = tmp_path / "subthermal_ckpt"
    monkeypatch.setattr(mod, "CHECKPOINT_DIR", ckpt)
    return ckpt


def _substation_thermal_anomaly_cfg(
    tiny_cfg: dict[str, Any], tmp_path: Path
) -> dict[str, Any]:
    return _base_cfg_for(
        tiny_cfg, _substation_thermal_anomaly_data_root(tmp_path)
    )


def test_smoke_substation_thermal_anomaly(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    """Option A: real Dataset on tiny on-disk tiles (ADR-0002 format)."""
    import ml.training.substation.thermal_anomaly_train as mod

    ckpt = _patch_substation_thermal_anomaly_checkpoint_dir(monkeypatch, tmp_path)
    cfg = _substation_thermal_anomaly_cfg(tiny_cfg, tmp_path)
    mod.train(cfg)
    assert (ckpt / "epoch_0000.pt").is_file()


def test_smoke_substation_thermal_anomaly_wandb_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    import ml.training.substation.thermal_anomaly_train as mod

    _patch_substation_thermal_anomaly_checkpoint_dir(monkeypatch, tmp_path)
    wandb_stub, _ = stub_wandb_mlflow
    cfg = {**_substation_thermal_anomaly_cfg(tiny_cfg, tmp_path),
           "use_wandb": True, "wandb_project": "test-tnv-subthermal"}
    mod.train(cfg)
    assert wandb_stub.init.called
    assert wandb_stub.init.call_args.kwargs.get("project") == "test-tnv-subthermal"


def test_smoke_substation_thermal_anomaly_mlflow_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path, monkeypatch
):
    import ml.training.substation.thermal_anomaly_train as mod

    _patch_substation_thermal_anomaly_checkpoint_dir(monkeypatch, tmp_path)
    _, mlflow_stub = stub_wandb_mlflow
    cfg = {**_substation_thermal_anomaly_cfg(tiny_cfg, tmp_path),
           "use_mlflow": True, "mlflow_uri": "http://test-mlflow-subthermal"}
    mod.train(cfg)
    mlflow_stub.set_tracking_uri.assert_called_with("http://test-mlflow-subthermal")
    assert mlflow_stub.start_run.called


# ===========================================================================
# 5. Agriculture crop stress — Option A
# ===========================================================================


def _crop_stress_data_root(tmp_path: Path) -> Path:
    """Crop-stress tiles: (5,H,W) float32 ``input`` + (H,W) uint8 ``target``
    in [0,3].
    """
    root = tmp_path / "cropstress_data"
    _write_segmentation_tiles(
        root,
        image_shape=(5, _TINY_H, _TINY_W),
        mask_shape=(_TINY_H, _TINY_W),
        image_key="input",
        mask_key="target",
        mask_max=3,
    )
    return root


def _crop_stress_cfg(
    tiny_cfg: dict[str, Any], tmp_path: Path
) -> dict[str, Any]:
    cfg = _base_cfg_for(tiny_cfg, _crop_stress_data_root(tmp_path))
    # crop_stress reads cfg["checkpoint_dir"] (no module-global override
    # needed); keep base_channels tiny so the forward pass is cheap.
    cfg["base_channels"] = 8
    cfg["in_channels"] = 5
    return cfg


def test_smoke_agriculture_crop_stress(
    tiny_cfg, stub_wandb_mlflow, tmp_path
):
    """train() runs 1 mini-epoch on tiny multispectral tiles (Option A).

    Unlike solar / methane / substation, the crop-stress script honours
    ``cfg["checkpoint_dir"]`` so no module-global monkeypatch is required.
    """
    import ml.training.agriculture.crop_stress_train as mod

    cfg = _crop_stress_cfg(tiny_cfg, tmp_path)
    mod.train(cfg)
    # crop_stress writes "epoch_000.pt" (zero-padded to 3, not 4).
    assert (Path(cfg["checkpoint_dir"]) / "epoch_000.pt").is_file()


def test_smoke_agriculture_crop_stress_wandb_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path
):
    import ml.training.agriculture.crop_stress_train as mod

    wandb_stub, _ = stub_wandb_mlflow
    cfg = {**_crop_stress_cfg(tiny_cfg, tmp_path),
           "use_wandb": True, "wandb_project": "test-tnv-crop-stress"}
    mod.train(cfg)
    assert wandb_stub.init.called
    assert wandb_stub.init.call_args.kwargs.get("project") == "test-tnv-crop-stress"


def test_smoke_agriculture_crop_stress_mlflow_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path
):
    import ml.training.agriculture.crop_stress_train as mod

    _, mlflow_stub = stub_wandb_mlflow
    cfg = {**_crop_stress_cfg(tiny_cfg, tmp_path),
           "use_mlflow": True, "mlflow_uri": "http://test-mlflow-crop"}
    mod.train(cfg)
    mlflow_stub.set_tracking_uri.assert_called_with("http://test-mlflow-crop")
    assert mlflow_stub.start_run.called


# ---------------------------------------------------------------------------
# 5b. Agriculture crop_stress backward-compat bridge
# ---------------------------------------------------------------------------


def test_smoke_agriculture_crop_stress_old_style_cfg_warns(
    tiny_cfg, stub_wandb_mlflow, tmp_path, caplog
):
    """Old-style implicit opt-in (mlflow_uri without use_mlflow) MUST
    fire the deprecation warning AND still invoke mlflow.

    This guards the agriculture-only backward-compatibility bridge added
    in the thirty-second follow-up; the bridge is scheduled for removal
    after 2026-Q4.
    """
    import ml.training.agriculture.crop_stress_train as mod

    cfg = _crop_stress_cfg(tiny_cfg, tmp_path)
    cfg["mlflow_uri"] = "http://legacy-mlflow"
    cfg.pop("use_mlflow", None)

    _, mlflow_stub = stub_wandb_mlflow
    with caplog.at_level(logging.WARNING, logger="ml.training.agriculture.crop_stress_train"):
        mod.train(cfg)

    # Deprecation warning emitted with the expected text.
    warn_msgs = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("[deprecated]" in m and "mlflow_uri" in m for m in warn_msgs), (
        f"expected '[deprecated] ... mlflow_uri ...' WARNING; got: {warn_msgs!r}"
    )
    # Implicit opt-in still invokes mlflow.
    mlflow_stub.set_tracking_uri.assert_called_with("http://legacy-mlflow")
    assert mlflow_stub.start_run.called


# ===========================================================================
# 6. Agriculture plant counter — Option A (ADR-0003)
# ===========================================================================
#
# As of 2026-05-23 the real `PlantCountDataset` consumes
# `input` + `density` + `plant_count_gt` .npz tiles per ADR-0003. The
# smoke test writes ULTRA-small (4 train + 2 val, 32x32) tiles matching
# the on-disk shape produced by
# `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`.


def _plant_counter_data_root(tmp_path: Path) -> Path:
    root = tmp_path / "plantcount_data"
    _write_plant_counter_tiles(root)
    return root


def _plant_counter_cfg(
    tiny_cfg: dict[str, Any], tmp_path: Path
) -> dict[str, Any]:
    cfg = _base_cfg_for(tiny_cfg, _plant_counter_data_root(tmp_path))
    cfg["base_channels"] = 8
    cfg["in_channels"] = 3
    return cfg


def test_smoke_agriculture_plant_counter(
    tiny_cfg, stub_wandb_mlflow, tmp_path
):
    """Option A: real Dataset on tiny on-disk tiles (ADR-0003 format).

    The plant-counter loop honours ``cfg["checkpoint_dir"]`` so no
    module-global override is needed.
    """
    import ml.training.agriculture.plant_counter_train as mod

    cfg = _plant_counter_cfg(tiny_cfg, tmp_path)
    mod.train(cfg)
    assert (Path(cfg["checkpoint_dir"]) / "epoch_000.pt").is_file()


def test_smoke_agriculture_plant_counter_wandb_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path
):
    import ml.training.agriculture.plant_counter_train as mod

    wandb_stub, _ = stub_wandb_mlflow
    cfg = {**_plant_counter_cfg(tiny_cfg, tmp_path),
           "use_wandb": True, "wandb_project": "test-tnv-plant-counter"}
    mod.train(cfg)
    assert wandb_stub.init.called
    assert wandb_stub.init.call_args.kwargs.get("project") == "test-tnv-plant-counter"


def test_smoke_agriculture_plant_counter_mlflow_on(
    tiny_cfg, stub_wandb_mlflow, tmp_path
):
    import ml.training.agriculture.plant_counter_train as mod

    _, mlflow_stub = stub_wandb_mlflow
    cfg = {**_plant_counter_cfg(tiny_cfg, tmp_path),
           "use_mlflow": True, "mlflow_uri": "http://test-mlflow-plant"}
    mod.train(cfg)
    mlflow_stub.set_tracking_uri.assert_called_with("http://test-mlflow-plant")
    assert mlflow_stub.start_run.called


# ---------------------------------------------------------------------------
# 6b. Agriculture plant_counter backward-compat bridge
# ---------------------------------------------------------------------------


def test_smoke_agriculture_plant_counter_old_style_cfg_warns(
    tiny_cfg, stub_wandb_mlflow, tmp_path, caplog
):
    """Old-style implicit opt-in (mlflow_uri without use_mlflow) fires the
    deprecation warning AND still invokes mlflow.

    Mirrors `test_smoke_agriculture_crop_stress_old_style_cfg_warns` for
    the second agriculture script.
    """
    import ml.training.agriculture.plant_counter_train as mod

    cfg = _plant_counter_cfg(tiny_cfg, tmp_path)
    cfg["mlflow_uri"] = "http://legacy-mlflow"
    cfg.pop("use_mlflow", None)

    _, mlflow_stub = stub_wandb_mlflow
    with caplog.at_level(logging.WARNING, logger="ml.training.agriculture.plant_counter_train"):
        mod.train(cfg)

    warn_msgs = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("[deprecated]" in m and "mlflow_uri" in m for m in warn_msgs), (
        f"expected '[deprecated] ... mlflow_uri ...' WARNING; got: {warn_msgs!r}"
    )
    mlflow_stub.set_tracking_uri.assert_called_with("http://legacy-mlflow")
    assert mlflow_stub.start_run.called


# ===========================================================================
# 7. Agriculture point-plant counter — sibling head (PointPlantCounter)
# ===========================================================================
#
# The new per-instance point-detection sibling lands 2026-05-24 with a
# Hungarian-matching loss. Density-map PlantCounter stays canonical until
# this sibling beats count_mae=1.130. The smoke tests below exercise:
#   * model construction with a tiny n_query (10) so the test stays fast
#   * forward shape (xy + scores) on a random 32x32 tensor
#   * one training step with the Hungarian loss decreases the loss across 5 steps
#
# Per the brief: tiny in-memory points dataset, Option B style monkeypatch
# (no on-disk tiles), <1 s per test.


def test_point_plant_counter_smoke_init():
    """PointPlantCounter constructs with a tiny query count."""
    from ml.inference.agriculture.models.plant_counter_points import (
        PointPlantCounter,
    )

    model = PointPlantCounter(
        in_channels=3, base_channels=8, n_query=10, d_query=16, n_heads=2,
    )
    assert model.n_query == 10
    assert model.d_query == 16
    # query_embed shape sanity
    assert model.query_embed.shape == (10, 16)


def test_point_plant_counter_smoke_forward():
    """Forward pass yields xy + scores of the documented shapes."""
    from ml.inference.agriculture.models.plant_counter_points import (
        PointPlantCounter,
    )

    model = PointPlantCounter(
        in_channels=3, base_channels=8, n_query=10, d_query=16, n_heads=2,
    )
    x = torch.randn(2, 3, 32, 32)
    out = model(x)
    assert "xy" in out and "scores" in out and "score_logits" in out
    assert out["xy"].shape == (2, 10, 2)
    assert out["scores"].shape == (2, 10)
    # xy in [0, W) / [0, H) — for a 32x32 tile.
    assert float(out["xy"][..., 0].min()) >= 0.0
    assert float(out["xy"][..., 0].max()) < 32.0
    assert float(out["xy"][..., 1].min()) >= 0.0
    assert float(out["xy"][..., 1].max()) < 32.0
    # scores in [0, 1].
    assert float(out["scores"].min()) >= 0.0
    assert float(out["scores"].max()) <= 1.0


def test_point_plant_counter_smoke_train_one_step():
    """One step of Hungarian-matching training reduces loss over 5 steps.

    Option B style: in-memory batch (no on-disk tiles). Verifies the
    Hungarian loss + scipy.optimize.linear_sum_assignment + the model's
    autograd path all compose end-to-end.
    """
    from ml.inference.agriculture.models.plant_counter_points import (
        PointPlantCounter,
    )
    from scripts.train_agriculture_plant_counter_points_gwhd import (
        collate_points,
        hungarian_loss,
    )

    torch.manual_seed(0)
    model = PointPlantCounter(
        in_channels=3, base_channels=8, n_query=20, d_query=16, n_heads=2,
    )
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3)

    # Fixed batch: two tiles, three ground-truth points each.
    rgb = torch.randn(3, 32, 32)
    gt = torch.tensor([[5.0, 6.0], [10.0, 20.0], [25.0, 15.0]],
                      dtype=torch.float32)
    items = [
        {"input": rgb.clone(), "points": gt.clone(),
         "n_points": torch.tensor(3, dtype=torch.int64)}
        for _ in range(2)
    ]
    batch = collate_points(items)

    losses: list[float] = []
    for _ in range(5):
        out = model(batch["input"])
        loss, _components = hungarian_loss(
            out["xy"], out["scores"], out["score_logits"],
            batch["points"], batch["mask"], batch["n_points"],
        )
        opt.zero_grad()
        loss.backward()
        opt.step()
        losses.append(float(loss.item()))

    assert losses[-1] < losses[0], (
        f"Hungarian-loss training did not decrease loss across 5 steps: "
        f"{losses!r}"
    )
