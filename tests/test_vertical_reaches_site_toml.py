"""A substation site must never be classified as cloud-eligible.

🔴 THE ONLY FINDING FROM THE 2026-08-07 GUI AUDIT WITH REGULATORY EXPOSURE.

The chain, verified end to end on 2026-08-10 before anything was changed:

1. the intake GUI captures the vertical (``IntakeDraft.vertical``);
2. ``_apply_draft_to_site_dict`` DROPPED it, so no site.toml the operator app
   ever wrote contains ``[identity].vertical`` — all 20 files under ``sites/``
   were missing it, including ``example-substation-2026-05-22``;
3. ``resolve_sensitivity_class_for_site`` then fell through to
   ``DEFAULT_SENSITIVITY_CLASS = "farmer_confidential"``;
4. ``farmer_confidential`` is in ``tnv.ai.client._CLOUD_ALLOWED_CLASSES``,
   so ``select_client`` returns a real cloud client instead of
   ``UnavailableClient``.

Net: **a substation job was classified non-BCSI and its context was eligible to
route to the Anthropic API.** Substation imagery is BCSI under NERC CIP;
methane is CEII.

Fourth instance of the write/read asymmetry after #555 / #563 / #564 — one side
captures a value, the other reads a different key or none at all.

⭐ Two fixes, because they cover different populations: persisting the key fixes
NEW sites, and structural inference fixes the ones already on disk. A test for
only the first would have left every existing substation site exposed.
"""
from __future__ import annotations

import pytest

from terranova_operator.services.intake_draft import (
    IntakeDraft,
    _apply_draft_to_site_dict,
)
from tnv.ai.client import _CLOUD_ALLOWED_CLASSES
from tnv.delivery.sensitivity import (
    DEFAULT_SENSITIVITY_CLASS,
    infer_vertical_from_structure,
    resolve_sensitivity_class_for_site,
)

SENSITIVE = {"substation": "BCSI", "methane": "CEII"}


def _site(**kw) -> dict:
    return _apply_draft_to_site_dict({}, IntakeDraft(short_id="s1", **kw))


# --------------------------------------------------------------------------- #
# ⭐ The promote path must persist what the GUI captured                        #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("vertical", ["solar", "substation", "methane", "agriculture"])
def test_promote_writes_the_vertical(vertical):
    assert _site(vertical=vertical)["identity"]["vertical"] == vertical


def test_the_vertical_survives_into_the_sensitivity_class():
    """The end-to-end claim: what the operator picked decides the class."""
    for vertical, expected in SENSITIVE.items():
        assert resolve_sensitivity_class_for_site(_site(vertical=vertical)) == expected


@pytest.mark.parametrize("vertical", list(SENSITIVE))
def test_a_sensitive_vertical_is_never_cloud_eligible(vertical):
    """🔴 THE POINT, stated as the thing that must not happen.

    Asserting the class string alone would still pass if someone added BCSI to
    the cloud allowlist. This asserts the CONSEQUENCE instead.
    """
    cls = resolve_sensitivity_class_for_site(_site(vertical=vertical))
    assert cls not in _CLOUD_ALLOWED_CLASSES, (
        f"a {vertical} site resolved to {cls!r}, which is cloud-eligible"
    )


def test_an_unset_vertical_still_writes_the_solar_default():
    """⚠️ Written unconditionally. A falsy guard could not tell "operator chose
    solar" from "nothing set", and the absent case is the hole being closed."""
    assert _site()["identity"]["vertical"] == "solar"


@pytest.mark.parametrize("raw,expected", [
    ("Substation", "substation"),
    ("  METHANE  ", "methane"),
    ("Solar", "solar"),
])
def test_the_written_vertical_is_normalised(raw, expected):
    """The map is keyed on lowercase; an unnormalised value would silently miss
    it and fall through to the cloud-eligible default."""
    assert _site(vertical=raw)["identity"]["vertical"] == expected
    if expected in SENSITIVE:
        assert resolve_sensitivity_class_for_site(_site(vertical=raw)) == SENSITIVE[expected]


def test_promote_does_not_clobber_an_existing_identity_block():
    existing = {"identity": {"short_id": "keep-me", "vertical": "solar"}}
    out = _apply_draft_to_site_dict(existing, IntakeDraft(short_id="s1", vertical="substation"))
    assert out["identity"]["short_id"] == "keep-me"
    assert out["identity"]["vertical"] == "substation"


# --------------------------------------------------------------------------- #
# ⭐ Structural inference — what protects the files ALREADY on disk             #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("block,expected", [
    ("substation", "BCSI"),
    ("methane", "CEII"),
])
def test_a_legacy_file_with_no_vertical_is_classified_from_its_blocks(block, expected):
    """🔴 THE LIVE CASE. Every site.toml on disk predates the fix, so this is
    not hypothetical — `example-substation-2026-05-22` resolves through here."""
    cfg = {"site": {"short_id": "legacy"}, block: {"site_id": "x"}}
    assert "identity" not in cfg
    assert resolve_sensitivity_class_for_site(cfg) == expected
    assert resolve_sensitivity_class_for_site(cfg) not in _CLOUD_ALLOWED_CLASSES


def test_a_solar_file_with_no_vertical_keeps_the_default():
    """⚠️ The fix must not sweep ordinary solar sites into a stricter class —
    that would disable the assistant on every existing site."""
    cfg = {"site": {"short_id": "legacy"}, "loss_model": {"module_w_dc": 550}}
    assert resolve_sensitivity_class_for_site(cfg) == DEFAULT_SENSITIVITY_CLASS


def test_inference_returns_none_rather_than_guessing_solar():
    """It answers only the question it can answer; the caller owns the default."""
    assert infer_vertical_from_structure({"loss_model": {}}) is None
    assert infer_vertical_from_structure({}) is None
    assert infer_vertical_from_structure("not a dict") is None


def test_an_explicit_vertical_beats_the_structure():
    """Precedence: a recorded fact outranks an inferred one."""
    cfg = {"identity": {"vertical": "substation"}, "loss_model": {}}
    assert resolve_sensitivity_class_for_site(cfg) == "BCSI"


def test_an_explicit_security_override_still_wins():
    cfg = {"security": {"sensitivity_class": "CEII"}, "substation": {}}
    assert resolve_sensitivity_class_for_site(cfg) == "CEII"


@pytest.mark.parametrize("junk", ["", "   ", 5, [], None])
def test_a_non_dict_marker_block_does_not_trigger_inference(junk):
    """⚠️ A scalar `substation = "yes"` is not a substation block. Inferring
    from it would be guessing from a typo."""
    assert infer_vertical_from_structure({"substation": junk}) is None


# --------------------------------------------------------------------------- #
# Guards the guard                                                             #
# --------------------------------------------------------------------------- #


def test_the_default_really_is_cloud_eligible():
    """If this ever stops being true the tests above still pass while asserting
    nothing — the whole finding rests on this being the case."""
    assert DEFAULT_SENSITIVITY_CLASS in _CLOUD_ALLOWED_CLASSES
