"""The document must describe the ordering it actually has.

It said: *"The list is ordered so the entries most likely to need attention
come first."*

`rank_confirmed` sorts on the artifact rejector's score, ascending — least
artifact-like first, i.e. **most likely to be a real thermal feature**. That is
a confidence ordering, not a severity ordering.

⚠️ Measured on the bundle delivered to a customer on 2026-09-07:

| | |
|---|---|
| Pearson r(rank, ΔT) | **+0.199** |
| rank 1 | 7.8 K |
| rank 8 | 17.8 K |
| median ΔT | 10.6 K (range 4.8–27.0) |

The correlation is very slightly **positive**, so later entries run marginally
hotter — the opposite of what a reader takes "most likely to need attention"
to mean. A utility engineer reads rank as severity and can falsify the sentence
from page one of the findings in about thirty seconds.

⛔ This was the one **false statement** in the document, as opposed to the
several omissions. Omissions cost credibility slowly; a claim a reader can
disprove on the first page costs it all at once.
"""

import pytest

from tnv.screening import ScreeningEntry, render_screening_report


def _entry(rank=1, delta_t_c=7.8):
    return ScreeningEntry(
        rank=rank, detection_id="d%d" % rank,
        model_version="hotspot_unet-0.2.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=delta_t_c,
        lat=32.1, lon=-102.5, address=None,
        recommended_action="Replace module within next O&M window",
        thermal_thumbnail=None, rgb_thumbnail=None, module_id=None)


@pytest.fixture(scope="module")
def md():
    return render_screening_report(
        [_entry(1, 7.8), _entry(2, 17.8)], site_name="Block 087",
        flight_date="2026-08-11", not_looked_for=["Soiling"],
        present_but_not_screened=[], reviewed_count=1532)


# --------------------------------------------------------------------------
# The false claim is gone and cannot come back
# --------------------------------------------------------------------------

def test_the_severity_claim_is_absent(md):
    assert "most likely to need attention" not in md


@pytest.mark.parametrize("phrase", [
    "most likely to need attention",
    "most severe first",
    "worst first",
    "ordered by severity",
])
def test_no_severity_ordering_claim_in_any_form(md, phrase):
    """The specific sentence is easy to delete and easy to reintroduce in a
    paraphrase. Any of these would be equally false."""
    assert phrase.lower() not in md.lower()


# --------------------------------------------------------------------------
# What replaces it is true of the code
# --------------------------------------------------------------------------

def test_the_ordering_is_described_as_confidence(md):
    assert "how confident we are that the thermal feature" in md
    assert "is real" in md


def test_it_says_explicitly_that_rank_is_not_severity(md):
    """⛔ THE LOAD-BEARING HALF. Stating the true basis is not enough — the
    reader arrives with "rank = worst first" already assumed, so the document
    has to contradict it out loud."""
    assert "not by severity" in md
    assert "not the hottest" in md


def test_it_tells_the_reader_how_to_get_a_severity_order(md):
    """A correction that leaves the reader unable to do what they wanted is
    half a fix. Every entry carries its ΔT, so say so."""
    assert "re-ordered on severity" in md


# --------------------------------------------------------------------------
# The claim matches the sort, checked against the sort itself
# --------------------------------------------------------------------------

def test_the_sort_is_by_artifact_score_not_delta_t():
    """⛔ THE ANCHOR. Every assertion above is about prose; this one pins the
    prose to the behaviour it describes. If the sort is ever changed to rank on
    ΔT, this fails and the wording must be revisited — otherwise the document
    would drift back into misdescribing itself from the other direction.
    """
    from tnv.screening import rank_confirmed

    # Lower artifact_score sorts first. The hotter finding is deliberately
    # given the WORSE (higher) score, so a ΔT-based sort would invert this.
    detections = {
        "cool-but-certain": {
            "detection_id": "cool-but-certain", "module_id": "m-1",
            "delta_t_c": 7.8, "artifact_score": 0.01,
            "model_version": "hotspot_unet-0.2.0-prod"},
        "hot-but-doubtful": {
            "detection_id": "hot-but-doubtful", "module_id": "m-2",
            "delta_t_c": 17.8, "artifact_score": 0.90,
            "model_version": "hotspot_unet-0.2.0-prod"},
    }
    adjudications = {
        k: {"verdict": "confirmed", "module_id": v["module_id"],
            "verdict_class": "multi_cell_hotspot"}
        for k, v in detections.items()}

    entries = rank_confirmed(adjudications, detections, {}, top_n=10)
    assert len(entries) == 2, entries
    assert entries[0].detection_id == "cool-but-certain"
    assert entries[0].delta_t_c < entries[1].delta_t_c, (
        "rank 1 is the COOLER finding — which is exactly why the document may "
        "not describe the ordering as severity")
