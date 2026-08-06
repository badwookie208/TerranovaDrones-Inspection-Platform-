from __future__ import annotations

"""Every customer-facing surface must honour the delivered/withheld split — not just
the one that was fixed first.

The punch-list exports and the PDF/HTML report are built by different code paths from
different inputs: `tnv.analyze` passes `delivered` to `export_all`, while
`tnv.report` re-reads `analysis/anomalies.json`, which deliberately holds BOTH sets
because adjudication needs the withheld ones.

Filtering only the exports produced a report that said, in its own words:

    "This report covers the fault classes listed in the findings below. It does not
     report multi cell hotspot, single cell hotspot, warm cell monitor…"

three paragraphs above a findings table listing 33 single-cell hotspots, 3 multi-cell
hotspots and 297 monitor items. Each half looked right in code. Only the rendered
page showed the contradiction.

So the decision rides on the RECORD (`withheld_from_deliverable`) rather than being
re-derived per consumer, and this test pins that every surface reads it.
"""

import inspect
from pathlib import Path

import pytest

from tnv.classify import ClassifiedAnomaly


def test_the_flag_exists_on_the_record_not_just_in_a_filtered_copy():
    """A filtered copy protects one consumer; a flag protects every consumer."""
    a = ClassifiedAnomaly(
        id="x", lat=32.1, lon=-102.5, delta_t_c=5.0, class_slug="module_outage",
        class_name="Module outage", severity="High", confidence=0.9,
        recommended_action="x", production_derate=1.0, address="—")

    assert a.withheld_from_deliverable is False          # default: delivered
    assert "withheld_from_deliverable" in a.to_dict()    # survives to anomalies.json


def test_analyze_stamps_the_flag_on_withheld_findings():
    import tnv.analyze

    src = inspect.getsource(tnv.analyze)
    assert "a.withheld_from_deliverable = True" in src, (
        "analyze no longer marks withheld findings; every downstream consumer would "
        "then treat them as deliverable")


def test_the_report_filters_on_the_flag():
    """🔴 THE ONE THAT WAS MISSING. The report re-reads anomalies.json, which holds
    both sets, so it must filter or it contradicts its own scope statement."""
    import tnv.report

    src = inspect.getsource(tnv.report)
    assert 'withheld_from_deliverable' in src, (
        "tnv.report does not consult the withheld flag — it will render findings the "
        "report's own Scope section says it does not report")


def test_the_exports_receive_only_delivered_findings():
    import tnv.analyze

    src = inspect.getsource(tnv.analyze)
    assert "export_all(\n        delivered," in src or "export_all(delivered," in src, (
        "punch-list exports are no longer restricted to delivered findings")


def test_analysis_json_keeps_both_sets():
    """The withheld findings must NOT be deleted: the review queue and adjudication
    are the whole reason they are computed."""
    import tnv.analyze

    src = inspect.getsource(tnv.analyze)
    assert "classified = delivered + withheld" in src, (
        "analysis/anomalies.json no longer holds the withheld findings — "
        "adjudication loses them")


def test_the_template_scope_section_and_the_tables_cannot_disagree():
    """Both come from the same filtered list plus the same coverage block, so the
    contradiction is structurally impossible rather than merely fixed."""
    tpl = Path("templates/report.html.j2").read_text(encoding="utf-8")

    assert "summary.coverage.withheld_classes" in tpl
    # The findings table renders summary.by_class, which is computed over delivered
    # only (tnv.production_loss.summarize is called with `delivered`).
    import tnv.analyze
    src = inspect.getsource(tnv.analyze)
    assert "summarize(delivered, lm)" in src
