"""Plausibility checks on ``[acquisition]`` — catch placeholder and impossible values.

Every number in ``[acquisition]`` feeds the radiometry: emissivity and reflected
apparent temperature go straight into the Planck inversion, and RH / pressure /
distance drive the atmospheric transmission correction. A wrong value here does not
crash anything — it silently shifts **every temperature in the flight**, and therefore
every ΔT, every IEC severity call, and every finding in the customer's report.

Why this exists, concretely
---------------------------
Three failures on this platform, all real:

* **Placeholders shipped as measurements.** The block-072 ``site.toml`` carried
  ``rh_percent = 0.0``, ``pressure_hpa = 0.0`` and ``wind_avg_m_per_s = 0.0`` (site
  configs live on disk and are never committed — ADR-0032). 0% relative humidity and
  0 hPa of atmosphere are not measurements; they are unfilled fields being fed to the
  correction as though they were. Corrected 2026-08-03, which moved that flight's
  median scene temperature by **+2.6 to +4.9 °C** — the cost was not theoretical.

* **A measurement stranded under a key nothing reads.** That same file recorded the
  pyranometer reading as ``irradiance_readings = [1012.0]``, but the pipeline reads
  ``irradiance_w_per_m2`` (``tnv/detect.py:257``, ``tnv/report.py:149``); the list is
  an intake-GUI draft field. So a genuinely measured value never reached the
  radiometry, and ``detect`` saw irradiance as ``None``. ⚠️ A present-but-unread key
  looks exactly like a filled-in form — which is why this module checks for the key
  the pipeline actually consumes, not for "did the operator write something down".
* **The Trefl incident.** A reflected apparent temperature of 77 °C was entered against
  a 33.9 °C ambient. The resulting scene had a median of 6.2 °C and a p01 of −17.9 °C —
  impossible at midday in July. It was caught only because a human noticed an absurd
  number downstream.

Both are mechanically detectable. That is all this module does.

⛔ What this is NOT
------------------
**Not a replacement for the IEC gate**, and deliberately not a new hard block. It
returns findings; the caller decides. The pre-flight gate in
:mod:`tnv.wizard.preflight` remains the thing that refuses to fly.

⚠️ **Not a source of truth either.** An earlier design for this work proposed reading
the camera's own embedded measurement params via ``dirp_get_measurement_params`` and
pre-filling from them. That was **tested and refuted on 2026-08-03**: across 2,017
block-072 frames the SDK returns constant factory defaults
(``distance=5.0, humidity=50.0, emissivity=0.95, reflection=25.0``) — identical to a
different flight weeks earlier. Pre-filling from those would have *overwritten* the
operator's correct 0.88 emissivity with a generic 0.95, and a real 30.6 m distance with
5.0 m. The camera does not know what the operator measured, so this module never
proposes a value; it only says when one looks wrong.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tnv.irradiance import resolve_irradiance_w_per_m2

#: Fields where an exact 0.0 is physically impossible rather than merely unusual —
#: a vacuum and a bone-dry atmosphere. These are unfilled-form tells, not readings.
#: ⚠️ BOTH ARE PLACEHOLDERS AND BOTH ARE REPORTED, BUT ONLY ONE IS LIVE.
#: Measured 2026-09-01:
#:
#:   `rh_percent = 0.0` REACHES THE RADIOMETRY. The fallback at
#:   `thermography/extract/solar/rjpeg.py:622` is
#:   `ambient.rh_percent if ... is not None else 50.0` -- a literal 0.0 is not
#:   None, so it passes straight through as 0% humidity (the DJI SDK then clamps
#:   it to 1.0 and says so once per frame).
#:
#:   `pressure_hpa = 0.0` DOES NOT. `_invert_dji_radiometric` guards
#:   `pressure_hpa is not None and pressure_hpa > 0`, so a literal 0.0 is
#:   ignored and behaves as absent.
#:
#: Both stay in this dict: a placeholder is worth reporting whether or not it
#: currently changes a number, because the guard that saves it is one refactor
#: from being removed. But when triaging, RH is the one that moves temperatures.
_IMPOSSIBLE_ZERO = {
    "rh_percent": "0% relative humidity is not a measurement",
    "pressure_hpa": "0 hPa means no atmosphere",
}

#: Plausible ranges. Deliberately WIDE — this flags the absurd, not the unusual.
#: A check that fires on merely-unusual values gets ignored, and then it catches
#: nothing at all.
_RANGES: dict[str, tuple[float, float, str]] = {
    "rh_percent": (1.0, 100.0, "%"),
    "pressure_hpa": (800.0, 1100.0, "hPa"),
    "emissivity": (0.50, 1.00, ""),
    "ambient_c_takeoff": (-40.0, 60.0, "°C"),
    "reflected_temp_c": (-40.0, 80.0, "°C"),
    "wind_avg_m_per_s": (0.0, 40.0, "m/s"),
    "distance_to_target_m": (0.5, 200.0, "m"),
}

#: Emissivity of PV module glass sits in a narrow band. Outside it is not an error
#: (a site could be measuring something else) but it is worth a look.
_PV_EMISSIVITY = (0.80, 0.95)

#: Reflected apparent temperature tracks SKY temperature, which outdoors is usually
#: at or BELOW ambient. A reflected temp far above ambient is the Trefl signature.
_REFLECTED_ABOVE_AMBIENT_MAX_K = 25.0

#: Takeoff-to-landing ambient swing that suggests conditions did not hold for the
#: flight. ⚠️ A JUDGMENT THRESHOLD, not a standard — IEC gives no figure for this.
#: Set wide deliberately: a couple of degrees over an hour is normal desert warming
#: and firing on it would train the operator to skim the findings list.
_AMBIENT_DRIFT_WARN_K = 5.0

#: IEC TS 62446-3 §6.2 wants these recorded for the flight. Absent is not the same
#: as out-of-range, and the IEC gate itself only fails closed on irradiance — the
#: other three pass when missing, so an absence here is genuinely unguarded.
_IEC_EXPECTED = (
    "irradiance_w_per_m2",
    "wind_avg_m_per_s",
    "wind_gust_m_per_s",
    "sun_elevation_deg",
)

#: How far the configured target distance may sit from the altitude actually flown
#: before it is worth reporting. Generous: the operator may be quoting slant range.
_DISTANCE_TOLERANCE_FRAC = 0.25
_DISTANCE_TOLERANCE_MIN_M = 3.0


@dataclass(frozen=True)
class AcquisitionFinding:
    """One problem found in ``[acquisition]``.

    ``severity`` is ``"error"`` for physically impossible values and ``"warning"``
    for implausible-but-conceivable ones. Callers that surface these to an operator
    should show both; callers that gate should gate on errors only.
    """
    field: str
    severity: str
    message: str
    observed: object = None
    evidence: str = ""

    def __str__(self) -> str:
        tag = "ERROR" if self.severity == "error" else "warn"
        body = f"[{tag}] {self.field}: {self.message}"
        return f"{body} ({self.evidence})" if self.evidence else body


def _flown_altitude_m(frames_dir: Path, sample: int = 5) -> float | None:
    """Median ``RelativeAltitude`` across a few frames, or ``None``.

    Best-effort and deliberately cheap — this is a sanity cross-check, not a survey
    product. Returns ``None`` on any failure so a missing SD card can never turn
    into a spurious finding.
    """
    try:
        from statistics import median

        from thermography.extract.solar.rjpeg import read_exif

        frames = sorted(Path(frames_dir).glob("*_T.JPG"))
        if not frames:
            return None
        step = max(1, len(frames) // max(1, sample))
        values: list[float] = []
        for p in frames[::step][:sample]:
            try:
                exif = read_exif(p)
            except Exception:
                continue
            raw = exif.get("drone-dji:RelativeAltitude")
            if raw in (None, ""):
                continue
            try:
                values.append(float(str(raw).lstrip("+")))
            except ValueError:
                continue
        return float(median(values)) if values else None
    except Exception:
        return None



#: A camera clock further than this from the site's true local time is reported.
#: Half an hour: comfortably past any plausible drift, and well inside the one
#: hour a wrong timezone costs — which is the error actually observed.
CAMERA_CLOCK_TOLERANCE_S: float = 1800.0


def camera_clock_error_s(frames_dir, utc_offset_hours: float, *, sample: int = 5):
    """How far the CAMERA's clock is from the site's true local time, or ``None``.

    Every R-JPEG carries ``drone-dji:UTCAtExposure`` beside EXIF's local
    ``DateTime``, so the camera's own files reveal its clock error without any
    external reference (see :mod:`tnv.frame_clock`).

    ``None`` when it cannot be measured — no frames, or no ``UTCAtExposure``.
    🔴 That is NOT zero. A camera whose metadata cannot be read is not a camera
    with a correct clock, and the caller must not render the two the same way.
    """
    from statistics import median

    from tnv.frame_clock import frame_offset_s

    frames = sorted(Path(frames_dir).glob("*_T.JPG"))[:sample]
    offsets = [o for o in (frame_offset_s(f) for f in frames) if o is not None]
    if not offsets:
        return None
    # frame_offset_s is (camera local - UTC). The site's true local clock sits
    # utc_offset_hours from UTC, so the camera's ERROR is the difference.
    return float(median(offsets)) - utc_offset_hours * 3600.0


def check_acquisition(
    site_cfg: dict,
    *,
    frames_dir: Path | str | None = None,
) -> tuple[AcquisitionFinding, ...]:
    """Inspect ``[acquisition]`` and report what looks wrong.

    Parameters
    ----------
    site_cfg : the parsed ``site.toml`` document.
    frames_dir : optional path to the flight's frames. When given, the configured
        ``distance_to_target_m`` is cross-checked against the altitude actually
        flown — the one field here with a genuine independent source.

    Returns findings ordered errors-first. An empty tuple means nothing looked wrong,
    which is **not** the same as "the values are correct" — this module cannot tell a
    plausible wrong number from a right one.

    When ``frames_dir`` is given AND ``[acquisition].utc_offset_hours`` is set,
    the CAMERA's clock is also checked against the site's true local time. The
    2026-08-11 flight ran 59 min 40 s fast — a wrong timezone plus drift — which
    nothing surfaced, and which would have compared the wrong frames to a probe
    reading had anyone reconciled the clocks by hand.
    """
    acq = (site_cfg.get("acquisition") or {}) if isinstance(site_cfg, dict) else {}
    findings: list[AcquisitionFinding] = []

    def num(key: str) -> float | None:
        raw = acq.get(key)
        if raw is None or isinstance(raw, bool):
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    # --- 1. Impossible zeros: the unfilled-form tell -----------------------
    # 🔴 An irradiance number with no instrument behind it. Not an
    # impossible value -- a value with no provenance, which the report must not
    # print with the authority of a measurement and nobody may sign a
    # conformance statement on. See `tnv.irradiance.irradiance_traceability`.
    from tnv.irradiance import (irradiance_cal_staleness,
                                irradiance_traceability)
    # Same isinstance guard `acq` gets above, and for the same reason: this
    # module is called on hand-edited and half-written configs, and a
    # checker that raises on garbage input reports nothing at all about it.
    _fl = (site_cfg.get("flight") or {}) if isinstance(site_cfg, dict) else {}
    _flight_date = _fl.get("date") if isinstance(_fl, dict) else None
    _prov, _gaps = irradiance_traceability(acq, _flight_date)
    _has_reading = bool(acq.get("irradiance_w_per_m2")
                        or acq.get("irradiance_readings"))
    if _gaps and _has_reading:
        findings.append(AcquisitionFinding(
            field="irradiance_traceability", severity="warning",
            message=("an irradiance reading is recorded but the instrument is "
                     "not: missing " + ", ".join(_gaps) + ". The value is "
                     "usable as a condition; it cannot support an IEC "
                     "TS 62446-3 conformance claim, which requires the sensor "
                     "calibrated to +/-5%."),
            observed=None))
    elif _has_reading:
        # 🔴 FULLY RECORDED IS NOT IN DATE, and `irradiance_traceability`
        # cannot tell you apart: it returns `gaps == []` for a stale AND for an
        # unparseable calibration date, encoding both in the provenance STRING
        # because its consumers print that string. So a caller branching on
        # `gaps` -- this one, and `tnv.claims` until 2026-09-04 -- reads an
        # instrument years past its 730-day interval as fully traceable.
        #
        # It matters HERE specifically because this is the check the intake
        # wizard runs. Catching an expired certificate before the flight is
        # worth more than catching it afterwards, and afterwards is the only
        # thing `tnv.claims` can do.
        _stale = irradiance_cal_staleness(acq, _flight_date)
        if _stale:
            findings.append(AcquisitionFinding(
                field="irradiance_cal_date", severity="warning",
                message=("the pyranometer's calibration is past its interval. "
                         "The reading is usable as a condition; it cannot "
                         "support an IEC TS 62446-3 conformance claim, which "
                         "requires a sensor calibrated to +/-5%. Recalibrate, "
                         "or record the current certificate."),
                observed=acq.get("irradiance_cal_date")))
        elif _stale is None:
            # None is not False. An unreadable date is not a fresh one, and the
            # caller must say so rather than omit the qualifier.
            findings.append(AcquisitionFinding(
                field="irradiance_cal_date", severity="warning",
                message=("the calibration date cannot be read, so the "
                         "instrument's age is UNKNOWN -- which is not the same "
                         "as in date. Use ISO YYYY-MM-DD."),
                observed=acq.get("irradiance_cal_date")))

    for key, why in _IMPOSSIBLE_ZERO.items():
        value = num(key)
        if value is not None and value == 0.0:
            findings.append(AcquisitionFinding(
                field=key, severity="error",
                message=f"{why} — this looks like an unfilled field, and it is "
                        f"feeding the atmospheric correction as if measured",
                observed=value,
            ))

    # --- 2. Range plausibility --------------------------------------------
    for key, (low, high, unit) in _RANGES.items():
        value = num(key)
        if value is None or (key in _IMPOSSIBLE_ZERO and value == 0.0):
            continue  # already reported above; don't double-report
        if not (low <= value <= high):
            findings.append(AcquisitionFinding(
                field=key, severity="error",
                message=f"{value}{unit} is outside the plausible range "
                        f"{low}–{high}{unit}",
                observed=value,
            ))

    # --- 2b. Dead-calm wind: possible, but usually an unfilled field -------
    # Not an error — genuine calm happens. But an exact 0.0 average paired with
    # no gust recorded is the same unfilled-form shape as the zeros above.
    wind_avg = num("wind_avg_m_per_s")
    if wind_avg == 0.0 and acq.get("wind_gust_m_per_s") is None:
        findings.append(AcquisitionFinding(
            field="wind_avg_m_per_s", severity="warning",
            message="exactly 0.0 m/s with no gust recorded — dead calm is possible, "
                    "but this is the shape of an unfilled field",
            observed=wind_avg,
        ))

    # --- 2c. Ambient drift across the flight ------------------------------
    # ⚠️ NOT a radiometric check, and it must not be read as one. `air_temp_c`
    # never reaches the DJI inversion — `_invert_dji_radiometric` takes emissivity,
    # distance, reflected temp, RH and pressure, and nothing else. Measured on real
    # frames 2026-08-03: moving ambient 33.9 -> 41.9 °C changes derived temperature
    # by 0.00 °C. Ambient's only role is as a DEFAULT for reflected apparent
    # temperature when none was supplied.
    #
    # What a large drift DOES signal is that conditions moved during the flight, so
    # the single irradiance reading is less likely to represent the whole of it —
    # which is an IEC stable-conditions concern, not a temperature-accuracy one.
    takeoff, landing = num("ambient_c_takeoff"), num("ambient_c_landing")
    if takeoff is not None and landing is not None and not (takeoff == 0.0 and landing == 0.0):
        drift = landing - takeoff
        if abs(drift) >= _AMBIENT_DRIFT_WARN_K:
            findings.append(AcquisitionFinding(
                field="ambient_c_landing", severity="warning",
                message=f"ambient moved {drift:+.1f} K between takeoff ({takeoff} °C) "
                        f"and landing ({landing} °C) — conditions changed during the "
                        f"flight, so a single irradiance reading may not represent it",
                observed=landing,
                evidence="does NOT affect derived temperature: air_temp_c is not an "
                         "input to the DJI inversion (verified on real frames)",
            ))

    # --- 3. Emissivity for PV glass ---------------------------------------
    emissivity = num("emissivity")
    if emissivity is not None and _RANGES["emissivity"][0] <= emissivity <= _RANGES["emissivity"][1]:
        if not (_PV_EMISSIVITY[0] <= emissivity <= _PV_EMISSIVITY[1]):
            findings.append(AcquisitionFinding(
                field="emissivity", severity="warning",
                message=f"{emissivity} is outside the usual PV-glass band "
                        f"{_PV_EMISSIVITY[0]}–{_PV_EMISSIVITY[1]}",
                observed=emissivity,
            ))

    # --- 4. The Trefl signature -------------------------------------------
    reflected, ambient = num("reflected_temp_c"), num("ambient_c_takeoff")
    if reflected is not None and ambient is not None:
        excess = reflected - ambient
        if excess > _REFLECTED_ABOVE_AMBIENT_MAX_K:
            findings.append(AcquisitionFinding(
                field="reflected_temp_c", severity="error",
                message=f"{reflected} °C is {excess:.1f} K above the {ambient} °C "
                        f"ambient. Reflected apparent temperature tracks SKY "
                        f"temperature, which outdoors is at or below ambient — a "
                        f"value this high drives every derived temperature down",
                observed=reflected,
                evidence="the 2026 Trefl incident: 77 °C here produced a scene "
                         "median of 6.2 °C and a p01 of -17.9 °C at midday",
            ))

    # --- 4b. The OTHER direction: exactly 0.0, the unfilled default --------
    #
    # The check above catches Trefl far ABOVE ambient. It had no lower side, and the
    # lower side is the one that actually bites: 0.0 is where `IntakeDraft` and the
    # scaffolded site.toml both start, and what `_build_calibration` substitutes when
    # the key is absent entirely (tnv/detect.py:599).
    #
    # ⚠️ Deliberately narrow — EXACTLY 0.0, not "far below ambient". Reflected
    # apparent temperature tracks sky temperature, and a clear dry sky genuinely
    # reads tens of K below air temperature, so a general below-ambient threshold
    # would need data this platform does not have. Inventing one would repeat the
    # scene check's mistake: a threshold cut from conditions too narrow to
    # generalise. What IS defensible is that a bit-exact 0.0 is far likelier to be an
    # unfilled field than a measurement.
    #
    # WARNING, not error: a genuine 0.0 is physically possible and the operator is
    # the one who knows.
    if reflected is not None and reflected == 0.0:
        findings.append(AcquisitionFinding(
            field="reflected_temp_c", severity="warning",
            message="0.0 °C is also the value this field starts at when nobody "
                    "fills it in. If you measured a cold clear sky, keep it — "
                    "otherwise set it to what you measured, or to ambient",
            observed=reflected,
            evidence="block 85 at Trefl 0.0 made 100% of its frames read "
                     "implausible; since the run-fraction gate that blocks the "
                     "whole run at detect time",
        ))

    # --- 5. IEC-expected fields that are simply absent ---------------------
    #
    # 🔑 Irradiance is RESOLVED, not read raw. This module's own docstring describes
    # the stranded-key bug (a pyranometer reading recorded as `irradiance_readings`
    # while the pipeline read `irradiance_w_per_m2`) — and until 2026-08-07 this loop
    # reproduced it: it checked the scalar directly, so it reported "absent" on a site
    # whose reading WAS recorded, in the readings list the GUI actually writes. The
    # checker warning about the very bug it documents.
    resolved_irradiance, _prov = resolve_irradiance_w_per_m2(acq)
    for key in _IEC_EXPECTED:
        present = (resolved_irradiance if key == "irradiance_w_per_m2"
                   else acq.get(key))
        if present is None:
            findings.append(AcquisitionFinding(
                field=key, severity="warning",
                message="absent — IEC TS 62446-3 §6.2 expects this recorded for "
                        "the flight",
                evidence="the pre-flight gate only fails closed on irradiance; "
                         "wind and sun elevation PASS when missing",
            ))

    # --- 6. Distance vs the altitude actually flown ------------------------
    configured = num("distance_to_target_m")
    if configured is not None and frames_dir is not None:
        flown = _flown_altitude_m(Path(frames_dir))
        if flown is not None:
            gap = abs(configured - flown)
            tolerance = max(_DISTANCE_TOLERANCE_MIN_M, flown * _DISTANCE_TOLERANCE_FRAC)
            if gap > tolerance:
                findings.append(AcquisitionFinding(
                    field="distance_to_target_m", severity="warning",
                    message=f"configured {configured} m but the frames were flown "
                            f"at {flown:.1f} m AGL — a {gap:.1f} m gap",
                    observed=configured,
                    evidence="median drone-dji:RelativeAltitude across sampled frames",
                ))

    # --- 7. The CAMERA's own clock ----------------------------------------
    # Checked against the site's declared UTC offset, using the camera's own
    # metadata as the reference (UTCAtExposure beside EXIF's local DateTime).
    # Silent until utc_offset_hours is declared: a site that has not said what
    # zone it is in cannot have its camera judged against one.
    tz = num("utc_offset_hours")
    if tz is not None and frames_dir is not None:
        err = camera_clock_error_s(Path(frames_dir), tz)
        if err is not None and abs(err) > CAMERA_CLOCK_TOLERANCE_S:
            mins = abs(err) / 60.0
            direction = "ahead of" if err > 0 else "behind"
            findings.append(AcquisitionFinding(
                field="camera_clock", severity="warning",
                message=f"the camera's clock is {mins:.0f} min {direction} this "
                        f"site's local time (UTC{tz:+g}) — set the aircraft's "
                        f"date/time and timezone, then re-sync",
                observed=round(err, 1),
                evidence="median (EXIF DateTime - drone-dji:UTCAtExposure) across "
                         "sampled frames, minus the site's declared UTC offset",
            ))

    findings.sort(key=lambda f: 0 if f.severity == "error" else 1)
    return tuple(findings)
