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
    # ⚠️ WAS `assert "summarize(delivered, lm)" in src` -- a SOURCE-TEXT
    # assertion, which broke the moment the call was reformatted across lines
    # while the behaviour was unchanged. That is the same anti-pattern that let
    # the detect() call-chain crash through: `test_lattice_check` asserted the
    # source text of tnv/detect.py and could not see a real TypeError.
    # Assert the STRUCTURE instead: whatever the formatting, the first
    # positional argument to summarize() must be `delivered`.
    import ast

    import tnv.analyze
    tree = ast.parse(inspect.getsource(tnv.analyze))
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call)
             and (getattr(n.func, "id", None) or getattr(n.func, "attr", None)) == "summarize"]
    assert calls, "no summarize(...) call found in tnv.analyze"
    for c in calls:
        assert c.args, "summarize() called with no positional argument"
        assert getattr(c.args[0], "id", None) == "delivered", (
            "summarize() must be called with the DELIVERED list; pricing "
            "withheld findings would put a dollar figure on output the "
            "platform does not stand behind")


def test_the_yoy_trend_panel_also_excludes_withheld_findings():
    """🔴 THE THIRD CODE PATH, found on page 3 of a rendered PDF.

    The Trend page's "Class mix shift" table listed 297 warm-cell-monitor, 33
    single-cell and 3 multi-cell rows — the exact three classes the Scope section on
    page 2 had just said were not reported.

    Every YoY consumer reads through ``load_run_anomalies``, so the filter lives
    there rather than in each caller. Two consumers were fixed one at a time before
    this; a shared reader is what stops there being a fourth.
    """
    import inspect

    import tnv.yoy.yoy as yoy_mod

    src = inspect.getsource(yoy_mod.load_run_anomalies)
    assert "withheld_from_deliverable" in src, (
        "the YoY loader does not filter withheld findings — the trend panel will "
        "contradict the report's own scope statement")


def test_the_yoy_loader_filters_and_keeps_history_intact(tmp_path):
    """Behavioural, not just structural: withheld out, and a PRIOR run written before
    the flag existed still counts in full."""
    import json

    from tnv.yoy.yoy import load_run_anomalies

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "anomalies.json").write_text(json.dumps([
        {"id": "a", "class_slug": "module_outage"},                       # legacy row
        {"id": "b", "class_slug": "module_outage",
         "withheld_from_deliverable": False},
        {"id": "c", "class_slug": "single_cell_hotspot",
         "withheld_from_deliverable": True},                              # withheld
    ]), encoding="utf-8")

    rows = load_run_anomalies(tmp_path)

    assert [r["id"] for r in rows] == ["a", "b"]


# --------------------------------------------------------------------------- #
# the scope section must never vanish (2026-08-31)
# --------------------------------------------------------------------------- #

def _scope(coverage, **summary):
    from jinja2 import ChainableUndefined, Environment, FileSystemLoader
    # ChainableUndefined so the REAL template can be rendered without building
    # a whole report context: everything this test does not supply resolves to
    # empty rather than raising, and the scope block still renders from the
    # coverage data that IS supplied.
    # ⚠️ Build the env through the PRODUCTION factory, then relax `undefined`
    # for this test's lenient summary. Constructing a bare `Environment` here
    # meant the suite rendered the template in a DIFFERENT environment from the
    # one production uses — so a filter added for production broke five tests,
    # and a filter a test happened to have would have hidden a production
    # break entirely.
    from pathlib import Path as _Path

    from tnv.report import build_report_env

    env = build_report_env(_Path("."))
    env.undefined = ChainableUndefined
    class _Lenient(dict):
        """A summary whose UNSET keys read as empty rather than raising, so the
        test supplies only the fields it is actually about."""
        def __getattr__(self, k):
            # 0, not "" -- the template compares several summary fields to
            # numbers, and a string default raises TypeError before the scope
            # block is ever reached.
            return self.get(k, 0)

    html = env.get_template("report.html.j2").render(
        summary=_Lenient(coverage=coverage, by_class=[], priority_actions=[],
                         **summary),
        anomalies=[], site={}, generated_at="", model={},
    )
    i = html.find("Scope of this inspection")
    return html[i:i + 1400] if i >= 0 else ""


def test_the_scope_section_survives_a_run_with_NOTHING_withheld():
    """🔴 It used to be gated on `withheld_count`, so it vanished entirely in
    exactly the run that looked cleanest — the target end state."""
    body = _scope({"withheld_count": 0, "withheld_classes": [],
                   "not_screened_classes": []}, inspection_complete=True)
    assert body, "the Scope section disappeared when nothing was withheld"
    assert "produced at least" in body


def test_a_class_with_NO_PRODUCER_is_named_as_not_screened():
    """The whole point: `module_outage` must be disclosed even though no record
    of it exists anywhere, delivered or withheld.

    ⚠️ The sentence deliberately says "no observations were produced", NOT "was
    not screened for". Block 087 seg3 came back inspection_complete=True with
    `module_outage` in this list -- the head RAN and found none -- and the
    platform has no class->head map to tell that from "nothing can produce it".
    """
    body = _scope({"withheld_count": 0, "withheld_classes": [],
                   "not_screened_classes": ["Module outage"]},
                  inspection_complete=True)
    assert "No observations of the following" in body
    assert "Module outage" in body
    assert "not</strong> evidence that they" in body


def test_the_all_clear_sentence_only_appears_when_it_is_TRUE():
    """It must not claim full coverage while a class is undisclosed."""
    body = _scope({"withheld_count": 0, "withheld_classes": [],
                   "not_screened_classes": ["Module outage"]},
                  inspection_complete=True)
    assert "produced at least" not in body


def test_an_incomplete_inspection_says_so_in_the_report_body():
    body = _scope({"withheld_count": 0, "withheld_classes": [],
                   "not_screened_classes": []},
                  inspection_complete=False,
                  heads_not_run=["module-outage / dead-string detector"])
    assert "This inspection is incomplete" in body
    assert "module-outage / dead-string detector" in body


def test_UNKNOWN_completeness_also_warns():
    body = _scope({"withheld_count": 0, "withheld_classes": [],
                   "not_screened_classes": []}, inspection_complete=None)
    assert "This inspection is incomplete" in body
    assert "could not be established" in body


# --------------------------------------------------------------------------- #
# the DERIVATION underneath the template
# --------------------------------------------------------------------------- #

_CFG = {
    "single_cell_hotspot": {"label": "Single cell hotspot", "severity": "High"},
    "module_outage": {"label": "Module outage", "severity": "High"},
    "reflection_artifact": {"label": "Reflection (FALSE POSITIVE)",
                            "severity": "Reject"},
}


class _A:
    def __init__(self, slug):
        self.class_slug = slug


def test_a_class_with_no_producer_is_derived_from_the_TAXONOMY():
    """🔴 The bug: both lists were Counters over records that EXIST, so a class
    nothing produced appeared in neither and vanished from the disclosure."""
    from tnv.analyze import _coverage_statement
    cov = _coverage_statement([_A("single_cell_hotspot")], [], class_config=_CFG)
    assert cov["delivered_classes"] == ["single_cell_hotspot"]
    assert cov["withheld_classes"] == []
    assert cov["not_screened_classes"] == ["Module outage"]


def test_a_class_that_was_WITHHELD_is_not_also_called_unscreened():
    """Withheld and never-looked-for are different statements; a class must not
    appear as both."""
    from tnv.analyze import _coverage_statement
    cov = _coverage_statement([], [_A("module_outage")], class_config=_CFG)
    assert "Module outage" not in cov["not_screened_classes"]


def test_REJECT_severity_classes_are_never_disclosed_as_unscreened():
    """'We did not look for false positives' is not a scope limitation a
    customer needs told."""
    from tnv.classify import classes_with_no_producer
    assert classes_with_no_producer(_CFG, set()) == ["Module outage",
                                                     "Single cell hotspot"]


def test_an_empty_config_yields_nothing_rather_than_raising():
    from tnv.classify import classes_with_no_producer
    assert classes_with_no_producer({}, set()) == []
    assert classes_with_no_producer(None, set()) == []


def test_screening_and_the_census_agree_on_what_was_not_screened():
    """They had drifted -- screening did it correctly while the census counted
    records -- and the drift reached a customer document.

    ⚠️ This asserted `"classes_with_no_producer" in inspect.getsource(...)`
    first. The mutation "return [] instead of delegating" SURVIVED it, because
    the import line keeps the string alive after the call is gone. A source-text
    assertion again -- the third today. Assert the BEHAVIOUR: both paths must
    return the same answer for the same taxonomy and the same produced set."""
    from tnv.analyze import _coverage_statement
    from tnv.screening import _classes_not_screened

    census = _coverage_statement([_A("single_cell_hotspot")], [],
                                 class_config=_CFG)["not_screened_classes"]
    triage = _classes_not_screened(
        _CFG, {"x": {"class_slug": "single_cell_hotspot"}})
    assert census == triage == ["Module outage"]


def test_the_MONITOR_tier_is_never_called_unscreened():
    """🔴 Caught by reading the first real render: the demo report announced it
    had not screened for "Warm cell below IEC threshold (MONITOR)".

    The monitor tier is populated by the same head that produces the reportable
    hotspot classes, so an empty tier means "nothing fell below the threshold",
    not "nobody looked" -- the opposite of what the disclosure would say."""
    from tnv.classify import MONITOR_CLASS_SLUG, classes_with_no_producer
    cfg = dict(_CFG)
    cfg[MONITOR_CLASS_SLUG] = {"label": "Warm cell (MONITOR)", "severity": "Low"}
    out = classes_with_no_producer(cfg, set())
    assert "Warm cell (MONITOR)" not in out
    assert "Module outage" in out          # a real gap still reported


def test_the_disclosure_never_claims_a_class_was_NOT_SCREENED_FOR():
    """🔴 The wording is a CLAIM the data cannot support.

    `classes_with_no_producer` is taxonomy minus produced RECORDS, so a class
    whose head ran and found nothing lands in the same list as a class nothing
    can produce. Saying "not screened for" asserts the second. Block 087 seg3
    proved it live: inspection_complete=True with `module_outage` listed.

    Pinned so nobody restores the stronger sentence without first building the
    class->head map that would justify it."""
    body = _scope({"withheld_count": 0, "withheld_classes": [],
                   "not_screened_classes": ["Module outage"]},
                  inspection_complete=True)
    assert "not screened for" not in body
    assert "No observations of the following" in body
