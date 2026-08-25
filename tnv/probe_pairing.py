"""Does the camera's ABSOLUTE output agree with a contact probe?

The desk half of the extractor ``-prod`` criterion.
``thermography/extract/solar/rjpeg.py`` is the authority on what promotion
requires; this module evaluates a flight against its clause 2 and refuses to
answer when the inputs cannot support an answer.

🔴 **Why a single frame proves nothing.** The sensor's absolute scale walks a
rigid sawtooth — measured at 8.75-12.73 K, with two frames of the same static
module 8 s apart reading 48.84 and 52.99 °C. The band the criterion allows is
``ABSOLUTE_TEMPERATURE_UNCERTAINTY_K`` = 6.5 K, which is SMALLER than the step,
so "is this frame within 6.5 K of the probe" is unsatisfiable by construction
and block 087's best frame agreeing to +0.23 K was luck. Clause 2 therefore asks
for the MEAN OVER WHOLE SAWTOOTH CYCLES, which is what this module computes.

⛔ **Four ways this refuses rather than guesses**, each because the failure it
prevents has already cost a site visit:

1. **Not camera-comparable.** An IR gun shares the extractor's own emissivity
   assumptions, and the backsheet is not the face the camera images — the
   2026-08-12 pairing was impeccable (Fluke 1587FC, 679 readings, 0.89 K
   spread) and 13.3 K below the front glass imaged in the same seconds. Gated
   on ``GroundTruthReading.is_camera_comparable``, which fails closed.
2. **No clock offset.** A reference reading's time is recorded in LOCAL clock
   time; the R-JPEG carries a bare local ``DateTimeOriginal`` with no
   ``OffsetTime`` tag and NO GPS timestamp (verified on real block-087 frames),
   so nothing in the imagery recovers it. The offset is a required argument
   with no default — guessing it silently compares the wrong frame.
3. **Too few NUC events.** Fewer than two events means no whole cycle exists to
   average over, so there is no defensible mean.
4. **Coupling not established.** Clause 2b: a probe that does not TRACK the
   camera through a real change is still equilibrating with a mixture of air
   and glass. Absent a probe trace the correlation is not run — and NOT RUN
   must never read as passed, so the verdict is INCONCLUSIVE, not PASS.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

#: Used only if the extractor stack is unavailable; the real value comes from
#: ``thermography.extract.solar.quality`` at call time so the two cannot drift.
_UNCERTAINTY_FALLBACK_K = 6.5

#: A frame-to-frame jump at least this large is treated as a NUC event. Half the
#: smallest measured step (8.75 K), so it cannot miss a real one, and far above
#: the ~0.9 K spread a settled scene shows between adjacent frames.
NUC_STEP_MIN_K: float = 4.0

#: Clause 2 wants at least two events: N events bound N-1 whole cycles, and
#: averaging needs at least one.
MIN_NUC_EVENTS: int = 2

#: Clause 2b. Below this the probe is not demonstrated to be coupled to the
#: surface the camera sees. The failed 2026-08-12 attempt correlated -0.284.
MIN_COUPLING_CORRELATION: float = 0.5

#: Whole cycles needed before a correlation is reported at all.
#:
#: 🔴 Correlating FEWER than this produces a number that looks like evidence and
#: is not. The 2026-08-25 pairing yielded 5 cycles: r = +0.430 over n=5, which
#: neither passes nor means anything. Returning ``None`` and saying "too few
#: cycles" is the honest output — a failure to TEST must not render as a failed
#: test.
#:
#: ⏭️ Capture implication: ~62 s per NUC cycle means 8 cycles needs roughly a
#: NINE-MINUTE hover, not the 3 min the criterion currently budgets.
MIN_COUPLING_CYCLES: int = 8

PASS = "PASS"
FAIL = "FAIL"
INCONCLUSIVE = "INCONCLUSIVE"
REFUSED = "REFUSED"


@dataclass(frozen=True)
class FrameSample:
    """One frame's reading of the marked module.

    ``t_s`` is seconds on the CAMERA's clock — any origin, since only intervals
    and the offset matter. ``temp_c`` is the module's temperature in that frame.
    """

    t_s: float
    temp_c: float


@dataclass(frozen=True)
class ProbeSample:
    """One probe reading. ``t_s`` is seconds on the PROBE's clock."""

    t_s: float
    temp_c: float


@dataclass(frozen=True)
class PairingVerdict:
    verdict: str
    reasons: list = field(default_factory=list)
    n_frames: int = 0
    hover_span_s: float = 0.0
    nuc_events: int = 0
    whole_cycles: int = 0
    camera_cycle_mean_c: Optional[float] = None
    probe_mean_c: Optional[float] = None
    delta_k: Optional[float] = None
    band_k: Optional[float] = None
    coupling_correlation: Optional[float] = None
    correlation_ran: bool = False
    #: Whole NUC cycles that had probe coverage — the correlation's sample size.
    #: Reported because r over 5 cycles is not r over 50, and the reader cannot
    #: tell the difference from the coefficient alone.
    coupling_cycles: int = 0

    @property
    def passed(self) -> bool:
        """True ONLY for an explicit PASS.

        A property rather than a stored flag, so no caller can construct a
        verdict that reads as passing while carrying refusal reasons.
        """
        return self.verdict == PASS


def find_nuc_events(frames: Sequence[FrameSample]) -> list:
    """Indices ``i`` where frame ``i`` steps from ``i-1`` by a NUC-sized jump."""
    return [
        i for i in range(1, len(frames))
        if abs(frames[i].temp_c - frames[i - 1].temp_c) >= NUC_STEP_MIN_K
    ]


def whole_cycle_mean(frames: Sequence[FrameSample]):
    """Mean over WHOLE sawtooth cycles only. Returns ``(mean, events, cycles)``.

    🔑 The partial cycles at each end are DISCARDED, which is the whole point. A
    hover that starts mid-ramp and ends mid-ramp contributes two fragments
    biased toward wherever the sawtooth happened to be, and averaging them in
    reintroduces exactly the single-frame luck clause 2 was rewritten to remove.
    Only frames from the first event up to (not including) the last are averaged.
    """
    events = find_nuc_events(frames)
    if len(events) < MIN_NUC_EVENTS:
        return None, len(events), 0
    window = frames[events[0]:events[-1]]
    if not window:
        return None, len(events), 0
    return (
        sum(f.temp_c for f in window) / len(window),
        len(events),
        len(events) - 1,
    )


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = len(xs)
    if n < 3 or n != len(ys):
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        # A perfectly flat trace. NOT a correlation of 1 — a flat probe is the
        # signature of one that has stopped responding, which is precisely what
        # clause 2b exists to catch.
        return None
    return sxy / (sxx * syy) ** 0.5


def cycle_means(
    frames: Sequence[FrameSample],
    probe: Sequence[ProbeSample],
    *,
    probe_clock_offset_s: float,
) -> list:
    """``(camera_mean, probe_mean)`` per whole NUC cycle, in time order.

    Both traces are averaged over the SAME window, so the comparison is like for
    like. A cycle with no probe sample inside it is DROPPED rather than
    interpolated — inventing a probe value to fill a gap is the fabrication this
    whole module exists to avoid.
    """
    shifted = [ProbeSample(p.t_s + probe_clock_offset_s, p.temp_c) for p in probe]
    events = find_nuc_events(frames)
    out = []
    for lo_i, hi_i in zip(events, events[1:]):
        seg = frames[lo_i:hi_i]
        if not seg:
            continue
        lo, hi = seg[0].t_s, seg[-1].t_s
        inside = [p.temp_c for p in shifted if lo <= p.t_s <= hi]
        if not inside:
            continue
        out.append((
            sum(x.temp_c for x in seg) / len(seg),
            sum(inside) / len(inside),
        ))
    return out


def coupling_correlation(
    frames: Sequence[FrameSample],
    probe: Sequence[ProbeSample],
    *,
    probe_clock_offset_s: float,
) -> Optional[float]:
    """Correlation between camera and probe, over WHOLE-CYCLE MEANS.

    🔴 **Not the raw traces.** REWRITTEN 2026-08-25, against the first real
    pairing this function was ever run on. The camera's raw trace that day
    spanned **14.47 K** while the probe's spanned **1.61 K** — because almost all
    of the camera's variance is its own NUC sawtooth, not surface change.
    Correlating raw traces therefore measures the INSTRUMENT ARTIFACT against the
    probe, and reports near-zero however well the probe is coupled: it gave
    **+0.073** where the cycle means gave **+0.430**.

    Clause 2b asks whether the probe tracks the camera through a real change in
    surface temperature. Averaging over whole cycles is what removes the sawtooth
    and leaves the change.

    Returns ``None`` — never a number — when there are fewer than
    :data:`MIN_COUPLING_CYCLES` cycles, or when either averaged trace is flat.

    ⚠️ Residual limitation, not solved here: even cycle means carry instrument
    variation (2026-08-25's ranged 60.48-64.27 °C across a hover whose true
    surface change was ~1.6 K), so a modest correlation is weak evidence either
    way. The GAP's consistency is often more telling — that day it was 11.16 K
    with sd 1.28 K over five cycles, a stable systematic offset, not noise.
    """
    if len(frames) < 3 or len(probe) < 3:
        return None
    pairs = cycle_means(frames, probe, probe_clock_offset_s=probe_clock_offset_s)
    if len(pairs) < MIN_COUPLING_CYCLES:
        return None
    return _pearson([c for c, _ in pairs], [p for _, p in pairs])


def evaluate_pairing(
    reading,
    frames: Sequence[FrameSample],
    *,
    probe_clock_offset_s: Optional[float],
    probe_trace: Optional[Sequence[ProbeSample]] = None,
    band_k: Optional[float] = None,
) -> PairingVerdict:
    """Evaluate one probe/camera pairing against clause 2.

    ``reading`` is a :class:`tnv.ground_truth.GroundTruthReading`.
    ``probe_clock_offset_s`` converts probe-clock seconds to camera-clock
    seconds and has NO DEFAULT — see this module's docstring.
    """
    if band_k is None:
        try:
            from thermography.extract.solar.quality import (
                ABSOLUTE_TEMPERATURE_UNCERTAINTY_K as _band,
            )
            band_k = _band
        except Exception:  # pragma: no cover — keeps this importable standalone
            band_k = _UNCERTAINTY_FALLBACK_K

    reasons = []
    span = (frames[-1].t_s - frames[0].t_s) if len(frames) >= 2 else 0.0

    if reading is None:
        return PairingVerdict(REFUSED, ["no ground-truth reading was recorded"])

    if not getattr(reading, "is_camera_comparable", False):
        method = getattr(reading, "method", "") or "unrecorded"
        surface = getattr(reading, "surface", "") or "unrecorded"
        return PairingVerdict(
            REFUSED,
            [
                f"reading is not camera-comparable (method={method}, "
                f"surface={surface}); the camera images the FRONT GLASS, and an "
                "IR gun shares this extractor's emissivity assumptions"
            ],
            n_frames=len(frames),
            hover_span_s=span,
        )

    if probe_clock_offset_s is None:
        return PairingVerdict(
            REFUSED,
            [
                "no probe/camera clock offset supplied; the R-JPEG carries a "
                "bare local timestamp with no UTC offset and no GPS time, so "
                "the offset cannot be recovered after the fact and must not be "
                "guessed"
            ],
            n_frames=len(frames),
            hover_span_s=span,
        )

    mean_c, events, cycles = whole_cycle_mean(frames)

    cycles_paired = (
        cycle_means(frames, probe_trace, probe_clock_offset_s=probe_clock_offset_s)
        if probe_trace
        else []
    )
    corr = (
        coupling_correlation(
            frames, probe_trace, probe_clock_offset_s=probe_clock_offset_s
        )
        if probe_trace
        else None
    )
    corr_ran = bool(probe_trace) and corr is not None

    if mean_c is None:
        reasons.append(
            f"only {events} NUC event(s) in the hover; clause 2 needs "
            f"{MIN_NUC_EVENTS} to bound a whole cycle (budget ~3 min of "
            "continuous nadir hover)"
        )

    if not probe_trace:
        reasons.append(
            "no probe trace supplied, so clause 2b coupling was NOT TESTED — "
            "this is why the verdict is not PASS"
        )
    elif len(cycles_paired) < MIN_COUPLING_CYCLES:
        # 🔴 NOT the same as a failed correlation. Reporting "correlation too
        # low" here would render a failed TEST where none was run — the
        # absent-vs-zero distinction, landing in the field that decides whether a
        # probe is trusted.
        reasons.append(
            f"only {len(cycles_paired)} whole cycle(s) had probe coverage; "
            f"clause 2b needs {MIN_COUPLING_CYCLES} before a correlation means "
            "anything, so COUPLING WAS NOT TESTED (~62 s per cycle, so budget a "
            "9-minute hover)"
        )
    elif corr is None:
        reasons.append(
            "probe/camera correlation undefined (a flat trace is a probe that "
            "has stopped responding, not a coupled one)"
        )
    elif corr < MIN_COUPLING_CORRELATION:
        reasons.append(
            f"probe/camera correlation {corr:.3f} is below "
            f"{MIN_COUPLING_CORRELATION}; the probe is not demonstrated to be "
            "coupled to the surface the camera sees"
        )

    probe_mean = (
        sum(p.temp_c for p in probe_trace) / len(probe_trace)
        if probe_trace
        else float(getattr(reading, "temp_c"))
    )
    delta = abs(mean_c - probe_mean) if mean_c is not None else None

    if mean_c is None:
        verdict = INCONCLUSIVE
    elif delta is not None and delta > band_k:
        verdict = FAIL
        reasons.append(
            f"cycle mean {mean_c:.2f} °C vs probe {probe_mean:.2f} °C = "
            f"{delta:.2f} K, outside the {band_k:g} K band"
        )
    elif reasons:
        # Inside the band, but something above was not established. Agreement
        # resting on an untested probe is not a pass.
        verdict = INCONCLUSIVE
    else:
        verdict = PASS

    return PairingVerdict(
        verdict=verdict,
        reasons=reasons,
        n_frames=len(frames),
        hover_span_s=span,
        nuc_events=events,
        whole_cycles=cycles,
        camera_cycle_mean_c=mean_c,
        probe_mean_c=probe_mean,
        delta_k=delta,
        band_k=float(band_k),
        coupling_correlation=corr,
        correlation_ran=corr_ran,
        coupling_cycles=len(cycles_paired),
    )


__all__ = [
    "FrameSample",
    "ProbeSample",
    "PairingVerdict",
    "evaluate_pairing",
    "find_nuc_events",
    "whole_cycle_mean",
    "coupling_correlation",
    "cycle_means",
    "MIN_COUPLING_CYCLES",
    "NUC_STEP_MIN_K",
    "MIN_NUC_EVENTS",
    "MIN_COUPLING_CORRELATION",
    "PASS",
    "FAIL",
    "INCONCLUSIVE",
    "REFUSED",
]
