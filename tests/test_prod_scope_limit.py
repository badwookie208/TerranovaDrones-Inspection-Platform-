from __future__ import annotations

"""A `-prod` promotion taken on single-site evidence must not travel.

`uniform_anomaly` and `module_segmenter` went to -prod on 2026-08-06 with strong
numbers — 79-92% recall, ZERO false positives across 750 modules on 18 verified-clean
frames — and with a limitation the arc has stated in every memo since July: **one
site, one aircraft, one labeller**. The owner promoted anyway, deliberately, on
condition the promotion is scoped.

🔴 A stage suffix cannot express that. It is GLOBAL: the day a model reads `-prod`,
every site publishes with it. So the scope lives in
``PROD_VALIDATED_LOCATION_PREFIXES`` and is checked by the gate — because a limit
recorded only in a comment fails open, which is exactly how site-specific constants
have burned this platform before.

These tests are the enforcement. If they are ever "simplified" away, the promotion
silently becomes global.
"""

import pytest

from tnv.detect import (
    PROD_VALIDATED_LOCATION_PREFIXES,
    _build_unpublishable_reasons,
)


def _reasons(location_id):
    """Gate reasons for a run that is otherwise perfectly publishable."""
    return _build_unpublishable_reasons(
        rich_records=[],
        seen_extractor_versions=set(),
        union_quality_flags=set(),
        total_extractions=5,
        location_id=location_id,
    )


def test_the_validated_site_publishes():
    assert _reasons("2w-permian-block-072") == []


def test_a_sibling_block_of_the_validated_site_publishes():
    """The prefix covers sibling blocks: the segmenter's corpus already spans two
    blocks of this site, so the evidence reaches them."""
    assert _reasons("2w-permian-block-085") == []


@pytest.mark.parametrize("elsewhere", [
    "sunrise-valley-block-01",
    "2w-odessa-block-072",          # different site, similar name
    "permian-2w-block-072",         # transposed — not the validated prefix
])
def test_any_other_site_is_blocked_with_the_reason_stated(elsewhere):
    """🔴 THE LOAD-BEARING TEST. The whole point of promoting under a scope limit."""
    reasons = _reasons(elsewhere)

    assert len(reasons) == 1
    assert "outside the validated scope" in reasons[0]
    assert "single-site evidence" in reasons[0]
    assert elsewhere in reasons[0]


def test_a_missing_location_id_fails_CLOSED():
    """"I cannot tell which site this is" must never read as "publish it"."""
    for missing in (None, ""):
        reasons = _reasons(missing)
        assert len(reasons) == 1
        assert "no [site].location_id" in reasons[0]


def test_the_scope_is_not_empty_and_not_a_catch_all():
    """A guard that enumerates something must assert the enumeration is non-empty —
    an empty tuple would block everything, and a bare '' prefix would match every
    site and quietly restore the global behaviour."""
    assert PROD_VALIDATED_LOCATION_PREFIXES, "empty scope blocks every site"
    assert all(p.strip() for p in PROD_VALIDATED_LOCATION_PREFIXES), (
        "an empty prefix matches every location_id — the scope limit would be gone")


def test_hotspot_did_not_ride_along_on_the_promotion():
    """The promotion covers the uniform stack ONLY. hotspot_unet finds 0 of 39
    marked hotspots and is floor-limited; if it ever reads -prod, that was not this
    decision."""
    pytest.importorskip("torch")
    from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY

    assert str(MODEL_VERSION_REGISTRY["hotspot"]).endswith("-candidate")
    assert str(MODEL_VERSION_REGISTRY["uniform"]).endswith("-prod")
    assert str(MODEL_VERSION_REGISTRY["segment"]).endswith("-prod")
