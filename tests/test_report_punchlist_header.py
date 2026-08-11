"""The report must not state two different anomaly counts.

🔴 THE DEFECT. Page 1's KPI reads `summary.anomaly_count`; the punch-list header
read `{{ punchlist|length }}` — a render-time count of the table's ROWS. Those
are different sets, and both were labelled "anomalies", so the SHIPPED demo
report says **16** in the KPI and **17** in the punch-list header. The extra row
is a `Reject` (class "Reflection artifact (FALSE POSITIVE)"), which `summarize`
excludes from every total but which is still listed -- correctly, because it
tells the field tech the detection was reviewed and dismissed.

⭐ The counting moved into `tnv.report._punchlist_composition`. Counting in the
template is precisely what kept this invisible: no Python test could see it, and
the two numbers only meet on the rendered page.

⚠️ THE HEADER DOES NOT RECONCILE TO THE KPI, ON PURPOSE. "16 reportable + 1
rejected = 17 listed" holds only where nothing clusters. `anomaly_count` is
summed BEFORE the cluster pass, so on a real flight (block085) it is 4,127
against 1,292 listed rows. A reconciling sentence would be arithmetic that is
false on exactly the sites that matter most. Which of the two counts is *right*
is a separate open question -- these tests pin only that the document stops
asserting both under one word.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from tnv.report import _punchlist_composition, render_html

COMMITTED_SITE = Path(__file__).resolve().parents[1] / "sites" / "permian-demo-block-a-2026-05-18"

_STABILITY = {"tolerance_m": 2.0, "band_low_m": 1.0, "band_high_m": 3.0,
              "count_tight": 2257, "count_at_tolerance": 1184, "count_loose": 653}


def _copy_site(tmp: Path) -> Path:
    """A COPY of the demo site — these tests must never write into the tracked
    customer-facing bundle (the lesson of #623)."""
    dst = tmp / COMMITTED_SITE.name
    shutil.copytree(dst=dst, src=COMMITTED_SITE,
                    ignore=shutil.ignore_patterns("preview"))
    return dst


def _text(html: str) -> str:
    """Rendered HTML as flat text — the two counts only 'meet' visually."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> str:
    site = _copy_site(tmp_path_factory.mktemp("punchlist"))
    return render_html(site, generated_at="2026-05-18T00:00:00Z").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# ⭐ The document-level invariant                                              #
# --------------------------------------------------------------------------- #


def test_every_anomaly_count_claim_in_the_report_agrees(rendered):
    """⭐ THE REGRESSION TEST. Any "<N> anomalies" phrasing anywhere in the
    report must use the SAME N. This is what failed before: 16 and 17.

    Deliberately phrased over the whole document rather than over one template
    line, because the bug was not in either number — it was in two code paths
    each printing its own and neither knowing about the other.
    """
    claims = {int(n.replace(",", ""))
              for n in re.findall(r"([\d,]+) anomalies\b", _text(rendered))}
    assert len(claims) <= 1, (
        f"the report states {sorted(claims)} for 'anomalies' — a reader gets a "
        f"different total depending on which page they are on"
    )


def test_the_punchlist_header_no_longer_competes_for_the_word(rendered):
    """The header describes its own table. It must not present its row count as
    an anomaly total, which is what put it in conflict with the KPI."""
    body = _text(rendered)
    assert "punch-list item" in body
    assert not re.search(r"17 anomalies", body)


# --------------------------------------------------------------------------- #
# The header states what it lists                                              #
# --------------------------------------------------------------------------- #


def test_the_header_counts_the_rows_it_actually_lists(rendered):
    """17 rows are listed, so the header says 17 — it does NOT get 'corrected'
    down to the KPI's 16, which would make it disagree with the table below it."""
    body = _text(rendered)
    anomalies = json.loads(
        (COMMITTED_SITE / "analysis" / "anomalies.json").read_text(encoding="utf-8"))
    listed = [a for a in anomalies if not a.get("withheld_from_deliverable")]
    assert f"{len(listed)} punch-list items" in body


def test_the_rejected_false_positive_is_disclosed_not_hidden(rendered):
    """The row stays (it records that we looked and dismissed it) and the header
    now says so, which is what makes 17 vs 16 legible instead of contradictory."""
    body = _text(rendered)
    assert "rejected as a false positive" in body
    assert "excluded from the totals above" in body


def test_the_kpi_still_reads_the_reportable_count(rendered):
    """The fix must not have moved the KPI — that number feeds the YoY delta,
    the dashboard rollup and the CMMS payload."""
    summary = json.loads(
        (COMMITTED_SITE / "analysis" / "summary.json").read_text(encoding="utf-8"))
    assert re.search(
        rf'kpi-num">{summary["anomaly_count"]}</div><div class="kpi-lbl">Anomalies found',
        rendered)


# --------------------------------------------------------------------------- #
# _punchlist_composition — counted in Python, where tests can see it           #
# --------------------------------------------------------------------------- #


def test_composition_counts_rejects_by_severity():
    out = _punchlist_composition([
        {"severity": "High", "class_slug": "hotspot"},
        {"severity": "Reject", "class_slug": "reflection_artifact"},
        {"severity": "Reject", "class_slug": "reflection_artifact"},
    ])
    assert out == {"listed": 3, "rejected": 2, "monitor": 0}


def test_composition_counts_monitor_by_CLASS_not_severity():
    """The monitor tier is defined by `class_slug == MONITOR_CLASS_SLUG`, and it
    is carried at Low severity — so keying off severity would count zero."""
    from tnv.classify import MONITOR_CLASS_SLUG

    out = _punchlist_composition([
        {"severity": "Low", "class_slug": MONITOR_CLASS_SLUG},
        {"severity": "Low", "class_slug": "soiling"},
    ])
    assert out["monitor"] == 1, "monitor rows must be found by class, not severity"
    assert out["listed"] == 2


def test_composition_of_an_empty_punchlist():
    assert _punchlist_composition([]) == {"listed": 0, "rejected": 0, "monitor": 0}


def test_a_monitor_row_is_disclosed_in_the_header(tmp_path):
    """Monitor rows are excluded from `anomaly_count` too, so they open the same
    gap as a Reject and must be disclosed the same way."""
    from tnv.classify import MONITOR_CLASS_SLUG

    site = _copy_site(tmp_path)
    path = site / "analysis" / "anomalies.json"
    anomalies = json.loads(path.read_text(encoding="utf-8"))
    seed = dict(anomalies[0])
    seed.update(id="A-MON", severity="Low", class_slug=MONITOR_CLASS_SLUG,
                class_name="Warm cell (monitor)", cluster_id=None, cluster_size=1)
    path.write_text(json.dumps(anomalies + [seed]), encoding="utf-8")

    body = _text(render_html(site, generated_at="2026-05-18T00:00:00Z")
                 .read_text(encoding="utf-8"))
    assert "sub-threshold warm cell" in body
    assert "monitor" in body.lower()


# --------------------------------------------------------------------------- #
# F3 — the accuracy footnote must not vouch for a number it did not produce    #
# --------------------------------------------------------------------------- #


def test_the_merge_claim_is_scoped_to_its_own_table(tmp_path):
    """🔴 The footnote read "nearby detections are merged before counting" with
    no subject — TRUE of the two counts in its own table, FALSE of the page-1
    KPI, which is summed before the cluster pass runs. As written it vouched for
    a number produced by a different code path."""
    site = _copy_site(tmp_path)
    summary_path = site / "analysis" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["count_stability"] = _STABILITY
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    body = _text(render_html(site, generated_at="2026-05-18T00:00:00Z")
                 .read_text(encoding="utf-8"))

    assert "Location accuracy" in body, "the accuracy section did not render"
    assert "the two counts in this table merge nearby detections" in body
    # the unscoped phrasing must not come back
    assert "detections are merged before counting" not in body
