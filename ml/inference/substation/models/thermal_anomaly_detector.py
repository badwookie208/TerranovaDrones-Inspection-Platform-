from __future__ import annotations

"""
Substation thermal anomaly detector.

Where it sits in the dispatch
-----------------------------
This head is the second pass on a ``"thermal_radiometric"`` extraction. The
``component_classifier`` runs first and produces a list of
``SubstationDetection`` records pinpointing component polygons (with a
``component_class`` and a conservative ``component_material``). The
thermal anomaly detector consumes BOTH:

  1. The °C temperature array from the extraction (``extraction.data``),
  2. The list of component-classifier ``SubstationDetection`` records,

and emits NEW ``SubstationDetection`` records with ``head_key=
"thermal_anomaly"`` and populated thermal numeric fields
(``peak_temp_c``, ``phase_reference_temp_c``, ``delta_t_phase_c``,
``delta_t_ambient_c``, ``severity_tier``).

Two-pass emissivity correction (approximation — read carefully)
---------------------------------------------------------------
The upstream extractor applied a SINGLE mission-wide assumed emissivity ε
to invert per-pixel radiance into °C
(``calibration["assumed_emissivity_table_id"]`` -> a value in
``DEFAULT_UNIFORM_EMISSIVITY``, recorded in
``provenance["extractor_params"]["assumed_emissivity_value"]``). For each
component polygon, the component classifier now tells us what the actual
material is and therefore the actual ε. We re-derive °C per-component
using:

    T_corrected_K^4  =  (T_assumed_K^4 * eps_assumed) / eps_component
    T_corrected_C    =  T_corrected_K - 273.15

This is the scaffold approximation. The honest correction operates in
radiance space — convert the extractor-output T back to apparent
radiance, subtract the reflected-atmosphere contribution Trefl using the
new ε, and re-invert. The Stefan-Boltzmann approximation above:

  - Treats the radiance as pure ε * sigma * T^4 (ignores transmission
    through the atmospheric path, reflected apparent temperature, and the
    non-blackbody emissivity spectral structure).
  - Works fine for high-ε materials (painted steel, porcelain) where
    ε_assumed ≈ ε_component.
  - Breaks down for low-ε / reflective materials — which is exactly why
    ``UNRELIABLE_MATERIALS`` (ε < 0.40) is a hard gate that REFUSES to
    issue a severity tier rather than relying on this approximation.

The full Planck-domain correction belongs to
``thermography/classify/substation.py`` and a future radiometric refactor;
the scaffold approximation is honest about its limits in the docstring
and in the model card.

NETA Table 100.18 severity gating
---------------------------------
A severity tier is emitted only when ALL of the following are true:

  - The component_material is NOT in ``UNRELIABLE_MATERIALS`` (ε threshold).
  - ``load_context.inspection_load_class`` is not ``"unknown"``.
  - ``load_context.load_percent`` is either unknown OR >=
    ``NETA_LOAD_REFERENCE_PERCENT`` (30%).
  - A ``phase_reference_temp_c`` was identifiable (a same-class peer in
    the frame). Without a comparable phase reference, NETA does not
    define a ΔT — the record carries the candidate, but ``severity_tier``
    is ``None``.

When any of those fail, ``severity_tier = None`` and the record still
flows downstream (an extracted candidate is auditable evidence even
without a tier; the review UI surfaces it under a "no-tier" badge with
the reason).
"""

import math
import copy
import logging
from typing import Any, Optional

import numpy as np

from thermography.extract.substation import (
    SUBSTATION_EMISSIVITY,
    UNRELIABLE_MATERIALS,
    NETA_LOAD_REFERENCE_PERCENT,
)

from ml.inference.substation.config import NETA_SEVERITY_TIERS
from ml.inference.substation.record import SubstationDetection


logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# NETA bucketing                                                                #
# --------------------------------------------------------------------------- #


def _bucket_delta_t_phase(delta_t_phase_c: float) -> Optional[str]:
    """Bucket a ΔT_phase value into the NETA Table 100.18 tier slug.

    Returns ``"none"`` for sub-monitor magnitudes (< 1.0 °C), ``"monitor"``
    / ``"minor"`` / ``"major"`` / ``"critical"`` for the four documented
    bins, or ``None`` when no grade can be derived -- a non-finite input, or
    (unreachable while the table is contiguous) a value matching no bin.

    ⚠️ ``None`` means UNGRADED and every caller must render it as absent.
    It must never be widened into a default tier: this function used to fall
    through to ``"critical"``, which turned three gaps in the table into false
    "repair immediately" grades on the mildest real readings.

    The NETA table is keyed on ΔT magnitude — a negative ΔT (cooler than
    phase reference) is not in NETA's purview as a heating-defect tier.

    ⛔ A NEGATIVE dT IS NOT GRADED. This used to tier on ``abs()``, with the
    rationale that a sign-flipped cooling defect (oil starvation, bypass
    damping) can still be material. That rationale does not survive contact
    with the reference: every component except the hottest has a negative dT
    under the old ``max(peers)`` reference, and every component except the
    coolest would under a ``min(peers)`` one. Grading the magnitude therefore
    turned the ordinary spread of a healthy bay into findings, and -- paired
    with the old reference -- graded components sitting AT AMBIENT as
    ``critical``.

    A genuine cooling anomaly is a different measurement against a different
    reference, and it needs its own path rather than a shared absolute value.
    The signed ``delta_t_phase_c`` is still recorded on the detection, so
    nothing is lost for a future cooling check.
    """
    if not np.isfinite(delta_t_phase_c):
        return None
    dt = float(delta_t_phase_c)
    if dt < 0.0:
        return "none"
    if dt < 1.0:
        return "none"
    # 🔴 HALF-OPEN [lo, hi), so the bins TILE the line with no gaps. The
    # previous form was `lo <= dt <= hi` over inclusive-inclusive bounds, which
    # left 3.0-4.0, 14.0-15.0 and 39.0-40.0 matching nothing -- and the
    # fall-through below returned "critical" for all of them. Measured before
    # the fix: 3.1 K, the mildest NETA band, graded "repair immediately".
    for tier, (lo, hi) in NETA_SEVERITY_TIERS.items():
        if lo <= dt < hi:
            return tier
    # ⛔ UNREACHABLE BY CONSTRUCTION, and it must stay that way. `critical`'s
    # upper bound is +inf and the bins are contiguous from 1.0, so every finite
    # dt >= 1.0 matches above. Reaching here means the table has developed a
    # gap again -- so this returns the SAFE answer (no grade) and says so,
    # rather than silently promoting an ungraded finding to the most alarming
    # tier. A severity nobody can derive must read as absent, not as urgent.
    logger.error(
        "NETA_SEVERITY_TIERS has a gap: dT_phase=%.3f K matched no tier. "
        "Refusing to grade it rather than defaulting to 'critical' -- a "
        "false 'repair immediately' costs more than a missing grade.", dt)
    return None


# --------------------------------------------------------------------------- #
# Two-pass emissivity correction                                                #
# --------------------------------------------------------------------------- #


_T_KELVIN_OFFSET: float = 273.15


def _two_pass_correct_temperature_c(
    t_assumed_c: float,
    eps_assumed: float,
    eps_component: float,
) -> float:
    """Approximate per-component °C correction (Stefan-Boltzmann inverse).

    See module docstring for the derivation and known limits. ε values
    are clamped to (epsilon_floor, 1.0] to avoid division blow-up; the
    caller is responsible for refusing to issue a severity tier when
    ``eps_component`` is structurally unreliable (the ``UNRELIABLE_MATERIALS``
    gate, applied in ``predict``).
    """
    eps_a = max(min(float(eps_assumed), 1.0), 1e-3)
    eps_c = max(min(float(eps_component), 1.0), 1e-3)
    t_assumed_k = float(t_assumed_c) + _T_KELVIN_OFFSET
    # Guard against negative absolute temperatures (would only happen if
    # the assumed-ε inversion went badly wrong upstream).
    t_assumed_k = max(t_assumed_k, 1.0)
    t_corrected_k_4 = (t_assumed_k ** 4) * (eps_a / eps_c)
    t_corrected_k = float(t_corrected_k_4 ** 0.25)
    return t_corrected_k - _T_KELVIN_OFFSET


# --------------------------------------------------------------------------- #
# Polygon -> pixel-window helper                                                #
# --------------------------------------------------------------------------- #


def phase_reference_c(
    peaks: "list[float]", index: int
) -> "Optional[float]":
    """The NETA phase reference for ``peaks[index]``: its COOLEST same-class peer.

    ⛔ COOLEST, not hottest. NETA phase comparison prices a suspect against a
    NORMAL sibling. Referencing the hottest peer inverts the whole grading —
    measured at ambient 25 °C, phases of 25 / 88 / 90 °C graded the two
    components running +63 K and +65 K over ambient as ``monitor`` (the mildest
    band) and the healthy phase as ``critical``.

    ⛔ SELF IS EXCLUDED BY INDEX, NEVER BY VALUE. Excluding with
    ``p != peak`` deletes every peer that happens to share a temperature, and
    when all components were priced off one shared pixel window that was ALL of
    them — producing ``None`` here on 100% of detections and surfacing as "no
    same-class peer in frame", a plausible and entirely false reason.

    Returns ``None`` when there is no peer at all, which is the genuine
    single-component case and must stay distinguishable from the above.

    This lives outside :meth:`ThermalAnomalyDetector.predict` so it can be
    tested directly. Mirroring it in a test helper instead would leave the
    shipped choice of reference unverified — a mutation restoring
    ``max(peers)`` passed a test suite that re-implemented the rule.
    """
    peers = [p for j, p in enumerate(peaks) if j != index]
    if not peers:
        return None
    return float(min(peers))


def _polygon_pixel_bbox(
    polygon: Any,
    image_hw: tuple[int, int],
    pose: Any = None,
    gsd_m_per_px: Optional[float] = None,
) -> Optional[tuple[int, int, int, int]]:
    """Return a (r0, c0, r1, c1) pixel bbox for a polygon, clamped to image.

    The component-classifier emits geometry in WGS84. For the scaffold
    thermal head we need a coarse pixel-domain bounding box to read peak
    temperatures off the °C array. The thermal head accepts an
    ``image_hw_for_polygons`` argument (defaults to the temperature
    array's shape) and projects polygon bounds back into pixel space via
    the polygon's own bounds-in-degrees and the assumption that the
    pixel grid spans those bounds 1:1.

    🔴 RETURNS ``None`` UNCONDITIONALLY. There is no inverse projector yet, so
    there is no honest way to say which pixels belong to a component.

    ⛔ WHAT THIS REPLACED, AND WHY IT WAS DANGEROUS. Until 2026-09-06 this
    function ignored the polygon and returned a fixed rectangle centred on the
    array (``cr = h // 2; cc = w // 2``, half-width ``min(h, w) // 8``). It
    took ``polygon.bounds`` only to decide not to return ``None``. So every
    component in a frame was priced off the SAME central window, and the
    caller's ``bbox is None`` skip branch could never fire.

    Measured on a 640x640 synthetic scene with one planted 65 K fault
    (true peak 90.0 °C over 25.0 °C ambient):

        fault position        reported peak_temp_c    delta_t_ambient_c
        at the frame centre         82.9 °C                57.9 K
        top-left corner             27.0 °C                 2.0 K
        bottom-right corner         27.0 °C                 2.0 K

    A real fault anywhere but the middle of the frame read as ambient, and
    three wildly different polygons all returned the identical bbox
    ``(240, 240, 400, 400)``.

    ⚠️ It did not fail. It produced a WELL-FORMED, PLAUSIBLE temperature for
    every component, which then flowed into ``peak_temp_c``,
    ``delta_t_ambient_c`` and the NETA ``severity_tier`` — and, since
    2026-09-06, into a human-confirmed customer deliverable whose whole claim
    is that an inspector stood behind every line. An inspector looking at a
    crop cannot see that the number came from the middle of the frame.

    Returning ``None`` costs the temperature fields until ``geo/`` lands the
    inverse projector. That is the correct trade: the caller already skips
    cleanly, and the screening renderer already prints "not measured" rather
    than a zero. An absent reading is honest; a fabricated one is not.
    """
    # ✅ 2026-09-07: `geo/` landed the inverse projector this docstring was
    # waiting on, so the honest answer now exists.
    #
    # ⛔ Do NOT restore a centre-of-frame fallback in any of the refusal
    # branches below. What made the old version dangerous was not its
    # imprecision -- it was that it ALWAYS returned something, so no
    # downstream check could tell "we could not locate this component" from
    # "we located it and it is cool". Every `return None` here is load-bearing.
    if polygon is None:
        return None
    if pose is None or gsd_m_per_px is None or not gsd_m_per_px > 0.0:
        # No scale means no honest mapping. The forward direction refuses on
        # exactly this condition; refusing here too keeps the pair symmetric.
        return None

    # 🔴 Map the polygon's OWN VERTICES, not its lon/lat bounding box.
    #
    # The bounding box is axis-aligned in lon/lat, and the frame is rotated by
    # yaw, so on any heading that is not due north the box is strictly larger
    # than the component. On a 37.5 deg heading a 60x60 px component came back
    # as a 118x118 px window -- nearly four times the area.
    #
    # ⛔ That over-coverage is dangerous in the specific direction this head
    # must never fail in: `peak_temp_c` is a MAX over the window, so a window
    # spilling onto a hotter neighbour reports the neighbour's heat as this
    # component's. A crew is then sent to the wrong piece of apparatus while
    # the real one keeps running hot. Bigger is not safer here.
    coords = None
    exterior = getattr(polygon, "exterior", None)
    if exterior is not None and getattr(exterior, "coords", None) is not None:
        coords = [(float(x), float(y)) for x, y in exterior.coords]
    if not coords:
        bounds = getattr(polygon, "bounds", None)
        if not bounds or len(bounds) != 4:
            return None
        # Last resort for a geometry with no exterior ring. All four corners,
        # not two -- two would shrink the window on an oblique heading, which
        # is the opposite error and just as wrong.
        min_lon, min_lat, max_lon, max_lat = (float(v) for v in bounds)
        coords = [
            (min_lon, min_lat), (min_lon, max_lat),
            (max_lon, min_lat), (max_lon, max_lat),
        ]

    from geo.transform import _perframe_world_to_pixel_coords

    h, w = image_hw
    pixels = _perframe_world_to_pixel_coords(
        coords, pose, image_hw, gsd_m_per_px=gsd_m_per_px
    )
    if not pixels:
        return None

    cols = [p[0] for p in pixels]
    rows = [p[1] for p in pixels]
    c0 = int(math.floor(min(cols)))
    c1 = int(math.ceil(max(cols)))
    r0 = int(math.floor(min(rows)))
    r1 = int(math.ceil(max(rows)))

    # Clamp to the array. A component may legitimately straddle the frame
    # edge; what must not happen is a negative index quietly wrapping to the
    # far side of the array and reading a temperature from the wrong place.
    c0, c1 = max(0, c0), min(w, c1)
    r0, r1 = max(0, r0), min(h, r1)
    if c1 <= c0 or r1 <= r0:
        # Entirely outside the frame -- which means the polygon did not come
        # from this frame. Refuse rather than return an empty window that the
        # caller would read as "measured, found nothing".
        return None
    return (r0, c0, r1, c1)


# --------------------------------------------------------------------------- #
# Head                                                                          #
# --------------------------------------------------------------------------- #


class ThermalAnomalyDetector:
    """Rule-based thermal anomaly detector for substation components.

    NOT a ``nn.Module`` — this head consumes the component-classifier
    output and applies the NETA Table 100.18 ΔT severity logic. The
    "learning" piece (a per-class ΔT bias-correction head) is a training
    target scaffolded in ``ml/training/substation/thermal_anomaly_train.py``;
    once that lands the constructor will optionally accept a learned
    bias-correction table and ``from_pretrained`` will resolve to the
    learned overrides.
    """

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "ThermalAnomalyDetector":
        """Scaffold guard: no learned bias-correction overrides yet."""
        raise NotImplementedError(
            "weights not yet trained — see "
            "ml/cards/substation/thermal_anomaly_detector.md "
            "for the per-class ΔT bias-correction training plan"
        )

    # ------------------------------------------------------------------ #
    # Inference adapter                                                   #
    # ------------------------------------------------------------------ #

    def predict(
        self,
        data: np.ndarray,
        capture_pose: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        nerc_cip_classification: str,
        bay_id: str,
        bay_name: Optional[str],
        voltage_level_kv: float,
        load_context: Any,
        ambient: Any,
        assumed_emissivity_value: Optional[float],
        component_detections: list[SubstationDetection],
        stats: Optional[dict] = None,
    ) -> list[SubstationDetection]:
        """Emit thermal-anomaly records from component polygons + °C array.

        Parameters
        ----------
        data : np.ndarray
            ``(H, W)`` float32 °C array from
            ``SubstationExtraction.data`` for the thermal_radiometric
            modality. The thermal anomaly detector reads peak / per-
            component temperatures off this array.
        stats : dict, optional
            Out-param. When supplied, is updated with
            ``components_seen`` / ``components_measured`` /
            ``components_skipped_no_bbox``.

            🔴 This exists because ``[]`` from this head is two different
            answers and the caller cannot tell them apart. "Forty components
            measured, none running hot" is a healthy bay. "Forty components
            seen, none measurable" is a bay that was never surveyed. Both
            return ``[]``.

            The second is the CURRENT state, not a hypothetical:
            :func:`_polygon_pixel_bbox` returns ``None`` unconditionally
            (there is no inverse projector yet), so every component takes the
            ``bbox is None`` branch and this head cannot emit a record on any
            input. Without this counter that reads downstream as a clean scan.
        capture_pose, extraction_provenance :
            Carry through from the extraction; stamped on every emitted
            record.
        tenant_id, mission_id, site_id, model_version,
        nerc_cip_classification, bay_id, bay_name, voltage_level_kv :
            Required keyword-only. Stamped onto every emitted record. No
            ``"PLACEHOLDER"`` default (working agreement #2; carry-over
            from solar M5 lesson).
        load_context, ambient :
            ``SubstationLoadContext`` and ``SubstationAmbient`` from the
            extraction. Feed the NETA load gate and the ΔT_ambient term.
        assumed_emissivity_value : float | None
            The single ε the extractor applied at radiometric inversion
            time (carried via ``extraction.calibration`` or
            ``extraction.provenance["extractor_params"]``). Required for
            the two-pass correction; if ``None``, the correction step is
            skipped (peak_temp_c uses the extractor's value unchanged
            and a quality flag is logged).
        component_detections : list[SubstationDetection]
            Output of the component classifier on the same extraction.
            One thermal-anomaly record will be emitted per component
            detection (matching geometry, but with thermal fields
            populated and ``head_key="thermal_anomaly"``).

        Returns
        -------
        list[SubstationDetection]
            One per component detection. Severity_tier is ``None`` on any
            record where the load / emissivity / phase-reference gate
            short-circuits — the record still carries peak temperature
            and ΔT_ambient as audit evidence.
        """
        if stats is not None:
            stats["components_seen"] = len(component_detections)
            stats["components_measured"] = 0
            stats["components_skipped_no_bbox"] = 0

        if not component_detections:
            return []

        data = np.asarray(data, dtype=np.float32)
        if data.ndim != 2:
            raise ValueError(
                "ThermalAnomalyDetector.predict expected a (H,W) °C array, "
                f"got ndim={data.ndim}"
            )
        h, w = data.shape

        # --- Gather scalar context for the NETA gate. ---------------------
        ambient_air_c = float(getattr(ambient, "air_temp_c", float("nan")))
        load_class = str(getattr(load_context, "inspection_load_class", "unknown"))
        load_percent = getattr(load_context, "load_percent", None)
        load_too_low = (
            load_percent is not None
            and float(load_percent) < float(NETA_LOAD_REFERENCE_PERCENT)
        )

        # --- Pass 1: compute peak (corrected) temperature per component. ---
        per_component_peaks: list[tuple[SubstationDetection, float, float, str]] = []
        # tuple = (component_record, peak_temp_c_corrected, peak_temp_c_assumed, material)

        for comp_det in component_detections:
            material = comp_det.component_material or ""
            eps_component = SUBSTATION_EMISSIVITY.get(material)
            # Read raw peak from the array.
            bbox = _polygon_pixel_bbox(
                comp_det.geometry, (h, w),
                pose=capture_pose,
                gsd_m_per_px=getattr(capture_pose, "gsd_m_per_px", None),
            )
            if bbox is None:
                logger.info(
                    "ThermalAnomalyDetector: no pixel bbox for component "
                    "detection %s (geometry projection back failed); "
                    "skipping",
                    str(comp_det.detection_id),
                )
                if stats is not None:
                    stats["components_skipped_no_bbox"] += 1
                continue
            r0, c0, r1, c1 = bbox
            window = data[r0:r1, c0:c1]
            if window.size == 0:
                continue
            peak_assumed = float(np.max(window))

            if assumed_emissivity_value is not None and eps_component is not None:
                peak_corrected = _two_pass_correct_temperature_c(
                    peak_assumed,
                    float(assumed_emissivity_value),
                    float(eps_component),
                )
            else:
                # Skip correction; carry the extractor's value.
                if assumed_emissivity_value is None:
                    logger.warning(
                        "ThermalAnomalyDetector: extraction lacks "
                        "assumed_emissivity_value; skipping two-pass "
                        "correction (component_id=%s, material=%r)",
                        str(comp_det.detection_id),
                        material,
                    )
                peak_corrected = peak_assumed

            per_component_peaks.append(
                (comp_det, float(peak_corrected), float(peak_assumed), material)
            )
            if stats is not None:
                stats["components_measured"] += 1

        # --- Pass 2: derive phase reference (per component_class) and tier.
        # The "phase reference" heuristic for the scaffold: for each
        # candidate component, the next-highest peak among OTHER components
        # of the SAME class in this extraction. If no same-class peer
        # exists, phase reference is None and the tier is None.
        # 🔴 INDEXED, so a component can be excluded from its own peer set by
        # POSITION rather than by value. The previous form filtered with
        # `p != peak_corrected`, which removes every peer that happens to share
        # a temperature -- and when all components were priced off one shared
        # pixel window (the old `_polygon_pixel_bbox`), that was ALL of them.
        # The result was `phase_ref = None` on 100% of detections, reported as
        # "no same-class peer in frame": a plausible, entirely false reason.
        same_class_idx: dict[str, list[int]] = {}
        for i, (comp_det, _pc, _pa, _mat) in enumerate(per_component_peaks):
            same_class_idx.setdefault(comp_det.component_class, []).append(i)

        detections: list[SubstationDetection] = []

        for i, (comp_det, peak_corrected, peak_assumed, material) in enumerate(
                per_component_peaks):
            klass = comp_det.component_class
            cohort = same_class_idx.get(klass, [])
            phase_ref = phase_reference_c(
                [per_component_peaks[j][1] for j in cohort],
                cohort.index(i),
            )
            if phase_ref is not None:
                # 🔴 THE COOLEST SAME-CLASS PEER IS THE REFERENCE, NOT THE
                # HOTTEST. NETA phase comparison prices a suspect against a
                # NORMAL sibling; `max(peers)` prices it against the worst one.
                #
                # ⛔ Measured consequence of the old `max(peers)` + `abs(dT)`
                # pairing, ambient 25 °C:
                #
                #   phases 25 / 26 / 90  -> THREE `critical` findings, two of
                #       them on hardware sitting at ambient.
                #   phases 25 / 88 / 90  -> the two components running +63 K
                #       and +65 K over ambient graded `monitor`, the MILDEST
                #       band, while the healthy phase graded `critical`.
                #       A shared-bus fault and a load imbalance both look like
                #       this, and both are common.
                #   phases 25 / 26 / 27  -> three `monitor` findings on a
                #       clean bay.
                #
                # With the coolest peer as reference all three read correctly:
                # one fault -> one `critical` on the faulted phase; two faults
                # -> two `critical`; a healthy bay -> nothing above `monitor`
                # for a 2 K spread, which is where NETA puts it.
                delta_t_phase = float(peak_corrected - phase_ref)
            else:
                phase_ref = None
                delta_t_phase = None

            if np.isfinite(ambient_air_c):
                delta_t_amb = float(peak_corrected - ambient_air_c)
            else:
                delta_t_amb = None

            # NETA severity gating (see module docstring + config.py).
            severity_tier: Optional[str]
            material_unreliable = material in UNRELIABLE_MATERIALS
            if material_unreliable:
                severity_tier = None
                if material:
                    logger.info(
                        "ThermalAnomalyDetector: refusing tier for "
                        "unreliable material %r (component_id=%s)",
                        material,
                        str(comp_det.detection_id),
                    )
            elif load_class == "unknown":
                severity_tier = None
            elif load_too_low:
                severity_tier = None
            elif delta_t_phase is None:
                severity_tier = None
            else:
                severity_tier = _bucket_delta_t_phase(delta_t_phase)

            # Confidence: inherit component-classifier confidence as a
            # baseline. A learned bias-correction head will adjust this in
            # the candidate stage.
            confidence = float(comp_det.confidence)

            # Provenance: deep-copy extraction provenance and stamp the
            # thermal_anomaly model version on it. The same dict is also
            # stamped on the input component records by the orchestrator,
            # but we use a fresh deep-copy here so per-head provenance
            # mutations cannot bleed across records.
            prov = copy.deepcopy(extraction_provenance)
            prov["model_version"] = model_version

            detections.append(
                SubstationDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    modality="thermal_radiometric",
                    bay_id=bay_id,
                    bay_name=bay_name,
                    voltage_level_kv=float(voltage_level_kv),
                    component_class=comp_det.component_class,
                    component_material=comp_det.component_material,
                    geometry=comp_det.geometry,
                    confidence=confidence,
                    nerc_cip_classification=nerc_cip_classification,
                    model_version=model_version,
                    head_key="thermal_anomaly",
                    extraction_provenance=prov,
                    peak_temp_c=float(peak_corrected),
                    phase_reference_temp_c=phase_ref,
                    delta_t_phase_c=delta_t_phase,
                    delta_t_ambient_c=delta_t_amb,
                    severity_tier=severity_tier,
                )
            )

        return detections


__all__ = ["ThermalAnomalyDetector"]
