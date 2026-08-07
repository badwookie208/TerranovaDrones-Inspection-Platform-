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
