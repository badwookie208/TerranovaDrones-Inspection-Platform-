"""A GUI-created site could not run at all.

`tnv.detect._require_detect_cfg` demands `source_type`, `tenant_id`, `site_id`
and `mission_id` in `[detect]`. The GUI intake wrote none of them, so a site
created entirely in the app raised
`KeyError: '[detect] section is missing from site.toml'` before Detect even
started.

⚠️ Fixing the `[loss_model]` gap earlier the same day moved the failure one
stage EARLIER — from Analyze to Detect — it did not make the site runnable.
That is why this test exists separately: the two gaps look like one bug and
are not.

Every value here is DERIVED from something the operator already typed
(customer slug, site short_id, flight date), using the same rules as
`tnv/wizard/site.py`. None is a decision a week-one operator could make, which
is why the GUI must never show them.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from terranova_operator.services import intake_draft as idraft

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _root(monkeypatch):
    monkeypatch.setattr(idraft, "_REPO_ROOT_FOR_DRAFT", REPO)


def _draft(**kw):
    d = idraft.IntakeDraft()
    d.short_id = "acme-x-2026-09-14"
    d.customer_slug = "acme-energy"
    d.flight_date = "2026-09-14"
    for k, v in kw.items():
        setattr(d, k, v)
    return d


def _out(**kw):
    return idraft._apply_draft_to_site_dict({}, _draft(**kw))


# --------------------------------------------------------------------------
# The site can actually run
# --------------------------------------------------------------------------

def test_a_terra_ortho_site_satisfies_the_detect_contract():
    from tnv.detect import _require_detect_cfg

    _require_detect_cfg(_out(radiometric_tif_path="terra/ortho.tif"))


def test_an_existing_hand_written_frames_dir_is_completed():
    """A site scaffolded elsewhere, then edited in the GUI, must still run."""
    from tnv.detect import _require_detect_cfg

    existing = {"detect": {"rjpeg_frame": {"frames_dir": "G:/frames"}}}
    out = idraft._apply_draft_to_site_dict(existing, _draft())
    _require_detect_cfg(out)
    assert out["detect"]["source_type"] == "rjpeg_frame"


# --------------------------------------------------------------------------
# The derived values
# --------------------------------------------------------------------------

def test_the_identity_keys_are_derived_from_what_the_operator_typed():
    det = _out(radiometric_tif_path="terra/ortho.tif")["detect"]
    assert det["tenant_id"] == "acme-energy"       # customer slug
    assert det["site_id"] == "acme-x-2026-09-14"   # site short_id
    assert det["mission_id"] == "2026-09-14-am-01"  # flight date


def test_a_missing_customer_slug_falls_back_to_the_ad_hoc_tenant():
    """Mirrors `tnv/wizard/site.py` rather than inventing a second rule."""
    det = _out(customer_slug="", radiometric_tif_path="t.tif")["detect"]
    assert det["tenant_id"] == "_ad_hoc"


def test_an_existing_value_is_never_overwritten():
    existing = {"detect": {"tenant_id": "hand-set", "site_id": "hand-set",
                           "mission_id": "hand-set",
                           "source_type": "validated_ortho",
                           "validated_ortho": {"ortho_path": "x.tif"}}}
    det = idraft._apply_draft_to_site_dict(existing, _draft())["detect"]
    assert det["tenant_id"] == "hand-set"
    assert det["mission_id"] == "hand-set"


# --------------------------------------------------------------------------
# What it refuses to invent
# --------------------------------------------------------------------------

def test_NO_source_type_is_invented_when_neither_source_exists():
    """⛔ The remaining half of the gap, and it must stay visible.

    There is no photo-folder field in the GUI at all, so an SD-card
    inspection still cannot be created in the app. Defaulting `source_type`
    would satisfy the check while pointing at a path that does not exist —
    the error must keep naming the missing piece.
    """
    from tnv.detect import _require_detect_cfg

    out = _out()
    # No source at all -> no [detect] block written. Absent is clearer than
    # half-present, and `test_no_tif_leaves_the_detect_block_untouched` in
    # test_intake_draft.py pins that contract.
    assert "source_type" not in out.get("detect", {})
    with pytest.raises(Exception):
        _require_detect_cfg(out)


def test_no_mission_id_is_invented_without_a_flight_date():
    """A fabricated mission id would mislabel every audit record."""
    out = _out(flight_date="", radiometric_tif_path="t.tif")
    assert "mission_id" not in out["detect"]


def test_nothing_is_written_without_a_short_id():
    """No site identity means no [detect] identity."""
    d = _draft(radiometric_tif_path="t.tif")
    d.short_id = ""
    out = idraft._apply_draft_to_site_dict({}, d)
    assert "tenant_id" not in out.get("detect", {})
