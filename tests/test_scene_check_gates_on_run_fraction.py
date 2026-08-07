"""`scene_temps_implausible` blocks on the RUN FRACTION, not on any single frame.

The per-frame form of this gate could not tell a real fault from tight framing, and it
was refusing correct flights — 19.3% of one block-072 segment, on the flagship flight
whose settings were operator-validated and whose median matched NOCT exactly.

🔑 The separation is physical, not fitted. Reflected apparent temperature is a PER-RUN
CONSTANT: get it wrong and every frame inverts the same wrong way. Framing varies
frame to frame. Measured 2026-08-07:

    block 85 @ Trefl 0.0  (the real fault the gate was cut from)  -> 100.0%
    block 85 @ Trefl 25.0 (factory default)                       ->   7.5%
    block 85 @ Trefl 37.5 / 45.0 (plausible West Texas)           ->   0.0%
    block 072, correct settings, three segments                   -> 2.5 / 4.4 / 19.3%

⚠️ The real numbers are pinned below as fixtures. If someone retunes the threshold,
these tests say what it must still separate — the point is not the constant 0.50, it is
that 19.3% must pass and 100% must block.
"""
from __future__ import annotations

import pytest

from tnv.detect import FRACTION_GATED_FLAGS, _build_unpublishable_reasons

FLAG = "scene_temps_implausible"


def _reasons(*, n_flagged: int, total: int, extra_flags: set[str] | None = None):
    flags = {FLAG} | (extra_flags or set())
    return _build_unpublishable_reasons(
        rich_records=[],
        seen_extractor_versions={"thermography.extract.solar.rjpeg-1.0.0-prod"},
        union_quality_flags=flags,
        total_extractions=total,
        location_id="2w-permian-block-072",
        quality_flag_frame_counts={FLAG: n_flagged},
    )


def _scene_reason(reasons) -> str | None:
    return next((r for r in reasons if FLAG in r), None)


# --------------------------------------------------------------------------- #
# The measured cases — what the gate must separate                             #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("label,n,total", [
    ("block 072 seg1", 37, 1455),     # 2.5%
    ("block 072 seg2", 88, 2017),     # 4.4%
    ("block 072 seg3", 252, 1307),    # 19.3% — the worst good run measured
    ("block 85 @ Trefl 25", 6, 80),   # 7.5% — moderately wrong, known to slip
])
def test_a_minority_of_flagged_frames_does_not_block(label, n, total):
    """🔴 THE REGRESSION. These are CORRECT flights. Blocking them is what the
    per-frame gate did, and it made the flagship flight undeliverable."""
    assert _scene_reason(_reasons(n_flagged=n, total=total)) is None, (
        f"{label} ({100*n/total:.1f}% of frames) was blocked — this is the "
        f"false positive the fraction gate exists to remove"
    )


def test_the_real_calibration_fault_still_blocks():
    """🔴 The gate must still do its job. Block 85 at Trefl 0.0 flagged 100% of
    frames — every absolute °C in that run is shifted, and absolute °C is what a
    report prints."""
    reason = _scene_reason(_reasons(n_flagged=80, total=80))

    assert reason is not None, "a 100%-implausible run was allowed to publish"
    assert "80/80" in reason and "100%" in reason, (
        f"the reason must state the evidence, got: {reason!r}")


def test_the_threshold_sits_inside_the_measured_gap():
    """Pins the derivation, not the number. Whatever the threshold becomes, it has to
    stay above the worst correct run and below the fault — otherwise it is picked, not
    derived."""
    threshold = FRACTION_GATED_FLAGS[FLAG]
    worst_good = 252 / 1307      # block 072 seg3, 19.3%
    the_fault = 1.0              # block 85 @ Trefl 0.0

    assert worst_good < threshold < the_fault, (
        f"threshold {threshold} is outside the measured gap "
        f"({worst_good:.3f} .. {the_fault})")


# --------------------------------------------------------------------------- #
# It must not have loosened anything else                                      #
# --------------------------------------------------------------------------- #


def test_other_blocking_flags_still_block_on_a_single_frame() -> None:
    """🔴 Only `scene_temps_implausible` moved. A per-frame `saturated` or
    `rtk_lost` must still block immediately — those are not per-run constants and one
    frame IS the evidence."""
    reasons = _reasons(n_flagged=1, total=1000, extra_flags={"saturated"})

    assert any("saturated" in r for r in reasons), (
        "a single saturated frame no longer blocks — the fraction gate leaked")


def test_a_run_with_no_frames_does_not_divide_by_zero() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[], seen_extractor_versions=set(),
        union_quality_flags={FLAG}, total_extractions=0,
        location_id="2w-permian-block-072", quality_flag_frame_counts={FLAG: 0},
    )

    assert any("zero extractions" in r for r in reasons)


def test_missing_counts_do_not_crash_the_gate() -> None:
    """Callers that predate the counter must not explode; absent counts simply mean
    the fraction cannot be computed."""
    reasons = _build_unpublishable_reasons(
        rich_records=[], seen_extractor_versions=set(),
        union_quality_flags={FLAG}, total_extractions=100,
        location_id="2w-permian-block-072",
    )

    assert _scene_reason(reasons) is None
