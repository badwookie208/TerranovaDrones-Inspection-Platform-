"""Progress + time-remaining for the long stages, with an estimate that tracks reality.

A block-072 detect runs 1,300-2,000 frames and takes ~an hour. Until now it announced
"Detect: starting" and then said nothing until it finished, so an operator watching a
field laptop had no way to tell a slow run from a hung one.

Why a ROLLING window and not total-elapsed / frames-done
-------------------------------------------------------
Frame cost varies by a large factor across a single flight, because it is driven by
how many modules the segmenter finds: a transit frame over bare desert exits early,
while a frame holding ~60 modules runs the crop-to-module head on every one. Block 072
starts and ends over array but the January corpus contains 17 bare-desert frames, and
a whole-run average lags badly whenever the terrain changes — it would show a
confidently falling ETA through the cheap section and then quietly stop moving.

A rolling window over the recent frames answers the question actually being asked:
"at the rate it is going NOW, how long is left?"

⚠️ The estimate is rounded to the minute and never presented to the second. It is an
extrapolation from a varying rate; second-level precision would imply a certainty this
cannot have.
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Optional

#: How many recent frame timings feed the rate. ~50 frames is 30-60 s of real work at
#: observed rates — long enough to smooth per-frame jitter, short enough to follow the
#: aircraft moving from desert onto array.
DEFAULT_WINDOW = 50


class RollingETA:
    """Frames-per-second from the last ``window`` frames, and the time remaining.

    Pure and clock-injected: ``tick`` takes the timestamp, so tests are deterministic
    and there is no sleeping in the suite.
    """

    def __init__(self, total: int, *, window: int = DEFAULT_WINDOW) -> None:
        self.total = max(0, int(total))
        self.done = 0
        self._window: Deque[float] = deque(maxlen=max(2, int(window)))
        self._last_t: Optional[float] = None

    def tick(self, now: float) -> None:
        """Record one completed frame at time ``now`` (monotonic seconds)."""
        if self._last_t is not None:
            delta = now - self._last_t
            # A non-positive delta means a clock that went backwards or two frames in
            # the same tick; either way it cannot inform a rate, so it is dropped
            # rather than allowed to divide by ~zero and produce a wild ETA.
            if delta > 0:
                self._window.append(delta)
        self._last_t = now
        self.done += 1

    @property
    def rate_per_s(self) -> Optional[float]:
        if not self._window:
            return None
        mean_delta = sum(self._window) / len(self._window)
        return (1.0 / mean_delta) if mean_delta > 0 else None

    @property
    def remaining(self) -> int:
        return max(0, self.total - self.done)

    @property
    def eta_s(self) -> Optional[float]:
        """Seconds remaining, or ``None`` when there is no basis to say.

        ``None`` — not zero, and not a guess — until at least two frames have been
        timed. A "0 min left" on the first frame is worse than no estimate.
        """
        rate = self.rate_per_s
        if rate is None or self.total <= 0:
            return None
        return self.remaining / rate


def format_eta(eta_s: Optional[float]) -> str:
    """Seconds -> a human phrase, rounded to the minute above a minute."""
    if eta_s is None:
        # ASCII, not an ellipsis character: this prints to a Windows console whose
        # code page is often legacy cp1252, where "…" comes out as a stray "?".
        return "estimating..."
    if eta_s < 60:
        return "<1 min left"
    minutes = int(round(eta_s / 60.0))
    if minutes < 60:
        return f"~{minutes} min left"
    hours, mins = divmod(minutes, 60)
    return f"~{hours}h {mins:02d}m left" if mins else f"~{hours}h left"


def render_bar(done: int, total: int, eta_s: Optional[float], *, width: int = 24) -> str:
    """One line: ``[#####-----]  312/1455   21%   ~52 min left``.

    Deliberately plain ASCII with no colour or cursor tricks beyond the caller's
    carriage return: this shows up over SSH, in a field-laptop terminal and in CI
    logs, and a control-sequence soup is unreadable in the last two.
    """
    total = max(0, int(total))
    done = max(0, min(int(done), total)) if total else max(0, int(done))
    frac = (done / total) if total else 0.0
    filled = int(frac * width)   # truncated for the same reason as the percentage:
                                 # a full bar means finished, not nearly finished
    bar = "#" * filled + "-" * (width - filled)
    if not total:
        pct = "  ?%"
    else:
        # Truncate, do not round: at 1454/1455 a rounded percentage reads "100%" while
        # a frame is still running, and 100% that is not done is a lie an operator will
        # act on. 100% appears only on the last frame.
        pct = f"{int(frac * 100):3d}%"
    counts = f"{done}/{total}" if total else f"{done}"
    return f"[{bar}] {counts:>12}  {pct}  {format_eta(eta_s)}"
