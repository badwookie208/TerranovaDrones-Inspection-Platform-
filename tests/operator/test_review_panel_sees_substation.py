from __future__ import annotations

"""The review panel must not claim a substation queue is empty.

`ReviewAdjudicationPanel` loads `review_queue/queue.json` through
`tnv.review_queue.load_review_queue`. Substation writes a different file with a
different item shape, in a different DIRECTORY —
`substation_review_queue/substation_queue.json`, via `tnv.substation_review`
— and this panel has **zero** references to it.

⚠️ The directory is `substation_review_queue/`, NOT `review_queue/`. The
review that surfaced this defect reported the latter, and the first draft of
this fixture inherited that error and passed its own count assertion at 0.

So the screen an operator actually opens rendered

    "No review queue yet. Run an inspection; an unpublishable run captures
     its flagged detections here for adjudication."

whether the Ohio flight produced zero findings or forty. The only route to
those findings is `python -m tnv substation-adjudicate`, which the module's own
docstring documents and no GUI surface mentions.

⛔ SAME CLASS AS THE DASHBOARD'S "ALL SITES IN GOOD CONDITION": a surface
asserting an absence it never checked for. The failure path produced the value
that means "nothing to do".

⚠️ THIS DOES NOT MAKE THE PANEL BILINGUAL, and deliberately so. Rendering
substation items here is real work — item shape, crop paths and the NETA
severity vocabulary all differ from solar's. What it fixes is the false
statement: the count is surfaced and the route is named. An operator who just
flew a substation is told their findings exist and how to reach them, instead
of being told there are none.
"""

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.pipeline_panels.review_adjudication import (
    ReviewAdjudicationPanel,
)
from tnv.substation_review import (
    REVIEW_QUEUE_DIRNAME,
    SUBSTATION_QUEUE_FILENAME,
)


#: The panel resolves `repo_root / "sites" / short_id`, so the fixture has to
#: live where it will actually look.
_SHORT_ID = "ohio-yard-2026-10-01"


def _substation_site(tmp_path, n_items: int) -> Path:
    site = tmp_path / "sites" / _SHORT_ID
    (site / REVIEW_QUEUE_DIRNAME).mkdir(parents=True)
    (site / REVIEW_QUEUE_DIRNAME / SUBSTATION_QUEUE_FILENAME).write_text(
        json.dumps({
            "schema_version": 1,
            "site_short_id": "ohio-yard",
            "items": [
                {"detection_id": "sub-%d" % i,
                 "asset_key": "BAY-01",
                 "delta_t_c": 18.0 + i}
                for i in range(n_items)
            ],
        }),
        encoding="utf-8",
    )
    return site


# --------------------------------------------------------------------------
# The count helper — where the panel learns the queue exists
# --------------------------------------------------------------------------

def test_it_counts_a_substation_queue(tmp_path):
    site = _substation_site(tmp_path, 40)
    assert ReviewAdjudicationPanel._substation_queue_size(site) == 40


def test_no_substation_queue_counts_zero(tmp_path):
    """⛔ THE CONTROL. If this returned non-zero for a solar-only site, every
    solar operator would be told to run a substation command."""
    site = tmp_path / "sites" / "solar-site"
    (site / "review_queue").mkdir(parents=True)
    assert ReviewAdjudicationPanel._substation_queue_size(site) == 0


def test_an_empty_substation_queue_counts_zero(tmp_path):
    """A captured queue with no items is genuinely nothing to adjudicate."""
    assert ReviewAdjudicationPanel._substation_queue_size(
        _substation_site(tmp_path, 0)) == 0


def test_a_corrupt_queue_does_not_raise(tmp_path):
    """🔴 THIS RUNS ON THE EMPTY-STATE PATH. An exception here would replace an
    honest "nothing yet" with a traceback dialog — worse than the message it
    exists to improve. A read failure counts as zero, which is what was being
    shown anyway."""
    site = tmp_path / "broken"
    (site / REVIEW_QUEUE_DIRNAME).mkdir(parents=True)
    (site / REVIEW_QUEUE_DIRNAME / SUBSTATION_QUEUE_FILENAME).write_text(
        "{not json", encoding="utf-8")
    assert ReviewAdjudicationPanel._substation_queue_size(site) == 0


def test_a_missing_site_dir_does_not_raise(tmp_path):
    assert ReviewAdjudicationPanel._substation_queue_size(
        tmp_path / "nope") == 0


# --------------------------------------------------------------------------
# What the operator is told
# --------------------------------------------------------------------------

def test_the_panel_reports_the_waiting_substation_findings(qtbot, tmp_path):
    """🔴 THE DEFECT. Forty findings on disk; the panel said there were none."""
    _substation_site(tmp_path, 40)
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site(_SHORT_ID, "substation")

    msg = panel._stats_label.text()
    assert "40" in msg, msg
    assert "SUBSTATION" in msg.upper(), msg
    assert "No review queue yet" not in msg, (
        "the panel still claims there is nothing to adjudicate")


def test_it_names_the_command_that_can_adjudicate_them(qtbot, tmp_path):
    """⛔ Telling an operator that findings exist and not how to reach them is
    only half a fix. `substation-adjudicate` is documented in a module
    docstring and mentioned on no GUI surface."""
    _substation_site(tmp_path, 7)
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site(_SHORT_ID, "substation")
    assert "substation-adjudicate" in panel._stats_label.text()


def test_a_solar_site_with_no_queue_keeps_the_original_message(qtbot,
                                                               tmp_path):
    """⛔ THE OVER-CORRECTION GUARD. The substation branch must not fire for
    the ordinary empty case, or every solar operator is pointed at a
    substation command for a site that has none."""
    (tmp_path / "sites" / "solar-site" / "review_queue").mkdir(parents=True)

    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("solar-site", "solar")

    msg = panel._stats_label.text()
    assert "No review queue yet" in msg
    assert "substation" not in msg.lower()


def test_saving_stays_disabled_either_way(qtbot, tmp_path):
    """The panel cannot write substation verdicts, so its Save button must not
    look as though it can. Surfacing the count changes what is SAID, not what
    the panel can do."""
    _substation_site(tmp_path, 12)
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site(_SHORT_ID, "substation")
    assert not panel._save_btn.isEnabled()
