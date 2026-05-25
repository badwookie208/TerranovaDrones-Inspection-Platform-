"""
Generate a synthetic substation thermal-anomaly bias-correction dataset.

The model under training is ``ThermalAnomalyBiasCorrectionHead`` — a tiny
linear bias-correction head that ingests a per-component-pair feature
vector and emits a corrected ``delta_t_phase_c`` scalar. The
rule-based ``ThermalAnomalyDetector`` then buckets the corrected ΔT into
the NETA Table 100.18 fused four-tier severity (``monitor`` / ``minor``
/ ``major`` / ``critical``) — see
``ml/inference/substation/config.py`` and
``ml/inference/substation/models/thermal_anomaly_detector.py``.

The goal of this dataset is NOT a production-ready bias-correction
model; it is to give the training pipeline real-shape inputs so a
``thermal_anomaly_bias-0.1.0-candidate`` checkpoint can be produced as
proof that ``ml/training/substation/thermal_anomaly_train.py`` composes
end-to-end. The path past ``-candidate`` requires real utility O&M
records keyed by bay + date + SCADA load context — gated by
utility data-sharing agreements per the model card and ADR.

Per-sample feature contract (matches ``ThermalAnomalyBiasCorrectionHead.FEATURE_DIM = 19``)
----------------------------------------------------------------------------------------
The 19-feature vector is laid out as five contiguous blocks:

  * indices 0..4   — raw scalar thermal + ambient + load values:
      0 raw_delta_t_phase_c
      1 peak_temp_c
      2 phase_reference_temp_c
      3 ambient_air_c
      4 load_percent (None encoded as 0.0)
  * indices 5..8   — inspection_load_class one-hot, 4 classes:
      ``("unknown", "off_peak", "shoulder", "peak")``
  * indices 9..18  — component_class one-hot, 10 classes (matches
                     ``ComponentClassifier.CLASS_NAMES`` order):
      ``("bushing", "ct_pt", "breaker", "disconnect_switch",
         "transformer_radiator", "transformer_tank", "insulator",
         "conductor", "arrester", "unknown")``

This is the head's documented FEATURE_DIM = 5 + 4 + 10 = 19.

Per-sample target
-----------------
* ``target`` — float32 scalar; the **ground-truth** corrected
  ``delta_t_phase_c`` the head should regress toward. For the synthetic
  generator the GT = raw_delta_t_phase_c since there is no
  systematic-bias signal to learn (synthetic ε is perfect, phase-ref
  selection is perfect). A real-data run will swap this for the
  operator-confirmed ΔT_phase from utility O&M records.

Also written per-sample for QC + future loss reweighting:

* ``severity_class_id`` — int64 scalar in [0..4] matching the NETA Table
  100.18 fused bins:
      0 = none     (ΔT < 1 °C)
      1 = monitor  (1 ≤ ΔT ≤ 3 °C)
      2 = minor    (4 ≤ ΔT ≤ 14 °C)
      3 = major    (15 ≤ ΔT ≤ 39 °C)
      4 = critical (ΔT ≥ 40 °C)

  Cross-reference: ``ml/inference/substation/config.py``
  ``NETA_SEVERITY_TIERS``. The training script today uses MSE on the
  scalar ΔT target — the ``severity_class_id`` is QC metadata; a future
  focal-tversky-α=0.7 reweighting can promote the critical / major tiers
  per the brief without changing the regression objective.

Class-conditional value ranges (loosely calibrated to NETA Table 100.18
phase-comparison frame at >=30% load)
----------------------------------------------------------------------
* ``none``     ΔT 0.0-0.9 °C ;   peak ~ambient + 0-2 °C ;     load 30-100 %
* ``monitor``  ΔT 1.0-3.0 °C ;   peak ~ambient + 5-10 °C ;    load 30-100 %
* ``minor``    ΔT 4.0-14.0 °C ;  peak ~ambient + 10-25 °C ;   load 50-100 %
* ``major``    ΔT 15.0-39.0 °C ; peak ~ambient + 25-60 °C ;   load 70-100 %
* ``critical`` ΔT >=40.0 °C ;    peak ≥ 80 °C ;               load 80-100 %

(``peak`` is generated to be self-consistent with ΔT_phase and
phase_reference; ambient_air_c is drawn from a realistic 5-30 °C range
independent of ΔT.)

Class imbalance (modelled on real substation O&M punch-list statistics)
-----------------------------------------------------------------------
Severity-class distribution per the brief — majority none / monitor,
rare critical:

  none     45 %
  monitor  30 %
  minor    15 %
  major     7 %
  critical  3 %

Output structure::

    ml/training/substation/data/thermal_anomaly_synthetic_v1/
        train/
            tile_00000.npz       # "features" + "target" + "severity_class_id"
            ...
        val/
            tile_00000.npz
            ...
        MANIFEST.json

Run::

    python scripts/generate_substation_thermal_anomaly_synthetic_dataset.py

See also:
* ADR ``docs/adr/ADR-0002-substation-thermal-anomaly-dataset-format.md``
* Model card ``ml/cards/substation/thermal_anomaly_detector.md``
* Inference head ``ml/inference/substation/models/thermal_anomaly_detector.py``
* Training scaffold ``ml/training/substation/thermal_anomaly_train.py``
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

GENERATOR_VERSION = "thermal_anomaly_synthetic_v1"
SEED = 42
N_TRAIN = 800
N_VAL = 200

# ---- FEATURE_DIM layout (must match ThermalAnomalyBiasCorrectionHead.FEATURE_DIM = 19)
FEATURE_DIM = 19

# Inspection-load classes (4-way one-hot at feature indices 5..8).
INSPECTION_LOAD_CLASSES: tuple[str, ...] = (
    "unknown",
    "off_peak",
    "shoulder",
    "peak",
)

# Component classes (10-way one-hot at feature indices 9..18).
# Order matches ComponentClassifier.CLASS_NAMES.
COMPONENT_CLASSES: tuple[str, ...] = (
    "bushing",
    "ct_pt",
    "breaker",
    "disconnect_switch",
    "transformer_radiator",
    "transformer_tank",
    "insulator",
    "conductor",
    "arrester",
    "unknown",
)

# ---- NETA Table 100.18 fused four-tier boundaries (must match
# NETA_SEVERITY_TIERS in ml/inference/substation/config.py).
SEVERITY_CLASSES: tuple[str, ...] = ("none", "monitor", "minor", "major", "critical")
SEVERITY_CLASS_INDEX: dict[str, int] = {n: i for i, n in enumerate(SEVERITY_CLASSES)}

# ΔT_phase range per severity class (inclusive lower, exclusive upper)
# anchored to NETA boundaries; "none" is sub-monitor.
DELTA_T_RANGES_C: dict[str, tuple[float, float]] = {
    "none":     (0.0, 1.0),
    "monitor":  (1.0, 3.0001),
    "minor":    (4.0, 14.0001),
    "major":    (15.0, 39.0001),
    "critical": (40.0, 80.0),   # upper plausibility ceiling; physical defects do not exceed ~80 °C ΔT
}

# Realistic class imbalance (sums to 1.0).
CLASS_PROBABILITIES: dict[str, float] = {
    "none":     0.45,
    "monitor":  0.30,
    "minor":    0.15,
    "major":    0.07,
    "critical": 0.03,
}

# Load-percent floor per severity class (NETA reference is >=30 %).
LOAD_FLOOR_PER_CLASS: dict[str, float] = {
    "none":     30.0,
    "monitor":  30.0,
    "minor":    50.0,
    "major":    70.0,
    "critical": 80.0,
}

# Peak-temp-vs-ambient delta range per severity class (a coarse rule of
# thumb consistent with the NETA phase-comparison thresholds; the peak
# is then back-derived to keep raw_delta_t_phase_c self-consistent).
PEAK_VS_AMBIENT_RANGE_C: dict[str, tuple[float, float]] = {
    "none":     (0.0, 2.0),
    "monitor":  (5.0, 10.0),
    "minor":    (10.0, 25.0),
    "major":    (25.0, 60.0),
    "critical": (60.0, 80.0),
}

AMBIENT_AIR_RANGE_C: tuple[float, float] = (5.0, 30.0)

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = (
    REPO_ROOT / "ml" / "training" / "substation" / "data" / GENERATOR_VERSION
)


def _draw_severity(rng: np.random.Generator) -> str:
    keys = list(CLASS_PROBABILITIES.keys())
    probs = np.array([CLASS_PROBABILITIES[k] for k in keys], dtype=np.float64)
    probs = probs / probs.sum()
    idx = int(rng.choice(len(keys), p=probs))
    return keys[idx]


def _draw_inspection_load_class(rng: np.random.Generator, severity: str) -> str:
    # For "none"/"monitor" allow off_peak / shoulder more freely; for the
    # higher tiers bias toward peak (defects are more likely to be flagged
    # when the equipment is under load).
    if severity in ("major", "critical"):
        weights = np.array([0.0, 0.05, 0.20, 0.75])
    elif severity == "minor":
        weights = np.array([0.0, 0.15, 0.35, 0.50])
    else:
        weights = np.array([0.05, 0.30, 0.35, 0.30])
    weights = weights / weights.sum()
    idx = int(rng.choice(len(INSPECTION_LOAD_CLASSES), p=weights))
    return INSPECTION_LOAD_CLASSES[idx]


def _draw_component_class(rng: np.random.Generator) -> str:
    # Roughly uniform across the 10 classes; "unknown" is rare (most
    # operator-confirmed bias-correction GT comes from named components).
    weights = np.array([0.13, 0.10, 0.12, 0.12, 0.10, 0.10, 0.12, 0.10, 0.10, 0.01])
    weights = weights / weights.sum()
    idx = int(rng.choice(len(COMPONENT_CLASSES), p=weights))
    return COMPONENT_CLASSES[idx]


def _generate_sample(
    rng: np.random.Generator,
) -> tuple[np.ndarray, float, int]:
    """Return (features[19], target_delta_t_phase_c, severity_class_id)."""
    severity = _draw_severity(rng)
    severity_class_id = SEVERITY_CLASS_INDEX[severity]

    # Draw raw ΔT_phase within the severity class's NETA range.
    dt_lo, dt_hi = DELTA_T_RANGES_C[severity]
    raw_delta_t_phase_c = float(rng.uniform(dt_lo, dt_hi))

    # Draw ambient + peak self-consistently: peak ~ ambient + (per-class
    # ambient-delta band). phase_reference = peak - raw_delta_t_phase_c.
    ambient_air_c = float(rng.uniform(*AMBIENT_AIR_RANGE_C))
    pva_lo, pva_hi = PEAK_VS_AMBIENT_RANGE_C[severity]
    peak_vs_ambient_c = float(rng.uniform(pva_lo, pva_hi))
    peak_temp_c = ambient_air_c + peak_vs_ambient_c
    # For "critical" the brief asks peak >= 80 °C; enforce a floor.
    if severity == "critical":
        peak_temp_c = max(peak_temp_c, 80.0)
    phase_reference_temp_c = peak_temp_c - raw_delta_t_phase_c

    # Draw load_percent above the class-specific NETA floor.
    load_floor = LOAD_FLOOR_PER_CLASS[severity]
    load_percent = float(rng.uniform(load_floor, 100.0))

    # Inspection_load_class — biased by severity.
    inspection_load_class = _draw_inspection_load_class(rng, severity)
    inspection_load_idx = INSPECTION_LOAD_CLASSES.index(inspection_load_class)

    # Component class — roughly uniform.
    component_class = _draw_component_class(rng)
    component_idx = COMPONENT_CLASSES.index(component_class)

    # Assemble 19-feature vector.
    feats = np.zeros(FEATURE_DIM, dtype=np.float32)
    feats[0] = raw_delta_t_phase_c
    feats[1] = peak_temp_c
    feats[2] = phase_reference_temp_c
    feats[3] = ambient_air_c
    feats[4] = load_percent
    # inspection_load_class one-hot at indices 5..8
    feats[5 + inspection_load_idx] = 1.0
    # component_class one-hot at indices 9..18
    feats[9 + component_idx] = 1.0

    # GT corrected delta_t_phase_c. For synthetic data we have no
    # systematic ε / phase-ref bias to learn — GT == raw input. A small
    # Gaussian jitter (N(0, 0.05)) is added so the MSE objective is not
    # trivially zero; the head will still converge to the identity (good
    # behaviour for synthetic; a real-data run will see a non-trivial
    # systematic correction).
    jitter = float(rng.normal(0.0, 0.05))
    target_delta_t_phase_c = raw_delta_t_phase_c + jitter

    return feats, target_delta_t_phase_c, severity_class_id


def _write_split(
    rng: np.random.Generator, split: str, n: int
) -> dict[str, int]:
    split_dir = DATA_ROOT / split
    split_dir.mkdir(parents=True, exist_ok=True)
    severity_counts: dict[str, int] = {n_: 0 for n_ in SEVERITY_CLASSES}
    for i in range(n):
        feats, target_dt, severity_class_id = _generate_sample(rng)
        np.savez_compressed(
            split_dir / f"tile_{i:05d}.npz",
            features=feats,
            target=np.float32(target_dt),
            severity_class_id=np.int64(severity_class_id),
        )
        severity_counts[SEVERITY_CLASSES[severity_class_id]] += 1
    return severity_counts


def main() -> int:
    rng = np.random.default_rng(SEED)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic substation thermal-anomaly dataset at {DATA_ROOT}")
    print(
        f"  seed={SEED}, feature_dim={FEATURE_DIM}, train={N_TRAIN}, val={N_VAL}"
    )
    train_counts = _write_split(rng, "train", N_TRAIN)
    val_counts = _write_split(rng, "val", N_VAL)

    n_train = sum(train_counts.values())
    n_val = sum(val_counts.values())
    train_frac = {k: round(v / max(n_train, 1), 4) for k, v in train_counts.items()}
    val_frac = {k: round(v / max(n_val, 1), 4) for k, v in val_counts.items()}

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "feature_dim": FEATURE_DIM,
        "feature_layout": {
            "0": "raw_delta_t_phase_c",
            "1": "peak_temp_c",
            "2": "phase_reference_temp_c",
            "3": "ambient_air_c",
            "4": "load_percent (None -> 0.0)",
            "5-8": "inspection_load_class one-hot",
            "9-18": "component_class one-hot",
        },
        "inspection_load_classes": list(INSPECTION_LOAD_CLASSES),
        "component_classes": list(COMPONENT_CLASSES),
        "severity_classes": list(SEVERITY_CLASSES),
        "severity_class_index": SEVERITY_CLASS_INDEX,
        "delta_t_ranges_c_per_severity": {
            k: list(v) for k, v in DELTA_T_RANGES_C.items()
        },
        "peak_vs_ambient_range_c_per_severity": {
            k: list(v) for k, v in PEAK_VS_AMBIENT_RANGE_C.items()
        },
        "load_floor_per_severity": LOAD_FLOOR_PER_CLASS,
        "class_probabilities": CLASS_PROBABILITIES,
        "n_train": N_TRAIN,
        "n_val": N_VAL,
        "train_severity_counts": train_counts,
        "val_severity_counts": val_counts,
        "train_severity_fractions": train_frac,
        "val_severity_fractions": val_frac,
        "note": (
            "Synthetic feature vectors for the ThermalAnomalyBiasCorrectionHead "
            "(FEATURE_DIM = 19). Target is the corrected delta_t_phase_c; the "
            "synthetic GT is the raw value + small Gaussian jitter (no real "
            "ε / phase-ref bias to learn). severity_class_id is written per "
            "sample as QC metadata + future class-imbalance reweighting "
            "input; the train loop today is MSE on the scalar target. "
            "Production deployment requires real utility O&M records keyed by "
            "bay + date + SCADA load context — see ADR-0002 and "
            "ml/cards/substation/thermal_anomaly_detector.md."
        ),
    }
    (DATA_ROOT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print("Done.")
    print(f"  train severity fractions: {train_frac}")
    print(f"  val severity fractions:   {val_frac}")
    print(f"  manifest: {DATA_ROOT / 'MANIFEST.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
