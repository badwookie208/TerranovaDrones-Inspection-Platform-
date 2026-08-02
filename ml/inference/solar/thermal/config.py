from __future__ import annotations

"""
Configuration constants for solar PV thermal detection heads.

IEC thresholds bridge
---------------------
The IEC TS 62446-3 anomaly-class ΔT thresholds live in
``config/iec_thresholds.toml`` and are consumed by ``tnv/classify.py``.
:func:`load_iec_thresholds` is exposed here as a **read-only** bridge so that
the eval harness and model cards can quote the canonical numbers without
re-encoding them.

This module does NOT classify by those thresholds. Classification is
single-sourced in ``tnv/classify.py`` (IEC TS 62446-3 Annex B) and any local
re-encoding would create drift. The constants below
(``HOTSPOT_DELTA_T_MIN_C`` and friends) are detection-stage **signal/noise**
filters — knobs that decide whether something even counts as a candidate
worth producing a record for — not severity thresholds.

Panel grid
----------
``PANEL_GRID_SUPPLIED`` is reserved for the future ``site.toml`` extension
that supplies a GeoJSON panel grid for ``module_id``/``inverter_id``/
``string_id`` reverse-geocoding. Today the heads emit ``module_id=None``;
the backend pass can join against a panel grid post-hoc, and the eventual
in-head lookup will key off this flag.
"""

from pathlib import Path

import tomllib


# Repo root: ml/inference/solar/thermal/config.py -> ../../../../ -> repo root
IEC_THRESHOLDS_PATH: Path = (
    Path(__file__).resolve().parents[4] / "config" / "iec_thresholds.toml"
)


def load_iec_thresholds() -> dict:
    """Load IEC TS 62446-3 ΔT thresholds from ``config/iec_thresholds.toml``.

    Source of truth lives at ``config/iec_thresholds.toml``. ``cv-ml`` does
    NOT classify by these thresholds — that is the job of ``tnv/classify.py``.
    We expose them here only for sanity-check logging in the eval harness and
    for the model card's "what counts as a defect" reference table.
    """
    with IEC_THRESHOLDS_PATH.open("rb") as f:
        return tomllib.load(f)


# --- Hotspot head signal/noise filters ---------------------------------------
# These are **detection-stage** thresholds — they decide whether something is
# even a candidate worth producing a record for. They are NOT IEC severity
# thresholds. The IEC severity classification is single-sourced in
# tnv/classify.py and keyed off the canonical config TOML.

HOTSPOT_DELTA_T_MIN_C: float = 2.0
"""Minimum |ΔT vs local baseline| to emit a candidate at all. Below this
the signal is in the noise floor of the radiometric calibration. Set
deliberately below the lowest IEC class threshold (``pid.delta_t_c_min = 2.0``)
so we never filter out a candidate the downstream classifier would have
acted on."""

SHADOW_BELOW_FRAME_MEDIAN_K: float = -18.0
"""A crop this far BELOW its frame's panel median is inter-row shadow, not a module.

The subdivision can place a box across a row edge, so the crop is mostly the cold
shadow under the tracker with a sliver of sunlit ground. That produces a large internal
ΔT and reads as a hotspot. The operator adjudicated 4 such findings on block 072 and
named every one of them "shadow".

Calibrated against the operator's own verdicts and then checked against EVERY confirmed
fault on record, on the same basis (module median vs healthy modules in the same frame):

    the 4 shadow findings        -21.3 .. -23.2 K
    every other v5 card          >= -16.1 K  (median -1.5)
    36 confirmed real faults     worst -1.6 K  (hotspot); baddiode -0.6..+2.2,
                                 deadstring +1.6..+9.7, reversepolarity +6.5..+7.0

So -18.0 sits in a ~5 K gap above the shadow cluster and ~16 K below the most negative
real fault. It is a wide separation, not a tuned one.

⚠️ This rejects on a crop being COLD, which is the one thing the ground gate is
forbidden to do (a hot module in shadow-free daylight must never be dropped for its
temperature). It is safe ONLY because the margin is measured against every known fault
class -- a real defect never sits 18 K below its neighbours, it sits at or above them.
If a future fault class breaks that, this gate is wrong, not the class.

⚠️ It does NOT catch specular reflections (-5.5..+17.5 K) -- those overlap real faults
on this axis and still need a different mechanism.
"""

SINGLE_CELL_DELTA_T_MIN_C: float = 10.0
"""Minimum |ΔT| to emit a **single_cell** hotspot candidate specifically.

The generic 2.0 °C floor (above) lets a single_cell candidate through on 4 °C
thermal texture, and the classifier then assigns ``single_cell_hotspot`` off the
*pattern hint* — bypassing that class's own 20 °C IEC ΔT floor. Measured on the
real 2026-07-14 Permian flight this over-called ~40k modules (median ΔT 4.4 °C).
Gating single_cell at 10 °C — still below the 20 °C IEC class floor, so no real
defect is dropped — removes ~90% of that false population. Multi-cell / cluster
hints keep the generic floor. Detection-stage signal/noise, NOT an IEC severity
threshold."""

HOTSPOT_MIN_PIXELS: int = 4
"""Minimum connected-component area in the post-threshold mask. Anything
smaller is single-pixel sensor noise or a remnant of morphological opening."""

# --- Pattern classifier post-processing --------------------------------------

PATTERN_MIN_LINEAR_ASPECT: float = 4.0
"""Aspect ratio (major/minor axis of the candidate's minimum-area bounding
rectangle) above which we apply the ``"linear"`` hint. Matches the visual
signature of a cell-row crack or a sub-string-traced bus-bar fault."""

PATTERN_MIN_STRING_LEN_PX: int = 100
"""Pixel length above which a linear hot signature is classified as
``"full_string"`` rather than ``"sub_string"``. Keep in mind GSD: at
0.05 m/px (the IEC TS 62446-3 ceiling) this is 5 m on the ground, which
covers a full 1500-mm-module sub-string."""

# --- Panel-grid lookup -------------------------------------------------------

PANEL_GRID_SUPPLIED: bool = False
"""If True, ``site.toml`` is expected to supply a panel-grid GeoJSON that the
hotspot head can use to populate ``SolarDetection.module_id`` /
``inverter_id`` / ``string_id`` from the detection centroid. Today (scaffold
release) this is False and the heads emit ``module_id=None``; the backend
pass joins against a panel grid post-hoc if one is configured for the site."""


__all__ = [
    "IEC_THRESHOLDS_PATH",
    "load_iec_thresholds",
    "HOTSPOT_DELTA_T_MIN_C",
    "SHADOW_BELOW_FRAME_MEDIAN_K",
    "HOTSPOT_MIN_PIXELS",
    "PATTERN_MIN_LINEAR_ASPECT",
    "PATTERN_MIN_STRING_LEN_PX",
    "PANEL_GRID_SUPPLIED",
]
