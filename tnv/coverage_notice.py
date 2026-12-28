"""The run's coverage warning, in words an operator can act on.

``tnv.detect`` compares how much of each frame it recognised as panel against
what the site's nameplate and flight area predict, and writes
``coverage.coverage_warning`` into ``analysis/detect_summary.json`` when the two
disagree by more than its band. It deliberately does not stop the run. Until
this module existed nothing read that key, so the one per-run signal that would
have shown block 072's under-masking was visible only to someone who opened the
JSON file.

This module READS the fill warning. It does not decide when there is one: that
band lives in ``tnv.detect._summarize_coverage`` and nowhere else.

It also says when a large share of the frames flown never reached the detector
(:data:`DROPPED_FRAMES_NOTICE_FRACTION`). That is a second, separate way for
part of an array to go unexamined, and the fill figure cannot show it because it
is computed over the frames that were kept.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

SUMMARY_RELPATH = Path("analysis") / "detect_summary.json"

UNREADABLE_NOTICE = (
    "Coverage was not checked: this run's summary file "
    "(analysis/detect_summary.json) could not be read. Run Detect again before "
    "relying on the findings."
)

#: Appended to a run panel's final status line when the run carries a notice.
COVERAGE_STATUS_SUFFIX = " Coverage notice — read the log."

#: The same, for a run whose deliverable has already gone to the customer: the
#: generic wording would tell the operator to read it "before" something that
#: has happened.
COVERAGE_DELIVERED_SUFFIX = (
    " Coverage notice on a run that was DELIVERED — read the log now."
)

#: Share of frames flown that must be EXCEEDED before the dropped-frames notice
#: appears. A frame carrying a blocking quality flag yields no findings and no
#: coverage row. Detect never stops for this: it marks the run unpublishable
#: (for ``scene_temps_implausible``, only once the flag exceeds 50 % of frames)
#: and still writes its outputs.
#:
#: Block 087 sortie 3 (2026-08-11) lost 201 of 432 frames (46.5 %) under that
#: gate and said nothing. The other five runs on record with a coverage block
#: lost 2.3 %, 4.3 %, 5.0 %, 7.3 % and 19.1 % (measured 2026-12-28 from the
#: summaries on disk). Nothing lies between 19.1 % and 46.5 %, so any cut in
#: that gap fits equally: 0.25 is a judgement from six sorties of two blocks on
#: one site, not a calibrated figure. It only decides when the operator is
#: TOLD — it blocks nothing.
DROPPED_FRAMES_NOTICE_FRACTION: float = 0.25

#: Plain words for each blocking flag (``thermography.extract.solar.quality.
#: BLOCKING_FLAGS``). Kept here rather than imported because that module pulls in
#: the whole extraction stack; a test pins the two sets equal.
BLOCKING_FLAG_WORDS: dict[str, str] = {
    "scene_temps_implausible": (
        "scene temperatures that did not look plausible against the recorded "
        "air temperature"
    ),
    "irradiance_too_low": "irradiance too low",
    "wind_too_high": "wind too high",
    "gsd_too_coarse": "too coarse a ground resolution",
    "radiometric_validation_failed": "failed radiometric validation",
    "saturated": "a saturated sensor",
    "nuc_stale": "a stale sensor calibration",
    "rtk_lost": "lost RTK positioning",
}

_NEXT_STEP = (
    "First check the module nameplate ([loss_model].module_w_dc) and the site's "
    "DC capacity in site.toml — a wrong figure there causes this warning. If "
    "both are right, have this run reviewed before anything is delivered."
)


def _number(value: object) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _is_ortho_run(site_dir: Path) -> bool:
    """True only when site.toml positively says this is an orthomosaic run.

    Detect records one "frame flown" for an orthomosaic and no per-frame
    coverage, which is otherwise indistinguishable from a frame-based run in
    which every frame was lost. Anything unreadable answers False, so the
    doubtful case keeps its warning.
    """
    try:
        import tomllib

        with open(site_dir / "site.toml", "rb") as fh:
            cfg = tomllib.load(fh)
        return (cfg.get("detect") or {}).get("source_type") == "validated_ortho"
    except (OSError, ValueError, AttributeError):
        return False


def _not_checked_notice(coverage: dict) -> Optional[str]:
    """A notice for a run that has NO warning because the check never ran.

    ``tnv.detect`` only compares against an expected fill when it can derive one
    (capacity and nameplate present, enough GPS poses, a usable flight box). When
    it cannot, it writes no warning — which is not the same as passing. Likewise
    a flight where no frame was measured at all.
    """
    measured_frames = _number(coverage.get("frames_measured"))
    flown = _number(coverage.get("frames_flown"))
    if not measured_frames:
        if flown:
            return (
                f"Coverage warning: none of the {int(flown)} frames flown were "
                "measured, so no part of the array was examined in this run. "
                "Have this run reviewed before anything is delivered."
            )
        # No frames and no flight count: the orthomosaic path, which has no
        # per-frame coverage to check.
        return None
    if _number(coverage.get("measured_over_expected")) is not None:
        return None  # checked, and inside the band
    basis = coverage.get("expected_basis")
    reason = str(basis) if basis else "no expected panel fill was recorded"
    return (
        f"Coverage was not checked for this run: {reason}. The run cannot tell "
        "whether the whole array was examined. Set the site's DC capacity "
        "([site].capacity_mw) and module nameplate ([loss_model].module_w_dc) in "
        "site.toml so the next run can check."
    )


def _dropped_frames_notice(summary: dict, coverage: dict) -> Optional[str]:
    """A notice when a large share of the frames flown was never examined."""
    measured = _number(coverage.get("frames_measured"))
    # Summaries written before 2026-08-12 (#640) carry no ``frames_flown``; the run's
    # extraction count is the same number under its older name.
    flown = _number(coverage.get("frames_flown"))
    if flown is None:
        flown = _number(summary.get("total_extractions"))
    if not measured or not flown or flown <= measured:
        return None  # nothing dropped, unknown, or the all-dropped case above
    dropped = int(flown - measured)
    if dropped / flown <= DROPPED_FRAMES_NOTICE_FRACTION:
        return None

    counts = summary.get("quality_flag_frame_counts")
    reasons = []
    if isinstance(counts, dict):
        for flag, words in BLOCKING_FLAG_WORDS.items():
            n = _number(counts.get(flag))
            if n:
                reasons.append(f"{int(n)} for {words}")
    # The flag counts are frames, but a frame can carry two flags, and a frame
    # can also be lost to a processing error with no flag at all — so these are
    # offered as what was flagged, not as a breakdown that must add up.
    why = (
        f" Frames flagged in this run: {'; '.join(reasons)} (a frame can have "
        "more than one reason)."
        if reasons else ""
    )
    return (
        f"Coverage warning: {dropped} of the {int(flown)} frames flown "
        f"({dropped / flown:.0%}) were not examined, so faults in the area they "
        f"cover may be missing from this run.{why} Detect does not stop a run "
        "for this. Check whether neighbouring frames or another sortie cover "
        "the same ground; if not, that part of the array may not have been "
        "inspected."
    )


def _join(*parts: Optional[str]) -> Optional[str]:
    kept = [p for p in parts if p]
    return "\n".join(kept) if kept else None


def coverage_notice(site_dir: "str | Path") -> Optional[str]:
    """The operator-facing coverage notice for the site's latest Detect run.

    ``None`` means there is nothing to say: no summary file (Detect has not run
    here), no per-frame coverage at all (the orthomosaic path), or a run that
    was checked and is inside the band. A frame-based run whose check could not
    run gets a "not checked" notice — see :func:`_not_checked_notice`. A run
    that lost a large share of its frames gets a line saying so, before any fill
    line. An unreadable or malformed summary is NOT silence — it
    returns :data:`UNREADABLE_NOTICE`, because "could not check" must not look
    the same as "checked and fine".
    """
    path = Path(site_dir) / SUMMARY_RELPATH
    if not path.is_file():
        return None
    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return UNREADABLE_NOTICE
    if not isinstance(summary, dict):
        return UNREADABLE_NOTICE
    coverage = summary.get("coverage")
    if coverage is None:
        return None
    if not isinstance(coverage, dict):
        return UNREADABLE_NOTICE
    if not _number(coverage.get("frames_measured")) and _is_ortho_run(
        Path(site_dir)
    ):
        return None  # an orthomosaic has no per-frame coverage to report
    return _join(
        _dropped_frames_notice(summary, coverage), _fill_notice(coverage)
    )


def _fill_notice(coverage: dict) -> Optional[str]:
    """The fill-ratio half: Detect's own warning, or "not checked"."""
    raw = coverage.get("coverage_warning")
    if not raw:
        return _not_checked_notice(coverage)

    measured = _number(coverage.get("panel_area_fraction_median"))
    expected = _number(coverage.get("expected_panel_area_fraction"))
    ratio = _number(coverage.get("measured_over_expected"))
    if measured is None or expected is None or ratio is None:
        # The warning is there but its numbers are not: pass on what Detect wrote
        # rather than drop it.
        return f"Coverage warning: {raw}. {_NEXT_STEP}"

    if ratio < 1:
        meaning = (
            "Part of the array may not have been examined, so real faults may be "
            "missing from this run."
        )
    else:
        meaning = (
            "Ground or other surfaces may have been treated as panel, so this run "
            "may contain findings that are not on a module."
        )
    return (
        f"Coverage warning: the detector recognised {measured:.1%} of a typical "
        f"frame as panel, where this site's nameplate and flight area predict "
        f"about {expected:.1%} ({ratio:.2f}x). {meaning} {_NEXT_STEP}"
    )


__all__ = ["coverage_notice", "COVERAGE_STATUS_SUFFIX", "COVERAGE_DELIVERED_SUFFIX",
           "DROPPED_FRAMES_NOTICE_FRACTION", "BLOCKING_FLAG_WORDS",
           "UNREADABLE_NOTICE",
           "SUMMARY_RELPATH"]
