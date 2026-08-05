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

SUB_FLOOR_MONITOR_MIN_DELTA_T_C: float = 4.0
"""Minimum |ΔT| for a sub-floor single-cell signature to be REPORTED as a
low-severity *monitor* finding instead of being discarded.

Between this and ``SINGLE_CELL_DELTA_T_MIN_C`` a module is emitted with
``pattern_hint="sub_floor_single_cell"`` -> IEC class ``warm_cell_monitor``,
severity Low, **production_derate 0.0**. Below it, the module is dropped exactly
as before. The IEC floor itself is untouched: nothing here changes what qualifies
as a single-cell hotspot, and a monitor record never claims that severity.

**Why this exists.** Block 072's gold set: the operator marked 39 hotspots, the
head FIRED on 34 of them, and every one measured 2.2-8.2 K — so all 39 were
dropped by the 10 K floor and the platform reported nothing where a human could
see a warm cell. Re-centring each crop on the operator's own mark moved ΔT by a
median of -0.1 K, so that sub-floor reading is the module's real contrast, not a
crop-placement artefact.

**Why 4.0 and not lower.** Measured over stratum A's 2,068 modules (41 frames
sampled by position, so representative of the block rather than of the fault
regions), the sub-floor population is 259 modules — **12.5% of everything
examined**, against 18 findings kept today. Reporting all of it would multiply the
findings ~14x with ordinary thermal texture, which is precisely what the floor
exists to reject:

| floor | operator's 39 marks kept | items / 41 frames | vs kept today |
|---|---|---|---|
| none | 39 | 259 | 14.4x |
| **4.0** | **23** | **121** | **6.7x** |
| 5.0 | 14 | 88 | 4.9x |
| 6.0 | 7 | 69 | 3.8x |

⚠️ **No ΔT value separates the marks from the background** — the marks run p50
4.6 K and the sub-floor population p50 3.8 K, the same distribution. 4.0 is a
deliberate volume/recall trade chosen by the owner (2026-08-05), NOT a
discriminator, and it keeps a little over half of what a human marked. If a
separator is ever found, it belongs here instead of a bigger number.
⚠️ Calibrated on ONE block, one operator. Re-measure at a new site before
trusting the volume."""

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
    "SINGLE_CELL_DELTA_T_MIN_C",
    "SUB_FLOOR_MONITOR_MIN_DELTA_T_C",
    "HOTSPOT_MIN_PIXELS",
    "PATTERN_MIN_LINEAR_ASPECT",
    "PATTERN_MIN_STRING_LEN_PX",
    "PANEL_GRID_SUPPLIED",
]
