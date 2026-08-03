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

#: Fields where an exact 0.0 is physically impossible rather than merely unusual —
#: a vacuum and a bone-dry atmosphere. These are unfilled-form tells, not readings.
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

    # --- 5. IEC-expected fields that are simply absent ---------------------
    for key in _IEC_EXPECTED:
        if acq.get(key) is None:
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

    findings.sort(key=lambda f: 0 if f.severity == "error" else 1)
    return tuple(findings)
