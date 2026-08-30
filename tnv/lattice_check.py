"""Does the imagery agree with the module the site says it flew?

Every length the platform reports traces back to one anchor. Until 2026-08-30
that anchor was a barometer, and it was **~11% wrong** on the flight the whole
block-087 corpus came from — for six weeks, invisibly, because nothing ever
compared a computed length against a known one.

Once a site names its module (``[array].module_model``), the module lattice is
a free ruler in **every frame**: the along-row pitch is a fact about the
hardware, so measuring it and dividing by what the datasheet predicts gives a
per-flight audit of the GSD. This is the measurement that was done by hand on
2026-08-30, automated.

WHAT IT DOES AND DOES NOT DO
----------------------------
It **warns and records**. It never blocks and it never writes
``gsd_calibration``. Owner decision, 2026-08-30, for two reasons:

* a disagreement means EITHER a wrong module OR a wrong altitude, and this
  cannot tell which;
* a check that writes the calibration it validates can never disagree again —
  it would absorb any error and report success forever.

THE TWO GATES, AND WHICH ONE ACTUALLY BINDS
-------------------------------------------
A flight warns when the discrepancy is **both** materially large and
**supported by its own measurement**:

* ``|factor - 1| > MATERIAL_DISCREPANCY`` — the effect size;
* ``z > MIN_Z`` — the discrepancy measured against the bootstrap spread of
  the flight's own per-row medians.

⚠️ **Be honest about which does the work.** Over 100+ rows the bootstrap SE of
a median is tiny, so ``z`` clears 3 for almost any real flight (measured
2026-08-30: z ran 2.7 to 39 across seven flights). The **effect-size floor is
what separates the sorties.** ``z``'s job is the opposite one: to refuse a
confident claim on a measurement the rows do not support.

⚠️ **Its envelope is narrower than it looks, and I measured that wrong first.**
The bootstrap SE of a median falls as 1/sqrt(n), so at 355 rows even a scatter
of 0.9 still yields z = 4.1 and warns — I wrote a test asserting it would be
suppressed, and the test failed. Where ``z`` actually binds is a MODEST
discrepancy the rows disagree about on a smallish sample, i.e. a median that
lands above the floor by luck. On a large, tight sample :data:`MIN_ROWS` is
doing more of the thin-data work than ``z`` is.

MEASURED BEHAVIOUR (2026-08-30, seven flights, true pitch 1.012 m)
------------------------------------------------------------------
    flight  sortie      n   factor      z     verdict
    087a    08-11     208   1.1227   23.1     WARN
    087b    08-11      96   1.1141   11.4     WARN
    087c    08-11     132   1.1187   39.2     WARN
    005     08-13     180   1.0249   27.6     quiet
    008     08-13      94   1.0078    2.7     quiet
    007     08-13      45   1.0736   34.9     WARN
    ladder  08-13     304   1.0374   13.9     quiet

The sortie whose GSD was ~11% out is caught on all three of its flights; the
sortie that was ~2-3% out stays quiet. **007 warns at 7.4%** — it is a genuine
outlier among its own sortie-mates (1.008-1.037) and a warning there is
correct, not noise.

⚠️ These constants were CHOSEN first (3 sigma is conventional; 5% clears both
the estimator's own offset and the observed good-sortie spread with margin) and
the table above is what they then DID. It is validation, not the fitting
procedure. Seven flights on one site cannot price how they travel — see
``project-multi-site-generalisation``.

⚠️ THE ESTIMATOR CARRIES A KNOWN OFFSET
---------------------------------------
``estimate_row_period_px`` reads **~1.4% below** two independent methods on the
same frames (37.13 px against 37.63 from a Fourier band estimate and 37.79 from
prominence peak-finding). Three mechanisms were proposed and all three were
REFUTED by measurement on 2026-08-30 — integer-lag quantisation, biased
autocorrelation, and an undetrended low-frequency gradient each moved the
answer by under 0.1 px.

The offset is roughly CONSTANT (-1.67% on one sortie, -1.12% on another), and
the signal this check looks for is a 9-point separation, so a half-point wobble
is immaterial and the floor absorbs it. It is recorded here because a future
reader comparing this check's ``factor`` against a hand measurement will
otherwise be puzzled by a systematic 1.4%.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)

#: Effect size a discrepancy must exceed to be worth an operator's attention.
#: Chosen to clear the estimator's ~1.4% offset plus the spread seen within a
#: sortie whose GSD was fine (-0.2% to +3.7%), with margin. The sortie that was
#: ~11% out clears it on every flight.
MATERIAL_DISCREPANCY = 0.05

#: How many bootstrap standard errors the discrepancy must stand clear of. 3 is
#: conventional. Its job is to refuse a claim on a thin or self-disagreeing
#: measurement, NOT to discriminate normal flights — see the module docstring.
MIN_Z = 3.0

#: Fewer usable rows than this and no verdict is offered at all. A handful of
#: rows can produce any median, and "no measurement" must never be rendered as
#: agreement — the failure path must not produce the value that means fine.
MIN_ROWS = 30

_BOOTSTRAP_DRAWS = 2000


@dataclass(frozen=True)
class LatticeCheck:
    """One flight's imagery-vs-datasheet comparison."""

    #: measured pitch / expected pitch. 1.0 = the imagery agrees.
    factor: float

    #: Bootstrap standard error of :attr:`factor`.
    standard_error: float

    #: ``|factor - 1| / standard_error``.
    z: float

    #: Rows the verdict rests on.
    n_rows: int

    #: True when BOTH gates are met.
    disagrees: bool

    #: Human-readable, carrying every number the operator needs to act.
    message: str = ""

    #: What a `gsd_calibration` would have to be for the imagery to agree.
    #: ⚠️ REPORTED, NEVER APPLIED. A disagreement may be a wrong module rather
    #: than a wrong altitude, and this cannot tell which.
    suggested_gsd_calibration: float = 0.0

    def as_dict(self) -> dict:
        return {
            "factor": round(self.factor, 5),
            "standard_error": round(self.standard_error, 5),
            "z": round(self.z, 2),
            "n_rows": self.n_rows,
            "disagrees": self.disagrees,
            "suggested_gsd_calibration": round(self.suggested_gsd_calibration, 4),
            "message": self.message,
        }


def assess_lattice(measured_px: "list[float] | np.ndarray",
                   expected_px: "list[float] | np.ndarray",
                   *,
                   material_discrepancy: float = MATERIAL_DISCREPANCY,
                   min_z: float = MIN_Z,
                   min_rows: int = MIN_ROWS,
                   seed: int = 20260830) -> "LatticeCheck | None":
    """Compare measured module pitches against what the datasheet predicts.

    Both arrays are per-ROW and must be the same length: ``expected_px`` varies
    frame to frame with altitude, so a single scalar would silently average
    across a climb.

    Returns ``None`` when there is nothing to assess — fewer than *min_rows*
    usable pairs. 🔑 ``None`` is not "agrees". A run with too little to measure
    has no verdict, and rendering that as agreement is the platform's signature
    defect (the failure path producing the value that means *fine*).

    ``seed`` is fixed so the same frames give the same verdict — an audit line
    that changes between identical runs is not evidence of anything.
    """
    m = np.asarray(measured_px, dtype=float).ravel()
    e = np.asarray(expected_px, dtype=float).ravel()
    if m.size != e.size:
        raise ValueError(
            f"measured_px and expected_px must be per-row and the same length; "
            f"got {m.size} and {e.size}. A scalar expectation would average "
            f"across altitude changes within the flight.")

    ok = np.isfinite(m) & np.isfinite(e) & (m > 0) & (e > 0)
    ratios = m[ok] / e[ok]
    n = int(ratios.size)
    if n < int(min_rows):
        logger.info(
            "lattice self-check: only %d usable row(s), below the %d needed for "
            "a verdict; no claim is made about the GSD", n, min_rows)
        return None

    factor = float(np.median(ratios))
    rng = np.random.default_rng(seed)
    boot = np.median(rng.choice(ratios, size=(_BOOTSTRAP_DRAWS, n)), axis=1)
    se = float(np.std(boot))
    dev = abs(factor - 1.0)
    z = float(dev / se) if se > 0 else float("inf")
    disagrees = bool(dev > float(material_discrepancy) and z > float(min_z))

    suggested = float(1.0 / factor) if factor > 0 else 0.0
    if disagrees:
        msg = (
            f"LATTICE SELF-CHECK: the imagery disagrees with the declared "
            f"module by {dev * 100:.1f}% (measured pitch / datasheet pitch = "
            f"{factor:.4f}, se {se:.4f}, z {z:.1f}, over {n} rows). Either the "
            f"module model is wrong or this flight's altitude reference is. "
            f"A gsd_calibration of {suggested:.3f} would reconcile them, but "
            f"this check does not apply one - confirm WHICH is wrong first. "
            f"Note the estimator reads ~1.4% low by construction.")
    else:
        msg = (f"lattice self-check: imagery and datasheet agree to "
               f"{dev * 100:.1f}% ({n} rows, z {z:.1f}).")
    return LatticeCheck(factor=factor, standard_error=se, z=z, n_rows=n,
                        disagrees=disagrees, message=msg,
                        suggested_gsd_calibration=suggested)


__all__ = [
    "MATERIAL_DISCREPANCY",
    "MIN_ROWS",
    "MIN_Z",
    "LatticeCheck",
    "assess_lattice",
]
