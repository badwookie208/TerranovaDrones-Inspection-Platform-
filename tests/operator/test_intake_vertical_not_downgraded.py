"""Opening a substation site in the GUI must not re-label it as solar.

Until 2026-09-06, `load_submitted_site` read `[identity].vertical` and fell
back to `"solar"` — and NO site.toml on disk carries that key (0 of them;
`tnv.wizard.substation._project_to_toml` does not write one either). Submit
then wrote `out["identity"]["vertical"] = draft.vertical or "solar"`
unconditionally.

Measured end-to-end on a copy of `sites/example-substation-2026-05-22`:

    OLD CODE  loaded vertical = solar       identity = {'vertical': 'solar'}
              sensitivity after Submit = farmer_confidential
    WITH FIX  loaded vertical = substation  identity = {'vertical': 'substation'}
              sensitivity after Submit = BCSI

`farmer_confidential` is in `tnv.ai.client._CLOUD_ALLOWED_CLASSES`. So opening
a substation inspection and pressing Submit — even to correct a pilot name —
made BCSI imagery cloud-eligible, silently, with the operator doing nothing
wrong.

⛔ It is the #610 hole reopened from the other side. That fix added structural
inference as the safety net, and `[identity].vertical` takes PRECEDENCE over
it, so writing the wrong value disables the very net meant to catch this.
"""
from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import pytest

from terranova_operator.services import intake_draft as idraft

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "sites" / "example-substation-2026-05-22"
SHORT = "example-substation-2026-05-22"


@pytest.fixture
def substation_root(tmp_path):
    """A repo-shaped root holding a copy of the substation fixture."""
    if not FIXTURE.is_dir():
        pytest.skip("substation fixture site not present")
    (tmp_path / "sites").mkdir()
    shutil.copytree(FIXTURE, tmp_path / "sites" / SHORT)
    return tmp_path


def _site_cfg(root):
    return tomllib.loads(
        (root / "sites" / SHORT / "site.toml").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

def test_a_substation_site_loads_as_SUBSTATION(substation_root):
    """It has no [identity].vertical, so this is structural inference."""
    draft = idraft.load_submitted_site(substation_root, SHORT)
    assert draft is not None
    assert draft.vertical == "substation"


def test_the_fixture_genuinely_lacks_identity_vertical(substation_root):
    """If it ever gains one, the test above stops testing inference."""
    cfg = _site_cfg(substation_root)
    assert "vertical" not in cfg.get("identity", {})


def test_an_explicit_vertical_still_wins_over_structure():
    assert idraft._resolved_vertical(
        {"substation": {"bay_id": "B"}, "identity": {"vertical": "solar"}}
    ) == "solar"


def test_a_site_with_no_signal_returns_None_not_solar():
    """`unknown` and `solar` are different; conflating them caused this bug."""
    assert idraft._resolved_vertical({"site": {"name": "S"}}) is None


# --------------------------------------------------------------------------
# Writing — the regulatory half
# --------------------------------------------------------------------------

def test_SUBMIT_DOES_NOT_DOWNGRADE_THE_SENSITIVITY_CLASS(substation_root):
    """The whole finding, end to end.

    `_apply_draft_to_site_dict` RETURNS a new dict rather than mutating its
    argument — reading the input instead of the result is why this looked
    clean on three earlier attempts to reproduce it.
    """
    from tnv.delivery.sensitivity import resolve_sensitivity_class_for_site

    before = _site_cfg(substation_root)
    assert resolve_sensitivity_class_for_site(before) == "BCSI"

    draft = idraft.load_submitted_site(substation_root, SHORT)
    after = idraft._apply_draft_to_site_dict(before, draft)

    assert after["identity"]["vertical"] == "substation"
    assert resolve_sensitivity_class_for_site(after) == "BCSI", (
        "Submit downgraded a substation site's sensitivity class — "
        "farmer_confidential is cloud-eligible"
    )


def test_the_substation_block_survives_submit(substation_root):
    before = _site_cfg(substation_root)
    draft = idraft.load_submitted_site(substation_root, SHORT)
    after = idraft._apply_draft_to_site_dict(before, draft)
    assert "substation" in after


def test_a_draft_with_no_vertical_falls_back_to_STRUCTURE_not_solar():
    """The exact shape `load_submitted_site` produced before the fix."""
    d = idraft.IntakeDraft()
    d.vertical = None
    out = idraft._apply_draft_to_site_dict(
        {"substation": {"bay_id": "Bay 4"}, "site": {"name": "S"}}, d)
    assert out["identity"]["vertical"] == "substation"


def test_a_plain_solar_site_still_records_solar():
    d = idraft.IntakeDraft()
    d.vertical = None
    out = idraft._apply_draft_to_site_dict({"site": {"name": "S"}}, d)
    assert out["identity"]["vertical"] == "solar"
