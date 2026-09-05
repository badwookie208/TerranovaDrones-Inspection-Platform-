"""Resolve the irradiance the pipeline reads from the readings the operator recorded.

The intake GUI and the field-tablet server collect a pyranometer log —
``[acquisition].irradiance_readings``, a list of ``{time, w_per_m2}`` — and write it
to ``site.toml``. Nothing outside the intake surfaces ever read it. ``tnv.detect`` and
``tnv.report`` read ``irradiance_w_per_m2``, a scalar the GUI never writes.

So a measurement taken in the field, on the tablet built for taking it, reached the
config file and stopped there. On block 072 a real 1012 W/m² sat in ``site.toml``
while ``detect`` saw ``None`` — and because the IEC §6.2 check fails CLOSED on a
missing irradiance, the visible symptom was the gate refusing a flight whose
irradiance had in fact been measured. **A present-but-unread key looks exactly like a
filled-in form.**

⚠️ This is a READ-path resolver, deliberately. Rewriting ``site.toml`` to add the
scalar would mean the fix only helped sites intaken after it shipped, and would edit
a file the operator owns. Resolving on read fixes every site already on disk.

Which reading becomes the scalar
--------------------------------
The **minimum**. IEC TS 62446-3 §6.2 states irradiance as a FLOOR (≥600 W/m² hard,
≥700 preferred), so the question the standard asks is "did conditions hold for the
whole flight?" — and the answer is governed by the worst moment, not the average one.
A mean would let a flight that dipped to 400 W/m² pass on the strength of its good
minutes. This follows the precedent already set for sun elevation, which records the
flight minimum for exactly the same reason (``tnv.solar_position``).
"""
from __future__ import annotations

from typing import Any, Optional

#: Where the scalar the rest of the pipeline consumes lives.
SCALAR_KEY = "irradiance_w_per_m2"
#: Where the operator's pyranometer log lives.
READINGS_KEY = "irradiance_readings"


def _one_reading_w_per_m2(reading: Any) -> Optional[float]:
    """Pull W/m² out of a single entry, whichever shape it is on disk.

    Two shapes exist in real files and both must work:

    * ``{"time": "13:05", "w_per_m2": 1012}`` — what the intake GUI and the field
      tablet write (``intake_draft._acquisition_block``).
    * ``1012.0`` — a bare number, hand-written into a site.toml by an operator or a
      correction pass. Block 072 carries this shape.

    Anything else returns ``None`` rather than guessing: a malformed entry must not
    silently become an irradiance the report will print as measured.
    """
    if isinstance(reading, bool):        # bool is an int subclass; never a reading
        return None
    if isinstance(reading, (int, float)):
        return float(reading)
    if isinstance(reading, dict):
        value = reading.get("w_per_m2")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)
    return None


def resolve_irradiance_w_per_m2(acq: dict) -> tuple[Optional[float], Optional[str]]:
    """``(irradiance, provenance)`` for one ``[acquisition]`` table.

    Precedence, and why:

    1. **An explicit scalar wins.** It is never overwritten by a derived value. Block
       072 sets both deliberately — its 1012 was measured once and carried across the
       day's three flights, which is a judgement the readings list cannot express.
       Provenance ``"recorded"``.
    2. Otherwise the **minimum** of ``irradiance_readings``. Provenance
       ``"derived_from_readings_min"``.
    3. Otherwise ``(None, None)``.

    ⚠️ Absent stays absent. A missing irradiance fails the IEC check CLOSED, and that
    is correct — inventing a default here would convert a compliance stop into a
    silently non-compliant report.
    """
    if not isinstance(acq, dict):
        return None, None

    scalar = acq.get(SCALAR_KEY)
    if isinstance(scalar, (int, float)) and not isinstance(scalar, bool):
        return float(scalar), "recorded"

    readings = acq.get(READINGS_KEY)
    if not isinstance(readings, (list, tuple)):
        return None, None

    values = [v for v in (_one_reading_w_per_m2(r) for r in readings) if v is not None]
    if not values:
        return None, None

    return min(values), "derived_from_readings_min"


#: Recalibration interval for a field pyranometer, in days. Apogee recommend
#: every 2 years for the MP-100 class; IEC TS 62446-3 requires the irradiance
#: sensor calibrated to +/-5% and is silent on interval, so the manufacturer's
#: figure is the binding one.
IRRADIANCE_CAL_INTERVAL_DAYS: int = 730

#: The three fields that make an irradiance reading TRACEABLE rather than merely
#: present.
_TRACE_FIELDS = ("irradiance_instrument", "irradiance_cal_cert_id",
                 "irradiance_cal_date")


def irradiance_traceability(acq: dict,
                            flight_date: "str | None" = None) -> tuple:
    """``(provenance_str_or_None, gaps)`` for the irradiance measurement.

    🔴 A NUMBER IS NOT A MEASUREMENT WITHOUT AN INSTRUMENT. The platform
    has recorded the irradiance VALUE since the beginning and never the device
    that produced it -- no model, no calibration certificate, no calibration
    date, anywhere in `site.toml`, the intake or the report. The camera has all
    three (`sensor_calibration_id`, `calibration_date_utc`); the pyranometer has
    none.

    That is survivable while the report merely states a condition. It stops
    being survivable the moment anyone signs a conformance statement on it,
    because a signed claim of "measured to IEC TS 62446-3 +/-5%" resting on an
    instrument with no recorded traceability is the #590 / #591 / #608 / #612
    pattern -- a value carrying the authority of MEASURED with nothing behind it
    -- with a signature attached and money changing hands.

    ⚠️ Returns ``None`` for the provenance when ANY field is missing, not
    a partial string. "Apogee MP-100, calibration unknown" reads as more
    traceable than "instrument not recorded" while being worth exactly the same,
    and the whole point of this function is to stop that.
    """
    gaps = [f for f in _TRACE_FIELDS if not (acq.get(f) or "").strip()
            if isinstance(acq.get(f), (str, type(None)))]
    gaps += [f for f in _TRACE_FIELDS
             if f not in gaps and not str(acq.get(f) or "").strip()]
    gaps = sorted(set(gaps))
    if gaps:
        return None, gaps

    inst = str(acq["irradiance_instrument"]).strip()
    cert = str(acq["irradiance_cal_cert_id"]).strip()
    cal = str(acq["irradiance_cal_date"]).strip()
    prov = f"{inst}, cert {cert}, calibrated {cal}"

    stale = _cal_is_stale(cal, flight_date)
    if stale is None:
        return prov + " (calibration age UNKNOWN - date unparseable)", []
    if stale:
        # ASCII deliberately: this string flows into XLSX, CSV and PDF exports
        # as well as HTML, and an emoji that renders in one and mojibakes in
        # another is worse than caps. The emphasis is in the words.
        return prov + (f" (CALIBRATION OVER "
                       f"{IRRADIANCE_CAL_INTERVAL_DAYS // 365} YEARS OLD)"), []
    return prov, []


def irradiance_cal_staleness(acq: dict, flight_date: "str | None" = None):
    """``True`` stale / ``False`` in date / ``None`` unknown -- as a VALUE.

    🔴 :func:`irradiance_traceability` encodes staleness in its provenance
    STRING and returns ``gaps == []`` either way, because its consumers print
    the string. A caller that branches on ``gaps`` therefore reads an
    eight-year-expired calibration as fully traceable -- the failure path
    producing the value that means fine. This is the same fact as a value, so
    a check can refuse on it.

    ``None`` is not ``False``: an unparseable calibration date is not a fresh
    one, and a caller must say so rather than omit the qualifier.
    """
    cal = str(acq.get("irradiance_cal_date") or "").strip()
    if not cal:
        return None
    return _cal_is_stale(cal, flight_date)


def _cal_is_stale(cal_date: str, flight_date: "str | None"):
    """True/False, or None when either date cannot be read.

    ⚠️ None is NOT False. An unparseable calibration date is not a fresh
    one, and the caller must say so rather than omit the qualifier.
    """
    from datetime import date

    def _d(v):
        try:
            return date.fromisoformat(str(v)[:10])
        except Exception:
            return None

    c = _d(cal_date)
    f = _d(flight_date) if flight_date else date.today()
    if c is None or f is None:
        return None
    return (f - c).days > IRRADIANCE_CAL_INTERVAL_DAYS
