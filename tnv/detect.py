"""
Pipeline driver: reads a site directory, runs thermography solar extraction ->
ML solar inference, and writes:

    analysis/raw_anomalies.json         - list of RawAnomaly dicts; read by
                                          tnv.analyze._load_raw_anomalies()
    analysis/solar_detections.json      - rich SolarDetection dicts (audit)
    analysis/detect_summary.json        - run-level summary + publishability
    analysis/frame_tracks.json          - frame-to-frame association DIAGNOSTICS:
                                          one track per estimated physical module,
                                          plus the label-free detector-quality
                                          signal (observations per track).
                                          REPORTED, never applied — the anomaly
                                          count is deliberately unchanged.

Run via the operator launcher (preferred):
    tnv detect <site_dir>

Or directly as a module (developer / debugging path):
    python -m tnv.detect <site_dir>

Publishability vs methane
-------------------------
Unlike tnv/methane.py, when unpublishable=True we do NOT reroute
raw_anomalies.json to a separate directory.  The reason is that
raw_anomalies.json is an internal/diagnostic file that tnv/analyze.py reads
unconditionally from analysis/.  Hiding it would break the existing pipeline.
The publishability decision IS recorded (unpublishable=True) in
detect_summary.json so that tnv/punchlist.py, which is responsible for
customer deliverable gating, can refuse export at that layer.  This
intentionally differs from methane's handling, where the deliverable exports
are the "last mile" and can be safely rerouted to deliverable_unpublishable/.
For solar, the IEC punchlist gate in tnv/punchlist.py is the customer-facing
barrier — not the raw-anomaly file.

RTK gate (gap-review C5, 2026-07-25): detect_summary.json's `rtk` block
(built by `_summarize_rtk`) aggregates each extraction's
`SolarCapturePose.rtk_fix` / `horizontal_accuracy_m` across the run —
metadata that used to be discarded after georeferencing. `tnv.analyze`
reads it to derive the anomaly-dedup spatial tolerance
(`tnv.cluster.derive_spatial_tolerance_m`). Separately,
`_build_unpublishable_reasons` marks a run unpublishable when
`rtk_absent_acknowledged` (the `[rtk_gate] bypass=true` downgrade of the
blocking `rtk_lost` flag — see `_resolve_rtk_gate`) is present: a non-RTK
run's anomaly count is tolerance-dependent and must not reach a customer
deliverable, even though the bypass still lets it analyze.
"""
from __future__ import annotations

import copy
import json
import logging
import sys
import tomllib
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from tnv.lattice_check import assess_lattice
from tnv.module_profiles import ModuleProfileConflict, resolve_module_dims
from thermography.extract.solar import (
    ABSOLUTE_TEMPERATURE_UNCERTAINTY_K,
    SolarAmbient,
    SolarCalibration,
    BLOCKING_FLAGS,
    RJPEGExtractionParams,
    extract_ortho,
    extract_rjpeg,
    normalised_gsd_calibration,
    scene_temperature_stats,
)
from thermography.standards.atmospheric_transmission import (
    FORMULA_VERSION as ATMOSPHERIC_FORMULA_VERSION,
    atmospheric_transmittance,
)
from ml.inference.solar.thermal import (
    detect,
    SolarDetection,
    MODEL_VERSION_REGISTRY,
)
from ml.inference.solar.thermal.record import _VALID_HEAD_KEYS

logger = logging.getLogger(__name__)


def _by_head_key_summary(records: "list[SolarDetection]") -> dict[str, int]:
    """Detection counts per head, for ``detect_summary.json``.

    🔴 Derived from the record's OWN closed set, never a hand-written list. It
    was a hand-written list — ``hotspot`` / ``pattern`` / ``soiling`` — and so
    it never reported ``uniform``, the component that since 2026-08-06 produces
    the ONLY ``-prod`` records a run emits. ``frontend/report.py`` renders these
    counts as pills, so a run whose entire deliverable was 7 uniform outages
    showed three zeroes and nothing else.

    ⚠️ That is a DIFFERENT bug from the ordering one fixed alongside it, with
    the same symptom. Fixing the ordering made this one harder to see, because
    the obvious explanation for a missing count was now accounted for.

    Every valid key is present with an explicit 0, so "this head found nothing"
    stays distinguishable from "this head was never counted".
    """
    counts = {k: 0 for k in sorted(_VALID_HEAD_KEYS)}
    for d in records:
        counts[d.head_key] = counts.get(d.head_key, 0) + 1
    return counts

from .audit_log import emit as _audit_emit  # noqa: E402
from .irradiance import resolve_irradiance_w_per_m2  # noqa: E402

# ---------------------------------------------------------------------------
# IEC threshold defaults
# ---------------------------------------------------------------------------

# Final emissivity fallback if neither [acquisition].emissivity nor
# [detect].emissivity is present in site.toml AND iec_thresholds.toml can't
# be found / is malformed. The IEC TS 62446-3 AR-coated PV-glass
# value lives in config/iec_thresholds.toml; this literal is the last-resort
# safety net only.
_EMISSIVITY_HARD_FALLBACK = 0.88


def _load_iec_thresholds(site_dir: Path) -> dict:
    """Walk up from site_dir looking for config/iec_thresholds.toml.

    Inlined here (also present in tnv.classify, tnv.report — three callers
    is the sign that a `tnv/iec.py` shared module would pay rent; deferred
    to keep this PR single-concern). Returns {} if the file cannot be
    located rather than raising — the caller falls back to
    `_EMISSIVITY_HARD_FALLBACK` and the calibration audit event records
    `iec_default` so the gap is queryable.
    """
    here = Path(__file__).resolve()
    candidates = [site_dir.resolve(), *here.parents]
    for p in candidates:
        cfg_path = p / "config" / "iec_thresholds.toml"
        if cfg_path.is_file():
            try:
                with open(cfg_path, "rb") as f:
                    return tomllib.load(f)
            except (OSError, tomllib.TOMLDecodeError) as exc:
                logger.warning(
                    "Could not read %s: %s — falling back to %.2f",
                    cfg_path,
                    exc,
                    _EMISSIVITY_HARD_FALLBACK,
                )
                return {}
    return {}


# ---------------------------------------------------------------------------
# Publishability allow-lists — deny by default; be explicit when promoting.
# ---------------------------------------------------------------------------

# Only model-version strings whose originating head stage ends in one of these
# suffixes are considered production.  The combined "+refine:" form is handled
# by _is_publishable_model_version below — split on "+" first, check [0].
PUBLISHABLE_STAGE_SUFFIXES = ("-prod",)

#: Sites where the -prod solar detectors have actually been VALIDATED.
#:
#: `uniform_anomaly` and `module_segmenter` went to -prod on 2026-08-06 against a
#: blind gold set — 79-92% recall, zero false positives across 750 modules on 18
#: verified-clean frames — but **all of that evidence is one site, one aircraft,
#: one labeller**. The promotion was taken deliberately with that on the table, on
#: the condition that it does not travel.
#:
#: 🔴 This constant is what stops it travelling. A stage suffix is GLOBAL: the day
#: a model reads `-prod`, every site would publish with it. Without this check the
#: scope limit would live only in a comment — and a limit that nothing enforces
#: FAILS OPEN, which is exactly how site-specific constants have burned this
#: platform before.
#:
#: Matched as a PREFIX on `site.toml`'s `[site].location_id`, so sibling blocks of
#: a validated site are covered (the segmenter's own corpus already spans two
#: blocks of this one) while any other site is not. Adding an entry is a deliberate
#: claim that the detectors were validated THERE — make it with evidence, the way
#: this one was, and not because a run was inconvenient.
PROD_VALIDATED_LOCATION_PREFIXES: tuple[str, ...] = ("2w-permian-",)

# Only extractor versions ending in one of these suffixes are considered
# production.
PUBLISHABLE_EXTRACTOR_SUFFIXES = ("-prod",)


class FramesNotFoundError(RuntimeError):
    """`frames_dir` does not exist, or holds no readable frames.

    🔴 THIS MUST RAISE, NEVER WARN. A detect run that reads zero frames
    writes `raw_anomalies.json` = [] and `solar_detections.json` = [], reports
    `detection_count: 0`, and exits 0. That output is INDISTINGUISHABLE from a
    genuinely clean site -- the failure path produces the value that means
    "fine", which is this platform's most expensive recurring bug shape.

    Measured, 2026-09-01: block 087's `frames_dir` pointed at `D:/DCIM/...`,
    the drive letter the SD card had at flight time. The archive had since
    moved to `G:`. Re-running detect silently overwrote a live 5,837-detection
    analysis with empty files and printed only its usual "detect run is
    UNPUBLISHABLE" line, which is a NORMAL outcome for that site. The single
    tell was that 1,372 frames finished in seconds. Had that zero been
    believed, it would have been read as a detector fix working.

    ⚠️ Raised BEFORE any output file is opened, so a bad path cannot
    destroy the previous run's analysis on its way to failing.
    """


# ---------------------------------------------------------------------------
# Configuration loading and validation
# ---------------------------------------------------------------------------


def _load_site_cfg(site_dir: Path) -> dict:
    with open(site_dir / "site.toml", "rb") as f:
        return tomllib.load(f)


from tnv.errors import OperatorFacingError


def _require_detect_cfg(cfg: dict) -> dict:
    """
    Validate the [detect] block from site.toml.  Raises KeyError with a
    descriptive path on any missing required key.  Returns the [detect]
    sub-dict.
    """
    if "detect" not in cfg:
        # 🔴 OperatorFacingError, not KeyError — same reason as the per-key
        # checks below. As a bare KeyError this reached the operator app as
        # "This step didn't finish. Try again.", which is advice to retry
        # something that can NEVER succeed: nothing about running it again
        # writes the missing block.
        raise OperatorFacingError(
            "This inspection doesn't know where its photos are. Open the "
            "inspection, go to Flight data, and choose the folder they came "
            "from — or fill in the DJI Terra exports panel if it was processed "
            "in Terra."
        )

    dcfg = cfg["detect"]

    # 🔴 OperatorFacingError, NOT KeyError. This is the most common failure in
    # the product -- every GUI-created site hits it, because the intake writes
    # none of these keys -- and as a KeyError the operator app showed only
    # "This step didn't finish. Try again.", advice to retry something that can
    # never succeed. The message below was always correct and never reached
    # anyone. See tnv/errors.py.
    _WHAT_TO_DO = {
        "source_type": "Open the inspection, go to Flight data, and choose "
                       "where this flight's photos came from.",
        "tenant_id": "Open the inspection and press Submit once on the "
                     "Review & Submit panel — that fills in the ID fields.",
        "site_id": "Open the inspection and press Submit once on the "
                   "Review & Submit panel — that fills in the ID fields.",
        "mission_id": "Open the inspection and press Submit once on the "
                      "Review & Submit panel — that fills in the ID fields.",
    }
    for key in ("source_type", "tenant_id", "site_id", "mission_id"):
        if key not in dcfg:
            raise OperatorFacingError(
                "This inspection is missing a setting the pipeline needs "
                "(%s). %s" % (key, _WHAT_TO_DO[key])
            )

    source_type = dcfg["source_type"]
    _VALID_SOURCE_TYPES = ("validated_ortho", "rjpeg_frame")
    if source_type not in _VALID_SOURCE_TYPES:
        raise KeyError(
            f"[detect].source_type={source_type!r} is not valid. "
            f"Valid values: {list(_VALID_SOURCE_TYPES)}"
        )

    if source_type == "validated_ortho":
        if "validated_ortho" not in dcfg:
            raise KeyError(
                "[detect.validated_ortho] table is missing from site.toml. "
                "Required key: ortho_path"
            )
        if "ortho_path" not in dcfg["validated_ortho"]:
            raise KeyError(
                "[detect.validated_ortho].ortho_path is missing from site.toml."
            )
    elif source_type == "rjpeg_frame":
        # Both of these mean the same thing to the operator — the photo folder
        # is not recorded — and both used to surface as "Try again".
        if "rjpeg_frame" not in dcfg or "frames_dir" not in dcfg["rjpeg_frame"]:
            raise OperatorFacingError(
                "This inspection doesn't know where its photos are. Open the "
                "inspection, go to Flight data, and choose the folder they "
                "came from."
            )

    return dcfg


def _resolve_rtk_gate(cfg: dict) -> dict:
    """Project the ``[rtk_gate]`` block from a parsed site.toml.

    Mirrors the ``[pre_flight_gate]`` bypass shape (:mod:`tnv.preflight`) —
    ``bypass`` + ``bypass_reason`` — because it is the same kind of statement:
    the operator knowingly accepting a condition the gate would otherwise
    refuse, on the record.

    ``rtk_lost`` blocks by default and should: on an RTK-equipped flight it
    means the fix silently degraded mid-mission and the module addressing can't
    be trusted. But an aircraft with **no RTK module at all** trips it on every
    frame, making the whole flight unprocessable — which is the wrong answer
    when the operator chose that aircraft deliberately. Declaring it here
    downgrades the flag to the soft ``rtk_absent_acknowledged``; it is never
    dropped, so the deliverable still records GPS-grade (~1-3 m) coordinates.

    A bypass without a reason is refused. The reason is the entire point — it is
    what an auditor reads when they ask why a non-RTK flight was published.
    """
    block = cfg.get("rtk_gate") or {}
    bypass = bool(block.get("bypass", False))
    reason = str(block.get("bypass_reason", "") or "").strip()
    if bypass and not reason:
        raise KeyError(
            "[rtk_gate].bypass = true requires a [rtk_gate].bypass_reason in "
            "site.toml — record WHY this site is flown without RTK (e.g. "
            '"M3T has no RTK module; ~1-3 m GPS accepted for defect finding"). '
            "The reason is what an auditor reads to justify the accuracy claim."
        )
    return {"bypass": bypass, "bypass_reason": reason}


def _module_gap_from_cfg(cfg: dict) -> "float | None":
    """``[array].module_gap_m`` -- the air gap between adjacent module frames.

    🔑 The module PITCH is ``module_width_m + this``, and the crop grid needs the
    PITCH. ``MODULE_SHORT_M`` has been standing in for a pitch since the file was
    written; while the module width was ~13% too large it absorbed the gap and
    the grid happened to land. Correcting the width WITHOUT restoring the gap
    makes the grid worse: measured on block 087, -0.43% -> -1.24% against the
    real lattice, and back to -0.25% once the gap is declared.

    ``None`` leaves the ML layer on ``MODULE_GAP_M`` (0.0), which is not a claim
    that the gap is zero -- it is a claim that this site has not measured one.
    """
    arr = cfg.get("array") if isinstance(cfg, dict) else None
    if not isinstance(arr, dict):
        return None
    v = arr.get("module_gap_m")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def _gsd_calibration_from_cfg(cfg: dict) -> "float | None":
    """``[array].gsd_calibration`` for this site, or ``None``.

    🔴 A per-SORTIE correction, not a per-camera one. The GSD is computed from
    EXIF altitude and camera intrinsics; the intrinsics are right and the
    altitude reference is only as right as the flight's barometric zero.
    Measured 2026-08-30 against a datasheet module (Jinko JKM405M-72HL-V,
    1002 mm) via the along-row module lattice: the 2026-08-11 block-087 sortie
    runs **+10.3 to +11.2%** across its three flights while the 2026-08-13
    sortie over the same array runs **-0.2 to +6.3%**.

    ⚠️ It therefore belongs to the FLIGHT, and a site directory holds one
    sortie. Pointing a site.toml at frames from a different sortie applies the
    wrong calibration with no error — the same class of hazard as
    ``module_width_m``, and for the same reason: it re-keys ``module_id``.

    ``None`` (absent or unusable) leaves the GSD exactly as the intrinsics give
    it, so a site without the key behaves precisely as it does today.
    Validation — including the boolean trap — lives in
    :func:`~thermography.extract.solar.contract.normalised_gsd_calibration`, so
    the value cannot be believed here and rejected downstream.
    """
    arr = cfg.get("array") if isinstance(cfg, dict) else None
    if not isinstance(arr, dict):
        return None
    return normalised_gsd_calibration(arr.get("gsd_calibration"))


def _same_frame_gate_from_cfg(cfg: dict, site_dir) -> tuple:
    """``(gate_k, warning_or_None)`` -- the same-frame gate for THIS site.

    🔴 `same_frame_gate_for` was written in #769 so the gate would
    travel with the site's physics, and then nothing called it. `tnv.detect`
    invoked `find_uniform_anomalies` without `same_frame_excess`, so the flat
    `DEFAULT_SAME_FRAME_EXCESS_K` ran everywhere -- a constant derived at block
    072 (wind 3.10 m/s) applied to every site regardless of conditions.
    `tnv/claims.py` recorded the fact in a comment for a day. This is the
    caller.

    ⭐ ONE DEFINITION, shared with `claims._gate_below_physics`. The
    claim checks that the gate sits below what a real outage produces here; if
    the claim and the pipeline computed the gate separately they could disagree,
    and the claim would be certifying a number the detector does not use --
    which is the exact failure the claims module exists to prevent.

    A real outage's excess is `eta * G / U` with Faiman `U = 25 + 6.84v`, so the
    signal SHRINKS as wind rises. Above roughly 5 m/s the flat constant EXCEEDS
    what a full outage produces and rejects the faults it exists to protect.

    ⚠️ eta is DERATED. Nameplate-over-area is the STC value, ~13% high,
    and erring high makes the flat gate look safely below physics when it is
    not.

    ⚠️ A wind of exactly 0.0 is treated as ABSENT. It is the unfilled
    default six site.toml files carry under "FILL THESE AT THE SITE", and it is
    the single most favourable input this arithmetic takes (U is minimised at
    v=0, so the expected excess is maximised).

    Returns the flat default plus a reason whenever the site cannot supply the
    inputs -- never a silently-substituted constant.
    """
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K, derated_efficiency, same_frame_gate_for)

    acq = (cfg.get("acquisition") or {}) if isinstance(cfg, dict) else {}
    from tnv.irradiance import resolve_irradiance_w_per_m2

    g = resolve_irradiance_w_per_m2(acq)[0]
    v = acq.get("wind_avg_m_per_s")
    if v is not None and float(v) == 0.0:
        v = None
    dims = _module_dims_from_cfg(cfg, site_dir)
    w = ((cfg.get("loss_model", {}) or {}).get("module_w_dc")
         or (cfg.get("array", {}) or {}).get("module_w_dc"))
    if None in (g, v) or not dims or not w:
        missing = [name for name, ok in (("irradiance", g is not None),
                                         ("a nonzero measured wind", v is not None),
                                         ("module geometry", bool(dims)),
                                         ("the module nameplate (W DC)", bool(w))) if not ok]
        return DEFAULT_SAME_FRAME_EXCESS_K, (
            "same-frame gate: site does not supply " + ", ".join(missing) + ", so the flat "
            f"{DEFAULT_SAME_FRAME_EXCESS_K} K derived at another site is used")
    short_m, long_m = dims
    eta = derated_efficiency(float(w) / (float(long_m) * float(short_m) * 1000.0))
    # ⚠️ ONLY the missing-inputs case is a fallback. `same_frame_gate_for`
    # also returns a warning when the inputs ARE present and the flat constant
    # would have exceeded the physics -- i.e. when the derivation just SAVED a
    # finding. Returning that as "fallback" would report the success case as
    # the failure case, and it did: a 5 m/s site read as "the site's physics
    # could not be resolved" while the message it carried said the gate had
    # been lowered from 3.0 to 2.23.
    return same_frame_gate_for(float(g), float(v), eta)[0], None


def _module_dims_from_cfg(cfg: dict,
                          site_dir: "Path | None" = None,
                          ) -> "tuple[float, float] | None":
    """``(module_width_m, module_length_m)`` for this site, or ``None``.

    Resolves through :func:`tnv.module_profiles.resolve_module_dims`, so
    ``[array].module_model`` takes the dimensions from the module's DATASHEET
    rather than from a number somebody inferred. Explicit ``module_width_m`` /
    ``module_length_m`` still work unchanged when no model is declared.

    🔴 NOT a cosmetic knob. The RATIO of these two drives the pitch that
    subdivides a panel row into modules, so it determines ``module_key`` ->
    ``module_id`` -> the review queue's adjudication re-key. Measured
    2026-08-18: a 0.088% ratio change re-indexed modules on 1 of 60 block-087
    frames, silently re-pointing labels at different modules.

    ⚠️ **Raises** :class:`~tnv.module_profiles.ModuleProfileConflict` when a
    site declares BOTH a model and dimensions that contradict it. That is the
    one non-fail-soft path here and it is deliberate: silently preferring one
    source would move labels onto different glass and report success. No
    existing site can trip it — ``module_model`` is a new key.

    ``None`` (absent or unusable) leaves the ML layer on its platform
    constants, so a site without ``[array]`` behaves exactly as before.
    """
    arr = cfg.get("array") if isinstance(cfg, dict) else None
    if not isinstance(arr, dict):
        return None
    return resolve_module_dims(arr, site_dir)


def _summarize_lattice(samples: "list[tuple[float, float]]",
                       gsd_calibration: "float | None" = None) -> "dict | None":
    """Run the lattice self-check over a run's collected row periods.

    Warns loudly on a disagreement and returns the numbers for the summary. It
    never applies a correction: a disagreement means EITHER a wrong module OR a
    wrong altitude and this cannot tell which, and a check that writes the
    calibration it validates can never disagree again.

    ``None`` when there is nothing to assess. 🔑 That is "no verdict", not
    "agrees".
    """
    if not samples:
        return None
    measured = [m for m, _ in samples]
    expected = [e for _, e in samples]
    try:
        result = assess_lattice(measured, expected)
    except Exception:  # pragma: no cover - a diagnostic must not sink a run
        logger.debug("lattice self-check failed", exc_info=True)
        return None
    if result is None:
        return None
    out = result.as_dict()

    # ⭐ factor_RAW: the same comparison against the UNCALIBRATED GSD.
    #
    # `factor` above is measured against the gsd the run actually used, which on
    # a calibrated site already carries `gsd_calibration`. That is the right
    # number for "is this run's geometry sound", and it does still fire on a
    # WRONG calibration (measured: cal 0.80 -> 0.898, cal 0.95 -> 1.067, both
    # outside the floor). But on the site the calibration was FITTED to, it
    # equals 1 by construction, so a quiet check there is not independent
    # evidence that the altitude reference is good -- only that the correction
    # for it is self-consistent.
    #
    # factor_raw divides that back out. It audits the ALTITUDE REFERENCE itself
    # and keeps reading ~1.12 on the 2026-08-11 sortie however well calibrated
    # the run is, so a barometric zero that drifts again is visible instead of
    # being absorbed. It needs no re-measurement: the factor scales linearly
    # with the gsd, so factor_raw = factor / calibration.
    from tnv.lattice_check import MATERIAL_DISCREPANCY
    from ml.inference.solar.thermal.module_crops import normalised_gsd_calibration

    cal = normalised_gsd_calibration(gsd_calibration)
    if cal:
        out["gsd_calibration"] = round(float(cal), 4)
        out["factor_raw"] = round(result.factor / float(cal), 5)
        out["raw_altitude_reference_suspect"] = bool(
            abs(out["factor_raw"] - 1.0) > MATERIAL_DISCREPANCY)

    if result.disagrees:
        logger.warning("%s", result.message)
    elif out.get("raw_altitude_reference_suspect"):
        logger.warning(
            "lattice self-check: this run AGREES with the datasheet (%.4f) only "
            "because gsd_calibration=%.3f is applied; the uncalibrated geometry "
            "is off by %.1f%%. The correction is holding, the altitude reference "
            "underneath it is not.",
            result.factor, cal, abs(out["factor_raw"] - 1.0) * 100.0)
    else:
        logger.info("%s", result.message)
    return out


def _build_ambient(cfg: dict, dcfg: dict) -> SolarAmbient:
    """
    Build a SolarAmbient from [acquisition] (or a manual override if
    [detect].ambient_override = true, in which case the values must also
    appear in [detect]).

    Existing PV sites initialise [acquisition] values to 0.  We pass them
    through as-is and let thermography's collect_environment_flags raise the
    appropriate quality flags (irradiance_too_low, etc.).  That is the correct
    IEC-gate behaviour.
    """
    ambient_override = dcfg.get("ambient_override", False)

    if ambient_override:
        # Operator has explicitly set ambient values in [detect].
        air_temp_c = float(dcfg.get("air_temp_c", 0.0))
        irradiance = dcfg.get("irradiance_w_per_m2")
        wind_avg = dcfg.get("wind_avg_m_per_s")
        wind_gust = dcfg.get("wind_gust_m_per_s")
        rh = dcfg.get("rh_percent")
        pressure = dcfg.get("pressure_hpa")
    else:
        acq = cfg.get("acquisition", {})
        # air_temp_c: use ambient_c_takeoff from [acquisition].
        air_temp_c = float(acq.get("ambient_c_takeoff", 0.0))
        # Resolved, not read directly: the intake GUI and the field tablet write the
        # operator's pyranometer log to `irradiance_readings` and never write this
        # scalar, so reading the scalar alone stranded a real measurement in every
        # GUI-created site. An explicit scalar still wins. See tnv/irradiance.py.
        irradiance, irradiance_provenance = resolve_irradiance_w_per_m2(acq)
        if irradiance_provenance == "derived_from_readings_min":
            logger.info(
                "irradiance %.1f W/m² derived from the [acquisition] readings log "
                "(flight minimum); no irradiance_w_per_m2 was set",
                irradiance,
            )
        wind_avg = acq.get("wind_avg_m_per_s")
        if wind_avg is not None:
            wind_avg = float(wind_avg)
        wind_gust = acq.get("wind_gust_m_per_s")
        if wind_gust is not None:
            wind_gust = float(wind_gust)
        rh = acq.get("rh_percent")
        pressure = acq.get("pressure_hpa")

    return SolarAmbient(
        air_temp_c=air_temp_c,
        irradiance_w_per_m2=irradiance,
        wind_avg_m_per_s=wind_avg,
        wind_gust_m_per_s=wind_gust,
        rh_percent=float(rh) if rh is not None else None,
        pressure_hpa=float(pressure) if pressure is not None else None,
    )


def _coerce_iso_datetime(raw) -> datetime:
    """Accept either a datetime (from a TOML datetime literal) or an ISO
    string (date-only or full timestamp). Naive results are stamped UTC."""
    if isinstance(raw, datetime):
        out = raw
    else:
        out = datetime.fromisoformat(str(raw))
    if out.tzinfo is None:
        out = out.replace(tzinfo=timezone.utc)
    return out


def _resolve_calibration_sources(
    cfg: dict,
    dcfg: dict,
    site_dir: Path,
    *,
    exif_nuc_value: datetime | None = None,
) -> dict:
    """Walk the precedence chain for each calibration field and return a
    source-attribution map. Independent of _build_calibration so the
    detect-side audit emit can record where every value came from without
    re-deriving it. Keys end in ``_source`` and carry one of:

      emissivity_source           : "acquisition" | "detect_legacy" | "iec_default"
      sensor_calibration_id_source: "acquisition" | "detect_legacy" | "missing"
      calibration_date_source     : "acquisition" | "detect_legacy" | "missing"
      nuc_last_done_source        : "exif" | "acquisition" | "missing"

    Plus the resolved values for fields that downstream audit queries
    need without joining against solar_detections.json: emissivity_value
    (always set, since precedence yields some number) and
    nuc_last_done_value (the resolved datetime as ISO string, or None).

    The ``exif_nuc_value`` parameter is the EXIF-prefers-intake hook —
    when non-None (e.g. ``tnv.exif_nuc.read_nuc_last_done_utc`` returned
    a parseable timestamp from a representative R-JPEG), it wins over
    the intake-supplied value. The caller does the EXIF read because
    this function intentionally has no file IO; tests pass ``exif_nuc_value``
    directly without needing a real DJI fixture.
    """
    acq = cfg.get("acquisition", {})

    # emissivity precedence
    if "emissivity" in acq:
        emissivity_source = "acquisition"
        emissivity_value = float(acq["emissivity"])
    elif "emissivity" in dcfg:
        emissivity_source = "detect_legacy"
        emissivity_value = float(dcfg["emissivity"])
    else:
        iec = _load_iec_thresholds(site_dir)
        emissivity_source = "iec_default"
        emissivity_value = float(iec.get("emissivity_pv_glass", _EMISSIVITY_HARD_FALLBACK))

    # sensor_calibration_id precedence (empty string in [acquisition] from PR α's
    # "operator left it blank" path is treated as missing — fall through)
    if acq.get("sensor_calibration_id"):
        sensor_calibration_id_source = "acquisition"
    elif dcfg.get("sensor_calibration_id"):
        sensor_calibration_id_source = "detect_legacy"
    else:
        sensor_calibration_id_source = "missing"

    # calibration_date precedence (same empty-string handling)
    if acq.get("calibration_date_utc"):
        calibration_date_source = "acquisition"
    elif dcfg.get("calibration_date_utc"):
        calibration_date_source = "detect_legacy"
    else:
        calibration_date_source = "missing"

    # nuc_last_done_utc precedence (PR γ): EXIF NUC → intake → missing.
    # The EXIF tag detection itself is a spike in `tnv.exif_nuc`; until
    # validated against real DJI R-JPEGs the audit `"exif"` source is
    # the marker compliance uses to find frames where the spike fired.
    if exif_nuc_value is not None:
        nuc_last_done_source = "exif"
        nuc_last_done_value = exif_nuc_value
    elif acq.get("nuc_last_done_utc"):
        nuc_last_done_source = "acquisition"
        nuc_last_done_value = _coerce_iso_datetime(acq["nuc_last_done_utc"])
    else:
        nuc_last_done_source = "missing"
        nuc_last_done_value = None

    return {
        "emissivity_source": emissivity_source,
        "emissivity_value": emissivity_value,
        "sensor_calibration_id_source": sensor_calibration_id_source,
        "calibration_date_source": calibration_date_source,
        "nuc_last_done_source": nuc_last_done_source,
        "nuc_last_done_value": (
            nuc_last_done_value.isoformat() if nuc_last_done_value else None
        ),
    }


def _should_emit_iec_validity_warning(sources: dict, source_type: str) -> bool:
    """Soft IEC validity gate. Fires only for the per-frame R-JPEG path
    when emissivity fell all the way back to the IEC default — that's the
    combination where degraded radiometric accuracy is operationally
    consequential. Ortho path doesn't trigger because Terra / Pix4D
    radiometrics are baked in at processing time."""
    return (
        sources.get("emissivity_source") == "iec_default"
        and source_type == "rjpeg_frame"
    )


def _should_warn_missing_distance(
    distance_source: str, source_type: str
) -> bool:
    """Soft IEC validity gate for distance_to_target_m. Fires only for the
    per-frame R-JPEG path when the operator left the field blank on
    intake — atmospheric transmittance can't be computed and the
    radiometric inversion will run with the SDK's mission-level default.
    Ortho path doesn't trigger (same rationale as the emissivity gate)."""
    return distance_source == "missing" and source_type == "rjpeg_frame"


def _should_warn_missing_sdk_binding(source_type: str) -> bool:
    """Soft IEC validity gate for the SDK shim binding (split-off from
    PR ε' of the SDK-shim arc — the rig-independent half).

    Fires only for the per-frame R-JPEG path when the DJI Thermal SDK
    binding isn't importable. Solar's R-JPEG inversion is DJI-only
    per PR γ.5 of the SDK-shim arc; without the SDK on the import
    path, ``_invert_dji_radiometric`` raises ``NotImplementedError``
    with an install-hint message the operator sees as a deep
    traceback. This gate surfaces the same condition earlier — at
    detect-time setup, before the extractor iteration starts — so
    the audit trail records it cleanly + the operator sees a clear
    warning before the run crashes downstream.

    Closes the loop on PR γ-of-camera-cal's structural premise that
    an SDK-shimmed run is the canonical R-JPEG path.

    Ortho path doesn't trigger (same rationale as the emissivity /
    distance gates — Terra / Pix4D radiometrics are baked in at
    processing time so the shim isn't on the critical path there).
    """
    if source_type != "rjpeg_frame":
        return False
    from thermography.extract._sdk_availability import check_sdk_available
    return not check_sdk_available("dji")


def _resolve_distance(cfg: dict) -> tuple[float | None, str]:
    """Return ``(distance_m, distance_source)`` from PR α's intake field.

    ``distance_source`` is ``"acquisition"`` when a non-zero positive
    value was captured on intake; otherwise ``"missing"``. PR α stores
    the field as ``0.0`` when the operator didn't enter a value (the
    promote-merge always writes the numeric — see PR α's commit body),
    so 0 is the documented sentinel and we treat it as missing here.
    """
    acq = cfg.get("acquisition", {})
    raw = acq.get("distance_to_target_m")
    if raw is None:
        return None, "missing"
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, "missing"
    if value <= 0.0:
        return None, "missing"
    return value, "acquisition"


def _peek_exif_nuc(
    *, cfg: dict, dcfg: dict, site_dir: Path, source_type: str
) -> datetime | None:
    """Read the NUC EXIF tag from a representative R-JPEG, or ``None``.

    Called only for the per-frame R-JPEG path; the ortho path has no
    EXIF to consult (the SolarCalibration.nuc_last_done_utc docstring
    explicitly says R-JPEG-only). Picks the first matched R-JPEG as a
    mission-level representative; per-frame NUC would require pushing
    EXIF reads into the extractor loop, which is deferred until the SDK
    binding lands.

    Best-effort — any IO failure returns ``None`` so the precedence
    walk falls through to the intake-supplied value cleanly.
    """
    if source_type != "rjpeg_frame":
        return None
    try:
        frames_dir = _resolve_path(dcfg["rjpeg_frame"]["frames_dir"], site_dir)
    except (KeyError, TypeError):
        return None
    if not frames_dir.is_dir():
        return None
    candidates = sorted(frames_dir.glob("*_T.JPG"))
    if not candidates:
        candidates = sorted(frames_dir.glob("*.[Jj][Pp][Gg]"))
    if not candidates:
        return None
    from tnv.exif_nuc import read_nuc_last_done_utc
    return read_nuc_last_done_utc(candidates[0])


def _emit_atmospheric_transmittance_event(
    *,
    ambient: SolarAmbient,
    distance_m: float | None,
    distance_source: str,
    audit_common: dict,
) -> None:
    """Emit ``calibration.atmospheric_transmittance_resolved`` once per
    R-JPEG run. Carries the inputs + the resolved τ + a formula-version
    stamp so the radiometric provenance is queryable from the audit log
    without joining against per-frame extraction records.

    Sets ``transmittance`` / ``formula_version`` to ``None`` when any of
    the formula's required inputs (RH, distance) are missing — compliance
    queries can then count "skipped because distance was missing" runs
    directly without inferring from absence.
    """
    if (
        ambient.rh_percent is not None
        and distance_m is not None
        and distance_m > 0
    ):
        tau: float | None = atmospheric_transmittance(
            rh_percent=ambient.rh_percent,
            air_temp_c=ambient.air_temp_c,
            distance_m=distance_m,
            pressure_hpa=ambient.pressure_hpa,
        )
        formula_version: str | None = ATMOSPHERIC_FORMULA_VERSION
    else:
        tau = None
        formula_version = None

    _audit_emit(
        **audit_common,
        event_type="calibration.atmospheric_transmittance_resolved",
        severity="info",
        details={
            "rh_percent": ambient.rh_percent,
            "air_temp_c": ambient.air_temp_c,
            "pressure_hpa": ambient.pressure_hpa,
            "distance_m": distance_m,
            "distance_source": distance_source,
            "transmittance": tau,
            "formula_version": formula_version,
        },
    )


def _build_calibration(
    cfg: dict,
    dcfg: dict,
    site_dir: Path,
    *,
    exif_nuc_value: datetime | None = None,
) -> SolarCalibration:
    """
    Build a SolarCalibration with source precedence:

      emissivity:             [acquisition] -> [detect] -> iec_thresholds.toml
      sensor_calibration_id:  [acquisition] -> [detect] -> "unknown"
      calibration_date_utc:   [acquisition] -> [detect] -> 2000-01-01 placeholder
      nuc_last_done_utc:      EXIF (PR γ spike) -> [acquisition] -> None
      reflected_apparent_temp_c: [acquisition].reflected_temp_c
      camera_model:           [detect] -> [flight].aircraft -> "unknown"

    Source attribution for the four calibration fields is computed
    independently via _resolve_calibration_sources so the audit emit in
    _run_detect_body can record provenance without re-deriving values.

    ``exif_nuc_value`` is the EXIF-prefers-intake NUC override resolved
    by the caller (see ``tnv.exif_nuc.read_nuc_last_done_utc``). ``None``
    means "EXIF read didn't yield a value" and the function falls back
    to the intake-supplied ``[acquisition].nuc_last_done_utc``.
    """
    acq = cfg.get("acquisition", {})

    # emissivity
    if "emissivity" in acq:
        emissivity = float(acq["emissivity"])
    elif "emissivity" in dcfg:
        emissivity = float(dcfg["emissivity"])
    else:
        iec = _load_iec_thresholds(site_dir)
        emissivity = float(iec.get("emissivity_pv_glass", _EMISSIVITY_HARD_FALLBACK))

    # reflected_apparent_temp_c: from [acquisition].reflected_temp_c
    reflected_apparent_temp_c = float(acq.get("reflected_temp_c", 0.0))

    # sensor_calibration_id — empty string in [acquisition] falls through to
    # [detect] (PR α writes empty strings as omitted keys in promote-merge,
    # but a hand-edited site.toml might still carry "").
    sensor_calibration_id = (
        acq.get("sensor_calibration_id")
        or dcfg.get("sensor_calibration_id")
        or "unknown"
    )

    # calibration_date_utc
    cal_date_raw = acq.get("calibration_date_utc") or dcfg.get("calibration_date_utc")
    if cal_date_raw:
        calibration_date_utc = _coerce_iso_datetime(cal_date_raw)
    else:
        logger.warning(
            "calibration_date_utc is not set in [acquisition] or [detect] of "
            "site.toml; using placeholder 2000-01-01T00:00:00+00:00. "
            "Set this to the actual sensor calibration date for IEC traceability."
        )
        calibration_date_utc = datetime(2000, 1, 1, tzinfo=timezone.utc)

    # nuc_last_done_utc — EXIF (PR γ spike) -> intake -> None. EXIF read
    # itself lives in `tnv.exif_nuc`; the caller resolves and passes the
    # value in so this function has no file IO.
    if exif_nuc_value is not None:
        nuc_last_done_utc = exif_nuc_value
    else:
        nuc_last_done_raw = acq.get("nuc_last_done_utc")
        nuc_last_done_utc = (
            _coerce_iso_datetime(nuc_last_done_raw) if nuc_last_done_raw else None
        )

    # camera_model: [detect].camera_model > [flight].aircraft > "unknown"
    camera_model = dcfg.get("camera_model")
    if not camera_model:
        camera_model = cfg.get("flight", {}).get("aircraft", "unknown") or "unknown"

    return SolarCalibration(
        emissivity=emissivity,
        reflected_apparent_temp_c=reflected_apparent_temp_c,
        sensor_calibration_id=str(sensor_calibration_id),
        calibration_date_utc=calibration_date_utc,
        camera_model=str(camera_model),
        nuc_last_done_utc=nuc_last_done_utc,
    )


# ---------------------------------------------------------------------------
# Path resolution against site_dir
# ---------------------------------------------------------------------------


def _resolve_path(value: str | Path, site_dir: Path) -> Path:
    """Resolve a site.toml path value against site_dir if it's not already absolute.

    site.toml stores paths relative to the site directory; the extractors expect
    absolute (or at least cwd-resolvable) paths. Matches the helper that lives
    in tnv/methane.py, tnv/substation.py, tnv/agriculture.py — kept consistent
    across the four domain orchestrators.
    """
    p = Path(value)
    if not p.is_absolute():
        p = site_dir / p
    return p


# ---------------------------------------------------------------------------
# Tenant cross-check
# ---------------------------------------------------------------------------


def _cross_check(label: str, toml_val: str, provenance_val: str) -> None:
    """Raise hard on any mismatch between site.toml [detect] and extraction
    provenance.  This is a non-negotiable tenant-isolation guard."""
    if str(toml_val) != str(provenance_val):
        raise ValueError(
            f"Tenant isolation violation: site.toml [detect].{label}={toml_val!r} "
            f"does not match extraction.provenance['{label}']={provenance_val!r}. "
            "Aborting — do not mix tenant/site/mission data."
        )


# ---------------------------------------------------------------------------
# Publishability
# ---------------------------------------------------------------------------


def _is_publishable_model_version(mv: str) -> bool:
    """Return True iff every component of ``mv`` carries a publishable stage suffix.

    ``mv`` is a ``"+"``-joined list of components. Each is
    ``"name-semver-stage"``, optionally carrying a ``"<role>:"`` prefix:

    - Plain originating-head: ``"hotspot_unet-0.1.0-scaffold"``
    - Refined: ``"hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-scaffold"``
    - Segmented (crop-to-module arc):
      ``"hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-scaffold"``

    **EVERY component must carry a publishable stage suffix** — the originating
    head, any refiner, and any *upstream* component such as a module segmenter. A
    prod head refined by a scaffold classifier is not publishable; neither is a
    prod head fed by a scaffold segmenter.

    **The check is role-prefix-agnostic by construction** — the suffix test runs
    on the component, and a ``"<role>:"`` prefix cannot change what a string
    *ends with*. That is load-bearing, not incidental: it is what lets a new
    upstream component (the crop-to-module segmenter,
    ``docs/scoping/crop-to-module-arc-2026-07-15.md``) be gated the day it is
    first stamped, with no change here. **Do not "tighten" this into an
    allow-list of known role prefixes** — an unrecognised role would then be
    silently skipped, and a skipped component is an ungated one. Locked by
    ``tests/test_detect.py``.

    ⚠️ **This gate only sees what is STAMPED into a record's model_version.** A
    component that emits no ``SolarDetection`` — a segmenter, say — is invisible
    here unless its version is composed in via
    ``ml.inference.solar.thermal.detect._combine_model_versions``. **The
    stamping, not this function, is the weak link.**

    Examples (with ``PUBLISHABLE_STAGE_SUFFIXES = ("-prod",)``):
        ``"hotspot_unet-0.1.0-prod"`` -> True
        ``"hotspot_unet-0.1.0-scaffold"`` -> False
        ``"hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-prod"`` -> True
        ``"hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-scaffold"`` -> False
        ``"hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-prod"`` -> False
        ``"hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-scaffold"`` -> False
    """
    # Split on "+" — each component is "name-semver-stage", optionally "<role>:"-prefixed.
    components = mv.split("+")
    for component in components:
        # Strip any "<role>:" prefix (refine:, segment:, ...). Cosmetic for a
        # suffix check — a prefix can't change the ending — but it keeps the
        # intent legible and survives a future stage test that isn't a suffix.
        # rpartition returns ("", "", component) when there is no ":", so an
        # unprefixed component falls through unchanged.
        _role, _, stage_carrier = component.rpartition(":")
        if not any(stage_carrier.endswith(s) for s in PUBLISHABLE_STAGE_SUFFIXES):
            return False
    return True


def _is_publishable_extractor_version(ev: str) -> bool:
    return any(ev.endswith(s) for s in PUBLISHABLE_EXTRACTOR_SUFFIXES)


#: Flags judged on the RUN-LEVEL FRACTION of frames, not on any single frame.
#: Value = the fraction that must be EXCEEDED to block.
#:
#: 🔑 `scene_temps_implausible` is here because its per-frame form could not tell a
#: real fault from tight framing, and it was refusing correct flights. Measured
#: 2026-08-07:
#:
#:   block 85 @ Trefl 0.0 (the real fault it was cut from)  -> 100.0% of frames
#:   block 85 @ Trefl 25.0 (factory default)                ->   7.5%
#:   block 85 @ Trefl 37.5 / 45.0 (plausible West Texas)    ->   0.0%
#:   block 072, correct settings, 3 segments                -> 2.5% / 4.4% / 19.3%
#:
#: The physics behind the separation: reflected apparent temperature is a PER-RUN
#: CONSTANT, so a wrong one inverts every frame the same wrong way (100%). Framing
#: varies frame to frame — block 072 flew at 22.9 m AGL, low enough to fill a frame
#: edge-to-edge with panel, leaving no cool reference to anchor p01. That is why its
#: three segments differ threefold under identical settings; a constant error cannot
#: do that.
#:
#: 0.50 sits in the measured gap: 2.6x above the worst good run (19.3%) and 2x below
#: the fault (100%). ⚠️ KNOWN LIMIT, stated rather than hidden: a MODERATELY wrong
#: Trefl (25 °C -> 7.5%) stays under the threshold. The per-frame gate could not catch
#: that either — this is strictly better, not complete. ΔT is near-independent of
#: Trefl, so the residual harm is to ABSOLUTE temperatures only.
FRACTION_GATED_FLAGS: dict[str, float] = {
    "scene_temps_implausible": 0.50,
}


def _build_unpublishable_reasons(
    rich_records: list[SolarDetection],
    seen_extractor_versions: set[str],
    union_quality_flags: set[str],
    total_extractions: int,
    location_id: "Optional[str]" = None,
    quality_flag_frame_counts: "Optional[dict[str, int]]" = None,
) -> list[str]:
    reasons: list[str] = []

    # Site scope of the -prod promotion. A stage suffix is global; the evidence
    # behind it is not. Fails CLOSED on a missing location_id: "I could not tell
    # which site this is" must never read as "publish it".
    if not location_id:
        reasons.append(
            "Site has no [site].location_id, so the detectors' validated scope "
            "cannot be checked. The -prod solar detectors were validated on one "
            "site only; publication requires naming the site."
        )
    elif not any(location_id.startswith(p)
                 for p in PROD_VALIDATED_LOCATION_PREFIXES):
        reasons.append(
            f"Site {location_id!r} is outside the validated scope of the -prod "
            f"solar detectors {list(PROD_VALIDATED_LOCATION_PREFIXES)}. They were "
            f"promoted on single-site evidence (one site, one aircraft, one "
            f"labeller) and deliberately do not travel; validate here before "
            f"publishing."
        )

    # Model versions. Since 2026-08-06 a run legitimately mixes stages: the
    # uniform stack is -prod while hotspot_unet is -candidate. A non-prod finding
    # is therefore WITHHELD from the deliverable (tnv.analyze splits delivered from
    # withheld and the report states which classes it covers) rather than tainting
    # the whole run — previously one candidate record blocked everything, including
    # findings from components that had passed validation.
    #
    # 🔴 What still blocks: having NOTHING left to deliver. An empty deliverable
    # that reports itself as publishable is the failure this replaces the old
    # blanket rule with, not a loosening of it.
    publishable_records = [
        d for d in rich_records if _is_publishable_model_version(d.model_version)
    ]
    if rich_records and not publishable_records:
        non_prod_model_versions = sorted({d.model_version for d in rich_records})
        reasons.append(
            f"No detections from a production model: "
            f"{non_prod_model_versions}. "
            "Only -prod model versions may be delivered to customers, and nothing "
            "in this run qualifies."
        )

    # Non-prod extractor versions seen across all yields
    non_prod_extractor_versions = sorted(
        {
            ev
            for ev in seen_extractor_versions
            if not _is_publishable_extractor_version(ev)
        }
    )
    if non_prod_extractor_versions:
        reasons.append(
            f"Non-production extractor version(s): {non_prod_extractor_versions}. "
            "Upgrade to a production extractor before delivering results."
        )

    # Blocking quality flags — fires regardless of detection count.
    #
    # FRACTION_GATED_FLAGS are excluded here and judged below on the run-level
    # fraction instead: for those, one frame proves nothing.
    blocking_now = {f for f in union_quality_flags
                    if f in BLOCKING_FLAGS and f not in FRACTION_GATED_FLAGS}
    if blocking_now:
        reasons.append(
            "Blocking quality flag(s) present in extraction: "
            + ", ".join(sorted(blocking_now))
        )

    # Fraction-gated flags. See FRACTION_GATED_FLAGS for the measurement this
    # threshold comes from.
    for flag, min_fraction in FRACTION_GATED_FLAGS.items():
        if flag not in union_quality_flags or total_extractions <= 0:
            continue
        n = (quality_flag_frame_counts or {}).get(flag, 0)
        fraction = n / total_extractions
        if fraction > min_fraction:
            reasons.append(
                f"Quality flag {flag!r} on {n}/{total_extractions} frames "
                f"({fraction:.0%}) — above the {min_fraction:.0%} run-level "
                f"threshold, which indicates a per-run calibration fault rather "
                f"than frame composition."
            )

    # Zero extractions is itself a taint signal
    if total_extractions == 0:
        reasons.append(
            "Extractor yielded zero extractions — no data to publish."
        )

    # No-RTK gate (gap-review C5, owner decision 2026-07-25): a site flown
    # without RTK gets `rtk_absent_acknowledged` (the soft downgrade of the
    # blocking `rtk_lost` flag applied when [rtk_gate].bypass=true — see
    # tnv.detect._resolve_rtk_gate). That bypass exists to let a no-RTK
    # flight ANALYZE (the whole point of the downgrade from blocking
    # `rtk_lost`); it was never meant to authorize the resulting anomaly
    # count/coordinates reaching a customer. Non-RTK GPS error (1-3 m)
    # exceeds tnv.cluster's merge tolerance, so the anomaly COUNT on a
    # non-RTK run is tolerance-dependent (observed ~15x swing on Permian
    # R1) and must never headline a customer deliverable. This reason
    # routes the run to deliverable_unpublishable/ exactly like any other
    # unpublishable reason — analysis still runs in full (this function
    # only gates the deliverable/ vs deliverable_unpublishable/ export
    # split downstream in tnv.analyze.run), so permian-r1-full and other
    # [rtk_gate] bypass=true validation flights keep analyzing; only their
    # customer-facing delivery is blocked.
    if "rtk_absent_acknowledged" in union_quality_flags:
        reasons.append(
            "No RTK fix (rtk_absent_acknowledged): this run's anomaly "
            "coordinates are ~1-3 m GPS-grade, not RTK. The anomaly count "
            "is tolerance-dependent (dedup merge distance materially "
            "changes the count) and must not be delivered to a customer "
            "as a precise figure. The run remains fully analyzable for "
            "internal / validation review."
        )

    return reasons


def _expected_panel_fill(cfg: dict, poses: list) -> "tuple[float | None, str]":
    """An ABSOLUTE reference for panel fill, from data the site already carries.

    ``capacity_mw / module_w_dc`` gives the block's module count; times one module's
    footprint gives its panel area; over the flight's bounding box gives the fill
    fraction the segmenter ought to be finding. Nothing new to configure.

    ⚠️ **The bounding box is the weak term, measured not assumed.** Across the three
    2026-07-31 segments of block 072 the SAME nameplate produced expected fills of
    0.343 / 0.230 / 0.534 -- a 2.3x swing driven purely by how much ground each
    segment's path enclosed -- while the measured fill stayed at 0.275-0.353. An
    earlier read of this agreed to 2% on one segment; that was luck, and checking the
    other two segments is what showed it.

    So this is a WIDE-BAND smell test, not a calibration. On those three good runs the
    measured/expected ratio spanned **0.63-1.54**; the broken 0.1.0 segmenter would
    have landed at **0.13-0.29** on the same flights. The gap is real and that is all
    it is claimed to be.
    """
    try:
        site = cfg.get("site") or {}
        loss = cfg.get("loss_model") or {}
        cap_mw = float(site.get("capacity_mw") or 0.0)
        w_dc = float(loss.get("module_w_dc") or 0.0)
        if cap_mw <= 0 or w_dc <= 0:
            return None, "no capacity_mw / module_w_dc in site.toml"
        # SolarCapturePose names these lat_deg / lon_deg. An earlier version read
        # `.latitude` / `.longitude`, found nothing, and reported "too few poses" --
        # which LOOKS like a correct decline and is actually a silent miss. The
        # end-to-end run is what exposed it: 40 frames measured, 0 poses bounded.
        pts = [(p.lat_deg, p.lon_deg) for p in poses
               if getattr(p, "lat_deg", None) is not None
               and getattr(p, "lon_deg", None) is not None]
        if len(pts) < 8:
            return None, "too few poses to bound the flight"
        import math

        m_per_deg = 111_320.0
        lat0 = sorted(q[0] for q in pts)[len(pts) // 2]
        xs = [q[1] * m_per_deg * math.cos(math.radians(lat0)) for q in pts]
        ys = [q[0] * m_per_deg for q in pts]
        box = (max(xs) - min(xs)) * (max(ys) - min(ys))
        if box <= 0:
            return None, "degenerate flight bounding box"
        from ml.inference.solar.thermal.module_crops import (
            MODULE_LONG_M, MODULE_SHORT_M,
        )

        panel_area = (cap_mw * 1e6 / w_dc) * (MODULE_LONG_M * MODULE_SHORT_M)
        return panel_area / box, "nameplate / flight bounding box"
    except Exception:
        return None, "expected fill could not be derived"


def _summarize_scene_temperatures(rows: list[dict]) -> dict:
    """Run-level absolute temperature, from the per-frame rows.

    Deliberately reports the SPREAD across frames, not just an average. The two
    real radiometric failures this platform has had were whole-run offsets — a
    Trefl of 0.0 put block 85 15-23 K too hot, and a Trefl of 77 would have put
    block 072's midday median at 6.2 °C. A mean alone hides neither, but it also
    proves nothing; the min/max of the per-frame medians is what shows whether
    the run sat at one wrong level or drifted.

    ``frames: 0`` for a run with no usable distribution (ortho path, or every
    frame non-finite) — an empty block that says so, rather than a missing key
    a reader has to interpret.
    """
    if not rows:
        return {"frames": 0}
    p50s = sorted(r["p50"] for r in rows)
    return {
        "frames": len(rows),
        "median_of_frame_medians_c": p50s[len(p50s) // 2],
        "min_frame_median_c": p50s[0],
        "max_frame_median_c": p50s[-1],
        "min_c": min(r["min"] for r in rows),
        "max_c": max(r["max"] for r in rows),
        # What every number in this block is worth. Carried HERE rather than
        # left to each reader, because a float prints to 0.1 K and looks that
        # good; the camera's own scale moves 5.4 K on a static scene. See
        # quality.ABSOLUTE_TEMPERATURE_UNCERTAINTY_K for the measurement.
        "uncertainty_k": ABSOLUTE_TEMPERATURE_UNCERTAINTY_K,
        # What every number in this block is worth. Carried HERE rather than
        # left to each reader, because a float prints to 0.1 K and looks that
        # good; the camera's own scale moves 5.4 K on a static scene. See
        # quality.ABSOLUTE_TEMPERATURE_UNCERTAINTY_K for the measurement.
        # How many frames the plausibility gate considered implausible. Already
        # in quality_flag_frame_counts, repeated here so the temperature block
        # is readable on its own — this is the number that qualifies every
        # other number beside it.
        "frames_scene_flagged": sum(1 for r in rows if r["scene_flagged"]),
        "detail": "analysis/scene_temperatures.json",
    }


def _summarize_coverage(frames: list[dict], cfg: dict | None = None,
                        poses: list | None = None,
                        frames_flown: int | None = None) -> dict:
    """Per-run completeness: of the modules the MASK found, how many were examined?

    Reports the one completeness factor a single run can establish, and NAMES the one
    it cannot — because the gap between those two is exactly where an ~81% silent miss
    hid on block 072.

    ``cropped_area_fraction`` = summed crop-box area / masked panel area. Both sides
    are measured from the same frames, so it isolates the **mask -> crop** stage:
    masked panel that never became a crop (``plausible_rows`` rejected the row, the
    pitch derivation failed, the box clipped a frame edge).

    ``panel_area_fraction_median`` = masked panel / frame area. This is the one that
    would have caught block 072 from a SINGLE run: **0.076** under the old segmenter
    against **0.339** under the new one, on a site whose arrays are dense.

    WARNING: do NOT divide ``modules_examined`` by an area-derived module count and
    call it a yield. The subdivision emits boxes INSET relative to a nominal
    2.28 x 1.13 m module, so that ratio runs above 1 (measured 2.65 on real frames)
    and reads as nonsense. Different geometry bases; not a ratio.

    WARNING: it CANNOT see panels the mask never found, and no per-run quantity can.
    That is mask RECALL and it needs ground truth
    (``scripts/eval_module_segmenter_vs_truth.py``). The served segmenter's held-out
    recall lives in its model card, deliberately NOT folded in here, so a reader
    composes the two factors knowingly instead of being handed a false single number.

    WARNING: this is not "N of M modules on the site". Distinct modules cannot be
    resolved across a flight -- without RTK the per-frame GPS scatter (1-3 m) exceeds
    the 1.13 m module pitch, so repeat views of one module are indistinguishable from
    two different modules (measured dedup ratio: 1.00). Counts are module-FRAME
    observations.

    ``frames_flown`` is the run's total extraction count, and every number here is a
    measurement over ``frames_measured`` of it -- NOT over the flight.

    🔴 **Why that has to be stated (block 087 seg 3, 2026-08-12).** A frame carrying a
    BLOCKING quality flag returns no detections and contributes no coverage row, so it
    leaves this block entirely. On seg 3 that was **201 of 432 frames (46.5%)** --
    ``scene_temps_implausible``, which is fraction-gated at 0.50 and so did NOT trip
    the run-level gate, missing it by 3.5 points. The block then read
    ``frames_measured: 231``, which is indistinguishable from a complete measurement
    of a 231-frame flight. The arithmetic was exact on all three sorties
    (1372-68=1304, 1834-133=1701, 432-201=231), and every input was already in
    ``detect_summary.json`` -- in three different places a reader had to join by hand.

    ⇒ A counter states what it counted OUT OF, or a dropped population reads as a
    clean measurement. Same discipline as ``scene_temperature.frames_scene_flagged``
    just above, and as the #619 prod counter.
    """
    n = len(frames)
    if not n:
        out = {"frames_measured": 0,
               "note": "no per-frame coverage recorded (ortho path, or no segmenter)"}
        # 🔴 Zero measured out of a real flight is NOT the ortho path -- it is a run
        # whose every frame was blocked. The note above would misattribute it, so the
        # denominator has to appear on this branch too. This is the branch where a
        # missing denominator does the most damage.
        if frames_flown:
            out["frames_flown"] = frames_flown
            out["frames_not_measured"] = frames_flown
            out["note"] = (
                f"no per-frame coverage recorded for any of {frames_flown} frames "
                "flown -- every frame was blocked, or this is the ortho path / no "
                "segmenter"
            )
        return out
    examined = sum(int(f.get("modules_examined", 0)) for f in frames)
    mask_px = sum(float(f.get("mask_px", 0.0)) for f in frames)
    crop_px = sum(float(f.get("cropped_px", 0.0)) for f in frames)
    areas = sorted(float(f.get("panel_area_fraction", 0.0)) for f in frames)
    out = {
        "frames_measured": n,
        "frames_with_modules": sum(1 for f in frames if f.get("modules_examined", 0) > 0),
        # The denominator, so `frames_measured` cannot read as the whole flight. See
        # the docstring: seg 3 measured 231 and flew 432.
        "frames_flown": frames_flown,
        "frames_not_measured": (
            max(0, frames_flown - n) if isinstance(frames_flown, int) else None),
        "frames_not_measured_fraction": (
            round(max(0, frames_flown - n) / frames_flown, 4)
            if isinstance(frames_flown, int) and frames_flown > 0 else None),
        "modules_examined": examined,
        "modules_examined_per_frame_mean": round(examined / n, 2),
        "cropped_area_fraction": round(crop_px / mask_px, 4) if mask_px > 0 else None,
        "panel_area_fraction_median": round(areas[n // 2], 4),
        "measures": "the mask->crop stage ONLY",
        "does_not_measure": (
            "panels the mask never found (that is segmenter recall, needs ground "
            "truth: scripts/eval_module_segmenter_vs_truth.py) - compose the two "
            "factors deliberately"
        ),
        "not_distinct_modules": (
            "counts are module-FRAME observations; distinct modules cannot be "
            "resolved across a flight without RTK (GPS scatter 1-3 m > 1.13 m pitch)"
        ),
    }
    # An ABSOLUTE reference, so a uniformly under-masking segmenter is visible. A
    # flight-RELATIVE test cannot do this: measured on block 072, a "frame far below
    # the flight median" rule fires 8/50 under the broken segmenter and 8/50 under
    # the good one, because the under-masking is uniform and the median moves with it.
    if cfg is not None and poses:
        exp, basis = _expected_panel_fill(cfg, poses)
        out["expected_panel_area_fraction"] = round(exp, 4) if exp else None
        out["expected_basis"] = basis
        if exp and exp > 0:
            ratio = out["panel_area_fraction_median"] / exp
            out["measured_over_expected"] = round(ratio, 3)
            # Band is WIDE and PROVISIONAL: calibrated on 3 good runs of ONE block
            # (ratios 0.63-1.54) against the broken segmenter (0.13-0.29). It warns,
            # it does not gate -- a wrong nameplate or an irregular block must never
            # block a run, and the bounding-box term alone swings 2.3x.
            if not (0.4 <= ratio <= 2.5):
                out["coverage_warning"] = (
                    f"panel fill {out['panel_area_fraction_median']:.3f} is "
                    f"{ratio:.2f}x the {exp:.3f} expected from nameplate/flight box - "
                    f"the segmenter may be under- or over-masking this flight"
                )
    return out


def _summarize_rtk(
    *,
    rtk_fix_count: int,
    rtk_no_fix_count: int,
    horizontal_accuracy_samples: list[float],
) -> dict:
    """Aggregate the run's per-frame RTK signal into the ``rtk`` block of
    ``detect_summary.json`` (gap-review C5).

    This is the ONLY place ``SolarCapturePose.rtk_fix`` /
    ``horizontal_accuracy_m`` survive past the per-frame extraction loop —
    see the Step 4 accumulation above. Without this, RTK status/accuracy
    was extraction-time-only metadata, unreachable at ``tnv.analyze`` time
    (which reads only ``analysis/raw_anomalies.json`` +
    ``analysis/detect_summary.json``).

    ``status`` values:
      - ``"rtk"``     — every posed frame reported ``rtk_fix=True``.
      - ``"no_rtk"``  — every posed frame reported ``rtk_fix=False``.
      - ``"mixed"``   — some frames fixed, some not. Treated as no_rtk by
        the tolerance-derivation + delivery-gate logic downstream (a run
        that can't guarantee RTK accuracy across every frame can't claim
        it for the run as a whole) — see
        :func:`tnv.cluster.derive_spatial_tolerance_m`.
      - ``"unknown"`` — no posed frames at all (validated_ortho path,
        whose ``capture_pose`` is always ``None`` — Terra/Pix4D bake
        georeferencing in upstream — or a hand-crafted/Terra-legacy
        ``raw_anomalies.json`` with no ``detect_summary.json`` at all).

    ``aggregate_horizontal_accuracy_m`` is the arithmetic mean of every
    frame's ``horizontal_accuracy_m`` where the EXIF field was present
    (regardless of fix status — a receiver can report a std-dev estimate
    while in RTK float, not just RTK fixed). ``None`` when no frame
    reported one, which happens even on ``status="rtk"`` runs if the
    aircraft's GPS module doesn't populate ``drone-dji:RtkStdLon``.
    """
    pose_count = rtk_fix_count + rtk_no_fix_count
    if pose_count == 0:
        status = "unknown"
    elif rtk_no_fix_count == 0:
        status = "rtk"
    elif rtk_fix_count == 0:
        status = "no_rtk"
    else:
        status = "mixed"

    aggregate_h_acc = (
        sum(horizontal_accuracy_samples) / len(horizontal_accuracy_samples)
        if horizontal_accuracy_samples
        else None
    )

    return {
        "status": status,
        "pose_count": pose_count,
        "rtk_fix_count": rtk_fix_count,
        "no_fix_count": rtk_no_fix_count,
        "accuracy_sample_count": len(horizontal_accuracy_samples),
        "aggregate_horizontal_accuracy_m": aggregate_h_acc,
    }


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


#: on_progress(done, total) — called once per extracted frame. Best-effort: detect
#: swallows anything it raises rather than losing an hour of work to a display bug.
ProgressCallback = Callable[[int, int], None]


def run(site_dir: Path, *, force: bool = False,
        on_progress: Optional[ProgressCallback] = None) -> dict:
    """
    Orchestrate thermography solar extraction -> ML solar inference.

    1. Load and validate site.toml [detect] block.
    2. Build SolarAmbient and SolarCalibration from config.
    3. Dispatch to extract_ortho or extract_rjpeg based on source_type.
    4. Iterate the generator; cross-check provenance per yield; run detect().
    5. Determine publishability.
    6. Write analysis/raw_anomalies.json, solar_detections.json,
       detect_summary.json.
    7. Return result dict.

    Parameters
    ----------
    site_dir
        Site directory containing ``site.toml``.
    force
        If True, overwrite a prior run's ``analysis/detect_summary.json``.
        Default False (refuses to overwrite — working agreement #6).
    on_progress
        Optional ``(done, total)`` callback, fired once per extracted frame so a
        caller can show a progress bar over the ~hour this takes. ``total`` is the
        frame count resolved before extraction starts (1 for the ortho path).
        Best-effort: anything it raises is logged at debug and the run continues.

    Returns
    -------
    dict with keys:
        raw_anomalies_json, solar_detections_json, summary_json,
        detection_count, raw_anomaly_count, unpublishable
    """
    site_dir = site_dir.resolve()
    # Idempotency guard (working agreement #6 — audit log everything): refuse
    # to overwrite a prior run's summary unless force=True. The summary file
    # is the committed-run sentinel. NOTE: raw_anomalies.json is also
    # overwritten by run() and is downstream of tnv.analyze; the gate here is
    # the summary, which is the canonical audit anchor.
    _summary_idempotency_path = site_dir / "analysis" / "detect_summary.json"
    if _summary_idempotency_path.exists() and not force:
        raise FileExistsError(
            f"{_summary_idempotency_path} already exists from a prior run. "
            "Re-running would overwrite that audit evidence. Pass force=True "
            "(or --force on the CLI) to confirm, or rename/archive the "
            "analysis/ directory first."
        )
    cfg = _load_site_cfg(site_dir)
    dcfg = _require_detect_cfg(cfg)

    source_type: str = dcfg["source_type"]
    tenant_id: str = dcfg["tenant_id"]
    site_id: str = dcfg["site_id"]
    mission_id: str = dcfg["mission_id"]

    _audit_common = dict(
        site_dir=site_dir,
        tenant_id=tenant_id,
        site_id=site_id,
        mission_id=mission_id,
        domain="solar",
        actor="tnv.detect.run",
    )

    _audit_emit(
        **_audit_common,
        event_type="pipeline.run_started",
        severity="info",
        details={"source_type": source_type, "force": force},
    )

    # 🔴 The acquisition plausibility check runs HERE, on the run, not only
    # at intake. `tnv.acquisition_check` was built (#515) to catch placeholder
    # values being fed to the radiometry as measurements -- but it was wired only
    # into the intake wizard and the operator GUI's review-submit screen. A site
    # created before it existed, or edited by hand afterwards, was never checked
    # by anything, and `tnv detect` would consume the placeholder in silence.
    #
    # Measured 2026-09-01: 12 site.toml files on this machine still carry
    # `rh_percent = 0.0` and/or `pressure_hpa = 0.0`, including all three
    # block-087 sorties and all three block-085 sorties. The module's own
    # docstring records what that costs: correcting block 072's zeros on
    # 2026-08-03 moved that flight's median scene temperature by +2.6 to +4.9 C.
    #
    # ⚠️ WARN, DO NOT BLOCK. That is `acquisition_check`'s stated
    # contract ("returns findings; the caller decides", and the pre-flight gate
    # is the thing that refuses to fly). Blocking here would strand every
    # existing site. What it must NOT do is stay silent, which is what it did.
    acquisition_findings: list = []
    try:
        from tnv.acquisition_check import check_acquisition
        acquisition_findings = [
            {"field": f.field, "severity": f.severity, "message": f.message,
             "observed": f.observed}
            for f in check_acquisition(cfg, frames_dir=None)
        ]
    except Exception:
        # Never let a plausibility check take down a detect run. But do not let
        # the failure read as "nothing wrong" either -- an empty list and a
        # crashed checker are different things, so record which happened.
        logger.exception("acquisition plausibility check failed; continuing")
        acquisition_findings = [{"field": "_checker", "severity": "error",
                                 "message": "the acquisition check itself "
                                            "raised; findings are UNKNOWN, "
                                            "not absent", "observed": None}]
    for _f in acquisition_findings:
        # Once per finding, not once per frame. The SDK already logs its own
        # clamp per image (1372 identical lines on block 087), which is exactly
        # how a real problem becomes scrollback.
        logger.warning("acquisition.%s: %s (observed: %r)",
                       _f["field"], _f["message"], _f["observed"])
    if acquisition_findings:
        _audit_emit(
            **_audit_common,
            event_type="calibration.iec_validity_warning",
            severity="warning",
            details={"field": "acquisition_block",
                     "findings": acquisition_findings},
        )

    # 🔴 AND THE RECORDED CLAIMS, HERE, BEFORE THE WORK. `tnv.claims`
    # (#795/#798) makes a written-down constraint able to FAIL. It shipped as
    # `python -m tnv.claims` and nothing else -- no CI job, no pipeline stage --
    # which is the shape it was built to end: a check wired only where nobody
    # runs it is a check that cannot fail. Two of its five claims need only
    # `site.toml`, so they belong on the detect path; the other three need a
    # crop cache or a holdout that live outside the repo (ADR-0032) and are
    # checked by the trainer, which has those paths.
    #
    # ⚠️ WARN, DO NOT BLOCK -- the same contract as the acquisition check
    # above. `gate_below_physics` REFUTED means the flat same-frame constant
    # exceeds what a real outage produces at this site's wind, so real faults
    # are being rejected; that is a reason to say so loudly on every run, not a
    # reason to refuse to process a flight that has already been flown.
    claim_findings: list = []
    try:
        from tnv.claims import check_all as _check_claims
        claim_findings = [
            {"claim": c.name, "status": c.status, "detail": c.detail,
             "ok": c.ok, "evidence": c.evidence}
            for c in _check_claims(site_dir)
            # The three that need evidence this caller cannot supply would
            # report `unknown` on EVERY run. Recording a permanent unknown
            # teaches a reader to skip the block, which costs more than the
            # completeness is worth -- and their real check lives in the
            # trainer. `_CLAIMS_ON_THE_DETECT_PATH` names them so dropping one
            # is a decision rather than an omission.
            if c.name in _CLAIMS_ON_THE_DETECT_PATH
        ]
    except Exception:
        logger.exception("recorded-claims check failed; continuing")
        claim_findings = [{"claim": "_checker", "status": "unknown",
                           "ok": False, "evidence": {},
                           "detail": "the claims check itself raised; the "
                                     "claims are UNKNOWN, not established"}]
    for _c in claim_findings:
        if _c["status"] == "refuted":
            logger.warning("claim REFUTED -- %s: %s", _c["claim"], _c["detail"])
        elif not _c["ok"]:
            # ⚠️ At info, not silence. "We could not check" and "we checked
            # and it is fine" are the same sentence to a reader and opposite
            # facts -- that is the whole of `tnv.claims`' one rule.
            logger.info("claim not established -- %s: %s",
                        _c["claim"], _c["detail"])
    _unestablished = [c for c in claim_findings if not c["ok"]]
    if _unestablished:
        # Reuses the event type the operator app already reads (the calibration
        # narrator, suggested actions and the assistant panel all consume
        # `calibration.iec_validity_warning`). Both claims on this path ARE
        # calibration claims -- one is the pyranometer's traceability, the
        # other the physics the same-frame gate rests on -- so this is the
        # right channel rather than a convenient one. A new event type would
        # have no consumer, which is how the finding this wiring came from got
        # made in the first place.
        _audit_emit(
            **_audit_common,
            event_type="calibration.iec_validity_warning",
            severity="warning",
            details={"field": "recorded_claims", "findings": _unestablished},
        )

    try:
        result = _run_detect_body(
            acquisition_findings=acquisition_findings,
            claim_findings=claim_findings,
            on_progress=on_progress,
            site_dir=site_dir,
            cfg=cfg,
            dcfg=dcfg,
            source_type=source_type,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            _audit_common=_audit_common,
        )
    except Exception as exc:
        _audit_emit(
            **_audit_common,
            event_type="pipeline.run_failed",
            severity="error",
            details={
                "exception_type": type(exc).__name__,
                "exception_message": str(exc),
            },
        )
        raise

    _audit_emit(
        **_audit_common,
        event_type="pipeline.run_completed",
        severity="info",
        details={
            "detection_count": result["detection_count"],
            "unpublishable": result["unpublishable"],
        },
    )
    return result


#: The recorded claims `tnv detect` evaluates on the run. Deliberately a
#: SUBSET, and each exclusion is a decision rather than an omission:
#:
#: * ``crop_cache_joins`` / ``holdout_is_random`` need a celsius crop cache or
#:   an evaluation holdout, and both live OUTSIDE the repo (ADR-0032:
#:   confidential customer imagery). A caller without those paths gets
#:   ``unknown`` from them on every run forever, and a block of permanent
#:   unknowns is read once and skipped thereafter. They are HARD-GATED in
#:   ``ml/training/solar/thermal/train_artifact_rejector.py``, which has both
#:   paths and for which a wrong answer is a silently mistrained model.
#: * ``labels_carry_their_grid`` belongs to the verdict corpus, which `detect`
#:   does not read. It runs in ``tnv.analyze``.
#: * ``irradiance_is_traceable`` is covered one layer up: ``check_acquisition``
#:   above reports the same gaps AND the stale/unparseable calibration, and it
#:   runs at INTAKE as well, where an expired certificate can still be fixed
#:   before the flight. Running both would print the same fact twice on every
#:   run, and duplicate warnings are how a real one becomes scrollback -- the
#:   exact failure the per-finding loop above was written to avoid.
#:   ``tests/test_claims_are_wired.py`` pins that coverage so the two cannot
#:   drift apart silently.
_CLAIMS_ON_THE_DETECT_PATH = ("gate_below_physics",)


def _run_detect_body(
    *,
    on_progress: Optional[ProgressCallback] = None,
    site_dir: Path,
    cfg: dict,
    dcfg: dict,
    source_type: str,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    _audit_common: dict,
    acquisition_findings: "Optional[list]" = None,
    claim_findings: "Optional[list]" = None,
) -> dict:

    ambient = _build_ambient(cfg, dcfg)

    # PR γ — resolve EXIF NUC for R-JPEG runs before building calibration
    # so the EXIF preference shows up in calibration.source_resolved. The
    # frames_dir resolution + R-JPEG glob is hoisted here from the
    # extraction-generator block (Step 3 below) so the result can be reused;
    # the actual extraction generator is built from the same `rjpeg_paths`
    # variable.
    rjpeg_paths: list[Path] = []
    frames_dir: Path | None = None
    exif_nuc_value = _peek_exif_nuc(
        cfg=cfg, dcfg=dcfg, site_dir=site_dir, source_type=source_type
    )

    calibration = _build_calibration(
        cfg, dcfg, site_dir, exif_nuc_value=exif_nuc_value
    )
    calibration_sources = _resolve_calibration_sources(
        cfg, dcfg, site_dir, exif_nuc_value=exif_nuc_value
    )

    # Record where each calibration field's value came from before any
    # extraction work. Always emit, even when every source is "acquisition"
    # — compliance queries the source map to assert intake-driven coverage
    # across the fleet, so the negative case (everything captured) is
    # signal too.
    _audit_emit(
        **_audit_common,
        event_type="calibration.source_resolved",
        severity="info",
        details=dict(calibration_sources),
    )

    # Soft IEC validity gate. Per-frame R-JPEG detection with a default
    # emissivity will degrade radiometric accuracy enough to affect
    # PID / cell-crack ΔT diagnoses; ortho path is bound to whatever Terra /
    # Pix4D used at processing time so the gate is irrelevant there.
    if _should_emit_iec_validity_warning(calibration_sources, source_type):
        logger.warning(
            "calibration.iec_validity_warning: emissivity fell back to IEC "
            "default for R-JPEG run; non-trivial radiometric diagnoses will "
            "degrade. Set [acquisition].emissivity on intake.",
            extra={
                "emissivity": calibration.emissivity,
                "source_type": source_type,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )
        _audit_emit(
            **_audit_common,
            event_type="calibration.iec_validity_warning",
            severity="warning",
            details={
                "field": "emissivity",
                "fell_back_to": "iec_default",
                "value": calibration.emissivity,
                "source_type": source_type,
                "reason": (
                    "Per-frame R-JPEG detection with no operator-provided "
                    "emissivity will degrade radiometric accuracy."
                ),
            },
        )

    # Soft IEC validity gate — SDK binding absent (split-off from PR ε'
    # of the SDK-shim arc; the rig-independent half). Per-frame R-JPEG
    # runs invert via the DJI Thermal SDK per PR γ.5; without the
    # binding on the import path the extractor crashes mid-iteration
    # with a NotImplementedError install-hint. The gate surfaces the
    # same condition early so the audit trail records it cleanly + the
    # operator sees a clear warning before the run blows up downstream.
    if _should_warn_missing_sdk_binding(source_type):
        logger.warning(
            "calibration.iec_validity_warning: DJI Thermal SDK binding "
            "(dji_thermal_sdk) is not importable for R-JPEG run; the per-"
            "frame radiometric inversion will raise NotImplementedError "
            "mid-iteration. Install via `pip install -r requirements-dji.txt` "
            "+ configure the native DJI Thermal SDK binary per the file "
            "header. SDK-shimmed runs are the canonical R-JPEG path per "
            "PR γ-of-camera-cal.",
            extra={
                "vendor": "dji",
                "source_type": source_type,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )
        _audit_emit(
            **_audit_common,
            event_type="calibration.iec_validity_warning",
            severity="warning",
            details={
                "field": "sdk_binding",
                "fell_back_to": "not_installed",
                "vendor": "dji",
                "source_type": source_type,
                "reason": (
                    "DJI Thermal SDK binding not importable on R-JPEG "
                    "run; the per-frame inversion will raise "
                    "NotImplementedError mid-iteration. SDK-shimmed "
                    "runs are the canonical R-JPEG path per PR γ-of-"
                    "camera-cal."
                ),
            },
        )

    # PR γ — atmospheric transmittance for the per-frame R-JPEG path.
    # Ortho path is skipped because Terra / Pix4D bake atmospheric effects
    # in at processing time; emitting our IEC Annex B τ for an ortho run
    # would be misleading provenance.
    distance_m, distance_source = _resolve_distance(cfg)
    if source_type == "rjpeg_frame":
        _emit_atmospheric_transmittance_event(
            ambient=ambient,
            distance_m=distance_m,
            distance_source=distance_source,
            audit_common=_audit_common,
        )
        if _should_warn_missing_distance(distance_source, source_type):
            logger.warning(
                "calibration.iec_validity_warning: distance_to_target_m is "
                "not set on intake for R-JPEG run; atmospheric transmittance "
                "skipped. Set [acquisition].distance_to_target_m on intake.",
                extra={
                    "source_type": source_type,
                    "tenant_id": tenant_id,
                    "site_id": site_id,
                    "mission_id": mission_id,
                },
            )
            _audit_emit(
                **_audit_common,
                event_type="calibration.iec_validity_warning",
                severity="warning",
                details={
                    "field": "distance_to_target_m",
                    "fell_back_to": "missing",
                    "source_type": source_type,
                    "reason": (
                        "Per-frame R-JPEG run with no operator-provided "
                        "distance can't apply atmospheric transmittance "
                        "correction. Set [acquisition].distance_to_target_m."
                    ),
                },
            )

    # ------------------------------------------------------------------
    # Step 3: Build the extraction generator  (body of _run_detect_body)
    # ------------------------------------------------------------------
    _input_path_summary: dict = {}

    if source_type == "validated_ortho":
        ortho_path = _resolve_path(dcfg["validated_ortho"]["ortho_path"], site_dir)
        _input_path_summary["ortho_path"] = str(ortho_path)

        # One ortho is one extraction: a bar over a single item is noise, so the
        # total is 1 and the renderer simply completes.
        expected_frame_total = 1

        # OrthoValidationError is NOT caught — it is the thermography agent's
        # intentional hard-fail on a bad ortho.  Let it propagate.
        extraction_iter = extract_ortho(
            ortho_path=ortho_path,
            ambient=ambient,
            calibration=calibration,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
        )

    else:  # rjpeg_frame
        frames_dir = _resolve_path(dcfg["rjpeg_frame"]["frames_dir"], site_dir)
        _input_path_summary["frames_dir"] = str(frames_dir)

        # Collect R-JPEG paths.  DJI thermal frames are *_T.JPG by convention;
        # fall back to all .JPG/.jpg if none match (operator may use a flat
        # naming scheme).
        if not frames_dir.is_dir():
            raise FramesNotFoundError(
                f"[detect.rjpeg_frame].frames_dir does not exist: {frames_dir}\n"
                "Nothing was read and nothing was written. This is usually a "
                "stale drive letter -- an SD card mounts as D: in the field "
                "and the archive lives somewhere else. Fix frames_dir in "
                f"{site_dir / 'site.toml'} and re-run."
            )

        rjpeg_paths = sorted(frames_dir.glob("*_T.JPG"))
        if not rjpeg_paths:
            rjpeg_paths = sorted(frames_dir.glob("*.[Jj][Pp][Gg]"))
        if not rjpeg_paths:
            raise FramesNotFoundError(
                f"No frames in [detect.rjpeg_frame].frames_dir: {frames_dir}\n"
                "The directory exists but holds no *_T.JPG and no *.JPG. "
                "Nothing was read and nothing was written. Check that the "
                "thermal frames were copied, not just the visible ones."
            )

        # PR γ — plumb [acquisition].distance_to_target_m through to the
        # extractor so the SDK consumes the operator's nominal AGL. Note the
        # per-frame EXIF/XMP RelativeAltitude takes precedence over this
        # mission-level value where present (see _per_frame_distance_m).
        rtk_gate = _resolve_rtk_gate(cfg)
        if rtk_gate["bypass"]:
            # On the record before a single frame is read: this run knowingly
            # accepts ~1-3 m GPS geolocation instead of centimetre RTK.
            logger.warning(
                "rtk_gate.bypassed: site declares no RTK module; `rtk_lost` "
                "will be downgraded to `rtk_absent_acknowledged` for every "
                "frame. Reason: %s",
                rtk_gate["bypass_reason"],
            )
            _audit_emit(
                **_audit_common,
                event_type="rtk_gate.bypassed",
                severity="warning",
                details=dict(rtk_gate),
            )
        extract_params = RJPEGExtractionParams(
            distance_m_override=distance_m,
            rtk_gate_bypass=rtk_gate["bypass"],
            gsd_calibration=_gsd_calibration_from_cfg(cfg),
        )

        # What progress is measured against. Known before the first frame is read,
        # which is what lets the run say "312/1455" rather than counting upward into
        # the dark.
        expected_frame_total = len(rjpeg_paths)
        extraction_iter = extract_rjpeg(
            image_paths=rjpeg_paths,
            ambient=ambient,
            calibration=calibration,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            params=extract_params,
        )

    # ------------------------------------------------------------------
    # Step 4: Iterate generator; cross-check; run inference
    # ------------------------------------------------------------------
    rich_records: list[SolarDetection] = []
    #: Every module examined across the flight, plus each frame's median. The
    #: uniform-warm detector is a whole-flight POST-PASS: its signal is a module
    #: against a rolling-TIME baseline of neighbouring frames, which no single
    #: frame can supply.
    uniform_observations: list = []
    uniform_frame_medians: list[float] = []
    coverage_frames: list[dict] = []
    #: (measured_px, expected_px) per plausible row, for the lattice
    #: self-check. Costs one autocorrelation per row on a mask and an
    #: array the frame already holds.
    lattice_samples: list[tuple[float, float]] = []
    #: Per-gate crop counts, accumulated across frames. Carries the firing
    #: count of the one gate on the crop path that still DELETES.
    gate_counts: dict = {}
    #: Provenance of the first frame that yielded modules — the post-pass emits
    #: mission-level records, so it borrows a real extraction's provenance rather
    #: than inventing one, keeping extractor_version/params in the audit trail.
    uniform_provenance: dict = {}
    #: frame_id -> that frame's extraction provenance. 🔴 The uniform head
    #: emits one detection per CLUSTER, anchored to its primary module's frame,
    #: so its provenance must be that frame's -- not the run's first.
    uniform_provenance_by_frame: dict = {}
    raw_anomalies = []
    seen_extractor_versions: set[str] = set()
    seen_quality_flags: set[str] = set()
    #: Per-flag FRAME counts, not just the union. Needed because some flags are
    #: only meaningful as a run-level fraction — see FRACTION_GATED_FLAGS.
    quality_flag_frame_counts: dict[str, int] = {}
    #: Per-frame ABSOLUTE temperature distributions — the evidence the
    #: extractor's `-candidate` pin is about. Written to
    #: analysis/scene_temperatures.json; see the accumulation site below.
    scene_temp_rows: list[dict] = []
    total_extractions: int = 0
    any_blocking_gate_fired: bool = False

    # Mission-level radiometric-inversion accumulators (γ.5 follow-up of
    # the SDK-shim arc). Solar mirrors substation's emit shape from
    # `tnv.substation._run_substation_body` and adds
    # `distance_source_counts` aggregated from the per-frame plumb-through
    # γ.5 wired into `frame_extractor_params["distance_source"]`. R-JPEG
    # only — ortho radiometrics are baked in by Terra / Pix4D at
    # processing time so emitting our own inversion event would mislead.
    radiometric_vendor_counts: dict[str, int] = {}
    radiometric_distance_source_counts: dict[str, int] = {}
    radiometric_planck_sample: dict | None = None
    radiometric_min_c: float = float("inf")
    radiometric_max_c: float = float("-inf")
    radiometric_mean_c_sum: float = 0.0
    radiometric_frames_with_stats: int = 0

    # RTK / accuracy accumulators (gap-review C5). `extraction.capture_pose`
    # (thermography.extract.solar.contract.SolarCapturePose) carries
    # `rtk_fix` + `horizontal_accuracy_m` per rjpeg_frame extraction but was
    # previously discarded after georeferencing — never persisted past this
    # loop. Surfacing it here + into detect_summary.json (Step 6) is what
    # makes RTK status/accuracy reachable at tnv.analyze time for the
    # per-run dedup-tolerance derivation (tnv.cluster.derive_spatial_tolerance_m).
    # None (ortho path; capture_pose is always None for validated_ortho —
    # see thermography.extract.solar.contract.SolarThermalExtraction
    # docstring) contributes to neither counter, so an ortho run's
    # rtk_pose_count stays 0 and tnv.analyze treats it as "unknown" basis.
    rtk_fix_count: int = 0
    rtk_no_fix_count: int = 0
    rtk_horizontal_accuracy_samples: list[float] = []
    # Same poses, kept for the coverage block's expected-fill reference: the flight's
    # bounding box is what the nameplate panel area is divided by.
    poses_seen: list = []

    try:
        for extraction in extraction_iter:
            # Tenant/site/mission cross-check per yield — hard raise
            _cross_check(
                "tenant_id", tenant_id, extraction.provenance["tenant_id"]
            )
            _cross_check("site_id", site_id, extraction.provenance["site_id"])
            _cross_check(
                "mission_id", mission_id, extraction.provenance["mission_id"]
            )

            # Track extractor metadata
            ev = extraction.provenance.get("extractor_version", "")
            if ev:
                seen_extractor_versions.add(ev)
            seen_quality_flags.update(extraction.quality_flags)
            for _flag in extraction.quality_flags:
                quality_flag_frame_counts[_flag] = (
                    quality_flag_frame_counts.get(_flag, 0) + 1)

            # RTK / accuracy accumulation (gap-review C5). Runs regardless of
            # the blocking-quality-gate outcome below — a frame with a
            # degraded/absent fix is exactly the data point this aggregate
            # needs to see, not one to skip.
            _pose = extraction.capture_pose
            if _pose is not None:
                poses_seen.append(_pose)
                if getattr(_pose, "rtk_fix", False):
                    rtk_fix_count += 1
                else:
                    rtk_no_fix_count += 1
                _h_acc = getattr(_pose, "horizontal_accuracy_m", None)
                if _h_acc is not None:
                    rtk_horizontal_accuracy_samples.append(float(_h_acc))

            if extraction.has_blocking_quality_issue():
                any_blocking_gate_fired = True
                logger.info(
                    "Quality gate fired on extraction (blocking flags present); "
                    "detect() will return [] for this tile/frame",
                    extra={
                        "source_type": source_type,
                        "flags": list(extraction.quality_flags),
                        "tenant_id": tenant_id,
                        "site_id": site_id,
                        "mission_id": mission_id,
                    },
                )
                _audit_emit(
                    **_audit_common,
                    event_type="extraction.quality_gate_fired",
                    severity="warning",
                    details={
                        "blocking_flags": sorted(
                            f for f in extraction.quality_flags if f in BLOCKING_FLAGS
                        ),
                        "all_flags": sorted(extraction.quality_flags),
                        "source_type": source_type,
                    },
                )

            # --- Retain the frame's ABSOLUTE temperature distribution.
            #
            # 🔴 The platform kept `delta_t_c` and nothing else. Every absolute
            # temperature the extractor produced was discarded at the end of
            # this loop — including the percentiles `check_scene_plausibility`
            # had just computed to decide the flag. That is circular: the
            # extractor is pinned at `-candidate` BECAUSE its absolute
            # temperatures are unverified, and the evidence that would settle it
            # was being thrown away frame by frame.
            #
            # Retaining it costs one dict per frame and makes the question
            # answerable against a field reference reading
            # (`[acquisition].ground_truth_*`, #571) without re-running detect.
            # Best-effort: a stats failure must never sink a run that is
            # otherwise fine — this is evidence collection, not a gate.
            try:
                _stats = scene_temperature_stats(extraction.data)
            except Exception:  # noqa: BLE001 — never break a run to take a note
                logger.warning("scene temperature stats failed for a frame",
                               exc_info=True)
                _stats = None
            if _stats is not None:
                _raw = (extraction.provenance.get("raw_paths") or [""])[0]
                scene_temp_rows.append({
                    "frame": Path(_raw).name if _raw else "",
                    "captured_utc": (
                        extraction.capture_timestamp_utc.isoformat()
                        if extraction.capture_timestamp_utc is not None else None
                    ),
                    # The ambient this frame was judged against, so a row is
                    # self-contained: "p01 was 8 K above ambient" is only
                    # checkable if the ambient used is on the row.
                    "ambient_air_temp_c": getattr(
                        extraction.ambient, "air_temp_c", None),
                    "scene_flagged": "scene_temps_implausible" in extraction.quality_flags,
                    **_stats,
                })

            total_extractions += 1

            # Progress. Detect is ~95% of a run's wall clock and used to announce
            # "starting" and then nothing for an hour, so an operator could not tell
            # a slow run from a hung one. Best-effort by design: a progress callback
            # is a display concern and must never be able to sink a detect run.
            if on_progress is not None:
                try:
                    on_progress(total_extractions, expected_frame_total)
                except Exception:  # pragma: no cover - display must not break work
                    logger.debug("progress callback failed", exc_info=True)

            # Radiometric per-frame stats accumulation (γ.5 follow-up).
            # R-JPEG only — ortho path skips this branch because Terra /
            # Pix4D bake the radiometric inversion in at processing time.
            if source_type == "rjpeg_frame":
                _extractor_params = extraction.provenance.get(
                    "extractor_params", {}
                )
                _vendor = _extractor_params.get("vendor", "unknown")
                radiometric_vendor_counts[_vendor] = (
                    radiometric_vendor_counts.get(_vendor, 0) + 1
                )
                _dsrc = _extractor_params.get("distance_source", "unknown")
                radiometric_distance_source_counts[_dsrc] = (
                    radiometric_distance_source_counts.get(_dsrc, 0) + 1
                )
                if radiometric_planck_sample is None:
                    radiometric_planck_sample = dict(
                        _extractor_params.get("planck_constants") or {}
                    )
                _arr = getattr(extraction, "data", None)
                if _arr is not None and hasattr(_arr, "min"):
                    try:
                        radiometric_min_c = min(
                            radiometric_min_c, float(_arr.min())
                        )
                        radiometric_max_c = max(
                            radiometric_max_c, float(_arr.max())
                        )
                        radiometric_mean_c_sum += float(_arr.mean())
                        radiometric_frames_with_stats += 1
                    except (ValueError, TypeError):
                        pass

            # Run inference — do NOT wrap in try/except.
            # ValueError from missing provenance is a programming error and
            # MUST surface to the operator.
            # Save per-detection crop thumbnails under analysis/thumbnails so the
            # review-queue card can show the actual defect (opt-in; ml.detect only
            # writes them on the crop-to-module rjpeg path).
            # `module_sink` collects EVERY module examined, not just defective
            # ones — the uniform-warm post-pass needs the healthy population as
            # its baseline. Observations arrive with frame_order=-1 and are
            # stamped here, because only this loop knows the capture order.
            _frame_modules: list = []
            chunk: list[SolarDetection] = detect(
                extraction, thumbnail_dir=site_dir / "analysis" / "thumbnails",
                module_sink=_frame_modules,
                coverage_sink=coverage_frames,
                lattice_sink=lattice_samples,
                gate_counts_sink=gate_counts,
                module_dims=_module_dims_from_cfg(cfg, site_dir),
                gsd_calibration=_gsd_calibration_from_cfg(cfg),
                module_gap_m=_module_gap_from_cfg(cfg),
            )
            if _frame_modules:
                if not uniform_provenance:
                    # Retained ONLY as the fallback for a cluster whose primary
                    # frame is somehow absent from the per-frame map.
                    uniform_provenance = copy.deepcopy(extraction.provenance)
                # 🔴 Per FRAME. This assignment used to happen once, on the
                # first frame with modules, and that one dict was then stamped on
                # every uniform detection in the run -- so a finding's
                # `extraction_provenance.raw_paths` named a frame it had nothing
                # to do with, while its `frame_id` (a sha256 of the real frame)
                # named the right one. Two fields disagreeing, with the wrong one
                # the more readable.
                #
                # Measured 2026-09-01 on block 087: all 3 uniform detections
                # carried `..._0006_T.JPG` while their frame_ids resolved to
                # `..._0046_T` and `..._0047_T`, 41 frames and ~28 s away, with
                # panel medians 51.02 vs 57.76 C -- a different patch of array.
                # `docs/scoping/uniform-head-ground-finding-2026-08-31.md` (#760)
                # trusted the readable field and measured the wrong images; so
                # did the workbench crop cache. The hotspot path was never
                # affected (1253 distinct provenances over 5834 records).
                _fid = getattr(_frame_modules[0], "frame_id", None)
                if _fid and _fid not in uniform_provenance_by_frame:
                    uniform_provenance_by_frame[_fid] = copy.deepcopy(
                        extraction.provenance)
                _order = len(uniform_frame_medians)
                for _m in _frame_modules:
                    _m.frame_order = _order
                uniform_observations.extend(_frame_modules)
                _arr2 = getattr(extraction, "data", None)
                if _arr2 is not None:
                    import numpy as _np2
                    uniform_frame_medians.append(float(_np2.median(_arr2)))
                else:
                    uniform_frame_medians.append(0.0)
            rich_records.extend(chunk)
            for d in chunk:
                raw_anomalies.append(d.to_raw_anomaly())

    except NotImplementedError as exc:
        # The extractor hit the SDK stub.  Re-raise with context so the
        # operator sees a clean message instead of a deep traceback.
        raise NotImplementedError(
            f"Extractor for source_type={source_type!r} raised NotImplementedError "
            f"while iterating (after {total_extractions} extraction(s)). "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # Mission-level `extraction.radiometric_inverted` emit (γ.5
    # follow-up of the SDK-shim arc). Mirrors substation's payload
    # shape + adds the solar-specific `distance_source_counts` aggregated
    # from the per-frame plumb-through γ.5 wired into
    # `frame_extractor_params['distance_source']`. R-JPEG only. Skipped on
    # the NotImplementedError-mid-stream path (the except above re-raises,
    # so flow never reaches here) — only complete runs are logged.
    # Best-effort: an audit-write failure must not break a successful
    # detect run; substation's emit is unwrapped, but solar's call site
    # also writes deliverable outputs after this point and we'd rather
    # ship those than abort on a transient audit-log error.
    if source_type == "rjpeg_frame" and total_extractions > 0:
        try:
            _audit_emit(
                **_audit_common,
                event_type="extraction.radiometric_inverted",
                severity="info",
                details={
                    "frame_count": total_extractions,
                    "vendor_counts": dict(radiometric_vendor_counts),
                    "distance_source_counts": dict(
                        radiometric_distance_source_counts
                    ),
                    "planck_constants_sample": dict(
                        radiometric_planck_sample or {}
                    ),
                    "per_pixel_stats": {
                        "min_c": (
                            radiometric_min_c
                            if radiometric_frames_with_stats else None
                        ),
                        "max_c": (
                            radiometric_max_c
                            if radiometric_frames_with_stats else None
                        ),
                        "mean_c": (
                            radiometric_mean_c_sum
                            / radiometric_frames_with_stats
                            if radiometric_frames_with_stats else None
                        ),
                        "frames_with_stats": radiometric_frames_with_stats,
                    },
                    "formula_version": "dji-dirp-via-dji-thermal-sdk-0.0.2",
                },
            )
        except Exception:
            logger.warning(
                "Best-effort emit of extraction.radiometric_inverted failed; "
                "detect run continues.",
                exc_info=True,
            )

    # ------------------------------------------------------------------
    # Step 5b: uniform-warm POST-PASS (whole-module / string / LBD outages)
    # ------------------------------------------------------------------
    #
    # Runs here, not per frame, because its signal is each module against a
    # rolling-TIME baseline of NEIGHBOURING frames — no single frame can supply
    # that, and per-FRAME normalisation would cancel any fault larger than one
    # 21x17 m footprint (a string outage is ~34 m).
    #
    # ⚠️ This ADDS DETECTIONS, deliberately. These faults were previously missed
    # entirely: HotspotUNet segments hot regions WITHIN a module crop, so a
    # uniformly hot open-circuit module produces no component at all. Measured on
    # block 072 against four operator-marked faults (two dead LBDs, two partial
    # string outages), the shipped detector emitted essentially nothing on all
    # four while they ran +5.3 to +8.7 K above a 2,274-module control. Counts
    # therefore go UP relative to any earlier run of the same flight.
    uniform_summary: "Optional[dict]" = None
    if uniform_observations and uniform_frame_medians:
        try:
            from ml.inference.solar.thermal.uniform_anomaly import (
                find_uniform_anomalies, to_detections,
            )

            # 🔴 STAMP THE SEGMENTER. Every module observation this post-pass
            # clusters came out of `module_sink`, which is filled inside
            # `_detect_per_module` AFTER `segmenter.segment()` — so the uniform
            # detector sits entirely downstream of the segmenter, exactly as the
            # hotspot head does, and the segmenter emits no records of its own.
            #
            # Without this the gate cannot see it: a uniform record read
            # `uniform_anomaly-x.y.z-<stage>` alone, so promoting uniform to -prod
            # would publish findings whose every input came from a -candidate
            # segmenter. That is the hole #405 closed for the hotspot path — see
            # `_combine_model_versions`, whose docstring says the stamping, not the
            # check, is the weak link. The uniform path was added later and never
            # got it.
            #
            # ⚠️ Unconditional on purpose: uniform observations exist ONLY on the
            # crop-to-module path, which always segments. If that ever stops being
            # true, this must pass segmenting=None deliberately, never by omission.
            from ml.inference.solar.thermal.detect import _combine_model_versions

            uniform_mv = _combine_model_versions(
                str(MODEL_VERSION_REGISTRY["uniform"]),
                segmenting=str(MODEL_VERSION_REGISTRY["segment"]),
            )
            # 🔴 THE GATE NOW TRAVELS WITH THE SITE. It never did:
            # this call omitted `same_frame_excess`, so the flat constant
            # derived at block 072 ran at every site. See
            # `_same_frame_gate_from_cfg`.
            _sf_gate, _sf_warn = _same_frame_gate_from_cfg(cfg, site_dir)
            if _sf_warn:
                logger.warning("%s", _sf_warn)
            anomalies, u_summary = find_uniform_anomalies(
                uniform_observations, uniform_frame_medians,
                same_frame_excess=_sf_gate,
            )
            uniform_summary = u_summary.to_dict()
            # Recorded, because a finding measured under a 2.66 K gate and one
            # measured under 3.0 K are not the same observation, and the run
            # artifact is the only place that survives.
            uniform_summary["same_frame_gate_k"] = _sf_gate
            uniform_summary["same_frame_gate_fallback"] = _sf_warn
            from ml.inference.solar.thermal.module_crops import (
                crop_grid_version as _crop_grid_version,
            )

            u_dets = to_detections(
                anomalies,
                tenant_id=tenant_id, mission_id=mission_id, site_id=site_id,
                source_type=source_type, model_version=uniform_mv,
                extraction_provenance={**uniform_provenance,
                                       "model_version": uniform_mv},
                provenance_by_frame=uniform_provenance_by_frame,
                # The uniform head now emits a module_id, so it must emit the
                # grid that gives it meaning -- same components the hotspot path
                # stamps, resolved from the same site config.
                crop_grid_version=_crop_grid_version(
                    _module_dims_from_cfg(cfg, site_dir),
                    _gsd_calibration_from_cfg(cfg),
                    _module_gap_from_cfg(cfg)),
            )
            rich_records.extend(u_dets)
            for d in u_dets:
                raw_anomalies.append(d.to_raw_anomaly())
            uniform_summary["n_detections_emitted"] = len(u_dets)
            if u_dets:
                logger.info(
                    "uniform-warm: %d outage(s) found across %d module "
                    "observations — a class the per-frame heads cannot see",
                    len(u_dets), len(uniform_observations),
                    extra={"tenant_id": tenant_id, "site_id": site_id,
                           "mission_id": mission_id},
                )
        except Exception:
            # A post-pass must never cost the run its real detections.
            logger.exception(
                "uniform-warm post-pass failed; continuing without it",
                extra={"tenant_id": tenant_id, "site_id": site_id,
                       "mission_id": mission_id},
            )
            uniform_summary = None

    # ⚠️ ORDER IS LOAD-BEARING: the uniform POST-PASS runs BEFORE publishability.
    # It appends its records to rich_records, and since 2026-08-06 those are the
    # only -prod records a run produces. Gating first made them invisible: a real
    # run reported "No detections from a production model" while listing 7 uniform
    # outages in its own log. The by_head_key audit below was undercounting for the
    # same reason.
    # ------------------------------------------------------------------
    # Step 5: Publishability
    # ------------------------------------------------------------------
    unpublishable_reasons = _build_unpublishable_reasons(
        rich_records=rich_records,
        seen_extractor_versions=seen_extractor_versions,
        union_quality_flags=seen_quality_flags,
        quality_flag_frame_counts=quality_flag_frame_counts,
        total_extractions=total_extractions,
        location_id=(cfg.get("site") or {}).get("location_id"),
    )
    unpublishable = bool(unpublishable_reasons)

    if unpublishable:
        logger.warning(
            "detect run is UNPUBLISHABLE",
            extra={
                "reasons": unpublishable_reasons,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )

    # Emit detection summary audit event (before writing outputs).
    by_head_key_audit: dict[str, int] = {}
    for d in rich_records:
        by_head_key_audit[d.head_key] = by_head_key_audit.get(d.head_key, 0) + 1

    _audit_emit(
        **_audit_common,
        event_type="detection.emitted",
        severity="info",
        details={
            "count": len(rich_records),
            "model_versions": sorted({d.model_version for d in rich_records}),
            "by_head_key": by_head_key_audit,
        },
    )

    if unpublishable:
        _audit_emit(
            **_audit_common,
            event_type="publishability.gate_fired",
            severity="warning",
            details={"unpublishable_reasons": unpublishable_reasons},
        )

    # ------------------------------------------------------------------
    # Step 6: Write outputs
    # ------------------------------------------------------------------
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    raw_anomalies_json = analysis_dir / "raw_anomalies.json"
    solar_detections_json = analysis_dir / "solar_detections.json"
    detect_summary_json = analysis_dir / "detect_summary.json"
    frame_tracks_json = analysis_dir / "frame_tracks.json"

    # --- frame_tracks.json: frame-to-frame association, REPORTED not APPLIED.
    #
    # Groups detections of the same physical module across nearby frames. It
    # deliberately does NOT change ``raw_anomaly_count`` and does NOT stamp
    # ``module_id`` (``frame_match.stamp_track_ids`` exists for that and is
    # NOT called here).
    #
    # Why reporting-only: measured on real block-85 frames, matching collapses
    # the count by only **1.26x**, and the dominant inflation is detector false
    # positives, which matching does not touch. Changing a customer-facing number
    # for that gain was judged not worth it (owner decision 2026-07-29,
    # docs/scoping/frame-to-frame-matching-arc-2026-07-29.md decision 5).
    #
    # What IS valuable is ``frame_to_frame_consistency``: a real defect is visible
    # from several consecutive viewpoints while a false positive usually is not,
    # so observations-per-track is a detector-quality signal that needs **no
    # ground truth**. That makes it usable on every flight, unlike the gold set at
    # 2-3 h of expert labelling per block.
    frame_match_summary = None   # dict when matching ran, None when it did not
    try:
        from ml.inference.solar.thermal.frame_match import match_across_frames

        tracks, match_summary = match_across_frames(rich_records)

        # 🔴 STAMP THE TRACK ONTO THE RECORDS. Until 2026-09-09 the grouping
        # was computed here, written to frame_tracks.json, and then discarded —
        # so every consumer downstream had only `module_id`, which is
        # FRAME-LOCAL: the same physical module carries a different one in
        # every frame that saw it.
        #
        # Measured on block 087: 452 confirmed verdicts -> 308 distinct tracks,
        # and the 150 findings delivered to Permian are ~102 physical modules,
        # four of them listed FOUR times at scattered ranks.
        #
        # ⛔ THIS IS NOT `stamp_track_ids`, WHICH OVERWRITES `module_id`. The
        # 2026-07-29 owner decision (matching REPORTED not APPLIED) forbids
        # that, because it changes customer-facing census numbers for a 1.26x
        # collapse whose dominant term is detector false positives. That
        # decision is untouched: `module_id`, `raw_anomaly_count` and every
        # census figure are byte-identical. This writes a SEPARATE field, so a
        # consumer whose unit is a MODULE rather than an OBSERVATION can say
        # which it means. See `test_module_id_is_NOT_rewritten`.
        for _t in tracks:
            for _d in _t.detections:
                _d.track_id = _t.track_id

        frame_match_summary = match_summary.to_dict()
        frame_match_summary["frame_to_frame_consistency"] = (
            round(match_summary.n_input / match_summary.n_tracks, 3)
            if match_summary.n_tracks
            else None
        )
        frame_tracks_json.write_text(
            json.dumps(
                {
                    "summary": frame_match_summary,
                    # Detection IDs only. The full records already live in
                    # solar_detections.json; duplicating them lets the two drift.
                    "tracks": [
                        {
                            "track_id": t.track_id,
                            "n_observations": t.n_observations,
                            "n_frames": t.n_frames,
                            "peak_delta_t_c": round(t.peak_delta_t_c, 3),
                            "diameter_m": round(t.diameter_m, 3),
                            "centroid_lat": t.centroid_lat_lon[0],
                            "centroid_lon": t.centroid_lat_lon[1],
                            "detection_ids": [
                                str(d.detection_id) for d in t.detections
                            ],
                        }
                        for t in tracks
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception:
        # Diagnostics must never take a detect run down. No count, artifact or
        # deliverable depends on this block.
        logger.exception(
            "frame-to-frame matching failed; continuing without it (counts and "
            "artifacts are unaffected)",
            extra={"tenant_id": tenant_id, "site_id": site_id,
                   "mission_id": mission_id},
        )
        frame_match_summary = None

    # --- raw_anomalies.json
    # Field set MUST match tnv/analyze.py:_load_raw_anomalies() exactly.
    # Required (non-.get()): id, lat, lon, delta_t_c
    # Optional (.get() with defaults): module_id, crop_grid_version,
    #     inverter_id, string_id,
    #     pattern_hints (default []), rgb_thumbnail, thermal_thumbnail,
    #     affected_module_count (default None = one module)
    raw_rows = []
    for a in raw_anomalies:
        raw_rows.append({
            "id": a.id,
            "lat": a.lat,
            "lon": a.lon,
            "delta_t_c": a.delta_t_c,
            "module_id": a.module_id,
            # The grid that gave module_id its meaning. Dropping it here would
            # make every verdict join read as "pre-versioning", which
            # tnv.verdicts treats as v1 — so a re-keyed grid would re-point
            # labels silently, the exact failure the stamp exists to catch.
            "crop_grid_version": a.crop_grid_version,
            "inverter_id": a.inverter_id,
            "string_id": a.string_id,
            "pattern_hints": a.pattern_hints,
            "rgb_thumbnail": a.rgb_thumbnail,
            "thermal_thumbnail": a.thermal_thumbnail,
            "affected_module_count": a.affected_module_count,
            # The bracket's upper end. Dropping it here silently collapses a large
            # fault's price back to the floor at the NEXT stage — which is exactly
            # what happened the first time this shipped: the ml side computed
            # 62-428 modules, this line wrote only the 62, and analyze had nothing
            # to build a range from.
            "affected_module_count_max": a.affected_module_count_max,
            # Which components produced this finding. tnv.analyze needs it to
            # deliver only the proven ones and to say which classes it covered.
            # Omitted at first — a scripted edit whose anchor did not match, and
            # which reported success anyway — so every finding arrived with
            # model_version None, nothing was ever withheld, and a run that should
            # have held back its -candidate hotspot findings delivered all of them.
            "model_version": a.model_version,
        })
    raw_anomalies_json.write_text(
        json.dumps(raw_rows, indent=2),
        encoding="utf-8",
    )

    # --- solar_detections.json (rich audit record)
    solar_detections_json.write_text(
        json.dumps([d.to_dict() for d in rich_records], indent=2),
        encoding="utf-8",
    )

    # --- detect_summary.json
    by_pattern_hint: dict[str, int] = defaultdict(int)
    for d in rich_records:
        by_pattern_hint[d.pattern_hint] = (
            by_pattern_hint.get(d.pattern_hint, 0) + 1
        )

    model_versions_used = sorted({d.model_version for d in rich_records})

    rtk_summary = _summarize_rtk(
        rtk_fix_count=rtk_fix_count,
        rtk_no_fix_count=rtk_no_fix_count,
        horizontal_accuracy_samples=rtk_horizontal_accuracy_samples,
    )

    detect_summary = {
        # ⚠️ Placeholder values found in [acquisition]. An EMPTY LIST here
        # means the check ran and found nothing; a MISSING key means an older
        # run that never checked. They are not the same and must not read the
        # same -- see `tnv.acquisition_check`.
        "acquisition_findings": list(acquisition_findings or []),
        # 🔴 Recorded so a later reader can see WHICH claims were
        # established when this run was produced -- not just that the run
        # finished. A finding measured while `gate_below_physics` was refuted
        # was measured with a gate that rejects real outages, and the run
        # artifact is the only place that fact survives.
        "claim_findings": list(claim_findings or []),
        # 🔴 So "how many findings did the reflection gate delete?" has an
        # answer on disk. It had none: the count went to a log line, and a
        # deleted crop has no id, no queue entry and no adjudication, so it
        # cannot be recovered from any other artifact afterwards.
        "gate_counts": dict(gate_counts or {}),
        "detection_count": len(rich_records),
        "raw_anomaly_count": len(raw_anomalies),
        "total_extractions": total_extractions,
        "by_head_key": _by_head_key_summary(rich_records),
        "by_pattern_hint": dict(by_pattern_hint),
        "extractor_versions": sorted(seen_extractor_versions),
        "model_versions": model_versions_used,
        "model_versions_would_have_used": {
            "hotspot": str(MODEL_VERSION_REGISTRY["hotspot"]),
            "pattern": str(MODEL_VERSION_REGISTRY["pattern"]),
            "soiling": str(MODEL_VERSION_REGISTRY["soiling"]),
        },
        # Heads intentionally not run on this run's source type, so a reader does
        # not misread by_head_key.soiling==0 as "regressed / head broke". Soiling
        # is suppressed on the per-frame rjpeg path by policy (its residual is
        # indistinguishable from row-edge/irradiance/emissivity confounders on a
        # single frame — see ml/.../detect.py::_SOILING_ENABLED_ON_RJPEG); it runs
        # full-strength on the validated-ortho path, where this dict is empty.
        "heads_suppressed": (
            {"soiling": "rjpeg_frame_unsupported"}
            if source_type == "rjpeg_frame"
            else {}
        ),
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "unpublishable": unpublishable,
        "unpublishable_reasons": unpublishable_reasons,
        "quality_flags": sorted(seen_quality_flags),
        # Per-flag FRAME counts. Without these a fraction-gated flag that did
        # NOT block leaves no trace of how close it came — and "19% of frames
        # looked implausible" is exactly what an operator should see.
        "quality_flag_frame_counts": dict(sorted(quality_flag_frame_counts.items())),
        "any_blocking_gate_fired": any_blocking_gate_fired,
        "rtk": rtk_summary,
        # Association DIAGNOSTICS. `detection_count` and `raw_anomaly_count`
        # above are deliberately NOT derived from this — see frame_tracks.json.
        # `n_tracks` is the estimated physical-module count; report it, do not
        # silently substitute it for the anomaly count.
        "frame_matching": frame_match_summary,
        # Whole-module / string / LBD outages. These ADD to detection_count --
        # they are a fault class the per-frame heads cannot see at all.
        "uniform_warm": uniform_summary,
        # How COMPLETE was this run? The platform reported modules EXAMINED with
        # nothing to divide it by, so every count it produced was of unknown
        # completeness — which hid an ~81% miss (20.5 modules/frame examined against
        # a true ~110) until two segmenter checkpoints were run side by side.
        "coverage": _summarize_coverage(coverage_frames, cfg, poses_seen,
                                        frames_flown=total_extractions),
        # Does the imagery agree with the module this site says it flew? Until
        # 2026-08-30 nothing ever compared a computed length against a known
        # one, and a ~11% GSD error survived six weeks because of it. Absent
        # (None) means NO VERDICT -- too few rows, or no module declared -- and
        # must never be read as agreement.
        "lattice_check": _summarize_lattice(
            lattice_samples, _gsd_calibration_from_cfg(cfg)),
        # ABSOLUTE temperature, retained at last. Run-level here (small, always
        # read); per-frame rows in analysis/scene_temperatures.json. Everything
        # else in this summary is a ΔT or a count, which is exactly why the
        # extractor's absolute output has never been checkable after the fact.
        "scene_temperature": _summarize_scene_temperatures(scene_temp_rows),
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    if scene_temp_rows:
        (analysis_dir / "scene_temperatures.json").write_text(
            json.dumps({
                "units": "celsius",
                "uncertainty_k": ABSOLUTE_TEMPERATURE_UNCERTAINTY_K,
                "note": (
                    "Per-frame absolute temperature distribution AS EXTRACTED. "
                    "These are the values the rjpeg extractor's -candidate pin is "
                    "about. They were FIRST checked against an independent "
                    "reference on 2026-08-11 (block 087, contact probe on a named "
                    "module): the check did not find a reflected-temperature "
                    "error, it found that the sensor's own scale drifts and steps "
                    "by ~5 K on a STATIC scene, so any single frame's absolute "
                    "value is worth +/- uncertainty_k and no better. Two frames "
                    "of the same module 8 s apart read 48.84 and 52.99 C. "
                    "Differences WITHIN one frame are unaffected — a rigid offset "
                    "cancels — which is why delta_t_c is trustworthy where these "
                    "absolute values are not. "
                    "Compare against [acquisition].ground_truth_* when "
                    "a contact reading was taken, over several frames spanning a "
                    "step rather than one frame, which can land anywhere in the "
                    "sawtooth. "
                    "captured_utc is UTC. A reference reading's time is recorded "
                    "in LOCAL clock time, but the flight's UTC offset IS stored: "
                    "every R-JPEG carries drone-dji:UTCAtExposure in its XMP "
                    "packet (tnv.frame_clock). Measured 2026-08-22 across all "
                    "three block-087 sorties: 0 of 126 sampled frames missing it. "
                    "Do NOT assume the camera clock is site-local — that flight's "
                    "was UTC-4h00m20s while Permian is UTC-5, so assuming site "
                    "time would have been an hour out and compared the wrong "
                    "frames. What is still NOT stored is the PROBE's zone."
                ),
                "frames": scene_temp_rows,
            }, indent=2),
            encoding="utf-8",
        )
    detect_summary_json.write_text(
        json.dumps(detect_summary, indent=2),
        encoding="utf-8",
    )

    # Emit deliverable.written for the summary file (the canonical audit anchor).
    _audit_emit(
        **_audit_common,
        event_type="deliverable.written",
        severity="info",
        details={
            "path": str(detect_summary_json),
            "publishable_or_unpublishable": "unpublishable" if unpublishable else "publishable",
            "export_key": "detect_summary",
        },
    )

    # ------------------------------------------------------------------
    # Step 7: Return
    # ------------------------------------------------------------------
    return {
        "raw_anomalies_json": str(raw_anomalies_json),
        "solar_detections_json": str(solar_detections_json),
        "summary_json": str(detect_summary_json),
        "detection_count": len(rich_records),
        "raw_anomaly_count": len(raw_anomalies),
        # Estimated PHYSICAL-module count from frame-to-frame association,
        # reported next to the observation count rather than replacing it. None
        # when matching could not run.
        "frame_track_count": (
            frame_match_summary.get("n_tracks") if frame_match_summary else None
        ),
        "uniform_warm_count": (
            uniform_summary.get("n_detections_emitted") if uniform_summary else None
        ),
        "unpublishable": unpublishable,
    }


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = list(sys.argv[1:])
    # `-h` / `--help` route to usage + rc=0 instead of being treated
    # as a positional site_dir. Resolved 2026-06-15 CLI Tier 3 polish
    # — pre-polish, `tnv detect --help` errored with "Not a directory:
    # --help" (the manual arg-parse treated --help as the site path).
    if "-h" in args or "--help" in args:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.detect')} <site_dir> [--force]"
        )
        return 0
    force = False
    if "--force" in args:
        force = True
        args.remove("--force")
    if len(args) != 1:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.detect')} <site_dir> [--force]",
            file=sys.stderr,
        )
        return 2
    site_dir = Path(args[0])
    if not site_dir.is_dir():
        print(f"Not a directory: {site_dir}", file=sys.stderr)
        return 2
    # A live one-line bar on the terminal these runs are actually launched from.
    #
    # Written to STDERR and only when stderr is a TTY: stdout carries the JSON result
    # that callers parse, and a carriage-return bar in a redirected log or a CI
    # transcript is thousands of unreadable lines. Piping the output therefore gets
    # exactly what it got before.
    import time

    from tnv.progress import RollingETA, render_bar

    tracker: "dict[str, RollingETA | None]" = {"eta": None}
    show = False
    try:
        show = sys.stderr.isatty()
    except Exception:      # a replaced stderr need not implement isatty
        pass

    def _on_progress(done: int, total: int) -> None:
        eta = tracker["eta"]
        if eta is None or eta.total != total:
            eta = tracker["eta"] = RollingETA(total)
        eta.tick(time.monotonic())
        # Repaint every frame is wasteful and flickers over SSH; every 5 (and on the
        # last) keeps it lively without spamming.
        if done % 5 == 0 or done == total:
            print("\r" + render_bar(done, total, eta.eta_s), end="",
                  file=sys.stderr, flush=True)

    # No terminal -> no callback at all, rather than a callback that returns early:
    # the redirected path then calls run() exactly as it always has, and pays nothing
    # per frame for a bar nobody will see.
    result = (run(site_dir, force=force, on_progress=_on_progress) if show
              else run(site_dir, force=force))
    if show and tracker["eta"] is not None:
        print(file=sys.stderr)          # close the bar's line before the JSON
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
