"""
DJI R-JPEG per-frame solar PV thermal extraction.

Decisions baked into this module
--------------------------------
- **Radiometric inversion**: DJI's R-JPEG format stores the raw thermal
  payload in an APP / XMP segment alongside the visual JPEG. The DJI Thermal
  SDK (``dji_thermal_sdk``) exposes a ``measure`` API that returns the
  per-pixel temperature array in °C given the embedded camera constants
  (R, B, F, O — the Planck-equation form) and the operator-set environment
  parameters (emissivity, reflected apparent temperature, ambient
  temperature, relative humidity, distance, transmission). We pass the
  ``SolarCalibration`` + ``SolarAmbient`` records straight through. If the
  SDK binding is not present in the environment, this module raises
  ``NotImplementedError`` at the inversion step — we refuse to silently
  fall back to the rendered 8-bit thermal JPEG.

- **EXIF audit reuse**: every R-JPEG read goes through
  ``tnv.ingest._read_exif`` so the rendered metadata (camera model,
  emissivity, reflected apparent temp, dimensions) matches what
  ``tnv.ingest.audit_folder`` already reports. Solar is the one domain where
  importing from ``tnv/`` is the right call — see CLAUDE.md.

- **GSD per frame**: GSD is computed from drone altitude AGL, the camera's
  intrinsic focal length, and pixel pitch. AGL itself is the WGS84 altitude
  minus the DEM at the drone's lat/lon — handled in ``_compute_gsd_m_per_px``
  with a TODO for the DEM lookup. R-JPEG missions for IEC compliance work
  flow at <= 40 m AGL on the M3T thermal (640 x 512 / 9 mm); the resulting
  GSD ranges from ~3-5 cm/px.

- **Emissivity default**: 0.85 (IEC TS 62446-3 Annex A). Overridable via
  ``site.toml -> [acquisition].emissivity``; the operator's value flows in
  through ``SolarCalibration.emissivity``.

- **Reflected apparent temperature default**: ``ambient.air_temp_c + 0``
  for outdoor daytime PV under solar elevation > 30°. Documented here for
  reference; the operator-set value in EXIF / XMP wins.

What this module does NOT do
----------------------------
- It does not classify severity. ΔT-vs-reference is downstream in
  ``tnv/classify.py``.
- It does not render thermal images for the report. Rendering is
  ``thermography/render/`` (not in this scaffold).
- It does not run any detection. That's cv-ml.
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

logger = logging.getLogger(__name__)

# Lazy heavy imports — keep this module importable from a thin worker even
# without numpy / the DJI SDK installed (the import errors then surface only
# at extraction time, not at scheduler-startup time).
try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

# Reuse tnv's EXIF reader so a single helper drives both the audit gate and
# the per-frame extractor. Imported lazily inside the functions that use
# them so this module stays importable without ``exifread`` (the tnv.ingest
# transitive dep) — matches the methane sibling's lazy-import discipline.

from .contract import (
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
    normalised_gsd_calibration,
)
from . import quality


#: ⚠️ CARRIES A STAGE, and the publishability gate reads it: a run cannot be
#: delivered unless this ends in "-prod" (tnv.detect.PUBLISHABLE_EXTRACTOR_SUFFIXES).
#: It was a bare "0.1.0" until 2026-08-06 — unstaged, which the gate correctly
#: refused but which also left a reader unable to tell "not staged" from "not
#: validated".
#:
#: -candidate, not -prod. The criterion was RESTATED on 2026-08-11 after block
#: 087 measured the thing it had been assuming; both halves are recorded here
#: because the original wording quietly expected something unachievable.
#:
#: ORIGINALLY: "the reflected-apparent-temperature input shifts every absolute
#: °C, and until check_scene_plausibility has run against real flights beyond
#: the two it was derived from, absolute temperatures are not something to stand
#: behind."
#:
#: ✅ HALF ONE IS NOW MET. check_scene_plausibility has run against a third real
#: flight — block 087, three sorties, 3,638 frames — and behaved: 4.96% / 7.25%
#: / 46.53% of frames flagged against a 50% run-level gate, none blocking. (The
#: 46.53% is sortie 3 judged against an ambient measured 3.1 h earlier and never
#: re-taken; aged forward at the site's own recorded +0.94 K/h drift it falls to
#: 8.80%. The gate is sound; the ambient reference goes stale.)
#:
#: 🔴 HALF TWO CANNOT BE MET AS WRITTEN, AND THE DIAGNOSIS ABOVE IS WRONG. The
#: first independent check finally happened — a Fluke 1587FC CONTACT probe on a
#: named module, 48.61 °C, with the drone imaging that module at the same time —
#: and it did not find a reflected-temperature error. It found that the SENSOR's
#: absolute scale moves on its own: the same module read 48.84 °C, then 52.99 °C
#: eight seconds later, on a hovering aircraft. See
#: quality.ABSOLUTE_TEMPERATURE_UNCERTAINTY_K for the static-scene measurement
#: (a 5.4 K rigid sawtooth) and why Trefl cannot be the explanation.
#:
#: ⇒ REWRITTEN 2026-08-25. THE ABSOLUTE-TEMPERATURE CLAUSES ARE WITHDRAWN.
#:
#: 🔴 They gated `-prod` on a quantity the deliverable never uses, and the
#: standard does not ask for it. IEC TS 62446-3:2017 §5.4.2 classifies drone
#: survey as a SIMPLIFIED inspection, and §5.4.1(a) defines that mode as one in
#: which "no absolute temperatures are determined, therefore thermal patterns are
#: used to evaluate the abnormalities". §7.2(a) is explicit that "measurement of
#: absolute and relative temperature values are not necessary". Even for a
#: DETAILED inspection §8(s) accepts "temperatures ... or temperature difference
#: at the thermal abnormality, preferably in comparison to the temperature of a
#: regular spot".
#:
#: ⚠️ PROVENANCE: those clause quotes were read from a licensed copy of the TS
#: hosted publicly, not from a purchased standard. They are almost certainly
#: right and the clause numbering matches the official contents page — but a
#: CUSTOMER-FACING compliance citation must not rest on that. Buy the standard
#: before quoting it to anyone outside this repo.
#:
#: The confirming measurement: `tnv/report.py`, `tnv/classify.py` and
#: `tnv/production_loss.py` contain no reference to `peak_temp_c` or
#: `baseline_temp_c` at all. Severity, class, recommended action and the loss
#: model are keyed entirely on `delta_t_c` against `config/iec_thresholds.toml`.
#:
#: WITHDRAWN, and why each was unsatisfiable or unnecessary:
#:   • the contact-probe pairing (old clauses 1, 1b, 2, 2b, 2c). Three attempts
#:     produced the same 10-14 K low bias; the mechanism is now understood — a
#:     solar-reflective patch on a solar-driven surface, see
#:     `docs/scoping/probe-coupling-problem-2026-08-25.md`. The checklist's own
#:     bonding advice (aluminium tape, insulate, shield) DEEPENS the depression
#:     it was meant to remove. A larger sensor makes it worse, not better.
#:   • the ±band on every displayed absolute °C (old clause 3). Superseded by
#:     not displaying absolute °C at all — §8(s) accepts the difference, and a
#:     number carrying a band wider than most real findings adds nothing.
#:
#: WHAT `-prod` REQUIRES NOW:
#:   1. the module-normal angle clause below, which is a ΔT requirement that was
#:      wearing an absolute-path label: emissivity varies with the angle between
#:      camera and MODULE NORMAL, and ε error scales ΔT directly (≈8% low at the
#:      26-45° angles measured here, against a 3.0 K reporting floor). Backed by
#:      §5.4.1 ("as perpendicular as possible", ≥30° from the module plane),
#:      §5.4.3(e) and Annex A.2;
#:   2. ✅ flights beyond the two this extractor was derived from — ALREADY MET,
#:      and I got this wrong on the first pass of this rewrite. I wrote "still
#:      the binding constraint" three paragraphs below the file's own "HALF ONE
#:      IS NOW MET", and `docs/scoping/absolute-temperature-stability-2026-08-11.md`
#:      says the same: block 087, three sorties, 3,638 frames, 4.96/7.25/46.53%
#:      flagged against a 50% run-level gate, none blocking. Corrected 2026-08-25
#:      after flight-ops read the criterion back to me.
#:      ⚠️ Also already recorded: the mounting type clause 1c asks for is in
#:      `sites/permian-block087-2026-08-11/site.toml`
#:      (`mount = "single_axis_tracker"`, `tracker_vendor = "NEXTracker"`), and
#:      that flight's mapping sortie sat at ~21° off-normal, which clause 1c
#:      itself calls defensible;
#:   3. ⚠️ the GLINT GATE FIRST. `crop_thumbnails.py` is the one place absolute
#:      temperature is still load-bearing: `peak_temp_c > 85 °C` suppresses a
#:      detection outright. Withdrawing the probe gate does not remove that
#:      dependence — it leaves it resting on an unvalidated scale, and it already
#:      misbehaves on the measured ±6.5 K sawtooth alone. Replace the absolute
#:      rail with a relative or geometric test before relying on this rewrite.
#:
#: 🚩 CONSEQUENCE, STATED PLAINLY SO NOBODY HAS TO INFER IT: with the
#: absolute clauses withdrawn, requirement 2 already met and the glint gate fixed,
#: **there is no outstanding FLIGHT-shaped requirement for extractor `-prod`.**
#: What remains is a promotion DECISION and a version bump, not another trip.
#: Whoever makes it should re-read the withdrawn clauses first and satisfy
#: themselves the withdrawal is right, because promoting this changes what the
#: publishability gate lets reach a customer.
#:
#: 🔑 THE OBLIGATION THAT DOES EXIST, AND IS UNMET: IEC Table 1(j) requires the
#: camera to be "traceably calibrated at least every two years", documented, with
#: manufacturer readjustment if non-compliant. That is a purchase order, not a
#: flight, and it is the standard's actual answer to "is my absolute scale right".
#: Table 1(f) asks for absolute error < ±2 K; the measured 8.75-12.73 K sawtooth
#: on a static hover says this airframe does not meet it, which is a DJI
#: conversation, not a probe one.
#:
#:   1c. 🔴🔴 ON A TRACKER SITE, NADIR IS NOT PERPENDICULAR. ADDED 2026-08-13.
#:      Clause 1 says "nadir" and gives emissivity as the reason — but emissivity
#:      varies with the angle between the camera and the MODULE NORMAL, and
#:      clause 1 silently assumed those are the same thing. They are on
#:      fixed-tilt. Permian block 087 is on a NEXTracker single-axis tracker, so
#:      the modules rotate to face the sun and a gimbal at -90 deg views them
#:      off-normal by the tracker tilt. Every pairing attempted so far — block
#:      087's, and both 2026-08-13 flights — was recorded as satisfying clause 1
#:      and was in fact off-normal by an unrecorded angle.
#:      ⇒ a pairing on a tracker site must either be flown with the gimbal set
#:      to the module normal (pitch AND azimuth matching the tracker), or near
#:      solar noon when the tilt passes through zero; and the site's mounting
#:      type belongs in site.toml so this cannot be assumed again.
#:      ✅ MEASURED 2026-08-17, and it is NOT small. The projected row width
#:      (module width x cos(tilt)) was read off the segmenter mask in METRES
#:      across seven flights. It is fixed hardware, so its variation IS
#:      cos(tilt) varying:
#:          087a/b/c mapping 2.125 / 2.123 / 2.149 m  (74 rows, three sorties)
#:          007 pairing      2.046 m (sd 0.212, tightest)
#:          004 hover        1.697 m
#:          006 ladder       1.615 m (sd 0.808, noisy)
#:      A 1.33x spread in a dimension that cannot physically change ⇒ THE
#:      TRACKERS ARE ROTATING and each flight was off-normal by a DIFFERENT
#:      angle. The three mapping sorties agree, so tilt held roughly constant
#:      through the block-087 flight.
#:      Taking the module width as 2.278 m — inferred from the 1.13 m along-row
#:      module pitch this codebase uses throughout, i.e. a standard
#:      1.134 x 2.278 m module mounted portrait across the rotation axis — the
#:      off-nadir angles are ~21 deg (087 mapping), ~26 deg (007), ~42 deg (004),
#:      ~45 deg (006).
#:      ⚠️ THE ABSOLUTE SCALE IS ONE ASSUMPTION DEEP: the relative variation is
#:      measured, the module width is INFERRED, not read off a datasheet. The
#:      NEXTracker model or a module datasheet would settle it, and site.toml
#:      should carry both.
#:      ⇒ PRACTICAL READING: at ~21 deg the IEC perpendicular emissivity band
#:      (0.85-0.90) still roughly holds, so the block-087 MAPPING flight is
#:      defensible on this axis. The PAIRINGS are the problem — 26-45 deg is
#:      where emissivity starts falling away from the assumed 0.88, and that is
#:      exactly where every contact-probe comparison was taken.
#:      ⛔ Two measurement approaches failed first and should not be retried:
#:      whole-frame mask COVERAGE is confounded by how much open ground is in
#:      view (the hovers sit near the array edge), and a nearest-neighbour ROW
#:      PITCH estimator returned ~190 px at every altitude — 5.75 m at 22.9 m and
#:      5.10 m at 20.5 m for the same fixed hardware, i.e. it was measuring frame
#:      geometry, not the array. Only the projected WIDTH IN METRES is sound;
#:
#: delta-T — and therefore detection and IEC severity — is near-independent of
#: BOTH error sources: of Trefl (2.56 -> 2.84 °C across Trefl 0-45 on block 85)
#: and of the sawtooth, which is a rigid offset and cancels in a within-frame
#: difference. That is why detection work has been sound throughout on this same
#: extractor, and why this pin has never blocked the product — a sentence written
#: before the rewrite above, and the reason the rewrite is safe.
__version__ = "0.1.0-candidate"


# ---------------------------------------------------------------------------
# Tunable defaults (move to YAML under thermography/standards/ once first
# in-production dataset has these empirically tuned)
# ---------------------------------------------------------------------------

# DJI camera intrinsics keyed by KNOWN_THERMAL_CAMERAS family slug. Focal
# length is *effective* IR focal length (mm); pixel pitch is the IR sensor's
# pitch (µm). Values from DJI public spec sheets — verify against the per-
# camera EXIF block at runtime; the EXIF wins where they disagree.
_DJI_IR_INTRINSICS_MM_UM: dict[str, tuple[float, float]] = {
    # camera: (focal_mm, pitch_um)
    "M3T":  (9.1, 12.0),
    "H30T": (24.0, 12.0),
    "H20T": (13.5, 12.0),
    "M30T": (9.1, 12.0),
    "XT2":  (13.0, 17.0),
}


# ---------------------------------------------------------------------------
# Public re-exports
# ---------------------------------------------------------------------------
# Surface tnv's EXIF helper here so downstream code can stay inside the
# solar package while still benefiting from the canonical audit-grade reader.

#: How far into the file to scan for the XMP packet. DJI writes XMP as an APP1
#: segment in the JPEG header, within the first few KB; 512 KB is generous slack
#: while keeping the read bounded (a frame is ~2 MB and there are ~2,000 of them).
_XMP_SCAN_BYTES = 512 * 1024

_XMP_START = b"<x:xmpmeta"
_XMP_END = b"</x:xmpmeta>"

#: `drone-dji:Name="value"` — DJI writes its tags as rdf:Description attributes.
_XMP_ATTR_RE = re.compile(r'\b(drone-dji:[A-Za-z0-9_]+)\s*=\s*"([^"]*)"')
#: `<drone-dji:Name>value</drone-dji:Name>` — element form, seen on some firmwares.
_XMP_ELEM_RE = re.compile(r"<(drone-dji:[A-Za-z0-9_]+)>([^<]*)</\1>")


def read_xmp_tags(path: Path | str) -> dict:
    """Read DJI's ``drone-dji:*`` XMP tags from an R-JPEG.

    Returns a flat ``{tag: stringified value}`` dict — deliberately the same
    contract as :func:`tnv.ingest._read_exif`, so the two merge cleanly and the
    existing ``_coerce_*`` helpers work unchanged on the result.

    **Why this exists.** ``exifread`` does not parse the XMP segment at all, so
    every ``drone-dji:*`` tag was simply absent from what
    ``tnv.ingest._read_exif`` returned — and this module keys its per-frame
    distance and its whole gimbal/yaw pose off exactly those tags. On real
    frames from the 2026-07-14 Permian flight the data is right there in the
    file (``RelativeAltitude=+30.566``, ``GimbalPitchDegree=-89.90``,
    ``FlightYawDegree=+89.30``) while we fell back to DJI's 5.0 m embedded
    default distance and a fabricated 0.0 yaw. Distance is worth ~2.8 °C of
    absolute temperature.

    Best-effort by contract: an unreadable file, a missing packet, or malformed
    XML yields ``{}``, and the caller degrades exactly as it did before this
    existed. Never raises.
    """
    try:
        with open(path, "rb") as f:
            blob = f.read(_XMP_SCAN_BYTES)
    except OSError:
        return {}

    start = blob.find(_XMP_START)
    if start == -1:
        return {}
    end = blob.find(_XMP_END, start)
    if end == -1:
        return {}

    packet = blob[start:end + len(_XMP_END)].decode("utf-8", "replace")
    tags: dict = {}
    for pattern in (_XMP_ATTR_RE, _XMP_ELEM_RE):
        for name, value in pattern.findall(packet):
            tags[name] = value.strip()
    return tags


def read_exif(path: Path | str) -> dict:
    """Read EXIF **and** DJI XMP tags from an R-JPEG.

    Thin wrapper around ``tnv.ingest._read_exif`` (so callers don't reach into a
    private module name), merged with :func:`read_xmp_tags`.

    The XMP merge is not decoration: exifread ignores the XMP segment, so
    without it every ``drone-dji:*`` tag this module depends on is missing. This
    docstring claimed "EXIF / XMP" long before anything here read XMP.

    EXIF keys win on collision — exifread's are the audit-grade reader's own
    output, and the two namespaces don't currently overlap anyway.
    """
    from tnv.ingest import _read_exif as _tnv_read_exif

    path = Path(path)
    merged = dict(read_xmp_tags(path))
    merged.update(_tnv_read_exif(path))
    return merged


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


@dataclass
class RJPEGExtractionParams:
    """Operator-supplied parameters for one R-JPEG mission's extraction.

    Attributes
    ----------
    output_dtype : str
        Numpy dtype string for the calibrated °C array. Default
        ``"float32"`` — IEC reports do not need float64 and the storage
        saving is meaningful at mission scale (a 5-hour M3T mission is
        ~50k frames; float64 doubles the in-memory and on-disk footprint
        with no measurable accuracy gain over float32).
    distance_m_override : float | None
        Override the SDK's default distance parameter (typically the
        operator's site config) for atmospheric transmission correction.
        ``None`` -> use whatever is embedded in the R-JPEG.
    skip_bad_exif : bool
        If True, frames that fail EXIF parsing — or that carry a camera
        model outside ``KNOWN_THERMAL_CAMERAS`` — are logged at WARNING and
        skipped rather than raising. Used by batch extraction to keep going
        past the occasional corrupt file. Default False — fail loud.

        ⚠️ A skipped frame is not yielded, so it reaches no quality flag, no
        audit record and no downstream consumer; the log line is the whole of
        its trace. That is the exception to this module's "flags are still
        yielded" rule below, and it is unavoidable — the extraction that would
        carry the flag is the thing that failed. Callers that care about
        coverage should compare the number of yielded extractions against the
        number of input paths, because this generator cannot report the
        difference itself.
    gsd_calibration : float | None
        Per-sortie multiplicative correction applied to the GSD computed from
        EXIF altitude and camera intrinsics. ``None`` (default) leaves the GSD
        exactly as the intrinsics give it, i.e. today's behaviour.

        🔴 **This exists because the altitude reference is per-sortie, not
        per-camera.** Measured 2026-08-30 against a datasheet module (Jinko
        JKM405M-72HL-V, 1002 mm) using the along-row module lattice: the
        2026-08-11 block-087 sortie reads **+10.3 to +11.2%** across its three
        flights, while the 2026-08-13 sortie over the same patch of array reads
        **-0.2 to +6.3%**. Same camera, same code, same modules. A wrong focal
        length or pixel pitch would be a constant on every flight, so it is the
        flight's altitude reference that moves.

        ⚠️ The three 2026-08-11 flights agree with each other to 0.9%, which
        reads as replication and is not: they share a takeoff point and a
        barometric zero, so they are one measurement made three times.

        Validated through
        :func:`thermography.extract.solar.contract.normalised_gsd_calibration`
        — an out-of-range or boolean value is ignored, not applied.
    rtk_gate_bypass : bool
        The site declares it is flown WITHOUT an RTK module (``[rtk_gate]``
        in site.toml). The blocking ``rtk_lost`` flag is downgraded to the
        soft ``rtk_absent_acknowledged`` — recorded, not silenced, so the
        ~1-3 m GPS accuracy still reaches the deliverable's provenance.

        Default False: RTK-lost blocks, because on an RTK-equipped flight a
        lost fix means the geolocation silently degraded mid-mission and the
        module addressing can't be trusted. That is a genuinely different
        situation from a drone that never had RTK at all, which is what this
        flag exists to express.
    """

    output_dtype: str = "float32"
    distance_m_override: Optional[float] = None
    skip_bad_exif: bool = False
    rtk_gate_bypass: bool = False
    gsd_calibration: Optional[float] = None


def extract_frame(
    *,
    image_paths: Iterable[str | Path],
    ambient: SolarAmbient,
    calibration: SolarCalibration,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    params: Optional[RJPEGExtractionParams] = None,
) -> Iterator[SolarThermalExtraction]:
    """Generator over one mission's worth of per-R-JPEG ``SolarThermalExtraction``.

    For each input image the extractor:

      1. Reads EXIF via ``tnv.ingest._read_exif`` (so the rendered-metadata
         view matches the audit gate).
      2. Verifies the camera model is in ``KNOWN_THERMAL_CAMERAS``.
      3. Invokes the DJI Thermal SDK to invert the embedded raw thermal
         payload to a °C array, passing ``calibration.emissivity``,
         ``calibration.reflected_apparent_temp_c``,
         ``ambient.air_temp_c``, ``ambient.rh_percent``, and the per-frame
         distance from EXIF (or ``params.distance_m_override``).
      4. Computes ground sample distance from drone altitude AGL and
         camera intrinsics.
      5. Builds a ``SolarCapturePose`` from EXIF GPS + gimbal tags.
      6. Runs ``quality.collect_environment_flags`` plus per-frame checks
         (NUC age, RTK).
      7. Yields a ``SolarThermalExtraction``.

    Parameters
    ----------
    image_paths : iterable of Path
        DJI R-JPEG files (typically ``*_T.JPG`` from a mission folder).
    ambient : SolarAmbient
        Mission-level environmental record. Per-frame ambient drift on a
        single-leg mission is below the IR sensor's noise floor; per-frame
        override is not supported here on purpose.
    calibration : SolarCalibration
        Mission-level calibration record. ``camera_model`` is used as a
        consistency check against the per-frame EXIF camera model.
    tenant_id, site_id, mission_id : str
        Tenant-isolation working-agreement #2.
    params : RJPEGExtractionParams | None
        Override defaults; see dataclass.

    Yields
    ------
    SolarThermalExtraction
        One per successfully extracted frame. Frames with blocking quality
        flags are still yielded (audit log completeness); cv-ml filters.

    Raises
    ------
    NotImplementedError
        The DJI Thermal SDK binding is required for radiometric inversion.
        If the binding is not present the extractor raises here rather than
        silently falling back to the 8-bit rendered thermal preview.
    """
    params = params or RJPEGExtractionParams()

    # Lazy import so this module is importable without exifread installed.
    from tnv.ingest import (
        KNOWN_THERMAL_CAMERAS,
        canonical_camera_model,
        _camera_model_from_exif,
    )

    for raw in image_paths:
        path = Path(raw)
        raw_sha = {str(path): _sha256(path)}
        # Per-frame quality flags accumulated across the EXIF / SDK / pose
        # / quality stages. Started here so the camera-model mismatch
        # (M4) can append to it without forward-referencing the post-SDK
        # block below.
        frame_quality_flags: list[str] = []
        # Per-frame extractor provenance. Carries the audit-trail answer
        # to "did this frame's EXIF camera match the mission calibration?"
        # so backend queries can count matched vs. mismatched frames
        # without re-parsing logs.
        frame_extractor_params: dict[str, Any] = {
            "output_dtype": params.output_dtype,
            "distance_m_override": params.distance_m_override,
        }

        # --- (1) EXIF audit via tnv.ingest's reader, merged with DJI's XMP.
        # The XMP half carries RelativeAltitude (per-frame distance) and the
        # gimbal/yaw pose; exifread doesn't see that segment at all.
        try:
            exif = read_exif(path)
        except Exception as exc:
            if params.skip_bad_exif:
                # 🔴 LOG BEFORE SKIPPING. This `continue` was silent, while the
                # `skip_bad_exif` docstring promised frames are "logged and
                # skipped" and the note above promises the audit log stays
                # complete. A skipped frame CANNOT be yielded — the extraction
                # it would carry is the thing that failed — so this log line is
                # its only audit record. Without it the frame leaves no trace
                # anywhere, and a directory of unreadable files finishes quietly
                # having extracted nothing.
                logger.warning(
                    "Skipping %s: EXIF unreadable (%s: %s). skip_bad_exif=True "
                    "so extraction continues, but this frame contributes "
                    "NOTHING to the mission and appears in no downstream record.",
                    str(path), type(exc).__name__, exc,
                )
                continue
            raise

        # --- (2) Camera model consistency check.
        exif_cam = _camera_model_from_exif(exif)
        if exif_cam not in KNOWN_THERMAL_CAMERAS:
            # Unknown thermal camera or visible-only file; cannot extract.
            if params.skip_bad_exif:
                # ⚠️ THE HIGH-VOLUME CASE. An unrecognised camera is a property
                # of the PAYLOAD, not of one file, so this branch tends to fire
                # on every frame in the mission at once — #596 was exactly that
                # (the intake's aircraft label vs the extractor's EXIF code
                # disagreed for every frame of every GUI-created site). Silent,
                # that is an empty extraction indistinguishable from a clean
                # run over an empty directory.
                logger.warning(
                    "Skipping %s: camera %r is not a known DJI thermal payload "
                    "(known: %s). skip_bad_exif=True so extraction continues; "
                    "if this repeats for every frame, the mission will yield NO "
                    "extractions at all.",
                    str(path), exif_cam, sorted(KNOWN_THERMAL_CAMERAS),
                )
                continue
            raise ValueError(
                f"{path.name}: camera {exif_cam!r} is not a known DJI "
                "thermal payload. R-JPEG extraction requires one of "
                f"{sorted(KNOWN_THERMAL_CAMERAS)}."
            )
        frame_extractor_params["exif_camera_model"] = exif_cam
        # 🔴 COMPARE CANONICAL CODES, NOT RAW STRINGS. `exif_cam` is already
        # normalised to a KNOWN_THERMAL_CAMERAS code; `calibration.camera_model`
        # is whatever the site recorded. The operator intake writes the friendly
        # label its combo offers ("DJI Mavic 3 Thermal (M3T)"), so a raw `!=`
        # flagged EVERY frame of EVERY GUI-created site — a permanently-on flag
        # that would mask the real calibration-vs-airframe mismatch this check
        # exists to catch. Found by driving the real path against real frames.
        #
        # An unrecognised calibration string resolves to None and still
        # mismatches: "we do not know what camera this is" must not read as
        # agreement.
        calibration_cam = canonical_camera_model(calibration.camera_model)
        if exif_cam != calibration_cam:
            # Don't raise — soft flag plus provenance breadcrumb so the
            # audit log can show which frames disagreed with the mission
            # calibration. cv-ml may still process the frame.
            logger.warning(
                "Camera model mismatch on %s: EXIF reports %r, mission "
                "calibration.camera_model is %r — emitting "
                "'camera_model_mismatch' quality flag.",
                str(path),
                exif_cam,
                calibration.camera_model,
            )
            frame_quality_flags.append("camera_model_mismatch")
            frame_extractor_params["exif_camera_matches_calibration"] = False
        else:
            # Record the positive case too so an audit query can answer
            # "how many frames matched" without inferring from absence.
            frame_extractor_params["exif_camera_matches_calibration"] = True

        # --- (3) Invert the embedded raw thermal -> °C array via the
        # DJI Thermal SDK (PR γ.5 of the SDK-shim arc).
        #
        # Cross-package reference: the helpers below were established
        # for substation at PR γ' and live in
        # :mod:`thermography.extract.substation.thermal`. PR γ.5
        # reuses them rather than duplicating; the helpers' keyword-
        # only API + the swap-point discipline mean the per-frame
        # call surface is the same whether the caller is solar
        # (per-frame R-JPEG) or substation (single-frame inversion).
        #
        # Three-tier distance precedence (Q2 of PR γ.5):
        #   per-frame EXIF -> mission-level intake -> SDK default.
        # ``_per_frame_distance_m`` returns the resolved value + the
        # ``distance_source`` label; the future mission-level
        # ``extraction.radiometric_inverted`` audit (Q1 = mission-
        # level, matches substation) aggregates the source-label
        # counts via ``frame_extractor_params["distance_source"]``.
        #
        # On platforms where the SDK is not available we MUST NOT
        # fall back to PIL.Image.open(path) — that's the 8-bit
        # rendered preview and carries no quantitative temperature.
        # `_invert_dji_radiometric` raises ``NotImplementedError``
        # with an install hint in that case; we let it propagate so
        # the operator sees the actionable message.
        from thermography.extract.substation.thermal import (
            _invert_dji_radiometric,
        )

        per_frame_distance_m, distance_source = _per_frame_distance_m(
            exif, intake_distance_m=params.distance_m_override,
        )
        frame_extractor_params["distance_source"] = distance_source
        frame_extractor_params["per_frame_distance_m"] = per_frame_distance_m

        rh_percent = (
            ambient.rh_percent if ambient.rh_percent is not None else 50.0
        )
        data_celsius, dji_provenance, capture_t_utc = _invert_dji_radiometric(
            path,
            emissivity=calibration.emissivity,
            distance_m=per_frame_distance_m,
            reflected_apparent_temp_c=calibration.reflected_apparent_temp_c,
            rh_percent=rh_percent,
            pressure_hpa=getattr(ambient, "pressure_hpa", None),
        )
        frame_extractor_params["vendor"] = dji_provenance.get("vendor", "dji")
        frame_extractor_params["sdk_module"] = dji_provenance.get("sdk_module", "")
        # Substation symmetry: the mission-level
        # ``extraction.radiometric_inverted`` aggregator reads
        # ``extractor_params['planck_constants']`` for its
        # ``planck_constants_sample`` payload. DJI doesn't expose Planck
        # constants (they're embedded in the DLL), so we mirror
        # substation's DJI branch which stores the SDK provenance dict in
        # the same slot — caller-side uniformity over semantic purity.
        frame_extractor_params["planck_constants"] = dict(dji_provenance)

        # --- (4) GSD per frame from EXIF RelativeAltitude + intrinsics.
        # The post-γ.5 follow-up bypasses the original DEM lookup
        # (the geo package never grew the helper); EXIF
        # ``drone-dji:RelativeAltitude`` IS the AGL value for the
        # standard nadir PV inspection geometry. Off-nadir captures
        # raise ``dem_lookup_skipped`` so downstream consumers know
        # the AGL is unrefined.
        gsd_m_per_px, gsd_flags = _compute_gsd_m_per_px(
            gsd_calibration=params.gsd_calibration,
            exif=exif, camera_model=exif_cam,
        )
        frame_quality_flags.extend(gsd_flags)
        if gsd_m_per_px is None:
            # Carry the gsd_unknown flag downstream + fall back to a
            # sentinel non-zero value so __post_init__'s
            # ``gsd_m_per_px > 0`` invariant doesn't trip; cv-ml uses
            # the flag to gate.
            gsd_m_per_px_for_record = 1e-9
        else:
            gsd_m_per_px_for_record = gsd_m_per_px

        # --- (5) Pose from EXIF GPS + drone-dji XMP tags.
        pose = _pose_from_exif(exif)
        if pose is None:
            # GPS missing / unparseable. Skip the frame entirely —
            # cv-ml cannot map the per-frame detection back to a
            # module address without a coordinate. Audit log gets a
            # ``gps_dropout`` quality flag via the next frame's
            # extract_frame iteration (the current one is simply
            # skipped).
            logger.warning(
                "Solar extract_frame: skipping %s — GPS coordinates "
                "missing or unparseable.", str(path),
            )
            if params.skip_bad_exif:
                continue
            raise ValueError(
                f"{path.name}: GPS coordinates required for rjpeg_frame "
                "extraction but missing or unparseable in EXIF."
            )

        # --- (6) Quality flags — environment + per-frame.
        env_flags = quality.collect_environment_flags(
            ambient=ambient,
            calibration=calibration,
            gsd_m_per_px=gsd_m_per_px,
        )
        frame_quality_flags.extend(env_flags)
        nuc_flag = quality.check_nuc_age(
            calibration.nuc_last_done_utc, capture_t_utc,
        )
        if nuc_flag:
            frame_quality_flags.append(nuc_flag)
        rtk_flag = quality.check_rtk(pose)
        if rtk_flag:
            # A site flown deliberately without RTK declares it once in
            # site.toml, and the blocking `rtk_lost` becomes the soft,
            # on-the-record `rtk_absent_acknowledged`. The flag is DOWNGRADED,
            # never dropped: the deliverable still says these coordinates are
            # ~1-3 m GPS, not centimetre RTK. Without this an entire non-RTK
            # flight is unprocessable — every frame hard-blocked — which is the
            # right default and the wrong answer when the operator knowingly
            # flew a drone with no RTK module.
            if params.rtk_gate_bypass:
                frame_quality_flags.append("rtk_absent_acknowledged")
            else:
                frame_quality_flags.append(rtk_flag)

        # --- (6b) Is the EXTRACTED scene physically possible?
        #
        # Every check above inspects an INPUT. The reflected-apparent-temperature
        # input shifts every absolute °C in the frame, and the input check only
        # catches the factory default (25 °C) — so 0.0, the value that ships when
        # nobody measures, sails through and puts a whole block 15-23 K too hot.
        # Both real failures this platform has had were caught by a human noticing
        # the RESULT was impossible, which is what this asks.
        #
        # Runs on the extracted array, so it belongs here rather than with the
        # acquisition checks.
        scene_flag = quality.check_scene_plausibility(
            data_celsius, getattr(ambient, "air_temp_c", None),
        )
        if scene_flag:
            frame_quality_flags.append(scene_flag)

        # --- (7) Yield the canonical SolarThermalExtraction record.
        yield SolarThermalExtraction(
            source_type="rjpeg_frame",
            data=data_celsius.astype(params.output_dtype, copy=False)
                if hasattr(data_celsius, "astype")
                else data_celsius,
            crs=None,
            geotransform=None,
            tile_bounds=None,
            gsd_m_per_px=gsd_m_per_px_for_record,
            capture_timestamp_utc=capture_t_utc,
            capture_pose=pose,
            ambient=ambient,
            calibration=calibration,
            quality_flags=sorted(set(frame_quality_flags)),
            provenance={
                "raw_paths": [str(path)],
                "raw_sha256": raw_sha,
                "extractor_version": __version__,
                "extractor_params": dict(frame_extractor_params),
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )

        # --- The remainder is the post-SDK pipeline. Kept here as a fully
        # specified algorithm outline so cv-ml and the reviewer can see the
        # complete shape of what the SDK integration will hand them.
        #
        # data_c: np.ndarray  # populated by SDK above
        #
        # # (4) GSD per frame from altitude AGL + intrinsics
        # gsd_m_per_px = _compute_gsd_m_per_px(
        #     exif=exif,
        #     camera_model=exif_cam,
        # )
        #
        # # (5) Pose from EXIF GPS + gimbal tags
        # pose = _pose_from_exif(exif)
        #
        # # (6) Quality flags — environment + per-frame
        # flags = quality.collect_environment_flags(
        #     ambient=ambient,
        #     calibration=calibration,
        #     gsd_m_per_px=gsd_m_per_px,
        # )
        # nuc_flag = quality.check_nuc_age(
        #     calibration.nuc_last_done_utc,
        #     pose_timestamp_utc,
        # )
        # if nuc_flag:
        #     flags.append(nuc_flag)
        # rtk_flag = quality.check_rtk(pose)
        # if rtk_flag:
        #     flags.append(rtk_flag)
        # # Optional opencv checks (saturation, motion blur, partial module)
        # # left as TODO in quality.py; surface when implemented.
        # flags = sorted(set(flags))
        #
        # # (7) Yield
        # yield SolarThermalExtraction(
        #     source_type="rjpeg_frame",
        #     data=data_c.astype(params.output_dtype, copy=False),
        #     crs=None,
        #     geotransform=None,
        #     tile_bounds=None,
        #     gsd_m_per_px=gsd_m_per_px,
        #     capture_timestamp_utc=pose_timestamp_utc,
        #     capture_pose=pose,
        #     ambient=ambient,
        #     calibration=calibration,
        #     quality_flags=flags,
        #     provenance={
        #         "raw_paths": [str(path)],
        #         "raw_sha256": raw_sha,
        #         "extractor_version": __version__,
        #         "extractor_params": {
        #             "output_dtype": params.output_dtype,
        #             "distance_m_override": params.distance_m_override,
        #             "exif_camera_model": exif_cam,
        #             "exif_camera_matches_calibration":
        #                 exif_cam == calibration.camera_model,
        #         },
        #         "model_version": None,
        #         "tenant_id": tenant_id,
        #         "site_id": site_id,
        #         "mission_id": mission_id,
        #     },
        # )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


#: Gimbal pitch tolerance for the nadir-vs-off-nadir decision. PR-following-γ.5
#: bypasses the DEM lookup for nadir flights (the standard PV inspection
#: geometry) by treating EXIF ``drone-dji:RelativeAltitude`` as AGL directly.
#: When the gimbal pitch is outside ``-90 ± _NADIR_PITCH_TOLERANCE_DEG``,
#: ``_compute_gsd_m_per_px`` emits the ``dem_lookup_skipped`` quality flag
#: so downstream consumers know the AGL is unrefined.
_NADIR_PITCH_TOLERANCE_DEG: float = 5.0


def _compute_gsd_m_per_px(
    *, exif: dict, camera_model: str, gsd_calibration: float | None = None,
) -> tuple[float | None, list[str]]:
    """Return ``(gsd_m_per_px, quality_flags)`` from EXIF + camera
    intrinsics.

    GSD = (AGL_m * pixel_pitch_m) / focal_length_m

    Algorithm (post-γ.5 follow-up):

    1. Read drone AGL from EXIF ``drone-dji:RelativeAltitude``. For
       DJI nadir flights — the standard PV inspection geometry —
       this tag IS the AGL value. No DEM lookup required.
    2. Look up intrinsics in :data:`_DJI_IR_INTRINSICS_MM_UM` keyed
       on *camera_model*. EXIF's ``EXIF FocalLength`` wins when
       present + within 5% of the table value.
    3. Compute GSD; convert pitch from µm to m + focal from mm to m.
    4. Emit ``dem_lookup_skipped`` when gimbal pitch is non-nadir
       (the DEM lookup would refine AGL further; this PR bypasses
       it for the common case).

    Returns ``(None, ["gsd_unknown"])`` when AGL or intrinsics can't
    be resolved — the caller raises the ``gsd_unknown`` flag and the
    extraction stays usable for cv-ml as a lower-confidence record.
    """
    flags: list[str] = []
    intrinsics = _DJI_IR_INTRINSICS_MM_UM.get(camera_model)
    if intrinsics is None:
        return None, ["gsd_unknown"]
    focal_mm_table, pitch_um = intrinsics

    agl_m = _exif_distance_m(exif)
    if agl_m is None:
        return None, ["gsd_unknown"]

    focal_mm = focal_mm_table
    exif_focal = _coerce_distance_m(exif.get("EXIF FocalLength"))
    if exif_focal is not None and exif_focal > 0:
        # Accept EXIF override when within 5% of the table value;
        # otherwise stay with the documented table value to avoid
        # operator-typed garbage poisoning the GSD.
        if abs(exif_focal - focal_mm_table) / focal_mm_table <= 0.05:
            focal_mm = exif_focal

    # GSD = AGL * (pitch_µm * 1e-6) / (focal_mm * 1e-3)
    #     = AGL * pitch_µm / (focal_mm * 1000)
    gsd_m_per_px = float(agl_m) * float(pitch_um) / (float(focal_mm) * 1000.0)

    # Per-sortie correction. The formula above is right about the CAMERA and
    # only as right about the ALTITUDE as the barometric zero it was given;
    # see RJPEGExtractionParams.gsd_calibration for the measurement. Applied
    # here, at the single point the GSD is produced, so every consumer -- crop
    # pitch, row plausibility, crop area, geolocation -- sees one number.
    cal = normalised_gsd_calibration(gsd_calibration)
    if cal is not None:
        gsd_m_per_px *= cal
        flags.append("gsd_calibrated")

    # Off-nadir → DEM lookup would refine AGL; we bypassed it.
    gimbal_pitch = _coerce_float(exif.get("drone-dji:GimbalPitchDegree"))
    if gimbal_pitch is None:
        gimbal_pitch = _coerce_float(exif.get("XMP drone-dji:GimbalPitchDegree"))
    if gimbal_pitch is not None and abs(gimbal_pitch + 90.0) > _NADIR_PITCH_TOLERANCE_DEG:
        flags.append("dem_lookup_skipped")

    return gsd_m_per_px, flags


def _pose_from_exif(exif: dict) -> SolarCapturePose | None:
    """Build a :class:`SolarCapturePose` from DJI EXIF / XMP tags.

    Reads GPS lat / lon / altitude (WGS84) + drone-dji yaw / pitch
    / roll + gimbal yaw / pitch / roll + RTK fix flag. Returns
    ``None`` when GPS lat or lon are missing / unparseable — without
    a coordinate the pose is not actionable; the extractor raises
    a ``gps_dropout`` flag and the frame is skipped from cv-ml's
    spatial reasoning surface.

    Best-effort: non-critical fields (gimbal angles; accuracy
    estimates) fall through to ``None`` rather than raising.
    """
    # GPS coordinates in EXIF are typically a (deg, min, sec) ratio
    # tuple; try DMS conversion first since _coerce_float would
    # incorrectly pick up just the degree component otherwise.
    lat = _coerce_gps_dms(
        exif.get("GPS GPSLatitude"),
        ref=str(exif.get("GPS GPSLatitudeRef", "N")),
    )
    if lat is None:
        lat = _coerce_float(exif.get("GPS GPSLatitude"))
    lon = _coerce_gps_dms(
        exif.get("GPS GPSLongitude"),
        ref=str(exif.get("GPS GPSLongitudeRef", "E")),
    )
    if lon is None:
        lon = _coerce_float(exif.get("GPS GPSLongitude"))
    if lat is None or lon is None:
        return None

    alt = _coerce_float(exif.get("GPS GPSAltitude")) or 0.0

    yaw = _coerce_float(exif.get("drone-dji:FlightYawDegree")) or 0.0
    pitch = _coerce_float(exif.get("drone-dji:FlightPitchDegree")) or 0.0
    roll = _coerce_float(exif.get("drone-dji:FlightRollDegree")) or 0.0

    gimbal_yaw = _coerce_float(exif.get("drone-dji:GimbalYawDegree"))
    gimbal_pitch = _coerce_float(exif.get("drone-dji:GimbalPitchDegree"))
    gimbal_roll = _coerce_float(exif.get("drone-dji:GimbalRollDegree"))

    rtk_flag_raw = exif.get("drone-dji:RtkFlag") or exif.get("XMP drone-dji:RtkFlag")
    rtk_fix = _coerce_rtk_fix(rtk_flag_raw)

    horiz_acc = _coerce_float(exif.get("drone-dji:RtkStdLon"))
    vert_acc = _coerce_float(exif.get("drone-dji:RtkStdHgt"))

    return SolarCapturePose(
        lat_deg=lat,
        lon_deg=lon,
        alt_m_wgs84=alt,
        yaw_deg=yaw,
        pitch_deg=pitch,
        roll_deg=roll,
        rtk_fix=rtk_fix,
        gimbal_yaw_deg=gimbal_yaw,
        gimbal_pitch_deg=gimbal_pitch,
        gimbal_roll_deg=gimbal_roll,
        horizontal_accuracy_m=horiz_acc,
        vertical_accuracy_m=vert_acc,
    )


def _coerce_float(raw) -> float | None:
    """Same coercion shape as :func:`_coerce_distance_m` but without
    the distance-specific Ratio-list assumption — used for arbitrary
    EXIF numeric tags (focal length, gimbal angles)."""
    if raw is None:
        return None
    values = getattr(raw, "values", None)
    if values is not None:
        if isinstance(values, (list, tuple)) and values:
            first = values[0]
            num = getattr(first, "num", None)
            den = getattr(first, "den", None)
            if num is not None and den:
                try:
                    return float(num) / float(den)
                except (TypeError, ValueError, ZeroDivisionError):
                    return None
        try:
            return float(values)
        except (TypeError, ValueError):
            pass
    # The production shape (see _coerce_gps_dms): tnv.ingest._read_exif
    # stringifies every tag, so a rational arrives as "478599/500" and a ratio
    # list as "[123, 10]". float() chokes on both. Missing this silently zeroed
    # GPSAltitude (`_coerce_float(...) or 0.0`) on every real frame — 957 m of
    # West-Texas elevation read as sea level, with no error to notice.
    text = str(raw).strip()
    if text.startswith("[") and text.endswith("]"):
        tokens = [t for t in text[1:-1].split(",") if t.strip()]
        if not tokens:
            return None
        text = tokens[0].strip()
    try:
        return _parse_ratio_token(text)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _parse_ratio_token(token: str) -> float:
    """Parse one component of a stringified EXIF ratio list.

    exifread renders each component either as a plain integer (``32``) or as
    an unreduced rational (``292671/5000``). Raises ValueError/ZeroDivisionError
    on anything else, for the caller to catch.
    """
    token = token.strip()
    if "/" in token:
        num, _, den = token.partition("/")
        return float(num) / float(den)
    return float(token)


def _coerce_gps_dms(raw, *, ref: str) -> float | None:
    """Convert an EXIF GPS coordinate (deg, min, sec) to decimal degrees.

    The reference char (``N`` / ``S`` / ``E`` / ``W``) flips the sign for
    southern / western coordinates.

    Accepts BOTH shapes this is fed in practice:

    * **A stringified list** — ``"[32, 5, 292671/5000]"``. This is what
      production actually delivers: :func:`tnv.ingest._read_exif` flattens every
      exifread tag with ``str(v)`` ("return a flat dict of stringified tag ->
      value"), so the object form never survives to this function.
    * **An exifread ``IfdTag``** — ``.values`` being a list of Ratio objects with
      ``.num`` / ``.den``. Kept for any caller that reads exifread directly.

    Until PR ε'.1 only the object form was handled, so **every real frame
    returned None here** → no pose → `rjpeg_frame` extraction raised
    "GPS coordinates required ... missing or unparseable" on frame 1. The
    coordinates were in the file the whole time; we just couldn't read the shape
    our own EXIF reader hands us. The tests missed it because their fake
    `_read_exif` returns tag *objects* — a shape `_read_exif` cannot emit.
    """
    if raw is None:
        return None

    parts: list[float] = []
    values = getattr(raw, "values", None)
    if isinstance(values, (list, tuple)) and len(values) >= 3:
        # exifread IfdTag: list of Ratio(num, den).
        try:
            parts = [
                float(v.num) / float(v.den) for v in values[:3]
            ]
        except (TypeError, AttributeError, ValueError, ZeroDivisionError):
            return None
    else:
        # The production shape: "[32, 5, 292671/5000]".
        text = str(raw).strip()
        if not (text.startswith("[") and text.endswith("]")):
            return None
        tokens = [t for t in text[1:-1].split(",") if t.strip()]
        if len(tokens) < 3:
            return None
        try:
            parts = [_parse_ratio_token(t) for t in tokens[:3]]
        except (TypeError, ValueError, ZeroDivisionError):
            return None

    deg, minutes, seconds = parts
    decimal = deg + (minutes / 60.0) + (seconds / 3600.0)
    if ref.strip().upper() in ("S", "W"):
        decimal = -decimal
    return decimal


def _coerce_rtk_fix(raw) -> bool:
    """DJI's drone-dji:RtkFlag is 50 (RTK fixed) on M3T / M4T; lower
    values are float-int / single-point / no-fix. Match the
    documented threshold (50 = fixed) and treat anything missing or
    unparseable as no-fix → ``rtk_lost`` flag fires downstream."""
    if raw is None:
        return False
    parsed = _coerce_float(raw)
    if parsed is None:
        return False
    return parsed >= 50.0


#: Sanity bounds for parsed EXIF distance values. PR γ.5: DJI thermal
#: PV-inspection flights operate well within this band (typical
#: ~20-40 m AGL); values outside it are almost certainly a parse
#: error or operator misconfiguration and the per-frame helper falls
#: through to the intake-level fallback rather than feeding bad data
#: to the SDK's atmospheric correction.
_EXIF_DISTANCE_M_MIN: float = 0.5
_EXIF_DISTANCE_M_MAX: float = 500.0

#: EXIF / XMP tag names checked in order for the per-frame distance
#: derivation. DJI thermal cameras write ``drone-dji:RelativeAltitude``
#: as the canonical AGL field on M3T / M4T / H30T families; the other
#: candidates are fallbacks for older firmwares + community-reported
#: variants. First parseable + in-bounds value wins.
_CANDIDATE_DISTANCE_TAGS: tuple[str, ...] = (
    "drone-dji:RelativeAltitude",
    "XMP drone-dji:RelativeAltitude",
    "GPS GPSAltitude",
    "Image GPSAltitude",
)


def _exif_distance_m(exif: dict) -> float | None:
    """Read the per-frame subject distance (m) from EXIF / XMP.

    Walks :data:`_CANDIDATE_DISTANCE_TAGS` in order; returns the first
    in-bounds (:data:`_EXIF_DISTANCE_M_MIN` ≤ value ≤
    :data:`_EXIF_DISTANCE_M_MAX`) parseable float. Returns ``None``
    when nothing parses cleanly — the caller falls through to the
    mission-level intake distance per the camera-cal arc's three-tier
    precedence (PR γ.5 Q2 = three-tier).

    For the standard PV inspection geometry (nadir capture at fixed
    AGL) the AGL value is what the DJI SDK's atmospheric model wants
    for ``distance``. DJI writes the AGL into
    ``drone-dji:RelativeAltitude`` directly; the
    ``GPS GPSAltitude`` fallback (WGS84 above the ellipsoid) would
    need a DEM lookup to convert to AGL — :func:`_compute_gsd_m_per_px`
    handles that for the GSD computation but PR γ.5 keeps this helper
    DEM-free and returns the raw value, expecting the caller to surface
    it as ``distance_source="exif_gps_altitude_unrefined"`` for audit
    transparency. Best-effort: never raises.
    """
    for tag_name in _CANDIDATE_DISTANCE_TAGS:
        raw = exif.get(tag_name)
        if raw is None:
            continue
        parsed = _coerce_distance_m(raw)
        if parsed is None:
            continue
        if _EXIF_DISTANCE_M_MIN <= parsed <= _EXIF_DISTANCE_M_MAX:
            return parsed
    return None


def _coerce_distance_m(raw) -> float | None:
    """Best-effort numeric coercion for an EXIF distance value.

    ``exifread`` returns ``IfdTag`` instances whose ``.values`` may be
    a list of :class:`Ratio` (numerator/denominator) objects, or a
    plain string. Handles both shapes; returns ``None`` on any failure.
    """
    if raw is None:
        return None
    values = getattr(raw, "values", None)
    if values is not None:
        # Ratio-list shape: take the first element.
        if isinstance(values, (list, tuple)) and values:
            first = values[0]
            num = getattr(first, "num", None)
            den = getattr(first, "den", None)
            if num is not None and den:
                try:
                    return float(num) / float(den)
                except (TypeError, ValueError, ZeroDivisionError):
                    return None
        try:
            return float(values)
        except (TypeError, ValueError):
            pass
    # Plain scalar / string fallback.
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _per_frame_distance_m(
    exif: dict, *, intake_distance_m: float | None,
) -> tuple[float | None, str]:
    """Resolve the per-frame distance for the DJI SDK call.

    Three-tier precedence (PR γ.5 Q2 = three-tier):

    1. Per-frame EXIF ``drone-dji:RelativeAltitude`` (or fallback
       distance tags) when parseable + in-bounds.
    2. Mission-level intake distance from
       :class:`RJPEGExtractionParams.distance_m_override` (operator-
       entered at intake; matches the camera-cal arc's
       ``_resolve_distance``).
    3. ``None`` — passed to :func:`_invert_dji_radiometric` as the
       "SDK default" sentinel; the DJI SDK's
       ``dirp_measurement_params_t`` treats distance=0.0 as "use the
       per-image embedded default" via
       :func:`thermography.extract.substation.thermal._build_dji_measurement_params`.

    Returns ``(distance_m, distance_source)`` where ``distance_source``
    is one of:

    * ``"exif"`` — per-frame EXIF tag parsed cleanly.
    * ``"intake"`` — EXIF missing/unparseable; fell back to intake.
    * ``"sdk_default"`` — neither EXIF nor intake provided a value;
      caller passes ``None`` to the SDK helper which substitutes 0.0
      and lets the SDK use its embedded default.

    The future mission-level ``extraction.radiometric_inverted``
    audit emit (Q1 = mission-level) aggregates these source labels
    into a ``distance_source_counts`` dict so compliance can spot
    which frames fell through to each tier.
    """
    exif_value = _exif_distance_m(exif)
    if exif_value is not None:
        return exif_value, "exif"
    if intake_distance_m is not None and intake_distance_m > 0:
        return float(intake_distance_m), "intake"
    return None, "sdk_default"


def _sha256(path: Path) -> str:
    """Stream-hash a file. R-JPEGs are 1-2 MB each but mission archives
    can be tens of thousands of files — keep this streaming."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "RJPEGExtractionParams",
    "extract_frame",
    "read_exif",
]
