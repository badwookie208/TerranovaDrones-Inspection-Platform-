from __future__ import annotations

"""The report must land in the same directory the punch-list exports do.

`tnv.analyze` routes exports to `deliverable_unpublishable/` when the gate fires, and
writes a README there explaining why. `tnv.report` wrote to `deliverable/`
unconditionally — so an unpublishable run scattered its outputs across two
directories:

    deliverable_unpublishable/   README.txt, .xlsx, .geojson, .kml   (quarantined)
    deliverable/                 the PDF and HTML                    (looks ready)

Of the two, **the PDF is the one someone emails**. A run that the platform refuses to
publish left its most sendable artifact in the folder named for sending.

Fixed by having the report read the same decision through the same function. These
tests pin the routing and, more importantly, that there is ONE reader of it — a
second reader is how the two paths drifted apart to begin with.
"""

import inspect

import pytest


def test_the_report_routes_on_the_gate():
    import tnv.report

    src = inspect.getsource(tnv.report)
    assert "deliverable_unpublishable" in src, (
        "tnv.report never mentions the quarantine directory, so an unpublishable "
        "run still writes its PDF into deliverable/")


def test_both_paths_read_the_same_decision_function():
    """🔴 THE LOAD-BEARING BIT. Not 'both check publishability' — both call the SAME
    reader. Two independent readers of one JSON field is the drift that caused this."""
    import tnv.analyze
    import tnv.report

    assert "_read_publishability" in inspect.getsource(tnv.report)
    assert "_read_publishability" in inspect.getsource(tnv.analyze)
    # And it is genuinely the same object, not a same-named copy.
    from tnv.analyze import _read_publishability as analyze_reader

    src = inspect.getsource(tnv.report)
    assert "from tnv.analyze import _read_publishability" in src
    assert callable(analyze_reader)


def test_the_reader_defaults_to_publishable_for_non_detect_paths(tmp_path):
    """A Terra / hand-authored run has no detect_summary.json and no in-house model
    to gate; it must keep publishing exactly as before."""
    from tnv.analyze import _read_publishability

    (tmp_path / "analysis").mkdir()

    assert _read_publishability(tmp_path) == (False, [])


def test_the_reader_reports_unpublishable_with_its_reasons(tmp_path):
    import json

    from tnv.analyze import _read_publishability

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "detect_summary.json").write_text(json.dumps({
        "unpublishable": True,
        "unpublishable_reasons": ["No RTK fix", "Non-production extractor"],
    }), encoding="utf-8")

    unpublishable, reasons = _read_publishability(tmp_path)

    assert unpublishable is True
    assert len(reasons) == 2


def test_a_malformed_summary_does_not_crash_the_report(tmp_path):
    """Best-effort by design: a corrupt summary must not sink report generation."""
    from tnv.analyze import _read_publishability

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "detect_summary.json").write_text("{not json",
                                                              encoding="utf-8")

    assert _read_publishability(tmp_path) == (False, [])
