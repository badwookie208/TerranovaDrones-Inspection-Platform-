"""The run's coverage warning, in words an operator can act on.

``tnv.detect`` compares how much of each frame it recognised as panel against
what the site's nameplate and flight area predict, and writes
``coverage.coverage_warning`` into ``analysis/detect_summary.json`` when the two
disagree by more than its band. It deliberately does not stop the run. Until
this module existed nothing read that key, so the one per-run signal that would
have shown block 072's under-masking was visible only to someone who opened the
JSON file.

This module READS the warning. It does not decide when there is one: the band
lives in ``tnv.detect._summarize_coverage`` and nowhere else.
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
COVERAGE_STATUS_SUFFIX = " Coverage warning — read the log before delivering."

_NEXT_STEP = (
    "First check the module nameplate ([loss_model].module_w_dc) and the site's "
    "DC capacity in site.toml — a wrong figure there causes this warning. If "
    "both are right, have this run reviewed before anything is delivered."
)


def _number(value: object) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def coverage_notice(site_dir: "str | Path") -> Optional[str]:
    """The operator-facing coverage notice for the site's latest Detect run.

    ``None`` means there is nothing to say: no summary file (Detect has not run
    here, or the run was not a frame-based solar run) or a summary with no
    coverage warning. An unreadable or malformed summary is NOT silence — it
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
    raw = coverage.get("coverage_warning")
    if not raw:
        return None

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


__all__ = ["coverage_notice", "COVERAGE_STATUS_SUFFIX", "UNREADABLE_NOTICE",
           "SUMMARY_RELPATH"]
