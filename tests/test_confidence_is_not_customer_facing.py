"""`confidence` is a heuristic, and it does not go to the customer.

🔴 WHY. `tnv.classify._confidence_for` is a four-level heuristic — 0.95 when a
pattern hint matched and ΔT was in range, down to 0.40 — and its own docstring
says "Heuristic confidence". That word never reached the customer: it was
rendered as a bare number in a column headed **Confidence**, which a reader
takes as "95% likely correct".

MEASURED 2026-08-30 over 1,255 adjudicated findings on block 087, it does not
merely fail to inform — it points the WRONG WAY:

    confidence 0.40   n=808   actually confirmed 43.8%
    confidence 0.95   n=447   actually confirmed 30.0%
    AUC 0.474

On the unbiased random sample it measures 0.490. Both at or below chance.

Owner decision 2026-08-30: keep the heuristic internally, where it feeds class
assignment and the review queue, and remove it from the three delivered formats.
"""
from __future__ import annotations

import inspect

from tnv import punchlist


def test_the_xlsx_has_no_confidence_column():
    """Asserts against the HEADER LIST, not the whole module -- the explanatory
    comment above `_CONFIDENCE_IS_INTERNAL_ONLY` quotes the old column name, and
    a source-wide search matches its own documentation."""
    src = inspect.getsource(punchlist)
    start = src.index("headers = [")
    headers = src[start:src.index("]", start)]
    assert "Confidence" not in headers, (
        "the XLSX header re-added a Confidence column; the value behind it is "
        "anti-correlated with a finding being real")
    assert "Delta T (C)" in headers, "wrong block — this is not the header list"


def test_the_geojson_has_no_confidence_property():
    src = inspect.getsource(punchlist)
    assert '"confidence": a.confidence' not in src


def test_the_kml_placemark_does_not_state_a_confidence():
    src = inspect.getsource(punchlist)
    assert '"Confidence: "' not in src


def test_no_export_reads_the_field_at_all():
    """⭐ The guard that survives a rename of the column."""
    src = inspect.getsource(punchlist)
    assert "a.confidence" not in src, (
        "an export is reading the heuristic again — renaming the column does "
        "not make an inverted number safe to show")


def test_the_heuristic_itself_is_untouched():
    """It still feeds classification and queue ordering. This PR changed what
    reaches the customer, not what the platform computes."""
    from tnv.classify import _confidence_for

    assert callable(_confidence_for)
    src = inspect.getsource(_confidence_for)
    assert "0.95" in src and "0.40" in src


def test_the_removal_is_explained_where_someone_would_re_add_it():
    """A future reader adding the column back needs the measurement, not a
    silent absence."""
    src = inspect.getsource(punchlist)
    assert "_CONFIDENCE_IS_INTERNAL_ONLY" in src
    assert "0.474" in src, "the measurement that justifies the removal is gone"
